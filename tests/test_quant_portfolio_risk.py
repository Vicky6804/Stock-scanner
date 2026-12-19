import statistics
import unittest
from decimal import Decimal as D

from app.quant.portfolio_ledger import LedgerError
from app.quant.portfolio_risk import (CorrelationSettings,PortfolioRiskPolicy,clusters,correlation_snapshot,
    evaluate_order,pearson,turnover_pct)

H=3600000
BASE=dict(max_portfolio_exposure_pct='100',max_symbol_exposure_pct='40',max_strategy_exposure_pct='60',
    max_cluster_exposure_pct='50',turnover_window_ms=86400000,max_turnover_pct='300')


def policy(**changes):return PortfolioRiskPolicy.parse({**BASE,**changes})


def bars(closes,start=0):return [(start+(i+1)*H,str(c)) for i,c in enumerate(closes)]


def state(**changes):
    return {**dict(equity='1000',initial_capital='1000',now=10*H,holdings={},pending_buys=[],executions=[],correlation=None),**changes}


class PearsonTests(unittest.TestCase):
    def test_exact_reference_values(self):
        self.assertEqual(pearson([D(1),D(2),D(3)],[D(2),D(4),D(6)]),D(1))
        self.assertEqual(pearson([D(1),D(2),D(3)],[D(3),D(2),D(1)]),D(-1))

    def test_matches_independent_float_implementation(self):
        xs=[D('0.01'),D('-0.02'),D('0.015'),D('0.003'),D('-0.007'),D('0.02')]
        ys=[D('0.012'),D('-0.01'),D('0.004'),D('0.006'),D('-0.011'),D('0.009')]
        expected=statistics.correlation([float(x) for x in xs],[float(y) for y in ys])
        self.assertAlmostEqual(float(pearson(xs,ys)),expected,places=12)

    def test_constant_and_tiny_scale(self):
        self.assertIsNone(pearson([D(1),D(1),D(1)],[D(1),D(2),D(3)]))
        tiny=[D('1e-15'),D('2e-15'),D('4e-15')]
        self.assertEqual(pearson(tiny,[x*1000 for x in tiny]),D(1))


class CorrelationSnapshotTests(unittest.TestCase):
    settings=CorrelationSettings.parse(dict(window=5,min_observations=3,threshold='0.7',max_age_ms=2*H,interval_ms=H))

    def test_causal_cutoff_ignores_future_bars(self):
        a=bars([100,101,103,102,105,104]);b=bars([50,50.5,51.5,51,52.5,52])
        future=a+[(7*H,'1')];snap=correlation_snapshot({'A':future,'B':b},self.settings,6*H)
        self.assertEqual(snap,correlation_snapshot({'A':a,'B':b},self.settings,6*H))
        self.assertEqual(snap['pairs'][('A','B')]['value'],D(1))

    def test_short_gapped_stale_and_constant_are_undefined_not_zero(self):
        short=correlation_snapshot({'A':bars([1,2,3]),'B':bars([1,2,4])},self.settings,3*H)
        self.assertIsNone(short['pairs'][('A','B')]['value'])
        gapped=[(H,'1'),(2*H,'2'),(4*H,'3'),(5*H,'4'),(7*H,'5')]
        self.assertIsNone(correlation_snapshot({'A':gapped,'B':bars([1,2,3,4,5,6,7])},self.settings,7*H)['pairs'][('A','B')]['value'])
        stale=correlation_snapshot({'A':bars([1,2,3,4,5]),'B':bars([1,2,3,4,6])},self.settings,10*H)
        self.assertIn('Stale',stale['pairs'][('A','B')]['reason'])
        flat=correlation_snapshot({'A':bars([5]*6),'B':bars([1,2,3,4,5,6])},self.settings,6*H)
        self.assertIn('Constant',flat['pairs'][('A','B')]['reason'])

    def test_clusters_are_transitive_components_and_report_undefined(self):
        pairs={('A','B'):dict(value=D('0.8'),reason=None),('A','C'):dict(value=D('0.1'),reason=None),
            ('B','C'):dict(value=D('0.75'),reason=None),('A','D'):dict(value=D('-0.9'),reason=None),
            ('B','D'):dict(value=D(0),reason=None),('C','D'):dict(value=None,reason='x')}
        groups,undefined=clusters('ABCD',dict(pairs=pairs),self.settings)
        self.assertEqual(groups,[['A','B','C'],['D']]);self.assertEqual(undefined[0]['pair'],['C','D'])
        absolute=CorrelationSettings.parse(dict(window=5,min_observations=3,mode='absolute'))
        self.assertEqual(clusters('ABCD',dict(pairs=pairs),absolute)[0],[['A','B','C','D']])


