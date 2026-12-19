import math
import random
import unittest
from unittest.mock import patch

import numpy as np

from app.quant.mean_reversion import equilibrium_statistics, hurst_variogram, add_mean_reversion
from app.quant.research_features import ResearchParameters, research_features
from app.quant.research_contract import ResearchRequest
from app.quant.labs_api import research_lab
from app.quant.market_data import CandleQuery
from test_quant_research_labs import candles, START, STEP


class MeanReversionTests(unittest.TestCase):
    def prices(self, count=180):
        rng=random.Random(721)
        x=0
        result=[]
        for _ in range(count):
            x=.7*x+rng.gauss(0,.01)
            result.append(100*math.exp(x))
        return result

    def features(self,bars,p=None):
        p=p or ResearchParameters(mr_window=50)
        return add_mean_reversion(bars,research_features(bars,'1m',p),p)

    def test_ar1_exact_half_life_and_invalid_phi(self):
        values=[4+.2*.8**i for i in range(40)]
        result=equilibrium_statistics(values)
        self.assertAlmostEqual(result['mr_ar1_phi'],.8,places=10)
        self.assertAlmostEqual(result['mr_half_life_bars'],-math.log(2)/math.log(.8),places=9)
        self.assertAlmostEqual(result['mr_equilibrium_log_price'],4,places=10)
        self.assertIsNone(equilibrium_statistics([4+.001*i for i in range(40)])['mr_half_life_bars'])
        self.assertIsNone(equilibrium_statistics([4+.1*(-.8)**i for i in range(40)])['mr_half_life_bars'])
        flat=equilibrium_statistics([4]*50)
        self.assertIsNone(flat['mr_adf_pvalue'])
        self.assertIn('degenerate',flat['mr_statistics_reason'])

    def test_adf_statistic_against_independent_design_matrix(self):
        x=np.log(self.prices(80));delta=np.diff(x)
        # Delta x[t] = intercept + beta*x[t-1] + gamma*Delta x[t-1] + residual.
        matrix=np.column_stack([np.ones(len(x)-2),x[1:-1],delta[:-1]])
        target=delta[1:]
        beta=np.linalg.lstsq(matrix,target,rcond=None)[0]
        residual=target-matrix@beta
        covariance=np.linalg.inv(matrix.T@matrix)*(residual@residual)/(len(target)-3)
        statistic=beta[1]/math.sqrt(covariance[1,1])
        actual=equilibrium_statistics(list(x),lags=1)
        self.assertAlmostEqual(actual['mr_adf_statistic'],statistic,places=7)
        self.assertEqual(actual['mr_adf_nobs'],78)
        self.assertGreaterEqual(actual['mr_adf_pvalue'],0)
        self.assertLessEqual(actual['mr_adf_pvalue'],1)

    def test_warmup_deviations_and_prefix_invariance(self):
        bars=candles(prices=self.prices(),start=START+STEP)
        full=self.features(bars)
        self.assertIsNone(full[48]['mr_price_zscore'])
        window=np.array([float(c.close) for c in bars[:50]])
        self.assertAlmostEqual(full[49]['mr_price_zscore'],(window[-1]-window.mean())/window.std(ddof=1))
        returns=np.diff(np.log(window))
        self.assertAlmostEqual(full[49]['mr_return_zscore'],(returns[-1]-returns.mean())/returns.std(ddof=1))
        self.assertEqual(full[:115],self.features(bars[:115]))
        self.assertIsNone(full[49]['mr_distance_vwap_pct']) # Truncated first UTC session.

    def test_gap_resets_and_constant_window_is_unknown(self):
        bars=candles(prices=self.prices(100))
        after=candles(prices=self.prices(60),start=START+101*STEP)
        joined=self.features(bars+after)
        self.assertEqual(joined[100:],self.features(after))
        self.assertIsNone(joined[148]['mr_adf_pvalue'])
        flat=self.features(candles(prices=[100]*65))[-1]
        for name in ['mr_price_zscore','mr_return_zscore','mr_half_life_bars','mr_hurst','mr_adf_pvalue']:
            self.assertIsNone(flat[name],name)

    def test_hurst_independent_slope_and_scale_invariance(self):
        values=np.log(self.prices(100))
        lags=range(2,21)
        x=np.log(list(lags));y=np.log([np.std(values[lag:]-values[:-lag],ddof=1) for lag in lags])
        slope=sum((a-x.mean())*(b-y.mean()) for a,b in zip(x,y))/sum((a-x.mean())**2 for a in x)
        self.assertAlmostEqual(hurst_variogram(values),slope)
        self.assertAlmostEqual(hurst_variogram(values+10),slope)

    def test_guard_filters_both_cohorts_and_replay(self):
        bars=candles(prices=self.prices())
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],dataset_hash='fixture-only',
                     start=bars[0].open_time,end=bars[-1].end_time)
        request=ResearchRequest(module='mean-reversion',dataset=CandleQuery(interval='1m'),
            metric='mr_price_zscore',operator='gt',threshold=-100,trigger='level',event_spacing_bars=1,
            parameters=ResearchParameters(mr_window=50,mr_max_adx=10))
        with patch('app.quant.labs_api.candles',return_value=dataset):
            guarded=research_lab(request)
            unguarded=research_lab(request.model_copy(update={'mean_reversion_guard':False}))
            replay=research_lab(ResearchRequest.model_validate(guarded['research']['settings']))
        self.assertEqual(guarded['analysis_hash'],replay['analysis_hash'])
        self.assertNotEqual(guarded['analysis_hash'],unguarded['analysis_hash'])
        research=guarded['research']
        self.assertGreater(research['mean_reversion_guard']['rejected'],0)
        self.assertLess(research['eligible_signal_bars'],unguarded['research']['eligible_signal_bars'])
        self.assertTrue(all(event['features']['adx']<=10 for event in research['events']))
        self.assertEqual(research['event_count'],research['eligible_signal_bars'])
        self.assertTrue(research['horizon_summary']['5']['unconditional_same_sample']['count']<=research['eligible_signal_bars'])

    def test_defaults_and_alignment_validation(self):
        request=ResearchRequest(module='mean-reversion')
        self.assertEqual((request.operator,request.threshold),('lt',-2))
        self.assertTrue(request.mean_reversion_guard)
        with self.assertRaises(ValueError):
            add_mean_reversion(candles(2),[],ResearchParameters())
