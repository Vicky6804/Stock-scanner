from decimal import Decimal
import json
import math
import pandas as pd
from statistics import mean, stdev
from threading import BoundedSemaphore
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.quant.event_study import MomentumRequest, forward_label, study
from app.quant.labs_api import momentum_lab
from app.quant.market_data import Candle, CandleQuery, encoded
from app.quant.momentum import momentum_features

START = 1704067200000
STEP = 60000


def candles(count=100, flat=False):
    output = []
    for i in range(count):
        price = Decimal(100 if flat else 100+i)
        output.append(Candle(open_time=START+i*STEP,end_time=START+(i+1)*STEP,
            open=price,high=price+1,low=price-1,close=price,base_volume=10,quote_volume=price*10,
            trades=10,taker_buy_base=6,taker_buy_quote=price*6,closed=True))
    return output


class MomentumMeasurementTests(unittest.TestCase):
    def test_independent_momentum_ratios_and_warmups(self):
        output = momentum_features(candles(),'1m')
        self.assertIsNone(output[19]['roc_20_pct'])
        self.assertAlmostEqual(output[20]['roc_20_pct'],20)
        self.assertIsNone(output[36]['tsi_25_13'])
        self.assertAlmostEqual(output[37]['tsi_25_13'],100)
        returns = [math.log((101+i)/(100+i)) for i in range(20)]
        self.assertAlmostEqual(output[20]['risk_adjusted_return_20'],mean(returns)/stdev(returns))
        self.assertAlmostEqual(output[20]['volatility_adjusted_momentum_20'],math.log(1.2)/(stdev(returns)*math.sqrt(20)))
        self.assertEqual(output[20]['positive_return_fraction_20'],1)
        self.assertIsNone(output[19]['risk_adjusted_return_20'])

    def test_flat_series_does_not_invent_strength(self):
        latest = momentum_features(candles(flat=True),'1m')[-1]
        self.assertEqual(latest['rsi'],50)
        self.assertEqual(latest['roc_10_pct'],0)
        for key in ('tsi_25_13','stochastic_rsi','stochastic_rsi_k','stochastic_rsi_d',
                    'risk_adjusted_return_20','volatility_adjusted_momentum_20'):
            self.assertIsNone(latest[key])

    def test_stochastic_rsi_matches_independent_rolling_reference(self):
        data = candles()
        for i, bar in enumerate(data):
            price = Decimal(str(100+5*math.sin(i*.7)+i*.1))
            data[i] = bar.model_copy(update=dict(open=price,close=price,high=price+1,low=price-1,
                quote_volume=price*10,taker_buy_quote=price*6))
        output = momentum_features(data,'1m')
        rsi = pd.Series([row['rsi'] for row in output],dtype=float)
        raw = 100*(rsi-rsi.rolling(14).min())/(rsi.rolling(14).max()-rsi.rolling(14).min())
        k = raw.rolling(3).mean();d = k.rolling(3).mean()
        self.assertIsNone(output[28]['stochastic_rsi_k'])
        self.assertIsNotNone(output[29]['stochastic_rsi_k'])
        self.assertIsNone(output[30]['stochastic_rsi_d'])
        for i in (31,40,60,80,99):
            self.assertAlmostEqual(output[i]['stochastic_rsi'],raw.iloc[i])
            self.assertAlmostEqual(output[i]['stochastic_rsi_k'],k.iloc[i])
            self.assertAlmostEqual(output[i]['stochastic_rsi_d'],d.iloc[i])

    def test_prefix_invariance_and_gap_reset(self):
        data = candles()
        prefix = momentum_features(data[:80],'1m')
        data[-1] = data[-1].model_copy(update={'close':Decimal(1000),'high':Decimal(1001),'quote_volume':Decimal(10000)})
        self.assertEqual(prefix,momentum_features(data,'1m')[:80])
        gapped = momentum_features(data[:30]+data[31:],'1m')
        self.assertIsNone(gapped[30]['roc_10_pct'])
        self.assertIsNone(gapped[39]['roc_10_pct'])
        self.assertIsNotNone(gapped[40]['roc_10_pct'])

    def test_duplicate_out_of_order_and_forming_data_rejected(self):
        data = candles(3)
        for invalid in (data+[data[-1]],list(reversed(data)),[data[0].model_copy(update={'closed':False})]):
            with self.assertRaises(ValueError):
                momentum_features(invalid,'1m')


