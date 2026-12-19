from decimal import Decimal
import unittest

from app.quant.backtest_api import BacktestRequest
from app.quant.stress_testing import StressPlan,CostStressLevel,prepare_stress_cases,regime_coverage
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_rules import ExecutionSettings,Predicate,RuleEvaluator
from test_quant_position_lifecycle import definition
from test_quant_execution_model import T,D


class StressPlanningTests(unittest.TestCase):
    def request(self,symbols=('ABCUSDT',)):
        return BacktestRequest.model_validate(dict(dataset=dict(symbol=symbols[0],interval='1m',start=T,end=T+70*D,limit=70),
            assumption_source='Explicit synthetic stress verification capacity',spread_bps='10',
            instruments={s:dict(tick_size='.01',step_size='.001',min_quantity='.001',min_notional='1',buy_capacity_base='1000',sell_capacity_base='1000') for s in symbols}))

    def bounds(self,count=70):return dict(start=T,end=T+count*D,bars=count)

    def test_all_predeclared_families_and_original_inputs_remain_unchanged(self):
        model=definition(symbols=['ABCUSDT','XYZUSDT']);request=self.request(tuple(model.symbols))
        before=(model.model_dump(mode='json'),request.model_dump(mode='json'))
        generated=prepare_stress_cases(model,request,self.bounds(),StressPlan())
        self.assertEqual(len(generated['cases']),9)
        self.assertEqual([c['kind'] for c in generated['cases']],['baseline','cost','cost','cost','symbol','symbol','regime','regime','regime'])
        self.assertTrue(all(c['status']=='valid' for c in generated['cases']))
        self.assertEqual(before,(model.model_dump(mode='json'),request.model_dump(mode='json')))
        self.assertEqual(generated,prepare_stress_cases(model,request,self.bounds(),StressPlan()))

    def test_adverse_financial_values_match_independent_decimal_arithmetic(self):
        model=definition(execution=ExecutionSettings(fee_bps_per_side='10.123456789012345678',slippage_bps_per_side='5.5'))
        level=CostStressLevel(label='decimal_cost',fee_multiplier='1.25',fee_add_bps='.001',slippage_multiplier='2.5',slippage_add_bps='.2',spread_multiplier='1.5',spread_add_bps='.03')
        row=prepare_stress_cases(model,self.request(),self.bounds(),StressPlan(costs=[level],cross_symbol=False,include_regimes=False))['cases'][1]
        self.assertEqual(Decimal(row['definition']['execution']['fee_bps_per_side']),Decimal('10.123456789012345678')*Decimal('1.25')+Decimal('.001'))
        self.assertEqual(row['definition']['execution']['slippage_bps_per_side'],'13.95')
        self.assertEqual(row['execution']['spread_bps'],'15.03');self.assertIn('Stress hypothesis',row['execution']['assumption_source'])

    def test_zero_cost_multipliers_retain_duplicate_slots_instead_of_inventing_costs(self):
        model=definition(execution=ExecutionSettings(fee_bps_per_side=0,slippage_bps_per_side=0));request=self.request().model_copy(update={'spread_bps':Decimal(0)})
        plan=StressPlan(costs=[CostStressLevel(label='zero_times_two',fee_multiplier=2,slippage_multiplier=2,spread_multiplier=2)],cross_symbol=False,include_regimes=False)
        rows=prepare_stress_cases(model,request,self.bounds(),plan)['cases']
        self.assertEqual([r['status'] for r in rows],['valid','duplicate']);self.assertEqual(rows[1]['duplicate_of'],1)
        self.assertEqual(rows[0]['case_hash'],rows[1]['case_hash'])

    def test_hard_execution_caps_leave_invalid_proposal_visible(self):
        model=definition(execution=ExecutionSettings(fee_bps_per_side=200))
        plan=StressPlan(costs=[CostStressLevel(label='over_cap',fee_multiplier=2)],cross_symbol=False,include_regimes=False)
        rows=prepare_stress_cases(model,self.request(),self.bounds(),plan)['cases']
        self.assertEqual(rows[0]['status'],'valid');self.assertEqual(rows[1]['status'],'invalid')
        self.assertEqual(rows[1]['definition']['execution']['fee_bps_per_side'],'400')
        self.assertIn('200',rows[1]['error'])

    def test_single_symbol_cases_keep_full_initial_capital_and_subset_instruments(self):
        model=definition(symbols=['ABCUSDT','XYZUSDT']);request=self.request(tuple(model.symbols))
        rows=prepare_stress_cases(model,request,self.bounds(),StressPlan(costs=[],include_regimes=False))['cases']
        for row in rows[1:]:
            self.assertEqual(row['definition']['symbols'],[row['symbol']]);self.assertEqual(list(row['execution']['instruments']),[row['symbol']])
            self.assertEqual(row['execution']['initial_cash'],str(request.initial_cash));self.assertEqual(row['execution']['dataset']['symbol'],row['symbol'])
        single=prepare_stress_cases(definition(),self.request(),self.bounds(),StressPlan(costs=[],include_regimes=False))['cases']
        self.assertEqual(single[1]['status'],'duplicate')

    def test_regime_gate_preserves_original_filter_and_ignores_future_confirmation(self):
        model=definition(regime_filter=Predicate(timeframe='1m',field='close',operator='gt',value=100))
        rows=prepare_stress_cases(model,self.request(),self.bounds(),StressPlan(costs=[],cross_symbol=False))['cases']
        bullish=next(r for r in rows if r.get('regime_state')==1);stressed=type(model).model_validate(bullish['definition'])
        self.assertEqual(stressed.regime_filter.children[0],model.regime_filter)
        evaluator=RuleEvaluator({'1m':[dict(end_time=T+D,close=101,regime_direction=None),
            dict(end_time=T+2*D,close=101,regime_direction=1),dict(end_time=T+3*D,close=99,regime_direction=1)]})
        self.assertIsNone(evaluator.evaluate(stressed.regime_filter,T+D)[0])
        self.assertTrue(evaluator.evaluate(stressed.regime_filter,T+2*D)[0])
        self.assertFalse(evaluator.evaluate(stressed.regime_filter,T+3*D)[0])

    def test_regime_coverage_excludes_warmup_and_later_rows_and_keeps_unknowns(self):
        run=dict(settings=dict(definition=dict(timeframe='1m',symbols=['ABCUSDT']),observations={'ABCUSDT':{'1m':[
            dict(end_time=T,regime_direction=1),dict(end_time=T+D,regime_direction=None),
            dict(end_time=T+2*D,regime_direction=-1),dict(end_time=T+3*D,regime_direction=1),dict(end_time=T+4*D,regime_direction=1)]}}),execution_window=self.bounds(3))
        coverage=regime_coverage(run,'direction',1)[0]
        self.assertEqual((coverage['decision_observations'],coverage['known_observations'],coverage['matching_observations'],coverage['unknown_observations']),(3,2,1,1))

    def test_cost_policy_and_total_work_bounds_fail_without_clipping_or_hidden_omissions(self):
        for body in [dict(label='not_adverse'),dict(label='baseline',fee_multiplier=2),dict(label='float_cost',fee_multiplier=1.5),dict(label='cheaper',fee_multiplier='.9')]:
            with self.assertRaises(ValueError):CostStressLevel(**body)
        with self.assertRaises(ValueError):StressPlan(costs=[CostStressLevel(label='repeat',fee_multiplier=2)]*2)
        plan=StressPlan(costs=[CostStressLevel(label='level_'+str(i),fee_multiplier=2) for i in range(6)])
        with self.assertRaises(LedgerError):prepare_stress_cases(definition(symbols=['ABCUSDT','XYZUSDT']),self.request(('ABCUSDT','XYZUSDT')),self.bounds(1000),plan)
