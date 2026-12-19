import math
import unittest
from decimal import Decimal,localcontext

import numpy as np
from statsmodels.stats.multitest import multipletests

from app.quant.stat_arb import adjust_pvalues,half_life,pair_statistics,rolling_spread,select_pairs,simulate_pair
from app.quant.market_data import Candle

T=1704067200000;H=3600000


def cointegrated(n=400,seed=7,beta=1.5,phi=0.8):
    rng=np.random.default_rng(seed);b=np.cumsum(rng.normal(0,0.01,n))+4
    noise=np.zeros(n)
    for i in range(1,n):noise[i]=phi*noise[i-1]+rng.normal(0,0.005)
    return 0.5+beta*b+noise,b


class StatisticsTests(unittest.TestCase):
    def test_cointegrated_pair_recovers_hedge_ratio_and_half_life(self):
        a,b=cointegrated()
        s=pair_statistics(a,b)
        self.assertAlmostEqual(s['hedge_ratio'],1.5,delta=0.05)
        self.assertLess(s['coint_pvalue'],0.01)
        self.assertAlmostEqual(s['half_life_bars'],-math.log(2)/math.log(0.8),delta=1.0)
        self.assertGreaterEqual(s['beta_stability']['segments_cointegrated'],3)

    def test_correlation_is_not_cointegration(self):
        rng=np.random.default_rng(3);common=rng.normal(0,0.01,400)
        a=np.cumsum(common+rng.normal(0,0.004,400));b=np.cumsum(common+rng.normal(0,0.004,400))
        s=pair_statistics(a,b)
        self.assertGreater(s['return_correlation'],0.7);self.assertGreater(s['coint_pvalue'],0.05)
        rows={(r['leg_a'],r['leg_b']):r for r in select_pairs({'A':a,'B':b})['pairs']}
        self.assertEqual(rows[('A','B')]['classification'],'correlated, not cointegrated')

    def test_constant_and_short_inputs_are_unavailable(self):
        self.assertIn('Constant',pair_statistics(np.linspace(1,2,50),np.ones(50))['reason'])
        self.assertIn('40',pair_statistics(np.ones(10),np.ones(10))['reason'])
        self.assertIsNone(half_life(np.cumsum(np.ones(50))))

    def test_adjusted_pvalues_match_statsmodels(self):
        p=[0.01,0.04,0.03,0.005,None]
        holm,bh=adjust_pvalues(p)
        ref_holm=multipletests(p[:4],method='holm')[1];ref_bh=multipletests(p[:4],method='fdr_bh')[1]
        for got,want in zip(holm[:4],ref_holm):self.assertAlmostEqual(got,want,places=12)
        for got,want in zip(bh[:4],ref_bh):self.assertAlmostEqual(got,want,places=12)
        self.assertIsNone(holm[4])


class CausalSpreadTests(unittest.TestCase):
    def test_future_values_do_not_change_past_spreads(self):
        a,b=cointegrated(120)
        base=rolling_spread(a,b,40);a2=a.copy();a2[100:]+=5
        self.assertEqual(base[:100],rolling_spread(a2,b,40)[:100])
        self.assertEqual(base[38]['reason'],'warm-up');self.assertIsNotNone(base[39]['zscore'])


def bar(i,o,c,qv='1000000'):
    o,c=Decimal(str(o)),Decimal(str(c))
    return Candle(open_time=T+i*H,end_time=T+(i+1)*H,open=o,high=max(o,c),low=min(o,c),close=c,base_volume=Decimal(qv)/c,
        quote_volume=Decimal(qv),trades=1,taker_buy_base=Decimal(0),taker_buy_quote=Decimal(0),closed=True)


SETTINGS=dict(fee_bps='0',slippage_bps='0',spread_bps='0',entry_z='2',exit_z='0.5',stop_z='4',leg_notional='1000',
    max_participation_pct='100',min_notional='10',initial_cash='10000',max_holding_bars=10,leg_execution='same_open')


