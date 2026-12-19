from decimal import Decimal
import unittest
from unittest.mock import patch

from app.quant.market_data import Candle, CandleQuery
from app.quant.research_features import ResearchParameters, research_features
from app.quant.research_contract import ResearchRequest, HigherConfirmation
from app.quant.volume import add_volume,candle_profile
from app.quant.labs_api import research_lab
from test_quant_research_labs import START, STEP, candles
import test_quant_research_labs as research_fixtures


class VolumeTests(unittest.TestCase):
    def bars(self):
        result=[]
        for i,(o,h,l,c,v) in enumerate([(10,12,8,11,10),(11,13,9,10,20),(10,12,8,9,30)]):
            result.append(Candle(open_time=START+i*STEP,end_time=START+(i+1)*STEP,
                open=o,high=h,low=l,close=c,base_volume=v,quote_volume=c*v,trades=1,
                taker_buy_base=0,taker_buy_quote=0,closed=True))
        return result

    def features(self,bars,p=None,interval='1m'):
        p=p or ResearchParameters(volume_window=2,volume_profile_window=3,volume_profile_bins=2)
        observations=research_features(bars,interval,p)
        profile=add_volume(bars,observations,interval,p)
        return observations,profile

    def test_independent_money_flow_obv_and_vwap(self):
        rows,profile=self.features(self.bars())
        self.assertEqual([r['volume_obv'] for r in rows],[0,-20,-50])
        self.assertEqual([r['volume_ad'] for r in rows],[5,-5,-20])
        self.assertIsNone(rows[0]['volume_cmf'])
        self.assertEqual(rows[-1]['volume_cmf'],-.5)
        self.assertIsNone(rows[1]['volume_mfi'])
        self.assertAlmostEqual(rows[-1]['volume_mfi'],100*640/1510)
        self.assertEqual(rows[-1]['volume_base_rvol'],2)
        self.assertAlmostEqual(rows[-1]['volume_quote_rvol'],270/155)
        self.assertAlmostEqual(rows[-1]['volume_acceleration_pct'],35)
        self.assertAlmostEqual(rows[-1]['volume_anchored_vwap'],580/60)
        self.assertEqual(profile['total_base_volume'],'60')
        self.assertEqual([Decimal(b['base_volume']) for b in profile['bins']],[40,20])
        self.assertEqual(Decimal(profile['poc_price']),Decimal('9.25'))

    def test_exact_profile_conservation_ties_and_flat_range(self):
        bars=self.bars()
        tied=[c.model_copy(update={'base_volume':Decimal(10),'quote_volume':c.close*10}) for c in bars[:2]]
        self.assertEqual(Decimal(candle_profile(tied,2)['poc_price']),Decimal('9.25'))
        profile=candle_profile(bars,7)
        self.assertEqual(sum(Decimal(b['base_volume']) for b in profile['bins']),sum(c.base_volume for c in bars))
        flat=[c.model_copy(update={'open':Decimal(10),'high':Decimal(10),'low':Decimal(10),
            'close':Decimal(10),'quote_volume':c.base_volume*10}) for c in bars]
        profile=candle_profile(flat,20)
        self.assertEqual(len(profile['bins']),1)
        self.assertEqual(profile['poc_price'],'10')
        rows,_=self.features(flat)
        self.assertEqual(rows[-1]['volume_cmf'],0)
        self.assertIsNone(rows[-1]['volume_mfi'])
        rising,_=self.features(candles(5))
        falling,_=self.features(candles(prices=[105,104,103,102,101]))
        self.assertEqual(rising[-1]['volume_mfi'],100)
        self.assertEqual(falling[-1]['volume_mfi'],0)

    def test_zero_activity_is_not_liquidity(self):
        bars=[c.model_copy(update=dict(base_volume=Decimal(0),quote_volume=Decimal(0),trades=0)) for c in self.bars()]
        rows,profile=self.features(bars)
        for row in rows:
            for field in ['volume_cmf','volume_mfi','volume_anchored_vwap','volume_order_participation_pct']:
                self.assertIsNone(row[field],field)
            self.assertEqual(row['volume_capacity_pass'],0)
        self.assertIsNone(profile['poc_price'])

    def test_anchor_timestamp_and_gap_invalidation(self):
        bars=self.bars()
        p=ResearchParameters(volume_anchor_ms=START+STEP)
        rows,_=self.features(bars,p)
        self.assertIsNone(rows[0]['volume_anchored_vwap'])
        self.assertAlmostEqual(rows[-1]['volume_anchored_vwap'],470/50)
        after=candles(5,start=START+4*STEP)
        joined,_=self.features(bars+after)
        self.assertTrue(all(row['volume_anchored_vwap'] is None for row in joined[3:]))
        self.assertEqual(joined[3]['volume_obv'],0)
        self.assertIsNone(joined[3]['volume_quote_rvol'])
        missing,_=self.features(bars,ResearchParameters(volume_anchor_ms=START-STEP))
        self.assertTrue(all(row['volume_anchored_vwap'] is None for row in missing))

    def test_time_of_day_uses_only_prior_matching_slots(self):
        bars=candles(prices=[100]*75,step=3600000)
        bars=[c.model_copy(update={'base_volume':Decimal(i+1),'quote_volume':Decimal(100*(i+1))}) for i,c in enumerate(bars)]
        p=ResearchParameters(volume_tod_sessions=2)
        rows,_=self.features(bars,p,'1h')
        self.assertIsNone(rows[47]['volume_tod_rvol'])
        self.assertAlmostEqual(rows[48]['volume_tod_rvol'],49/13)
        self.assertAlmostEqual(rows[72]['volume_tod_rvol'],73/37)
        daily,_=self.features(candles(60,step=86400000),p,'1d')
        self.assertTrue(all(row['volume_tod_rvol'] is None for row in daily))

    def test_prefix_invariance_profile_and_warmup(self):
        bars=candles(80)
        full,profile=self.features(bars)
        prefix,prefix_profile=self.features(bars[:50])
        self.assertEqual(full[:50],prefix)
        self.assertEqual(prefix_profile['end'],bars[49].end_time)
        self.assertNotEqual(profile['end'],prefix_profile['end'])
        with self.assertRaises(ValueError):
            add_volume(bars,[], '1m',ResearchParameters())

    def test_mandatory_capacity_screen_applies_to_both_cohorts(self):
        bars=candles(60)
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],start=bars[0].open_time,
                     end=bars[-1].end_time,dataset_hash='deterministic-fixture')
        request=ResearchRequest(module='volume',dataset=CandleQuery(interval='1m'),metric='volume_quote',threshold=0,
            trigger='level',parameters=ResearchParameters(volume_min_quote=1000000))
        with patch('app.quant.labs_api.candles',return_value=dataset):
            blocked=research_lab(request)
            allowed=research_lab(request.model_copy(update={'parameters':ResearchParameters(volume_min_quote=0,volume_order_quote=1)}))
            replay=research_lab(ResearchRequest.model_validate(allowed['research']['settings']))
        self.assertEqual(blocked['research']['event_count'],0)
        self.assertEqual(blocked['research']['volume_capacity_gate']['rejected'],60)
        self.assertEqual(blocked['research']['horizon_summary']['5']['unconditional_same_sample']['count'],0)
        self.assertGreater(allowed['research']['event_count'],0)
        self.assertNotEqual(blocked['analysis_hash'],allowed['analysis_hash'])
        self.assertEqual(replay['analysis_hash'],allowed['analysis_hash'])

    def test_volume_higher_confirmation_is_computed_and_causal(self):
        fixture=research_fixtures.ResearchAPITests().dataset
        request=ResearchRequest(module='volume',dataset=CandleQuery(interval='1m'),metric='volume_quote',threshold=0,
            confirmation=HigherConfirmation(timeframe='5m',metric='volume_quote',threshold=0),
            parameters=ResearchParameters(volume_min_quote=0,volume_order_quote=1))
        with patch('app.quant.labs_api.candles',side_effect=fixture):
            result=research_lab(request)
        self.assertGreater(result['research']['eligible_signal_bars'],0)
        for row in result['research']['observations']:
            evidence=row['higher_timeframe_evidence']
            self.assertLessEqual(evidence['bar_end'],row['end_time'])
            if row['end_time']-evidence['bar_end']<5*STEP:
                self.assertTrue(evidence['passed'])
            else:
                self.assertIsNone(evidence['passed'])
