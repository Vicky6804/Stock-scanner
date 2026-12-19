import copy
import unittest
from unittest.mock import patch

from app.quant.regime import add_regimes
from app.quant.research_features import ResearchParameters,research_features
from app.quant.research_contract import ResearchRequest,HigherConfirmation
from app.quant.volume import add_volume
from app.quant.labs_api import research_lab
from test_quant_research_labs import candles,START,STEP
import test_quant_research_labs as fixtures


class RegimeTests(unittest.TestCase):
    def rows(self,n):
        return [dict(end_time=START+(i+1)*STEP,trend_ema=100,trend_slope_pct=.03,adx=30,
                     volatility_percentile=90,volatility_expansion_pct=15,
                     volume_quote_rvol=1.5,volume_capacity_pass=1) for i in range(n)]

    def run_rows(self,rows,p=None,bars=None):
        bars=bars or candles(prices=[101]*len(rows))
        history=add_regimes(bars,rows,p or ResearchParameters())
        return rows,history

    def test_confirmation_timing_and_independent_dimensions(self):
        rows,history=self.run_rows(self.rows(5))
        self.assertIsNone(rows[1]['regime_direction'])
        self.assertEqual(rows[2]['regime_direction'],1)
        self.assertEqual(rows[2]['regime_trend'],2)
        self.assertEqual(rows[2]['regime_volatility'],1)
        self.assertEqual(rows[2]['regime_volatility_motion'],1)
        self.assertEqual(rows[2]['regime_liquidity'],1)
        self.assertEqual(len(history),5)
        self.assertTrue(all(h['confirmed_at']==START+3*STEP for h in history))
        evidence=rows[4]['regime_evidence']['direction']
        self.assertEqual(evidence['duration_bars'],3)
        self.assertEqual(evidence['duration_ms'],2*STEP)
        self.assertEqual(rows[4]['regime_evidence_agreement'],1)

    def test_hysteresis_prevents_threshold_chatter(self):
        rows=self.rows(9)
        for row in rows[3:]:
            row.update(trend_slope_pct=.005,adx=22,volatility_percentile=77,
                       volatility_expansion_pct=6,volume_quote_rvol=.8)
        rows,history=self.run_rows(rows)
        self.assertEqual(len(history),5)
        self.assertEqual(rows[-1]['regime_trend'],2)
        self.assertEqual(rows[-1]['regime_evidence_agreement'],1)

    def test_transition_requires_consecutive_evidence_and_is_not_backdated(self):
        rows=self.rows(10)
        for i in [3,4,6,7,8,9]:
            rows[i]['trend_slope_pct']=0
        rows,history=self.run_rows(rows)
        self.assertEqual(rows[4]['regime_direction'],1)
        self.assertEqual(rows[4]['regime_evidence']['direction']['pending_bars'],2)
        self.assertEqual(rows[5]['regime_evidence']['direction']['pending_bars'],0)
        self.assertEqual(rows[7]['regime_direction'],1)
        self.assertEqual(rows[8]['regime_direction'],0)
        transitions=[h for h in history if h['dimension']=='direction']
        self.assertEqual(transitions[-1]['effective_since'],START+9*STEP)
        self.assertEqual(rows[7]['regime_evidence_agreement'],.8)

    def test_insufficient_capacity_is_immediate_and_recovery_persists(self):
        rows=self.rows(8)
        rows[3]['volume_capacity_pass']=0
        rows,history=self.run_rows(rows)
        self.assertEqual(rows[3]['regime_liquidity'],-1)
        self.assertEqual(rows[5]['regime_liquidity'],-1)
        self.assertEqual(rows[6]['regime_liquidity'],1)
        self.assertIn('immediate',next(h for h in history if h['current']==-1)['reason'])

    def test_liquidity_recovery_hysteresis(self):
        rows=self.rows(12)
        for row in rows[3:6]:row['volume_quote_rvol']=.5
        for row in rows[6:9]:row['volume_quote_rvol']=.8
        rows,_=self.run_rows(rows)
        self.assertEqual(rows[5]['regime_liquidity'],0)
        self.assertEqual(rows[8]['regime_liquidity'],0)
        self.assertEqual(rows[10]['regime_liquidity'],0)
        self.assertEqual(rows[11]['regime_liquidity'],1)

    def test_unknown_and_gap_reset_with_explicit_history(self):
        rows=self.rows(7);rows[3]['adx']=None
        rows,history=self.run_rows(rows)
        self.assertIsNone(rows[3]['regime_trend'])
        self.assertEqual(rows[3]['regime_direction'],1)
        self.assertEqual(rows[3]['regime_evidence_coverage'],.8)
        self.assertEqual(rows[6]['regime_trend'],2)
        self.assertTrue(any(h['reason']=='unavailable evidence' for h in history))
        bars=candles(prices=[101]*4)+candles(prices=[101]*3,start=START+5*STEP)
        gap_rows=self.rows(7)
        for row,bar in zip(gap_rows,bars):row['end_time']=bar.end_time
        output,history=self.run_rows(gap_rows,bars=bars)
        self.assertIsNone(output[4]['regime_direction'])
        self.assertEqual(output[6]['regime_evidence']['direction']['duration_bars'],1)
        self.assertEqual(sum(h['reason']=='data gap' for h in history),5)

    def test_prefix_invariance_and_parameter_validation(self):
        rows=self.rows(25);rows[12]['volume_capacity_pass']=0
        full,_=self.run_rows(copy.deepcopy(rows))
        prefix,_=self.run_rows(copy.deepcopy(rows[:15]))
        self.assertEqual(full[:15],prefix)
        for settings in [dict(regime_adx_exit=10),dict(regime_slope_exit=.03),
                         dict(regime_motion_exit=11),dict(regime_vol_hysteresis=40),
                         dict(regime_liquidity_recover=.5)]:
            with self.assertRaises(ValueError):ResearchParameters(**settings)

    def test_real_feature_pipeline_and_api_replay(self):
        bars=candles(200);p=ResearchParameters(volume_min_quote=0,volume_order_quote=1)
        rows=research_features(bars,'1m',p);add_volume(bars,rows,'1m',p)
        history=add_regimes(bars,rows,p)
        self.assertTrue(history)
        self.assertTrue(all(r['regime_volatility'] is None for r in rows[:120]))
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],start=START,end=bars[-1].end_time,dataset_hash='fixture')
        request=ResearchRequest(module='regime',dataset={'interval':'1m'},metric='regime_evidence_coverage',
                                threshold=0,trigger='level',parameters=p)
        with patch('app.quant.labs_api.candles',return_value=dataset):
            first=research_lab(request)
            replay=research_lab(ResearchRequest.model_validate(first['research']['settings']))
        self.assertEqual(first['analysis_hash'],replay['analysis_hash'])
        self.assertEqual(first['research']['regime_transitions'],history)
        self.assertGreater(first['research']['event_count'],0)

    def test_completed_higher_regime_confirmation(self):
        request=ResearchRequest(module='trend',dataset={'interval':'1m'},
            confirmation=HigherConfirmation(timeframe='5m',metric='regime_direction'))
        with patch('app.quant.labs_api.candles',side_effect=fixtures.ResearchAPITests().dataset):
            result=research_lab(request)
        self.assertTrue(any(row['higher_timeframe_evidence']['passed'] is True for row in result['research']['observations']))
        self.assertTrue(all(row['higher_timeframe_evidence']['bar_end']<=row['end_time'] for row in result['research']['observations']))
