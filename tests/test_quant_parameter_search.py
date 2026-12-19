from copy import deepcopy
import unittest

from app.quant.parameter_search import ParameterSearchPlan,generate_candidates
from app.quant.portfolio_ledger import LedgerError
from app.quant.strategy_rules import RuleGroup,Predicate
from test_quant_position_lifecycle import definition


class ParameterSearchTests(unittest.TestCase):
    def plan(self,dimensions,**extra):return ParameterSearchPlan.model_validate(dict(dimensions=dimensions,**extra))

    def test_complete_grid_and_original_immutable_definition(self):
        original=definition();before=original.model_dump(mode='json')
        plan=self.plan([{'path':'/risk/stop_loss_pct','values':['1','2']},{'path':'/cooldown_bars','values':[0,5]}],max_candidates=4)
        result=generate_candidates(original,plan)
        self.assertEqual([r['assignments'] for r in result['candidates']],[
            {'/risk/stop_loss_pct':'1','/cooldown_bars':0},{'/risk/stop_loss_pct':'1','/cooldown_bars':5},
            {'/risk/stop_loss_pct':'2','/cooldown_bars':0},{'/risk/stop_loss_pct':'2','/cooldown_bars':5}])
        self.assertTrue(all(c['status']=='valid' for c in result['candidates']))
        self.assertEqual(original.model_dump(mode='json'),before)
        self.assertEqual(result,generate_candidates(original,plan))

    def test_seeded_random_has_distinct_bounded_cartesian_ranks(self):
        plan=self.plan([{'path':'/risk/stop_loss_pct','values':list(range(1,31))},{'path':'/cooldown_bars','values':list(range(30))}],method='random',seed=17,max_candidates=8)
        first=generate_candidates(definition(),plan);second=generate_candidates(definition(),plan)
        self.assertEqual(first,second);ranks=[c['cartesian_rank'] for c in first['candidates']]
        self.assertEqual(len(set(ranks)),8);self.assertTrue(all(0<=i<900 for i in ranks))
        self.assertNotEqual(ranks,[c['cartesian_rank'] for c in generate_candidates(definition(),plan.model_copy(update={'seed':18}))['candidates']])

    def test_invalid_cross_field_combinations_are_not_silently_replaced(self):
        plan=self.plan([{'path':'/sizing/value','values':['1000','20000']},{'path':'/sizing/max_quote','values':['10000','30000']}],max_candidates=4)
        rows=generate_candidates(definition(),plan)['candidates']
        self.assertEqual([c['status'] for c in rows],['valid','valid','invalid','valid'])
        self.assertIn('Fixed size exceeds maximum quote',rows[2]['error'])

    def test_normalized_duplicate_is_recorded_once_without_extra_execution_candidate(self):
        plan=self.plan([{'path':'/risk/stop_loss_pct','values':['2',2]}],max_candidates=2)
        rows=generate_candidates(definition(),plan)['candidates']
        self.assertEqual([c['status'] for c in rows],['valid','duplicate'])
        self.assertEqual(rows[1]['duplicate_of'],1)
        self.assertEqual(rows[0]['content_hash'],rows[1]['content_hash'])

    def test_nested_threshold_and_strict_integer_parameters(self):
        model=definition(entry=RuleGroup(children=[Predicate(timeframe='1m',field='close',value=100)]))
        plan=self.plan([{'path':'/entry/children/0/value','values':[90,110]},{'path':'/parameters/lookback','values':[20,'30']}],max_candidates=4)
        rows=generate_candidates(model,plan)['candidates']
        self.assertEqual([c['status'] for c in rows],['valid','invalid','valid','invalid'])
        self.assertEqual(rows[2]['definition']['entry']['children'][0]['value'],110)

    def test_structure_universe_frames_costs_and_unknown_paths_cannot_be_searched(self):
        for path in ['/symbols','/timeframe','/product','/execution/fee_bps_per_side','/entry/operator','/entry/value/0','/risk/unknown']:
            with self.assertRaises(LedgerError,msg=path):generate_candidates(definition(),self.plan([{'path':path,'values':[1]}]))

    def test_grid_budget_random_duplicates_and_nonfinite_inputs_are_explicit(self):
        with self.assertRaises(ValueError):self.plan([{'path':'/cooldown_bars','values':[0,1,2]}],max_candidates=2)
        with self.assertRaises(ValueError):self.plan([{'path':'/cooldown_bars','values':[0]}],method='random',max_candidates=2)
        with self.assertRaises(ValueError):self.plan([{'path':'/cooldown_bars','values':[0,0]}])
        with self.assertRaises(ValueError):self.plan([{'path':'/entry/value','values':[float('nan')]}])
