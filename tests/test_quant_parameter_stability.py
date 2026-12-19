from copy import deepcopy
from decimal import Decimal
import unittest

from app.quant.parameter_stability import RobustRegionPolicy,analyze_stability,stability_axes
from app.quant.portfolio_ledger import LedgerError
from app.quant.walk_forward import TrainingSelection


class ParameterStabilityTests(unittest.TestCase):
    def row(self,rank,score,status='completed',drawdown='0'):
        return dict(index=rank+1,cartesian_rank=rank,status=status,content_hash='hash-'+str(rank),request_id='trial-'+str(rank),
            candidate=dict(strategy_id='candidate-'+str(rank),version=1,content_hash='hash-'+str(rank)),
            summary=dict(total_return_pct=str(score),max_drawdown_pct=drawdown,sharpe=dict(value=None)),trades=dict(closed_campaigns=3))

    def analyze(self,rows,values=None,policy=None,dimensions=None):
        return analyze_stability(rows,dimensions or [dict(path='/cooldown_bars',values=values or list(range(7)))],
            TrainingSelection(min_training_score=None),policy or RobustRegionPolicy(max_score_range='3'))

    def test_plateau_beats_isolated_high_training_result(self):
        scores=[1,4,4,4,1,20,0];result=self.analyze([self.row(i,s) for i,s in enumerate(scores)])
        self.assertEqual(result['selected']['strategy_id'],'candidate-2');self.assertEqual(result['selected_score'],'4')
        spike=next(r for r in result['regions'] if r['center_index']==6)
        self.assertFalse(spike['eligible']);self.assertEqual(spike['score_range'],'20')
        self.assertIn('range',spike['reason'])

    def test_missing_neighbor_is_unavailable_instead_of_interpolated(self):
        result=self.analyze([self.row(1,4),self.row(2,4)])
        self.assertIsNone(result['selected']);self.assertTrue(all(not r['coverage_complete'] for r in result['regions']))
        missing=next(e for e in result['regions'][0]['evidence'] if not e['available'])
        self.assertIsNone(missing['score']);self.assertEqual(missing['attempted_indices'],[])

    def test_failed_and_gate_ineligible_neighbors_do_not_become_zero_scores(self):
        rows=[self.row(0,4),self.row(1,4),self.row(2,4,status='failed')]
        result=self.analyze(rows,values=[0,1,2]);self.assertIsNone(result['selected'])
        rows[2]=self.row(2,4,drawdown='50')
        result=self.analyze(rows,values=[0,1,2]);self.assertIsNone(result['selected'])
        center=next(r for r in result['regions'] if r['center_index']==2)
        self.assertEqual(center['verified_neighbors'],1);self.assertFalse(center['coverage_complete'])

    def test_numeric_order_and_aliases_are_independent_of_declared_choice_order(self):
        values=[100,0,10,'10'];axes=stability_axes([dict(path='/cooldown_bars',values=values)])
        self.assertEqual(axes[0]['mapping'],[2,0,1,1]);self.assertEqual(axes[0]['neighbors'],[[1],[0,2],[1]])
        rows=[self.row(i,4) for i in range(3)]
        alias=self.row(3,4,status='duplicate');rows.append(alias)
        result=self.analyze(rows,values=values)
        self.assertEqual(len(result['regions']),3);self.assertEqual(result['selected']['strategy_id'],'candidate-2')
        self.assertEqual(result['selected_center_index'],3)

    def test_categorical_and_numeric_pair_axes_require_every_alternative(self):
        for values in ([True,False,None],[[0,1],[0,2],[1,2]]):
            result=self.analyze([self.row(i,4) for i in range(3)],values=values)
            self.assertEqual(result['axes'][0]['geometry'],'all_categorical_alternatives')
            self.assertTrue(all(r['required_neighbors']==2 and r['eligible'] for r in result['regions']))
            partial=self.analyze([self.row(i,4) for i in range(2)],values=values)
            self.assertIsNone(partial['selected'])

    def test_multidimensional_neighbors_are_axis_adjacent_and_diagonals_disclosed(self):
        dimensions=[dict(path='/cooldown_bars',values=[0,1,2]),dict(path='/risk/max_holding_bars',values=[3,4,5])]
        rows=[self.row(i,4) for i in [1,3,4,5,7]]
        result=self.analyze(rows,dimensions=dimensions)
        center=next(r for r in result['regions'] if r['center_index']==5)
        self.assertEqual(center['required_neighbors'],4);self.assertTrue(center['coverage_complete'])
        self.assertEqual(result['selected']['strategy_id'],'candidate-4')
        self.assertTrue(any('Diagonal' in text for text in result['limitations']))

    def test_decimal_ranges_worst_gates_and_ties_have_independent_expected_values(self):
        rows=[self.row(i,s) for i,s in enumerate(['0.100000000000000001','0.100000000000000003','0.100000000000000002'])]
        policy=RobustRegionPolicy(max_score_range='0.000000000000000002',min_worst_score='0.1')
        result=self.analyze(rows,values=[0,1,2],policy=policy);region=result['regions'][1]
        self.assertTrue(region['eligible']);self.assertEqual(Decimal(region['score_range']),Decimal('2e-18'))
        self.assertEqual(Decimal(region['mean_score']),Decimal('0.100000000000000002'))
        self.assertEqual(result['selected_score'],'0.100000000000000001')
        stricter=policy.model_copy(update={'min_worst_score':Decimal('0.100000000000000002')})
        self.assertIsNone(self.analyze(rows,values=[0,1,2],policy=stricter)['selected'])

    def test_identical_coordinates_with_conflicting_evidence_are_rejected(self):
        with self.assertRaises(LedgerError):self.analyze([self.row(0,4),self.row(1,5)],values=[0,'0'])
        with self.assertRaises(LedgerError):self.analyze([self.row(9,4)],values=[0,1,2])
        with self.assertRaises(LedgerError):self.analyze([self.row(i,4) for i in range(33)],values=list(range(33)))
        with self.assertRaises(ValueError):RobustRegionPolicy(min_neighbors=0)

    def test_singleton_axis_cannot_certify_a_region_or_mutate_source(self):
        rows=[self.row(0,4)];before=deepcopy(rows)
        result=self.analyze(rows,values=[0]);self.assertIsNone(result['selected'])
        self.assertIn('Too few',result['regions'][0]['reason']);self.assertEqual(rows,before)
