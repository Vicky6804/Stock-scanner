from copy import deepcopy
from decimal import Decimal
import unittest

from pydantic import ValidationError
from scipy.stats import median_abs_deviation, pearsonr, rankdata, spearmanr

from app.quant.factor_model import (FactorGates, FactorModel, FactorSpec, average_ranks, correlation,
    deciles, groups, normalize, oriented, score_panel, target_turnover, weighted_mean)
from app.quant.portfolio_ledger import LedgerError


class FactorModelTests(unittest.TestCase):
    def raw(self):return {s:dict(momentum=str(i),trend=str(4-i),derivatives_positioning=None) for i,s in enumerate(['AAA','BBB','CCC'],1)}

    def test_percentile_midranks_match_independent_scipy_and_ties(self):
        values=[3,3,1,7,5]
        expected=(rankdata(values,method='average')-1)/(len(values)-1)
        actual=normalize(values,'percentile')
        self.assertEqual([float(v) for v in actual['values']],expected.tolist())
        self.assertEqual(normalize([7,7,7],'percentile')['values'],['0.5']*3)
        self.assertEqual(average_ranks([1,2,2]),[1,Decimal('2.5'),Decimal('2.5')])

    def test_robust_z_explicit_scale_clipping_and_degeneracy(self):
        values=[1,2,3,4,100]
        result=normalize(values,'robust_z',Decimal(2))
        self.assertAlmostEqual(float(result['scale']),1.4826*median_abs_deviation(values,scale=1))
        expected=[max(-2,min(2,(v-3)/1.4826)) for v in values]
        for actual,wanted in zip(result['values'],expected):self.assertAlmostEqual(float(actual),wanted)
        self.assertEqual(result['clipped_values'],1)
        self.assertEqual(normalize([2,2,2],'robust_z')['values'],['0']*3)
        sparse=normalize([1,1,1,5,8],'robust_z')
        self.assertEqual(sparse['status'],'unavailable');self.assertEqual(sparse['values'],[None]*5)

    def test_tiny_exact_scales_are_not_underflowed_or_called_constant(self):
        values=['1e-400','2e-400','3e-400']
        self.assertEqual(normalize(values,'percentile')['values'],['0','0.5','1'])
        z=normalize(values,'robust_z');self.assertEqual(z['status'],'available')
        self.assertAlmostEqual(float(z['values'][2]),1/1.4826)
        self.assertEqual(correlation(values,['3','2','1']),-1)

    def test_pearson_and_spearman_match_separate_library(self):
        a=[1,4,4,7,2];b=[9,2,5,1,4]
        self.assertAlmostEqual(correlation(a,b),pearsonr(a,b).statistic)
        self.assertAlmostEqual(correlation(a,b,rank=True),spearmanr(a,b).statistic)
        self.assertIsNone(correlation([1,1,1],[1,2,3]))
        self.assertIsNone(correlation([1,2],[1,2]))
        with self.assertRaises(LedgerError):correlation([1,2,3],[1,2])

    def test_orientations_and_exact_weighted_model(self):
        model=FactorModel(factors=[FactorSpec(factor='momentum',weight=3),FactorSpec(factor='trend',weight=1)])
        panel=score_panel(self.raw(),{s:[] for s in self.raw()},model)
        self.assertTrue(panel['eligible'])
        self.assertEqual([r['score'] for r in panel['rows']],['0.25','0.5','0.75'])
        self.assertEqual([r['rank'] for r in panel['rows']],['3','2','1'])
        self.assertEqual(panel['rows'][0]['ablations'],{'momentum':'1','trend':'0'})
        self.assertEqual(oriented('2',FactorSpec(factor='volatility',direction='target',target='3')),-1)
        self.assertEqual(oriented('2',FactorSpec(factor='risk',direction='lower')),-2)
        repeated=Decimal('0.'+'3'*50)
        self.assertEqual(weighted_mean([(repeated,Decimal(3)),(repeated,Decimal(1))]),repeated)

    def test_required_missing_factor_and_mandatory_gate_never_shrink_universe(self):
        raw=self.raw();model=FactorModel(factors=[FactorSpec(factor='momentum')])
        gate={s:[] for s in raw};gate['AAA']=['Risk limit failed']
        result=score_panel(raw,gate,model)
        self.assertFalse(result['eligible']);self.assertEqual(len(result['rows']),3)
        self.assertTrue(all(r['score'] is None for r in result['rows']))
        gate['AAA']=[];raw['BBB']['momentum']=None
        result=score_panel(raw,gate,model);self.assertFalse(result['eligible'])
        self.assertIn('Required factor unavailable: momentum',result['rows'][1]['gate_reasons'])

    def test_zero_weight_unknown_factor_is_visible_without_imputation_or_ablation_expansion(self):
        model=FactorModel(factors=[FactorSpec(factor='momentum'),FactorSpec(factor='derivatives_positioning',weight=0)])
        raw=self.raw();panel=score_panel(raw,{s:[] for s in raw},model)
        self.assertTrue(panel['eligible']);self.assertIsNone(panel['rows'][0]['raw']['derivatives_positioning'])
        self.assertNotIn('derivatives_positioning',panel['normalizations'])
        self.assertIsNone(panel['rows'][0]['ablations']['momentum'])
        model.factors[1].weight=Decimal(1)
        self.assertFalse(score_panel(raw,{s:[] for s in raw},model)['eligible'])

    def test_robust_model_missing_scale_unavailable_without_fallback(self):
        raw={str(i):{'momentum':str(v)} for i,v in enumerate([1,1,1,5,8])}
        model=FactorModel(normalization='robust_z',factors=[FactorSpec(factor='momentum')])
        result=score_panel(raw,{s:[] for s in raw},model)
        self.assertFalse(result['eligible'])
        self.assertEqual(result['normalizations']['momentum']['status'],'unavailable')
        self.assertTrue(all(row['score'] is None for row in result['rows']))

    def test_cutoff_ties_deciles_and_turnover_independent_target_weights(self):
        self.assertEqual(groups({'A':1,'B':1,'C':0},1),dict(high=['A','B'],low=['C']))
        self.assertEqual(groups({'A':1,'B':1,'C':1},1),dict(high=['A','B','C'],low=['A','B','C']))
        self.assertEqual(target_turnover(['A','B'],['B','C']),.5)
        self.assertEqual(target_turnover(['A'],['B','C']),1)
        self.assertIsNone(target_turnover(None,['A']))
        self.assertEqual(deciles({'S'+str(i):i for i in range(10)})['assignments'],{'S'+str(i):i+1 for i in range(10)})
        ties=deciles({'S'+str(i):1 for i in range(10)})
        self.assertEqual(set(ties['assignments'].values()),{5})
        self.assertEqual(deciles({'A':1,'B':2,'C':3})['status'],'unavailable')

    def test_contracts_and_universe_order_invariance(self):
        for kwargs in [dict(factors=[dict(factor='momentum',weight=0)]),dict(factors=[dict(factor='momentum')]*2)]:
            with self.assertRaises(ValidationError):FactorModel(**kwargs)
        for kwargs in [dict(direction='target'),dict(target=3),dict(weight=.1),dict(weight=True),dict(target='NaN')]:
            with self.assertRaises(ValidationError):FactorSpec(factor='momentum',**kwargs)
        with self.assertRaises(ValidationError):FactorGates(order_quote=.1)
        raw=self.raw();model=FactorModel(factors=[FactorSpec(factor='momentum')]);gates={s:[] for s in raw}
        self.assertEqual(score_panel(raw,gates,model),score_panel(dict(reversed(list(raw.items()))),gates,model))
        self.assertEqual(raw,self.raw())
        with self.assertRaises(LedgerError):score_panel(raw,{},model)
        with self.assertRaises(LedgerError):normalize([1,2],'percentile')
        with self.assertRaises(LedgerError):normalize([1,2,3],'unknown')
