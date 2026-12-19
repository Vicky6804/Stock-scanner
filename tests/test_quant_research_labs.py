from decimal import Decimal
import math
from threading import BoundedSemaphore, Barrier, Event
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.quant.event_study import study
from app.quant.labs_api import research_lab, momentum_lab
from app.quant.event_study import MomentumRequest
from app.quant.market_data import Candle, CandleQuery
from app.quant.research_contract import ResearchRequest, HigherConfirmation, join_confirmation
from app.quant.research_features import ResearchParameters, research_features, parabolic_sar, supertrend
from app.quant.structure import confirmed_structure

START = 1704067200000
STEP = 60000


def candles(count=150, prices=None, step=STEP, start=START):
    prices = prices if prices is not None else [100+i for i in range(count)]
    return [Candle(open_time=start+i*step,end_time=start+(i+1)*step,open=Decimal(str(price)),
        high=Decimal(str(price))+1,low=Decimal(str(price))-1,close=Decimal(str(price)),base_volume=10,
        quote_volume=Decimal(str(price))*10,trades=10,taker_buy_base=6,taker_buy_quote=Decimal(str(price))*6,
        closed=True) for i,price in enumerate(prices)]


def changed(bar, **values):
    raw = bar.model_dump()
    raw.update({key:Decimal(str(value)) for key,value in values.items()})
    raw['quote_volume'] = raw['base_volume']*raw['close']
    raw['taker_buy_base'] = raw['base_volume']/2
    raw['taker_buy_quote'] = raw['quote_volume']/2
    return Candle.model_validate(raw)