class EventStudyTests(unittest.TestCase):
    def test_next_open_timing_and_independent_cash_cost_example(self):
        data = candles(2)
        data[0] = data[0].model_copy(update={'open':Decimal(999),'high':Decimal(1000),'low':Decimal(998),'close':Decimal(999),'quote_volume':Decimal(9990)})
        data[1] = data[1].model_copy(update={'open':Decimal(100),'high':Decimal(120),'low':Decimal(90),'close':Decimal(110),'quote_volume':Decimal(1100)})
        label, reason = forward_label(data,0,1,10,0)
        self.assertIsNone(reason)
        self.assertEqual(label['reference_entry'],'100')
        self.assertEqual(label['entry_time'],data[0].end_time)
        self.assertEqual(label['exit_time'],data[1].end_time)
        self.assertAlmostEqual(label['gross_return_pct'],10)
        # One unit: pay 100.10; receive 109.89; total fees 0.21.
        self.assertEqual(Decimal(label['fees_quote_per_base_unit']),Decimal('.21'))
        self.assertEqual(Decimal(label['net_price_pnl_quote_per_base_unit']),Decimal('9.79'))
        self.assertAlmostEqual(label['cost_adjusted_return_pct'],100*(109.89/100.10-1))
        self.assertEqual(label['mfe_pct'],20)
        self.assertEqual(label['mae_pct'],-10)
        costly, _ = forward_label(data,0,1,10,100)
        self.assertEqual(Decimal(costly['entry_fill']),Decimal(101))
        self.assertEqual(Decimal(costly['exit_fill']),Decimal('108.9'))
        self.assertEqual(Decimal(costly['net_price_pnl_quote_per_base_unit']),Decimal('7.6901'))

    def test_gaps_and_sample_end_are_distinct(self):
        data = candles(5)
        self.assertEqual(forward_label(data[:2]+data[3:],0,2,0,0),(None,'data_gap'))
        self.assertEqual(forward_label(data[:2],0,3,0,0),(None,'end_of_sample'))
        self.assertEqual(forward_label(data,4,1,0,0),(None,'end_of_sample'))

    def test_complete_horizons_and_unconditional_comparison(self):
        request = MomentumRequest(dataset=CandleQuery(interval='1m'),metric='roc_1_pct',trigger='level',
            event_spacing_bars=1,horizons=[1,3],fee_bps_per_side=0,slippage_bps_per_side=0)
        data = candles(8)
        result = study(data,request)
        self.assertEqual(result['event_count'],7)
        self.assertEqual(result['horizon_summary']['1']['selected']['count'],6)
        self.assertEqual(result['horizon_summary']['3']['selected']['count'],4)
        self.assertEqual(result['horizon_summary']['3']['selected_exclusions']['end_of_sample'],3)
        self.assertEqual(result['horizon_summary']['3']['selected'],result['horizon_summary']['3']['unconditional_same_sample'])
        self.assertEqual(result['events'][0]['decision_time'],data[1].end_time)
        self.assertEqual(result['events'][0]['outcomes']['1']['label']['gross_return_pct'],0)
        self.assertEqual(result['events'][0]['outcomes']['3']['label']['reference_entry'],'102')
        self.assertEqual(result['events'][0]['outcomes']['3']['label']['reference_exit'],'104')
        self.assertIsNone(result['events'][-1]['outcomes']['1']['label'])

    def test_unknown_to_true_is_not_a_crossover_and_spacing_is_causal(self):
        crossing = MomentumRequest(dataset=CandleQuery(interval='1m'),metric='roc_1_pct',trigger='cross')
        self.assertEqual(study(candles(30),crossing)['event_count'],0)
        request = crossing.model_copy(update={'trigger':'level','event_spacing_bars':5})
        prefix = study(candles(15),request)['events']
        longer = study(candles(30),request)['events']
        self.assertEqual([(e['decision_time'],e['value']) for e in prefix],
                         [(e['decision_time'],e['value']) for e in longer if e['decision_time']<=START+15*STEP])
        self.assertEqual([e['decision_time'] for e in prefix],[START+2*STEP,START+7*STEP,START+12*STEP])

    def test_request_rejects_incomplete_and_invalid_horizons(self):
        for change in ({'dataset':{'closed_only':False}}, {'horizons':[True]}, {'horizons':[1.5]},
                       {'horizons':[0]}, {'horizons':[501]}, {'fee_bps_per_side':-1}, {'threshold':float('inf')}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                MomentumRequest(**change)


class MomentumAPITests(unittest.TestCase):
    def dataset(self):
        return dict(bars=[bar.model_dump(mode='json') for bar in candles(30)],dataset_hash='deterministic-fixture',
                    product='spot',source='fixture://test-only',start=START,end=START+30*STEP)

    def test_analysis_fingerprint_and_json_export_reproducibility(self):
        request = MomentumRequest(dataset=CandleQuery(interval='1m'),metric='roc_1_pct',trigger='level')
        with patch('app.quant.labs_api.candles',return_value=self.dataset()),patch('app.quant.labs_api.utc_ms',side_effect=[1,2]):
            a, b = momentum_lab(request), momentum_lab(request)
        self.assertNotEqual(a['calculated_at'],b['calculated_at'])
        self.assertEqual(a['analysis_hash'],b['analysis_hash'])
        self.assertEqual(a['research']['settings']['dataset']['start'],START)
        self.assertIsNone(request.dataset.start)
        self.assertEqual(json.loads(encoded(a))['research']['settings']['fee_bps_per_side'],'10')
        changed = request.model_copy(update={'threshold':2})
        with patch('app.quant.labs_api.candles',return_value=self.dataset()):
            self.assertNotEqual(a['analysis_hash'],momentum_lab(changed)['analysis_hash'])

    def test_failure_releases_capacity_and_busy_study_is_rejected(self):
        slots = BoundedSemaphore(1)
        request = MomentumRequest(dataset=CandleQuery(interval='1m'))
        with patch('app.quant.labs_api._slots',slots),patch('app.quant.labs_api.candles',side_effect=HTTPException(503,'offline')):
            with self.assertRaises(HTTPException):momentum_lab(request)
            self.assertTrue(slots.acquire(blocking=False))
            with self.assertRaises(HTTPException) as error:momentum_lab(request)
            self.assertEqual(error.exception.status_code,429)
            slots.release()


class MomentumEventTests(unittest.TestCase):
    def test_divergence_and_exhaustion_definitions(self):
        from app.quant.momentum import momentum_events
        n=26;closes=[100.0]*n;rsi=[50.0]*n;ema=[100.0]*n;atr=[1.0]*n;acc=[0.0]*n
        closes[8]=105;rsi[8]=80          # earlier extreme inside [i-20, i-5]
        closes[25]=106;rsi[25]=77        # higher close, RSI 3 points lower -> bearish divergence
        out=momentum_events(closes,rsi,ema,atr,acc)
        self.assertEqual(out['bearish_rsi_divergence'][25],1);self.assertIsNone(out['bearish_rsi_divergence'][19])
        rsi[25]=79;self.assertEqual(momentum_events(closes,rsi,ema,atr,acc)['bearish_rsi_divergence'][25],0)  # margin not met
        acc[25]=-1;rsi[25]=76;closes[25]=103
        self.assertEqual(momentum_events(closes,rsi,ema,atr,acc)['upside_exhaustion'][25],1)
        acc[25]=1;self.assertEqual(momentum_events(closes,rsi,ema,atr,acc)['upside_exhaustion'][25],0)
        atr[25]=None;self.assertIsNone(momentum_events(closes,rsi,ema,atr,acc)['upside_exhaustion'][25])

    def test_event_flags_are_causal(self):
        from app.quant.momentum import momentum_events
        import random
        rng=random.Random(4);closes=[100+rng.gauss(0,3) for _ in range(120)];rsi=[rng.uniform(10,90) for _ in closes]
        ema=[c-rng.uniform(-3,3) for c in closes];atr=[1.0]*120;acc=[rng.uniform(-1,1) for _ in closes]
        full=momentum_events(closes,rsi,ema,atr,acc);prefix=momentum_events(closes[:80],rsi[:80],ema[:80],atr[:80],acc[:80])
        for k in full:self.assertEqual(full[k][:80],prefix[k])


class MomentumPhaseTests(unittest.TestCase):
    def phase(self, vam, roc, acc, up=0, down=0, prior_vam=1.0):
        from app.quant.momentum import momentum_phases
        n = 11
        v = [prior_vam]*10+[vam]; r = [None]*10+[roc]; a = [None]*10+[acc]
        u = [None]*10+[up]; d = [None]*10+[down]
        direction, phase = momentum_phases(v, r, a, u, d)
        return direction[10], phase[10]

    def test_precedence_and_thresholds(self):
        self.assertEqual(self.phase(1.0, 5, 1), (1, 'accelerating'))
        self.assertEqual(self.phase(1.0, 5, -1), (1, 'decelerating'))
        self.assertEqual(self.phase(1.0, 5, 0.4), (1, 'sustained'))      # below 10% of |ROC10|
        self.assertEqual(self.phase(1.0, 5, 0.5), (1, 'accelerating'))   # boundary inclusive
        self.assertEqual(self.phase(-1.0, -5, -1, prior_vam=-1), (-1, 'accelerating'))
        self.assertEqual(self.phase(-1.0, -5, 1, prior_vam=-1), (-1, 'decelerating'))
        self.assertEqual(self.phase(1.0, 5, 1, prior_vam=0.2), (1, 'emerging'))
        self.assertEqual(self.phase(1.0, 5, 1, prior_vam=-1), (1, 'emerging'))
        self.assertEqual(self.phase(1.0, 5, -1, up=1, prior_vam=0.2), (1, 'exhaustion'))
        self.assertEqual(self.phase(1.0, 5, -1, down=1), (1, 'decelerating'))  # opposite-side flag ignored
        self.assertEqual(self.phase(0.3, 5, 1), (0, 'none'))
        self.assertEqual(self.phase(0.5, 5, 0), (1, 'sustained'))

    def test_missing_inputs_are_unavailable(self):
        self.assertEqual(self.phase(None, 5, 1), (None, None))
        self.assertEqual(self.phase(1.0, 5, None), (None, None))
        self.assertEqual(self.phase(1.0, 5, 1, up=None), (None, None))
        self.assertEqual(self.phase(1.0, 5, 1, prior_vam=None), (None, None))
        from app.quant.momentum import momentum_phases
        self.assertEqual(momentum_phases([1.0], [5], [1], [0], [0]), ([None], [None]))  # no 10-bar history

    def test_integrated_rows_are_causal_and_consistent(self):
        rows = momentum_features(candles(120), '1m')
        prefix = momentum_features(candles(80), '1m')
        keys = ('momentum_direction','momentum_phase','phase_emerging','phase_accelerating','phase_sustained','phase_decelerating','phase_exhaustion')
        for i in range(80):
            self.assertEqual({k: rows[i][k] for k in keys}, {k: prefix[i][k] for k in keys})
        for row in rows:
            flags = [row[f'phase_{p}'] for p in ('emerging','accelerating','sustained','decelerating','exhaustion')]
            if row['momentum_phase'] is None:
                self.assertTrue(all(f is None for f in flags))
            else:
                self.assertEqual(sum(flags), 0 if row['momentum_phase'] == 'none' else 1)
        self.assertTrue(any(r['momentum_phase'] not in (None,'none') for r in rows))
        flat = momentum_features(candles(120, flat=True), '1m')
        self.assertTrue(all(r['momentum_phase'] is None for r in flat))  # zero volatility -> unavailable
