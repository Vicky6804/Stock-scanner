import unittest
from decimal import Decimal

import numpy as np

from app.quant.portfolio_manager import (PortfolioRequest,combine,correlation,inverse_volatility,
    risk_budget_weights,risk_contributions)


def curves(seed=1,n=200,vols=(0.01,0.02,0.04),corr=0.3):
    rng=np.random.default_rng(seed);k=len(vols)
    c=np.full((k,k),corr);np.fill_diagonal(c,1);cov=c*np.outer(vols,vols)
    r=rng.multivariate_normal(np.full(k,0.0005),cov,n)
    out={}
    for j,name in enumerate('abc'[:k]):
        eq=1000*np.cumprod(1+r[:,j]);out[name]=[(i*60000,Decimal(repr(float(v)))) for i,v in enumerate(eq)]
    return out


SETTINGS=dict(method='equal',weights={},budgets={},capital='100000',invested_fraction='1',estimation_fraction='0.5')
INIT={n:Decimal('1000') for n in 'abc'};FEES={n:Decimal('10') for n in 'abc'}


class MathTests(unittest.TestCase):
    cov=np.array([[0.04,0.006,0.0],[0.006,0.09,0.012],[0.0,0.012,0.16]])

    def test_equal_risk_contributions(self):
        w=risk_budget_weights(self.cov,[1,1,1])
        sigma,_,rc=risk_contributions(w,self.cov)
        self.assertAlmostEqual(sum(w),1);self.assertAlmostEqual(sum(rc),sigma)
        for x in rc:self.assertAlmostEqual(x,sigma/3,places=9)

    def test_custom_budgets_and_diagonal_case(self):
        w=risk_budget_weights(self.cov,[2,1,1]);sigma,_,rc=risk_contributions(w,self.cov)
        self.assertAlmostEqual(rc[0]/sigma,0.5,places=8)
        diagonal=np.diag([0.01,0.04,0.09])
        np.testing.assert_allclose(risk_budget_weights(diagonal,[1,1,1]),inverse_volatility(diagonal),atol=1e-10)

    def test_correlation_matches_numpy(self):
        np.testing.assert_allclose(np.array(correlation(self.cov)),self.cov/np.outer(np.sqrt(np.diag(self.cov)),np.sqrt(np.diag(self.cov))))
        with self.assertRaises(ValueError):inverse_volatility(np.diag([0.01,0.0]))


class CombineTests(unittest.TestCase):
    def test_capital_is_split_once_and_starts_at_capital(self):
        out=combine(curves(),INIT,FEES,{**SETTINGS,'invested_fraction':'0.8'})
        allocated=sum(Decimal(v) for v in out['allocated_capital'].values())
        self.assertEqual(allocated+Decimal(out['unallocated_cash']),Decimal('100000'))
        self.assertAlmostEqual(float(allocated),80000,places=6)
        self.assertAlmostEqual(float(out['equity_curve'][0]['equity']),100000,places=6)

    def test_weights_ignore_holding_segment_data(self):
        base=curves();changed={k:list(v) for k,v in base.items()}
        changed['c'][150:]=[(t,e*3) for t,e in changed['c'][150:]]
        for method in ('equal','inverse_volatility','risk_budget'):
            a=combine(base,INIT,FEES,{**SETTINGS,'method':method});b=combine(changed,INIT,FEES,{**SETTINGS,'method':method})
            self.assertEqual(a['weights'],b['weights'],method)
            self.assertNotEqual(a['summary']['final'],b['summary']['final'])

    def test_inverse_volatility_prefers_low_vol(self):
        w=combine(curves(),INIT,FEES,{**SETTINGS,'method':'inverse_volatility'})['weights']
        self.assertGreater(Decimal(w['a']),Decimal(w['b']));self.assertGreater(Decimal(w['b']),Decimal(w['c']))

    def test_sleeve_scaling_is_exact(self):
        data=curves();out=combine(data,INIT,FEES,{**SETTINGS,'method':'fixed','weights':{'a':Decimal(1),'b':Decimal(0),'c':Decimal(0)}})
        start=dict(data['a'])[out['holding_start']];end=dict(data['a'])[out['holding_end']]
        self.assertAlmostEqual(float(out['summary']['final']),float(Decimal(100000)*end/start),places=6)

    def test_too_few_common_points(self):
        short={k:v[:20] for k,v in curves().items()}
        with self.assertRaises(ValueError):combine(short,INIT,FEES,SETTINGS)


class RequestTests(unittest.TestCase):
    def test_duplicate_and_fixed_validation(self):
        h1,h2='a'*64,'b'*64
        with self.assertRaises(ValueError):PortfolioRequest(run_hashes=[h1,h1])
        with self.assertRaises(ValueError):PortfolioRequest(run_hashes=[h1,h2],method='fixed',weights={h1:'1'})
        with self.assertRaises(ValueError):PortfolioRequest(run_hashes=[h1,h2],method='fixed',weights={h1:'-1',h2:'2'})
        PortfolioRequest(run_hashes=[h1,h2],method='fixed',weights={h1:'1',h2:'3'})


class UsageTests(unittest.TestCase):
    def test_exposure_utilization_and_window_fees_scale_with_sleeves(self):
        data=curves()
        # Each run holds half its equity in positions; cumulative fees grow by 0.01 quote per point.
        exposures={n:{t:v/2 for t,v in data[n]} for n in data}
        fee_paths={n:{t:Decimal(i)/100 for i,(t,_) in enumerate(data[n])} for n in data}
        out=combine(data,INIT,FEES,{**SETTINGS,'invested_fraction':'0.8'},exposures,fee_paths)
        usage=out['summary']['usage']
        # 80% invested, every sleeve 50% exposed -> utilization 40% of portfolio equity at the holding start.
        first=Decimal(usage['utilization_pct'][0]);self.assertAlmostEqual(float(first),40.0,places=9)
        self.assertLessEqual(Decimal(usage['max_leverage']),1)
        start=out['holding_start'];end=out['holding_end'];allocated={n:Decimal(v) for n,v in out['allocated_capital'].items()}
        eq={n:dict(data[n]) for n in data}
        expected=sum(allocated[n]/eq[n][start]*(fee_paths[n][end]-fee_paths[n][start]) for n in data)
        self.assertAlmostEqual(float(Decimal(usage['holding_fees_total'])),float(expected),places=9)
        self.assertEqual(len(usage['drawdown_pct']),out['holding_points']);self.assertLessEqual(max(Decimal(x) for x in usage['drawdown_pct']),0)
        self.assertIsNone(combine(data,INIT,FEES,SETTINGS)['summary']['usage'])


if __name__=='__main__':unittest.main()