class ResearchFeatureTests(unittest.TestCase):
    def test_independent_moving_averages_regression_and_aroon(self):
        p = ResearchParameters(trend_period=4)
        output = research_features(candles(prices=[101,102,104,108,116]),'1m',p)
        self.assertIsNone(output[2]['trend_wma'])
        self.assertAlmostEqual(output[3]['trend_wma'],104.9)
        self.assertAlmostEqual(output[3]['trend_ema'],103.75)
        self.assertAlmostEqual(output[4]['trend_ema'],108.65)
        self.assertAlmostEqual(output[4]['trend_sma'],107.5)
        self.assertIsNone(output[3]['trend_hma'])
        self.assertAlmostEqual(output[4]['trend_hma'],2053/18)
        linear = research_features(candles(30),'1m',p)
        self.assertAlmostEqual(linear[3]['trend_slope_pct'],100/101.5)
        self.assertAlmostEqual(linear[3]['trend_r2'],1)
        self.assertIsNone(linear[24]['aroon_up'])
        self.assertEqual(linear[25]['aroon_up'],100)
        self.assertEqual(linear[25]['aroon_down'],0)

    def test_parabolic_sar_clamps_and_reversal_reference(self):
        bars = [dict(open=c,high=c+1,low=c-1,close=c) for c in (10,11,12,13)]
        bars += [dict(open=12,high=13,low=8,close=8.5),dict(open=8.5,high=12,low=7,close=7.5)]
        output = parabolic_sar(bars)
        self.assertEqual(output[0],(None,None))
        self.assertEqual(output[1],(9,1))
        self.assertEqual(output[2],(9,1))
        self.assertAlmostEqual(output[3][0],9.16)
        self.assertEqual(output[4],(14,-1))
        self.assertEqual(output[5],(14,-1))

    def test_supertrend_seed_carry_and_reversal(self):
        bars = [dict(open=c,high=c+1,low=c-1,close=c) for c in (100,101,102,103)]
        bars.append(dict(open=100,high=100,low=98,close=99))
        result = supertrend(bars,[2,2,2,2,5],3,1)
        self.assertEqual(result[:2],[(None,None),(None,None)])
        self.assertEqual(result[2],(100,1))
        self.assertEqual(result[3],(101,1))
        self.assertEqual(result[4],(102,-1))

    def test_psar_touch_and_outside_bar_reversal_encloses_current_range(self):
        bars = [dict(open=c,high=c+1,low=c-1,close=c) for c in (10,11,12,13)]
        bars.append(dict(open=13,high=20,low=8,close=8.5))
        self.assertEqual(parabolic_sar(bars)[4],(20,-1))
        touch = bars[:2]+[dict(open=12,high=13,low=9,close=12)]
        self.assertEqual(parabolic_sar(touch)[2],(13,-1))

    def test_ichimoku_uses_delayed_cloud_and_explicit_projection_time(self):
        data = candles(100)
        result = research_features(data,'1m')
        self.assertIsNone(result[76]['ichimoku_direction'])
        self.assertEqual(result[77]['ichimoku_direction'],1)
        self.assertAlmostEqual(result[77]['ichimoku_cloud_a'],142.75)
        self.assertAlmostEqual(result[77]['ichimoku_cloud_b'],125.5)
        self.assertEqual(result[51]['ichimoku_projection_time'],data[77].end_time)
        self.assertAlmostEqual(result[77]['chikou_relative_pct'],100*(177/151-1))

    def test_range_volatility_and_strictly_prior_percentile_warmup(self):
        data = [changed(bar,open=100,close=100,high=110,low=90) for bar in candles(40)]
        p = ResearchParameters(volatility_window=5,percentile_lookback=20,atr_period=3)
        result = research_features(data,'1m',p)
        annual = 365*24*60
        self.assertEqual(result[5]['realized_volatility_pct'],0)
        self.assertEqual(result[5]['downside_volatility_pct'],0)
        self.assertAlmostEqual(result[4]['parkinson_volatility_pct'],math.sqrt(math.log(110/90)**2/(4*math.log(2))*annual)*100)
        self.assertAlmostEqual(result[4]['garman_klass_volatility_pct'],math.sqrt(.5*math.log(110/90)**2*annual)*100)
        self.assertEqual(result[2]['research_atr'],20)
        self.assertIsNone(result[24]['volatility_percentile'])
        self.assertEqual(result[25]['volatility_percentile'],50)
        self.assertIsNone(result[25]['volatility_zscore'])

    def test_downside_volatility_keeps_positive_returns_in_denominator(self):
        data = candles(prices=[100,90,100,90,100,90])
        result = research_features(data,'1m',ResearchParameters(volatility_window=5))[-1]
        expected = math.sqrt(3*math.log(.9)**2/5*(365*24*60))*100
        self.assertAlmostEqual(result['downside_volatility_pct'],expected)

    def test_breakout_excludes_current_extreme_and_retest_is_later(self):
        data = candles(22)
        data[20] = changed(data[20],open=125,close=125,high=200,low=124,base_volume=20)
        data[21] = changed(data[21],open=125,close=122,high=127,low=119)
        result = research_features(data,'1m')
        self.assertEqual(result[20]['prior_high'],120)
        self.assertEqual(result[20]['breakout_up'],1)
        self.assertEqual(result[20]['breakout_volume_confirmed'],1)
        self.assertEqual(result[20]['breakout_retest_up'],0)
        self.assertEqual(result[21]['breakout_retest_up'],1)
        evidence = result[21]['breakout_confirmation_up']
        self.assertEqual(evidence['level'],120)
        self.assertEqual(evidence['origin_decision_time'],data[20].end_time)
        self.assertEqual(evidence['confirmed_at'],data[21].end_time)
        data[21] = changed(data[21],close=118,low=117)
        failure = research_features(data,'1m')[21]
        self.assertEqual(failure['breakout_failure_up'],1)
        self.assertEqual(failure['breakout_retest_up'],0)

    def test_downward_retest_tracks_original_support(self):
        data = candles(prices=[200-i for i in range(22)])
        data[20] = changed(data[20],open=175,close=175,high=176,low=100)
        data[21] = changed(data[21],open=175,close=178,high=181,low=173)
        result = research_features(data,'1m')
        self.assertEqual(result[20]['prior_low'],180)
        self.assertEqual(result[20]['breakout_down'],1)
        self.assertEqual(result[21]['breakout_retest_down'],1)
        self.assertEqual(result[21]['breakout_confirmation_down']['level'],180)

    def test_pivot_confirmation_bos_and_choch_timestamps(self):
        data = candles(prices=[100,105,103,102,110,109,108,99])
        rows = confirmed_structure(data,left=1,right=2)
        self.assertEqual(rows[2]['pivot_events'],[])
        pivot = next(p for p in rows[3]['pivot_events'] if p['side']=='high')
        self.assertEqual(pivot['pivot_time'],data[1].open_time)
        self.assertEqual(pivot['confirmed_at'],data[3].end_time)
        self.assertEqual(rows[4]['bos_up'],1)
        self.assertIsNone(rows[5]['higher_high'])
        self.assertEqual(rows[6]['higher_high'],1)
        self.assertTrue(all(row['choch_down']==0 for row in rows[:7]))
        self.assertEqual(rows[7]['choch_down'],1)
        self.assertEqual(rows[:5],confirmed_structure(data[:5],1,2))

    def test_all_feature_prefixes_and_gap_states_are_causal(self):
        data = candles(prices=[100+math.sin(i*.5)*5+i*.03 for i in range(160)])
        prefix = research_features(data[:100],'1m')
        data[-1] = changed(data[-1],open=1000,close=1000,high=1001,low=999)
        self.assertEqual(prefix,research_features(data,'1m')[:100])
        gapped = research_features(data[:80]+data[81:],'1m')
        self.assertEqual(gapped[80]['bars_since_gap'],1)
        for key in ('trend_sma','prior_high','last_swing_high','psar','ichimoku_cloud_b','volatility_percentile'):
            self.assertIsNone(gapped[80][key])


