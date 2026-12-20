from copy import deepcopy
from decimal import Decimal
import math
import unittest

from scipy.stats import pearsonr, spearmanr

from app.quant.factor_research import FactorRequest, factor_study, summarize
from app.quant.market_data import Candle
from app.quant.portfolio_ledger import LedgerError
from test_quant_research_labs import candles, changed, START, STEP


class FactorResearchTests(unittest.TestCase):
    def request(self,symbols=None,**changes):
        body=dict(dataset=dict(interval='1m',limit=40),symbols=symbols or ['AAAUSDT','BBBUSDT','CCCUSDT','DDDUSDT'],
            model=dict(factors=[dict(factor='momentum',weight=3),dict(factor='trend',weight=1)]),
            parameters=dict(trend_period=3,lookback=2,atr_period=2,volatility_window=5,percentile_lookback=20,
                volume_window=2,volume_profile_window=2,volume_profile_bins=2,regime_persistence=1),
            gates=dict(min_quote_volume=0,order_quote=1,max_participation_pct=100,max_natr_pct=100),
            momentum_lookback=2,horizons=[1,3],top_n=1)
        body.update(changes);return FactorRequest.model_validate(body)

    def data(self,n=40,symbols=None):
        symbols=symbols or self.request().symbols
        return {**{s:candles(prices=[100*(1+(.004*(j+1)))**i for i in range(n)]) for j,s in enumerate(symbols)},
                'BTCUSDT':candles(prices=[100*1.006**i for i in range(n)])}

    def snapshot(self,panel):
        return {k:v for k,v in panel.items() if k!='forward'}

    def test_extracted_independent_returns_weights_costs_and_ic(self):
        request=self.request();result=factor_study(self.data(),request)
        panel=next(p for p in result['timeline'] if p['eligible'])
        self.assertEqual(panel['decision_time'],START+3*STEP)
        self.assertEqual(result['eligible_decisions'],38)
        self.assertEqual([r['score'] for r in panel['rows']],['0','0.33333333333333333333333333333333333333333333333333',
            '0.66666666666666666666666666666666666666666666666667','1'])
        best=panel['rows'][-1];self.assertAlmostEqual(float(best['raw']['momentum']),100*(1.016**2-1))
        self.assertAlmostEqual(float(best['raw']['relative_strength']),100*((1.016/1.006)**2-1))
        outcome=panel['forward']['3'];label=outcome['labels']['DDDUSDT']
        self.assertEqual(label['entry_time'],panel['decision_time'])
        expected=100*(1.016**2*(1-.0005)*(1-.001)/((1+.0005)*(1+.001))-1)
        self.assertAlmostEqual(label['cost_adjusted_return_pct'],expected)
        exposures=[float(r['score']) for r in panel['rows']]
        net=[outcome['labels'][r['symbol']]['cost_adjusted_return_pct'] for r in panel['rows']]
        self.assertAlmostEqual(outcome['diagnostics']['model']['information_coefficient'],pearsonr(exposures,net).statistic)
        self.assertAlmostEqual(outcome['diagnostics']['model']['rank_information_coefficient'],spearmanr(exposures,net).statistic)
        self.assertEqual(result['summary']['3']['model']['complete_outcome_decisions'],35)
        decay=result['matched_horizon_decay'];self.assertEqual(decay['complete_decisions'],35)
        self.assertEqual(decay['summary']['1']['model']['complete_outcome_decisions'],35)
        self.assertEqual(decay['summary']['3']['model']['complete_outcome_decisions'],35)
        self.assertEqual(len(decay['decision_times']),35)
        self.assertGreater(result['summary']['1']['model']['complete_outcome_decisions'],35)
        self.assertEqual(result['decile_status'],'unavailable')

    def test_future_mutation_and_append_cannot_revise_decision_exposures(self):
        data=self.data();request=self.request();original=factor_study(data,request)
        changed_data=deepcopy(data)
        for s,bars in changed_data.items():
            changed_data[s]=[changed(b,open=700,high=701,low=699,close=700) if i>=25 else b for i,b in enumerate(bars)]
        altered=factor_study(changed_data,request)
        self.assertEqual([self.snapshot(p) for p in original['timeline'][:25]],[self.snapshot(p) for p in altered['timeline'][:25]])
        prefix=factor_study({s:b[:25] for s,b in data.items()},request)
        self.assertEqual([self.snapshot(p) for p in original['timeline'][:25]],[self.snapshot(p) for p in prefix['timeline']])
        self.assertNotEqual(original['timeline'][24]['forward'],altered['timeline'][24]['forward'])

    def test_gate_cannot_be_overridden_by_high_score_and_missing_risk_is_unknown(self):
        data=self.data();data['DDDUSDT'][20]=changed(data['DDDUSDT'][20],base_volume=0)
        result=factor_study(data,self.request());panel=result['timeline'][20]
        self.assertFalse(panel['eligible']);self.assertEqual(len(panel['rows']),4)
        self.assertTrue(all(r['score'] is None for r in panel['rows']))
        self.assertIn('Mandatory quote-volume gate',panel['rows'][-1]['gate_reasons'])
        for limits in [dict(max_natr_pct='.0001'),dict(max_declared_roundtrip_bps=0),dict(require_historical_spread=True)]:
            req=self.request();req.gates=req.gates.model_copy(update={k:Decimal(v) if isinstance(v,str) else v for k,v in limits.items()})
            blocked=factor_study(self.data(),req)
            self.assertEqual(blocked['eligible_decisions'],0)
        self.assertTrue(any('known-NATR' in reason for row in result['timeline'][0]['rows'] for reason in row['gate_reasons']))

    def test_missing_paths_keep_original_ranks_and_reset_turnover(self):
        request=self.request();data=self.data();full=factor_study(data,request)
        data['BBBUSDT'].pop(15);result=factor_study(data,request)
        self.assertEqual(full['timeline'][14]['rows'],result['timeline'][14]['rows'])
        self.assertIn('BBBUSDT',result['timeline'][14]['forward']['3']['excluded'])
        self.assertEqual(result['timeline'][14]['forward']['3']['diagnostics'],{})
        self.assertNotIn(result['timeline'][14]['decision_time'],result['matched_horizon_decay']['decision_times'])
        self.assertFalse(result['timeline'][15]['eligible'])
        after=next(p for p in result['timeline'][16:] if p['eligible'])
        self.assertIsNone(after['target_turnover'])
        self.assertTrue(all(p['target_turnover']==0 for p in full['timeline'][3:] if p['eligible']))
        self.assertIsNone(full['timeline'][2]['target_turnover'])

    def test_ablations_keep_base_sample_and_never_refit_or_expand(self):
        result=factor_study(self.data(),self.request())
        base=result['summary']['3']['model']
        for omitted in ['momentum','trend']:
            self.assertEqual(result['summary']['3']['without_'+omitted]['complete_outcome_decisions'],base['complete_outcome_decisions'])
        single=self.request(model=dict(factors=[dict(factor='momentum')]))
        only=factor_study(self.data(),single)
        self.assertNotIn('without_momentum',only['summary']['3'])
        self.assertEqual(only['timeline'][2]['forward']['3']['ablations'],{})
        unknown=self.request(model=dict(factors=[dict(factor='momentum'),dict(factor='derivatives_positioning')]))
        unavailable=factor_study(self.data(),unknown)
        self.assertEqual(unavailable['eligible_decisions'],0)
        self.assertTrue(all(r['score'] is None for p in unavailable['timeline'] for r in p['rows']))

    def test_real_deciles_constant_ties_empty_buckets_and_cost_adjusted_results(self):
        symbols=['S'+str(i).zfill(2)+'USDT' for i in range(10)]
        request=self.request(symbols=symbols,model=dict(factors=[dict(factor='momentum')]))
        result=factor_study(self.data(n=12,symbols=symbols),request)
        self.assertEqual(result['decile_status'],'available')
        stats=result['timeline'][2]['forward']['3']['diagnostics']['model']
        self.assertEqual([row['count'] for row in stats['deciles']['rows']],[1]*10)
        self.assertLess(stats['high_mean_net_pct'],stats['high_mean_gross_pct'])
        self.assertEqual([row['count'] for row in result['summary']['3']['model']['deciles']],[7]*10)
        tied={s:candles(prices=[100]*12) for s in symbols+['BTCUSDT']}
        flat=factor_study(tied,request);stats=flat['timeline'][2]['forward']['3']['diagnostics']['model']
        self.assertEqual(stats['deciles']['rows'][4]['count'],10)
        self.assertIsNone(stats['deciles']['rows'][0]['mean_net_return_pct'])
        self.assertIsNone(stats['information_coefficient']);self.assertEqual(stats['high_minus_low_pp'],0)

    def test_correlations_include_unavailable_pairs_and_benchmark_known_regimes(self):
        result=factor_study(self.data(),self.request())
        pair=result['factor_correlations'][0]
        self.assertAlmostEqual(pair['mean_absolute_correlation'],1)
        self.assertTrue(pair['redundant_at_declared_threshold'])
        for row in result['regime_summary']:
            self.assertIn(row['benchmark_regime_direction'],['-1','0','1','unknown'])
        request=self.request(model=dict(factors=[dict(factor='momentum'),dict(factor='execution_cost',direction='lower')]))
        constant=factor_study(self.data(),request)['factor_correlations'][0]
        self.assertEqual(constant['status'],'unavailable');self.assertIsNone(constant['mean_correlation'])
        self.assertIsNone(constant['redundant_at_declared_threshold'])

    def test_bounded_empty_bad_and_reordered_sources(self):
        request=self.request();data=self.data()
        with self.assertRaises(LedgerError):factor_study({k:v for k,v in data.items() if k!='BTCUSDT'},request)
        broken=deepcopy(data);broken['AAAUSDT'][5],broken['AAAUSDT'][6]=broken['AAAUSDT'][6],broken['AAAUSDT'][5]
        with self.assertRaises(ValueError):factor_study(broken,request)
        empty=factor_study({s:[] for s in data},request)
        self.assertEqual(empty['eligible_decisions'],0);self.assertEqual(empty['summary']['3']['model']['valid_ic_decisions'],0)
        self.assertIsNone(empty['summary']['3']['model']['means']['information_coefficient'])
        original=factor_study(data,request)
        self.assertEqual(original,factor_study(dict(reversed(list(data.items()))),request))
        self.assertTrue(all(isinstance(b,Candle) for bars in data.values() for b in bars))


class FundingAsOfTests(unittest.TestCase):
    def test_only_settled_rates_at_or_before_decision_within_24h(self):
        from app.quant.factor_research import funding_asof, FUNDING_MAX_AGE_MS
        series=[dict(time=0,rate='0.0001'),dict(time=8*3600000,rate=None),dict(time=16*3600000,rate='-0.0002')]
        self.assertIsNone(funding_asof(series,-1))
        self.assertEqual(funding_asof(series,0)['rate'],'0.0001')
        self.assertEqual(funding_asof(series,10*3600000)['rate'],'0.0001')
        self.assertEqual(funding_asof(series,16*3600000)['rate'],'-0.0002')
        self.assertEqual(funding_asof(series,16*3600000+FUNDING_MAX_AGE_MS)['rate'],'-0.0002')
        self.assertIsNone(funding_asof(series,16*3600000+FUNDING_MAX_AGE_MS+1))
        self.assertIsNone(funding_asof(None,0))
        future=series+[dict(time=17*3600000,rate='0.9')]
        self.assertEqual(funding_asof(future,16*3600000+1)['rate'],'-0.0002')
