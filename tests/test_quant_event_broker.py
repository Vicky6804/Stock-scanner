from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.quant.event_broker import EventBroker
from app.quant.execution_model import EntryOrder
from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError
from test_quant_execution_model import T,D,F,FREE,candle,budget


class EventBrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.ledger=SpotPortfolioLedger(Path(self.temp.name)/'ledger.sqlite3')
        self.ledger.create('p','1000',T-1)
        for symbol in ['ABCUSDT','XYZUSDT']:self.ledger.mark('p',symbol,'100',T-1,T-1,'synthetic bootstrap close')
        self.broker=EventBroker(self.ledger,'p','USDT','1m',FREE,{'ABCUSDT':F,'XYZUSDT':F})

    def tearDown(self):self.temp.cleanup()

    def submit(self,identifier,quantity='2',kind='market',limit=None,cap='100',expiry=3,side='buy',fee='0',symbol='ABCUSDT'):
        spec=EntryOrder(side,kind,quantity,T,'1m',expiry,limit,cap if side=='buy' else None)
        return self.broker.submit(identifier,'a'*64,symbol,spec,fee,T,sell_reference='100')

    def test_shared_capacity_ioc_residual_and_idempotent_bar_replay(self):
        self.submit('b');self.submit('a')
        bars={'ABCUSDT':candle()};budgets={'ABCUSDT':budget(buy='3')}
        result=self.broker.process(bars,budgets)
        fills=[r for r in result['records'] if r['status']=='fill']
        self.assertEqual([r['order_id'] for r in fills],['a','b'])
        self.assertEqual([r['receipt']['quantity'] for r in fills],['2','1'])
        self.assertEqual(result['capacity_used'],{'ABCUSDT:buy':'3'})
        self.assertEqual(result['portfolio']['cash'],'700')
        self.assertEqual(result['portfolio']['equity'],'1015')
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertEqual(self.broker.pending,{})
        self.assertEqual(self.broker.process(bars,budgets),result)
        self.assertEqual(self.ledger.audit('p',T+D)['events'],3)
        with self.assertRaises(LedgerError):self.broker.process({'ABCUSDT':candle(close='106')},budgets)

    def test_intrabar_limit_timestamp_valuation_and_explicit_assumptions(self):
        self.submit('limit',kind='limit',limit='95',cap='95')
        result=self.broker.process({'ABCUSDT':candle(low='94')},{'ABCUSDT':budget()})
        fill=next(r for r in result['records'] if r['status']=='fill')
        self.assertEqual(fill['time'],T+D-1)
        self.assertEqual(fill['candidate']['available_at'],T+D)
        self.assertEqual(fill['candidate']['phase'],'intrabar_assumed')
        self.assertEqual(result['portfolio']['cash'],'810')
        self.assertEqual(result['portfolio']['equity'],'1020')
        self.ledger.audit('p',T+D)

    def test_resting_limit_expires_without_fabricated_touch_fill(self):
        self.submit('limit',kind='limit',limit='95',cap='95',expiry=2)
        first=self.broker.process({'ABCUSDT':candle(low='95')},{'ABCUSDT':budget()})
        self.assertEqual(first['portfolio']['reserved_quote'],'190')
        second=self.broker.process({'ABCUSDT':candle(T+D,low='95')},{'ABCUSDT':budget(asof=T+D-1)})
        self.assertEqual(second['portfolio']['cash'],'1000');self.assertEqual(second['portfolio']['reserved_quote'],'0')
        self.assertTrue(any(r['reason']=='Limit lifetime exhausted at completed bar end' for r in second['records']))
        self.assertEqual(self.broker.pending,{})

    def test_rejected_fill_does_not_consume_capacity_or_cash(self):
        self.ledger.create('half','1000',T-1,max_gross_pct='50')
        self.ledger.mark('half','ABCUSDT','100',T-1,T-1,'fixture')
        broker=EventBroker(self.ledger,'half','USDT','1m',FREE,{'ABCUSDT':F})
        for identifier,qty,fee in [('a','4','10'),('b','1','0')]:
            broker.submit(identifier,'a'*64,'ABCUSDT',EntryOrder('buy','market',qty,T,'1m',1,None,'100'),fee,T)
        result=broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget(buy='5')})
        self.assertEqual(result['capacity_used'],{'ABCUSDT:buy':'1'})
        self.assertEqual(result['portfolio']['cash'],'900')
        self.assertEqual([r['order_id'] for r in result['records'] if r['status']=='fill'],['b'])
        self.assertTrue(any('Independent accounting/risk gate' in r.get('reason','') for r in result['records']))
        self.ledger.audit('half',T+D)

    def test_exit_orders_precede_entries_at_same_open(self):
        self.ledger.submit('p','bootstrap','a'*64,'ABCUSDT','buy','1','100','0',F,T-1,quote_asset='USDT')
        self.ledger.fill('p','bootstrap-fill','bootstrap','1','100',T-1)
        self.submit('a-entry',quantity='1');self.submit('z-exit',quantity='1',side='sell')
        result=self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})
        self.assertEqual([r['order_id'] for r in result['records'] if r['status']=='fill'],['z-exit','a-entry'])
        self.assertEqual(result['capacity_used'],{'ABCUSDT:sell':'1','ABCUSDT:buy':'1'})

    def test_missing_capacity_is_unavailable_and_market_residual_is_cancelled(self):
        self.submit('unavailable')
        result=self.broker.process({'ABCUSDT':candle()},{})
        self.assertEqual(result['portfolio']['cash'],'1000');self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertFalse(any(r['status']=='fill' for r in result['records']))

    def test_missing_symbol_does_not_compress_pending_order_path(self):
        self.submit('missing',kind='limit',limit='95',cap='95')
        self.broker.process({'XYZUSDT':candle()},{'XYZUSDT':budget()})
        result=self.broker.process({'ABCUSDT':candle(T+D,low='94')},{'ABCUSDT':budget(asof=T+D-1)})
        self.assertEqual(result['portfolio']['positions'],[])
        self.assertTrue(any('Missing candle' in r.get('reason','') for r in result['records']))
        with self.assertRaises(LedgerError):self.broker.process({'ABCUSDT':candle(T+3*D)},{'ABCUSDT':budget(asof=T+3*D-1)})

    def test_unexpected_failure_aborts_run_without_replaying_committed_fills(self):
        self.submit('a',quantity='1');self.submit('b',quantity='1')
        actual=self.ledger.fill;calls=0
        def interrupted(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:raise RuntimeError('controlled worker/storage interruption')
            return actual(*args,**kwargs)
        with patch.object(self.ledger,'fill',side_effect=interrupted):
            with self.assertRaises(RuntimeError):self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})
        self.assertIsNotNone(self.broker.failed_reason)
        self.assertEqual(self.ledger.audit('p',T)['snapshot']['cash'],'900')
        with self.assertRaisesRegex(LedgerError,'fresh deterministic replay'):
            self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})
        with self.assertRaises(LedgerError):self.submit('new')

    def test_missing_held_price_path_blocks_new_exposure_and_flags_coverage(self):
        self.ledger.submit('p','bootstrap','a'*64,'ABCUSDT','buy','1','100','0',F,T-1,quote_asset='USDT')
        self.ledger.fill('p','bootstrap-fill','bootstrap','1','100',T-1)
        self.submit('new',quantity='1',symbol='XYZUSDT')
        result=self.broker.process({'XYZUSDT':candle()},{'XYZUSDT':budget()})
        self.assertEqual(result['status'],'incomplete')
        self.assertEqual(result['missing_required_symbols'],['ABCUSDT'])
        self.assertFalse(any(r['status']=='fill' for r in result['records']))
        self.assertEqual(result['portfolio']['cash'],'900')
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.ledger.audit('p',T+D)

    def test_missing_instrument_does_not_keep_capital_reserved_past_lifetime(self):
        self.submit('missing-limit',kind='limit',limit='95',cap='95',expiry=1)
        self.submit('missing-market',quantity='1')
        result=self.broker.process({'XYZUSDT':candle()},{'XYZUSDT':budget()})
        self.assertEqual(result['status'],'incomplete')
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertEqual(result['portfolio']['cash'],'1000')
        self.assertEqual(self.broker.pending,{})
        self.assertFalse(any(r['status']=='fill' for r in result['records']))

    def test_unexpected_submission_failure_marks_run_failed(self):
        with patch.object(self.ledger,'submit',side_effect=RuntimeError('controlled submission storage failure')):
            with self.assertRaises(RuntimeError):self.submit('failed')
        self.assertIsNotNone(self.broker.failed_reason)
        with self.assertRaises(LedgerError):self.submit('retry')
        self.assertEqual(self.ledger.snapshot('p',T)['reserved_quote'],'0')

    def test_outside_owner_completion_cannot_be_reported_as_cancelled(self):
        self.submit('outside',quantity='1');actual=self.ledger.cancel
        def externally_completed(portfolio,identifier,now):
            self.ledger.fill(portfolio,'outside-owner-fill',identifier,'1','100',now)
            return actual(portfolio,identifier,now)
        with patch.object(self.ledger,'cancel',side_effect=externally_completed):
            with self.assertRaisesRegex(LedgerError,'completed outside this broker'):
                self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget(buy='0')})
        self.assertIsNotNone(self.broker.failed_reason)
        self.assertEqual(self.ledger.audit('p',T)['snapshot']['cash'],'900')
        self.assertFalse(any(r['status']=='cancelled' for r in self.broker.records))


if __name__=='__main__':unittest.main()
