from decimal import Decimal
import unittest
from unittest.mock import Mock, patch

from pydantic import ValidationError
from app.quant.api import depth_metrics
from app.quant.features import directional_movement
from app.quant.market_data import Candle, INTERVAL_MS, utc_ms
from app.quant.scanner import Condition, FilterGroup, ScanRequest, collect_symbol, evaluate_filter, past_return, run_scan


class LogicTests(unittest.TestCase):
    def test_nested_and_or_not_and_unknown(self):
        a=Condition(field='rsi',value=50)
        b=Condition(field='adx',value=25)
        rule=FilterGroup(kind='all',children=[a,FilterGroup(kind='not',children=[b])])
        self.assertTrue(evaluate_filter(rule,{'1h':{'rsi':60,'adx':20}})[0])
        self.assertIsNone(evaluate_filter(rule,{'1h':{'rsi':60,'adx':None}})[0])
        self.assertFalse(evaluate_filter(rule,{'1h':{'rsi':40,'adx':None}})[0])
        either=FilterGroup(kind='any',children=[a,b])
        self.assertTrue(evaluate_filter(either,{'1h':{'rsi':60}})[0])
        self.assertIsNone(evaluate_filter(either,{'1h':{'rsi':40}})[0])
        self.assertFalse(evaluate_filter(Condition(field='rsi',operator='exists'),{})[0])

    def test_missing_multi_timeframe_is_not_substituted(self):
        rule=Condition(field='rsi',timeframe='4h',value=50)
        result,evidence=evaluate_filter(rule,{'1h':{'rsi':100}})
        self.assertIsNone(result)
        self.assertEqual(evidence['reason'],'Unavailable observation')

    def test_invalid_threshold_fields_and_resource_limits(self):
        for kwargs in [dict(field='fake',value=1),dict(field='rsi',value=float('nan')),
                       dict(field='rsi',operator='between',value=[70,30])]:
            with self.assertRaises(ValidationError):Condition(**kwargs)
        with self.assertRaises(ValidationError):FilterGroup(kind='not',children=[Condition(field='rsi',value=20),Condition(field='adx',value=25)])
        with self.assertRaises(ValidationError):ScanRequest(symbols=['../../secret'])
        node=Condition(field='rsi',value=50)
        for _ in range(9):node=FilterGroup(children=[node])
        with self.assertRaises(ValidationError):ScanRequest(filters=node)
        self.assertEqual(ScanRequest(symbols=['btcusdt','BTCUSDT']).symbols,['BTCUSDT'])

    def test_dmi_and_adx_linear_reference_and_causality(self):
        bars=[dict(high=101+i,low=99+i,close=100+i) for i in range(50)]
        values=directional_movement(bars)
        self.assertIsNone(values[13]['plus_di'])
        self.assertAlmostEqual(values[14]['plus_di'],50)
        self.assertEqual(values[14]['minus_di'],0)
        self.assertIsNone(values[26]['adx'])
        self.assertAlmostEqual(values[27]['adx'],100)
        self.assertEqual(directional_movement(bars[:35]),values[:35])


class CollectionTests(unittest.TestCase):
    def engine(self):
        def history(query):
            step=INTERVAL_MS[query.interval]
            bars=[Candle(open_time=t,end_time=t+step,open=100,high=101,low=99,close=100,base_volume=10,
                         quote_volume=1000,trades=10,taker_buy_base=5,taker_buy_quote=500,closed=True).model_dump(mode='json')
                  for t in range(query.start,query.end,step)]
            return dict(status='ok',bars=bars,dataset_hash='fixture-only',quality={'missing_count':0,'rejected':[]})
        return Mock(history=history)

    def test_mandatory_liquidity_checks_are_independent_of_scores(self):
        now=utc_ms()
        ticker={'lastPrice':'100','quoteVolume':'20000000','closeTime':now}
        book=depth_metrics({'bids':[['99.99','1000']],'asks':[['100.01','1000']]},Decimal(1000))
        book['received_at']=now
        with patch('app.quant.scanner.market',return_value={'book':book,'derivatives':None}):
            row=collect_symbol(ScanRequest(), 'TESTUSDT',now,ticker,self.engine())
        self.assertEqual(row['mandatory_failures'],[])
        self.assertEqual(row['metrics']['1h']['rsi'],50)
        self.assertEqual(row['metrics']['1h']['return_30d'],0)
        with patch('app.quant.scanner.market',return_value={'book':book,'derivatives':None}):
            rejected=collect_symbol(ScanRequest(max_spread_bps=Decimal('.1')),'TESTUSDT',now,ticker,self.engine())
        self.assertIn('Spread exceeds mandatory maximum',rejected['mandatory_failures'])

    def test_stale_quotes_and_missing_book_block_tradability(self):
        now=utc_ms()
        with patch('app.quant.scanner.market',return_value={'book':None,'derivatives':None}):
            row=collect_symbol(ScanRequest(),'TESTUSDT',now,dict(lastPrice='100',quoteVolume='20000000',closeTime=now-1000000),self.engine())
        self.assertIn('Order book unavailable',row['mandatory_failures'])
        self.assertTrue(any('stale' in reason for reason in row['mandatory_failures']))

    def test_run_freezes_cutoff_and_preserves_benchmark_missingness(self):
        provider=Mock(server_time=Mock(return_value=utc_ms()),root='fixture://test')
        provider.get.return_value=[dict(symbol='BTCUSDT',quoteVolume='100'),dict(symbol='TESTUSDT',quoteVolume='50')]
        metadata=dict(observed_at=utc_ms(),instruments=[dict(symbol=s,trading_allowed=True,quote_asset='USDT') for s in ['BTCUSDT','TESTUSDT']])
        def collect(request,symbol,as_of,ticker,engine):
            ret=2 if symbol=='TESTUSDT' else 1
            return dict(symbol=symbol,metrics={'1h':dict(return_1h=ret,return_4h=ret,return_24h=ret)},
                        datasets={i:dict(quality={'missing_count':0,'rejected':[]}) for i in ['1m','1h']},mandatory_failures=[])
        with patch('app.quant.scanner.BinancePublic',return_value=provider),patch('app.quant.scanner.instruments',return_value=metadata),patch('app.quant.scanner.service'),patch('app.quant.scanner.collect_symbol',side_effect=collect):
            result=run_scan(ScanRequest(symbols=['TESTUSDT']))
        self.assertEqual(len(result['rows']),1)
        self.assertEqual(result['rows'][0]['metrics']['1h']['relative_strength_1h'],1)
        self.assertFalse(result['universe']['historical_point_in_time'])


if __name__=='__main__':unittest.main()