class SimulationTests(unittest.TestCase):
    def fixture(self,qv='1000000'):
        a=[bar(i,100,100,qv) for i in range(5)];b=[bar(i,50,50,qv) for i in range(5)]
        a[1]=bar(1,100,100,qv);a[2]=bar(2,110,110,qv);b[2]=bar(2,50,50,qv)
        z=[dict(zscore=None,beta=None),dict(zscore=-2.5,beta=1.0),dict(zscore=-1,beta=1.0),dict(zscore=0.1,beta=1.0),dict(zscore=0,beta=1.0)]
        return a,b,z

    def test_hand_calculated_long_spread_trade(self):
        a,b,z=self.fixture()
        out=simulate_pair(a,b,z,SETTINGS)
        trade=out['trades'][0]
        # Signal at bar1 close -> long A at bar2 open (110), short B at 50; exit signal bar3 -> bar4 open (100 / 50).
        self.assertEqual(trade['direction'],'long A / short B');self.assertEqual(trade['exit_reason'],'reverted: |z| within exit')
        with localcontext() as ctx:
            ctx.prec=40;expected=Decimal(1000)/110*(100-110)
        self.assertEqual(Decimal(trade['pnl_a']),expected);self.assertEqual(Decimal(trade['pnl_b']),0)
        self.assertEqual(out['summary']['trades'],1)

    def test_costs_reduce_both_legs(self):
        a,b,z=self.fixture()
        free=Decimal(simulate_pair(a,b,z,SETTINGS)['summary']['net_realized_pnl'])
        costly=Decimal(simulate_pair(a,b,z,{**SETTINGS,'fee_bps':'10','slippage_bps':'5','spread_bps':'10'})['summary']['net_realized_pnl'])
        self.assertLess(costly,free)

    def test_capacity_scales_both_legs_and_skips_below_minimum(self):
        a,b,z=self.fixture(qv='500')
        out=simulate_pair(a,b,z,{**SETTINGS,'max_participation_pct':'1'})
        self.assertFalse(out['trades']);self.assertEqual(out['summary']['skipped_entries'],1)
        scaled=simulate_pair(a,b,z,{**SETTINGS,'max_participation_pct':'10','min_notional':'1'})
        self.assertEqual(Decimal(scaled['trades'][0]['notional_a']),Decimal('50'))


if __name__=='__main__':unittest.main()


class PairsApiTests(unittest.TestCase):
    def series(self):
        a,b=cointegrated(300,seed=11);rng=np.random.default_rng(5);c=np.cumsum(rng.normal(0,0.01,300))+3
        out={}
        for name,logs in (('AAAUSDT',a),('BBBUSDT',b),('CCCUSDT',c)):
            prices=np.exp(logs);out[name]=[bar(i,round(float(p),6),round(float(p),6)) for i,p in enumerate(prices)]
        return out

    def test_selection_uses_formation_only_and_replays_by_hash(self):
        from unittest.mock import patch
        from app.quant.stat_arb import PairsRequest,pairs_lab
        data=self.series()
        def fetch(query):
            return dict(bars=[c.model_dump(mode='json') for c in data[query.symbol]],start=query.start,end=query.end,dataset_hash='h'+query.symbol)
        request=PairsRequest.model_validate(dict(dataset=dict(interval='1h',start=T,end=T+300*H,limit=300),
            symbols=['AAAUSDT','BBBUSDT','CCCUSDT'],window=60,fee_bps='0',slippage_bps='0',spread_bps='0',max_participation_pct='100'))
        with patch('app.quant.stat_arb.candles',side_effect=fetch):
            first=pairs_lab(request);replay=pairs_lab(PairsRequest.model_validate(first['settings']))
            # Changing only evaluation-segment prices of C must not change which pair was selected.
            for i in range(200,300):data['CCCUSDT'][i]=bar(i,10,10)
            changed=pairs_lab(request)
        r=first['research']
        self.assertEqual((r['chosen_pair']['leg_a'],r['chosen_pair']['leg_b']),('AAAUSDT','BBBUSDT'))
        self.assertEqual(r['selection']['tested'],3);self.assertEqual(r['formation_bars'],150)
        self.assertEqual(first['analysis_hash'],replay['analysis_hash'])
        self.assertEqual(changed['research']['selection'],r['selection'])
        self.assertEqual(len(r['spread']),150)

    def test_gapped_timeline_is_rejected(self):
        from app.quant.stat_arb import PairsRequest,pairs_study
        data=self.series();data={k:v[:100]+v[101:] for k,v in data.items()}
        request=PairsRequest.model_validate(dict(dataset=dict(interval='1h',limit=300),symbols=['AAAUSDT','BBBUSDT'],window=60))
        with self.assertRaisesRegex(ValueError,'gaps'):pairs_study(data,request)
