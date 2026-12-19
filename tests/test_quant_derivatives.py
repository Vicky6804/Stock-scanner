import unittest
from statistics import mean,stdev

from app.quant.derivatives import (DerivativesRequest,FuturesData,asof,build_study,collect,crowding,
    funding_interval_hours,price_oi_regime,trailing_stats)
from app.quant.market_data import ProviderError

H=3600000;T=1704067200000


class PureTests(unittest.TestCase):
    def test_trailing_stats_use_prior_values_only(self):
        values=[0.01,0.02,0.03,0.04,0.05,0.06,0.10]
        out=trailing_stats(values,6)
        prior=values[:6]
        self.assertAlmostEqual(out[6]['zscore'],(0.10-mean(prior))/stdev(prior))
        self.assertEqual(out[6]['percentile'],100.0)
        self.assertIsNone(out[3]['zscore'])  # fewer than 5 prior observations
        changed=values[:6]+[99]
        self.assertEqual(trailing_stats(changed,6)[:6],out[:6])

    def test_asof_never_uses_later_observations(self):
        series=[dict(time=T+H,value=1),dict(time=T+3*H,value=3)]
        self.assertEqual(asof(series,[T,T+H,T+2*H,T+3*H],'value'),[None,1,1,3])

    def test_funding_interval_and_quadrants(self):
        self.assertEqual(funding_interval_hours([0,8*H,16*H,20*H,28*H]),8.0)
        self.assertEqual(price_oi_regime(1,-1),'price up / OI down');self.assertIsNone(price_oi_regime(None,1))
        self.assertEqual(crowding(95,92,97),'crowded long risk');self.assertEqual(crowding(5,95,3),'crowded short risk')
        self.assertIsNone(crowding(95,None,97))

    def test_basis_mark_and_premium_are_exact_bps(self):
        perp=[dict(end_time=T+i*H,close=101.0) for i in range(10)];spot=[dict(end_time=T+i*H,close=100.0) for i in range(10)]
        mark=[dict(end_time=T+i*H,close=100.5) for i in range(10)];index=[dict(end_time=T+i*H,close=100.0) for i in range(10)]
        out=build_study(perp,spot,mark,index,[],[],{},20,2)
        row=out['rows'][0]
        self.assertAlmostEqual(row['basis_bps'],100.0);self.assertAlmostEqual(row['premium_bps'],50.0)
        self.assertAlmostEqual(row['mark_last_bps'],10000*(101/100.5-1))
        self.assertIsNone(row['funding_rate']);self.assertEqual(out['coverage']['open_interest'],0)


class FakeProvider:
    prefix='/fapi/v1'
    def __init__(self,fail=()):self.calls=[];self.fail=fail
    def get(self,path,**params):
        self.calls.append(path)
        if any(f in path for f in self.fail):raise ProviderError('controlled failure')
        if path=='/fapi/v1/fundingRate':return [dict(fundingTime=T-i*8*H,fundingRate=str(0.0001*(i%5))) for i in range(40,-1,-1)]
        if 'Klines' in path:return [[T+i*H-H,'0','0','0',str(100+i),'0',T+i*H-1] for i in range(1,21)]
        if path.startswith('/futures/data/'):
            key={'openInterestHist':'sumOpenInterestValue','globalLongShortAccountRatio':'longShortRatio',
                'topLongShortPositionRatio':'longShortRatio','takerlongshortRatio':'buySellRatio'}[path.rsplit('/',1)[1]]
            return [dict(timestamp=T+i*H,**{key:str(1000+i)}) for i in range(20)]
        raise AssertionError(path)


def fake_candles(query):
    return dict(dataset_hash=query.product,bars=[dict(end_time=query.start+(i+1)*H,close=str(100+i)) for i in range((query.end-query.start)//H)])


class CollectionTests(unittest.TestCase):
    def request(self):return DerivativesRequest(symbol='BTCUSDT',interval='1h',limit=50,end=T+20*H,window=20,oi_change_bars=2)

    def test_absolute_paths_and_full_collection(self):
        provider=FakeProvider();data,errors,hashes,window=collect(self.request(),FuturesData(provider),fake_candles)
        self.assertEqual(provider.prefix,'');self.assertFalse(errors)
        self.assertIn('/futures/data/openInterestHist',provider.calls);self.assertEqual(hashes['perpetual'],'perpetual')
        self.assertEqual(len(data['mark']),20)

    def test_partial_failure_is_reported_not_fabricated(self):
        data,errors,_,_=collect(self.request(),FuturesData(FakeProvider(fail=('openInterestHist',))),fake_candles)
        self.assertIn('oi',errors);self.assertEqual(data['oi'],[])
        ratios={k:data[k] for k in ('global_account_long_short','top_trader_position_long_short','taker_buy_sell')}
        study=build_study(data['perp'],data['spot'],data['mark'],data['index'],data['funding'],data['oi'],ratios,20,2)
        self.assertTrue(all(r['open_interest'] is None and r['crowding'] is None for r in study['rows']))
        self.assertEqual(study['funding_interval_hours'],8.0)


if __name__=='__main__':unittest.main()


class ConditionalOutcomeTests(unittest.TestCase):
    def test_grouped_forward_returns_and_baseline(self):
        import math
        from app.quant.derivatives import conditional_outcomes
        rows=[dict(last=100*1.01**i,price_oi='long build-up' if i%2 else 'short build-up',crowding='no extreme' if i<6 else None) for i in range(10)]
        out=conditional_outcomes(rows,2,0)
        self.assertEqual(out['baseline']['count'],8);self.assertAlmostEqual(out['baseline']['mean_net_pct'],200*math.log(1.01))
        self.assertEqual(out['by_price_oi']['long build-up']['count'],4);self.assertEqual(out['by_crowding']['no extreme']['count'],6)
        self.assertAlmostEqual(conditional_outcomes(rows,2,10)['baseline']['mean_net_pct'],200*math.log(1.01)-0.2)
        self.assertEqual(conditional_outcomes(rows[:2],5,0)['baseline']['count'],0)