class PolicyTests(unittest.TestCase):
    def test_requires_explicit_limits_and_rejects_floats(self):
        with self.assertRaises(LedgerError):PortfolioRiskPolicy.parse({k:v for k,v in BASE.items() if k!='max_turnover_pct'})
        with self.assertRaises(LedgerError):policy(max_symbol_exposure_pct=0.4)
        with self.assertRaises(LedgerError):policy(max_symbol_exposure_pct='150')
        with self.assertRaises(LedgerError):policy(unexpected='1')

    def test_dump_round_trips(self):
        p=policy(strategy_overrides={'abc':'20'})
        dumped=p.dump();dumped.pop('engine')
        self.assertEqual(PortfolioRiskPolicy.parse(dumped),p);self.assertEqual(p.strategy_limit('abc'),D(20))


class EvaluateOrderTests(unittest.TestCase):
    def test_turnover_window_is_half_open(self):
        execs=[(0,'100'),(H,'200'),(10*H,'50')]
        self.assertEqual(turnover_pct(execs,'0',10*H,9*H,'1000'),D(5))  # (1h,10h]: excludes 1h, includes 10h
        self.assertEqual(turnover_pct(execs,'0',10*H,10*H,'1000'),D(25))  # (0,10h]: excludes 0
        self.assertEqual(turnover_pct(execs,'30',10*H,10*H,'1000'),D(28))  # pending buys count

    def test_symbol_limit_uses_conservative_projected_equity(self):
        order=dict(strategy='s',symbol='A',side='buy',notional='395',fee='0',adverse_gap='0')
        self.assertTrue(evaluate_order(policy(),state(),order)['allowed'])
        worse=evaluate_order(policy(),state(),{**order,'fee':'5','adverse_gap':'10'})
        self.assertFalse(worse['allowed']);self.assertIn('symbol',worse['breaches'])

    def test_reducing_sell_is_always_allowed(self):
        result=evaluate_order(policy(),state(equity='1',holdings={('s','A'):'999'}),dict(strategy='s',symbol='A',side='sell',notional='999'))
        self.assertTrue(result['allowed']);self.assertTrue(result['reducing'])

    def test_second_symbol_without_evidence_blocks_but_single_symbol_does_not(self):
        order=dict(strategy='s',symbol='B',side='buy',notional='100')
        self.assertTrue(evaluate_order(policy(),state(),order)['allowed'])
        result=evaluate_order(policy(),state(holdings={('s','A'):'100'}),order)
        self.assertFalse(result['allowed']);self.assertIn('correlation_evidence',result['breaches'])

    def test_correlated_cluster_and_pending_buys_count(self):
        snap=dict(pairs={('A','B'):dict(value=D('0.9'),reason=None)})
        st=state(holdings={('s','A'):'300'},pending_buys=[('t','B','150')],correlation=snap)
        result=evaluate_order(policy(),st,dict(strategy='s',symbol='B',side='buy',notional='100'))
        self.assertEqual(result['metrics']['cluster'],['A','B']);self.assertEqual(result['metrics']['cluster_pct'],'55')
        self.assertIn('cluster',result['breaches'])
        uncorrelated=dict(pairs={('A','B'):dict(value=D('0.2'),reason=None)})
        self.assertTrue(evaluate_order(policy(),{**st,'correlation':uncorrelated},dict(strategy='s',symbol='B',side='buy',notional='100'))['allowed'])

    def test_strategy_override_and_turnover_breach(self):
        p=policy(strategy_overrides={'s':'10'})
        self.assertIn('strategy',evaluate_order(p,state(),dict(strategy='s',symbol='A',side='buy',notional='150'))['breaches'])
        busy=state(executions=[(9*H,'2900')])
        self.assertIn('turnover',evaluate_order(policy(),busy,dict(strategy='s',symbol='A',side='buy',notional='150'))['breaches'])


if __name__=='__main__':unittest.main()