class HigherTimeframeTests(unittest.TestCase):
    def test_asof_alignment_and_missing_interval_staleness(self):
        primary = [dict(end_time=START+i*STEP) for i in range(1,16)]
        higher = [dict(end_time=START+i*STEP,trend_direction=i//5) for i in (5,10,15)]
        confirmation = HigherConfirmation(timeframe='5m',metric='trend_direction',operator='gt',threshold=1)
        mask = join_confirmation(primary,higher,confirmation)
        self.assertEqual(mask[:4],[None]*4)
        self.assertEqual(mask[4:9],[False]*5)
        self.assertEqual(mask[9:],[True]*6)
        self.assertEqual(primary[8]['higher_timeframe_evidence']['bar_end'],START+5*STEP)
        prefix = [dict(end_time=START+i*STEP) for i in range(1,10)]
        revised = [dict(higher[0]),dict(higher[1],trend_direction=999),dict(higher[2],trend_direction=-999)]
        self.assertEqual(join_confirmation(prefix,revised,confirmation),mask[:9])
        self.assertEqual(prefix,primary[:9])
        missing = [dict(end_time=START+i*STEP) for i in range(1,16)]
        mask = join_confirmation(missing,[higher[0],higher[2]],confirmation)
        self.assertEqual(mask[9:14],[None]*5)
        self.assertTrue(mask[14])

    def test_guard_restricts_both_cohorts_and_unknown_never_passes(self):
        data = candles(15)
        request = ResearchRequest(dataset=CandleQuery(interval='1m'),metric='trend_sma',trigger='level',
            event_spacing_bars=1,horizons=[1],parameters=ResearchParameters(trend_period=2))
        observations = research_features(data,'1m',request.parameters)
        higher = [dict(end_time=START+i*STEP,trend_direction=1) for i in (5,10,15)]
        mask = join_confirmation(observations,higher,HigherConfirmation(timeframe='5m'))
        result = study(data,request,observations,mask)
        self.assertEqual(result['eligible_signal_bars'],11)
        self.assertEqual(result['confirmation_unknown_bars'],3)
        self.assertEqual(result['horizon_summary']['1']['selected']['count'],10)
        self.assertEqual(result['horizon_summary']['1']['unconditional_same_sample']['count'],10)
        self.assertEqual(result['events'][0]['decision_time'],START+5*STEP)

    def test_request_defaults_and_invalid_configuration(self):
        self.assertEqual(ResearchRequest(module='breakout').metric,'breakout_up')
        self.assertEqual(ResearchRequest(module='breakout').trigger,'level')
        self.assertEqual(ResearchRequest(module='volatility').threshold,80)
        invalid = [dict(module='trend',metric='research_atr'),dict(confirmation={'timeframe':'1m'}),
            dict(parameters={'psar_step':.3,'psar_max':.2}),dict(parameters={'volatility_low_percentile':90,'volatility_high_percentile':80}),
            dict(parameters={'lookback':True}),dict(confirmation={'metric':'future_price'})]
        for body in invalid:
            with self.subTest(body=body),self.assertRaises(ValidationError):
                ResearchRequest(**body)


class ResearchAPITests(unittest.TestCase):
    def dataset(self, query, suffix=''):
        count = 300 if query.interval=='5m' else 30
        step = 5*STEP if query.interval=='5m' else STEP
        start = START-295*step if query.interval=='5m' else START
        data = candles(count,step=step,start=start)
        return dict(bars=[c.model_dump(mode='json') for c in data],dataset_hash=query.interval+suffix,
                    start=query.start or START,end=query.end or START+30*STEP,product=query.product,
                    interval=query.interval,source='fixture://deterministic-test-only')

    def test_higher_dataset_participates_in_reproducible_hash(self):
        request = ResearchRequest(dataset=CandleQuery(interval='1m'),confirmation=HigherConfirmation(timeframe='5m'))
        with patch('app.quant.labs_api.candles',side_effect=self.dataset):
            first = research_lab(request)
            replay = research_lab(ResearchRequest.model_validate(first['research']['settings']))
        self.assertEqual(first['analysis_hash'],replay['analysis_hash'])
        self.assertIsNotNone(first['confirmation_dataset'])
        with patch('app.quant.labs_api.candles',side_effect=lambda q:self.dataset(q,'revision' if q.interval=='5m' else '')):
            revised = research_lab(request)
        self.assertNotEqual(first['analysis_hash'],revised['analysis_hash'])

    def test_failure_releases_shared_capacity(self):
        slots = BoundedSemaphore(1)
        with patch('app.quant.labs_api._slots',slots),patch('app.quant.labs_api.candles',side_effect=HTTPException(503,'offline')):
            with self.assertRaises(HTTPException):
                research_lab(ResearchRequest())
            self.assertTrue(slots.acquire(blocking=False))
            slots.release()

    def test_momentum_and_research_share_the_same_concurrency_budget(self):
        entered, release = Barrier(3), Event()
        slots = BoundedSemaphore(2)
        def fetch(query):
            entered.wait(timeout=5)
            if not release.wait(timeout=5):
                raise RuntimeError('Controlled test worker was not released')
            return self.dataset(query)
        with patch('app.quant.labs_api._slots',slots),patch('app.quant.labs_api.candles',side_effect=fetch), \
             ThreadPoolExecutor(max_workers=2) as executor:
            one = executor.submit(momentum_lab,MomentumRequest(dataset=CandleQuery(interval='1m')))
            two = executor.submit(research_lab,ResearchRequest(dataset=CandleQuery(interval='1m')))
            try:
                entered.wait(timeout=5)
                with self.assertRaises(HTTPException) as error:
                    research_lab(ResearchRequest())
                self.assertEqual(error.exception.status_code,429)
            finally:
                release.set()
            self.assertIn('analysis_hash',one.result(timeout=5))
            self.assertIn('analysis_hash',two.result(timeout=5))
        self.assertTrue(slots.acquire(blocking=False))
        self.assertTrue(slots.acquire(blocking=False))
        slots.release();slots.release()
