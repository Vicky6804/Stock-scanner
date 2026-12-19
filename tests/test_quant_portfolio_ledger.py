from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError,amount,floor_step

T=1704067200000
FILTERS=dict(tick_size='0.01',step_size='0.01',min_quantity='0.01',min_notional='1')
HASH='a'*64


class PortfolioLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'ledger.sqlite3'
        self.ledger=SpotPortfolioLedger(self.path);self.ledger.create('p','1000',T)
        self.ledger.mark('p','ABCUSDT','100',T,T,'deterministic test fixture')

    def tearDown(self):self.temp.cleanup()

    def order(self,identifier='buy',side='buy',quantity='2',price='110',fee='10',now=T+1,symbol='ABCUSDT',strategy=HASH,limit=None):
        return self.ledger.submit('p',identifier,strategy,symbol,side,quantity,price,fee,FILTERS,now,limit,quote_asset='USDT')

    def state(self,now=T+100):return self.ledger.snapshot('p',now)

    def acquire(self,quantity='3',fee='0'):
        self.order(quantity=quantity,price='100',fee=fee)
        return self.ledger.fill('p','initial-buy','buy',quantity,'100',T+2)

    def test_independent_cash_fees_partial_cost_and_round_trip(self):
        self.order()
        self.assertEqual(self.state()['reserved_quote'],'220.22')
        self.assertEqual(self.state()['available_cash'],'779.78')
        first=self.ledger.fill('p','f1','buy','1','100',T+2)
        self.assertEqual(first['fee_quote'],'0.1')
        self.assertEqual(first['cash_after'],'899.9')
        self.assertEqual(self.state()['reserved_quote'],'110.11')
        self.assertEqual(self.state()['available_cash'],'789.79')
        self.ledger.fill('p','f2','buy','1','105',T+3)
        self.assertEqual(self.state()['positions'][0]['cost'],'205.205')
        self.assertEqual(self.state()['cash'],'794.795')
        self.ledger.mark('p','ABCUSDT','120',T+4,T+4,'deterministic test fixture')
        self.assertEqual(self.state()['equity'],'1034.795')
        self.assertEqual(self.state()['unrealized_pnl'],'34.795')
        self.order('sell1','sell','1','120',now=T+5)
        sold=self.ledger.fill('p','s1','sell1','1','120',T+6)
        self.assertEqual(sold['realized_pnl'],'17.2775')
        self.assertEqual(sold['position_cost_after'],'102.6025')
        self.order('sell2','sell','1','90',now=T+7)
        self.ledger.fill('p','s2','sell2','1','90',T+8)
        state=self.state()
        self.assertEqual(state['cash'],'1004.585') # Gross price profit 5 less total fees .415.
        self.assertEqual(state['realized_pnl'],'4.585')
        self.assertEqual(state['fees_quote'],'0.415')
        self.assertEqual(state['positions'],[])
        self.assertEqual(self.ledger.audit('p',T+100)['events'],5)

    def test_repeating_partial_cost_allocations_leave_no_orphan_cost(self):
        self.order(quantity='3',price='101',fee='10')
        self.ledger.fill('p','entry-one','buy','1','100',T+2)
        self.ledger.fill('p','entry-two','buy','2','101',T+2)
        for i in range(3):
            self.order('s'+str(i),'sell','1','102',fee='10',now=T+3+i*2)
            self.ledger.fill('p','close'+str(i),'s'+str(i),'1','102',T+4+i*2)
        self.assertEqual(self.state()['cash'],'1003.392')
        self.assertLess(abs(Decimal(self.state()['realized_pnl'])-Decimal('3.392')),Decimal('1e-24'))
        self.assertEqual(self.state()['positions'],[])
        self.ledger.audit('p',T+100)

    def test_concurrent_strategies_cannot_reserve_the_same_capital(self):
        self.ledger.mark('p','XYZUSDT','100',T,T,'deterministic test fixture')
        barrier=Barrier(2)
        def submit(i):
            barrier.wait(timeout=5)
            try:self.order('concurrent'+str(i),quantity='6',price='100',fee='0',symbol=['ABCUSDT','XYZUSDT'][i],strategy=['a'*64,'b'*64][i]);return 'accepted'
            except LedgerError:return 'rejected'
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(submit,[0,1]))
        self.assertEqual(sorted(results),['accepted','rejected'])
        self.assertEqual(self.state()['available_cash'],'400')
        self.assertEqual(self.state()['reserved_quote'],'600')
        self.ledger.audit('p',T+100)

    def test_concurrent_sell_orders_cannot_reserve_the_same_base(self):
        self.acquire('5');barrier=Barrier(2)
        def submit(i):
            barrier.wait(timeout=5)
            try:self.order('sell'+str(i),'sell','4','100','0',T+3);return True
            except LedgerError:return False
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(submit,[0,1]))
        self.assertEqual(sum(results),1)
        self.assertEqual(self.state()['positions'][0]['reserved_quantity'],'4')

    def test_duplicate_fills_are_durable_and_execute_once_even_concurrently(self):
        self.order();barrier=Barrier(2)
        def fill(_):
            barrier.wait(timeout=5)
            return self.ledger.fill('p','same-fill','buy','1','100',T+2)
        with ThreadPoolExecutor(max_workers=2) as pool:receipts=list(pool.map(fill,[0,1]))
        self.assertEqual(receipts[0],receipts[1])
        self.assertEqual(self.state()['cash'],'899.9')
        reopened=SpotPortfolioLedger(self.path)
        self.assertEqual(reopened.fill('p','same-fill','buy','1','100',T+2),receipts[0])
        with self.assertRaises(LedgerError):reopened.fill('p','same-fill','buy','1','101',T+2)
        self.ledger.audit('p',T+100)

    def test_order_idempotency_retries_do_not_allocate_more_cash(self):
        self.order();self.order(now=T+10)
        self.assertEqual(self.state()['reserved_quote'],'220.22')
        with self.assertRaises(LedgerError):self.order(quantity='3',now=T+11)
        self.assertEqual(self.state()['open_orders'],1)

    def test_partial_fill_cancel_releases_only_remainder(self):
        self.order();self.ledger.fill('p','partial','buy','1','100',T+2)
        self.ledger.cancel('p','buy',T+3);self.ledger.cancel('p','buy',T+4)
        self.assertEqual(self.state()['reserved_quote'],'0')
        self.assertEqual(self.state()['cash'],'899.9')
        self.assertEqual(self.state()['positions'][0]['quantity'],'1')
        with self.assertRaises(LedgerError):self.ledger.fill('p','late','buy','1','100',T+5)
        self.ledger.audit('p',T+100)

    def test_failed_journal_write_rolls_back_all_balances_and_order_state(self):
        self.order()
        with patch.object(self.ledger,'_post',side_effect=RuntimeError('controlled storage failure')):
            with self.assertRaises(RuntimeError):self.ledger.fill('p','crash','buy','1','100',T+2)
        state=self.state();self.assertEqual(state['cash'],'1000');self.assertEqual(state['reserved_quote'],'220.22')
        self.assertEqual(state['positions'],[])
        self.assertEqual(self.ledger.audit('p',T+100)['events'],1)
        self.ledger.fill('p','crash','buy','1','100',T+2)

    def test_fill_cap_limit_quantity_and_precision_rejections_are_atomic(self):
        self.order(limit='105')
        for qty,price in [('3','100'),('1','111'),('1','106'),('0.001','100'),('1','100.001')]:
            with self.assertRaises(LedgerError):self.ledger.fill('p','invalid','buy',qty,price,T+2)
            self.assertEqual(self.state()['cash'],'1000')
        self.ledger.fill('p','valid','buy','1','105',T+2)
        with self.assertRaises(LedgerError):self.order('short','sell','2','100',now=T+3)

    def test_sell_limits_and_cancelled_base_reservations(self):
        self.acquire('3');self.order('sell','sell','3','100','0',T+3,limit='101')
        with self.assertRaises(LedgerError):self.ledger.fill('p','bad-limit','sell','1','100',T+4)
        self.ledger.cancel('p','sell',T+4)
        self.assertEqual(self.state()['positions'][0]['reserved_quantity'],'0')
        self.order('replacement','sell','3','100','0',T+5)
        self.ledger.fill('p','market-exit','replacement','3','90',T+6)
        self.assertEqual(self.state()['realized_pnl'],'-30')

    def test_missing_future_stale_and_conflicting_marks(self):
        with self.assertRaises(LedgerError):self.order(symbol='UNKNOWN')
        with self.assertRaises(LedgerError):self.ledger.mark('p','ABCUSDT','101',T+5,T+4,'fixture')
        with self.assertRaises(LedgerError):self.ledger.mark('p','ABCUSDT','101',T,T+1,'deterministic test fixture')
        self.order()
        with self.assertRaises(LedgerError):self.ledger.fill('p','stale','buy','1','100',T+300001)
        self.assertEqual(self.state(T+300001)['cash'],'1000')

    def test_protective_sales_remain_possible_when_marks_are_stale(self):
        self.acquire();self.order('exit','sell','3','100','0',T+400000)
        self.ledger.fill('p','exit-fill','exit','3','90',T+400001)
        self.assertEqual(self.state(T+400002)['cash'],'970')
        self.ledger.audit('p',T+400002)

    def test_position_limit_counts_pending_entries(self):
        self.ledger.create('one','1000',T,max_positions=1)
        for symbol in ['ABCUSDT','XYZUSDT']:self.ledger.mark('one',symbol,'100',T,T,'fixture')
        self.ledger.submit('one','first',HASH,'ABCUSDT','buy','1','100','0',FILTERS,T+1,quote_asset='USDT')
        with self.assertRaises(LedgerError):self.ledger.submit('one','second',HASH,'XYZUSDT','buy','1','100','0',FILTERS,T+2,quote_asset='USDT')

    def test_gross_exposure_is_rechecked_after_fill_fees(self):
        self.ledger.create('half','1000',T,max_gross_pct='50')
        self.ledger.mark('half','ABCUSDT','100',T,T,'fixture')
        self.ledger.submit('half','order',HASH,'ABCUSDT','buy','5','100','10',FILTERS,T+1,quote_asset='USDT')
        with self.assertRaises(LedgerError):self.ledger.fill('half','fee-over-cap','order','5','100',T+2)
        self.assertEqual(self.ledger.snapshot('half',T+2)['cash'],'1000')

    def test_audit_detects_corruption_and_snapshot_rejects_time_travel(self):
        self.acquire()
        with self.assertRaises(LedgerError):self.ledger.snapshot('p',T)
        with self.ledger.connection(True) as db:db.execute("UPDATE sim_portfolios SET cash='699' WHERE id='p'")
        with self.assertRaises(LedgerError):self.ledger.audit('p',T+100)

    def test_decimal_boundaries_and_filters(self):
        self.assertEqual(floor_step('1.239','0.01'),Decimal('1.23'))
        for value in [1.0,True,'NaN','Infinity','-1','1e-19','1e19']:
            with self.assertRaises(LedgerError):amount(value)
        for qty,price,fee in [('0.001','100','0'),('1','100.001','0'),('1','100','201')]:
            with self.assertRaises(LedgerError):self.order(quantity=qty,price=price,fee=fee)
        with self.assertRaises(LedgerError):self.ledger.submit('p','missing-filters',HASH,'ABCUSDT','buy','1','100','0',{},T+1,quote_asset='USDT')

    def test_quote_assets_are_explicit_and_cannot_be_mixed(self):
        with self.assertRaises(LedgerError):self.ledger.submit('p','no-quote',HASH,'ABCUSDT','buy','1','100','0',FILTERS,T+1)
        with self.assertRaises(LedgerError):self.ledger.submit('p','wrong-quote',HASH,'ABCBTC','buy','1','100','0',FILTERS,T+1,quote_asset='BTC')
        with self.assertRaises(LedgerError):self.ledger.mark('p','ABCBTC','100',T,T,'fixture')
        with self.assertRaises(LedgerError):self.ledger.create('p','1000',T,quote_asset='BTC')
        self.assertEqual(self.state()['quote_asset'],'USDT')

    def test_cancel_fill_race_has_a_single_consistent_outcome(self):
        self.order(quantity='2',price='100',fee='0');barrier=Barrier(2)
        def cancel():barrier.wait(timeout=5);self.ledger.cancel('p','buy',T+2);return 'cancelled'
        def fill():
            barrier.wait(timeout=5)
            try:self.ledger.fill('p','racing-fill','buy','1','100',T+2);return 'filled'
            except LedgerError:return 'rejected'
        with ThreadPoolExecutor(max_workers=2) as pool:
            one=pool.submit(cancel);two=pool.submit(fill);one.result();outcome=two.result()
        state=self.state();self.assertEqual(state['reserved_quote'],'0')
        self.assertEqual(state['cash'],'900' if outcome=='filled' else '1000')
        self.assertEqual(len(state['positions']),1 if outcome=='filled' else 0)
        self.ledger.audit('p',T+100)

    def test_fill_and_journal_evidence_cannot_be_updated_or_deleted(self):
        self.acquire()
        import sqlite3
        with self.ledger.connection(True) as db:
            for sql in ['UPDATE sim_fills SET result=\'{}\'','DELETE FROM sim_fills','UPDATE sim_journal SET amount=\'0\'','DELETE FROM sim_journal']:
                with self.assertRaises(sqlite3.IntegrityError):db.execute(sql)

    def test_close_and_next_open_marks_have_distinct_asof_times_at_one_boundary(self):
        boundary=T+60000
        self.ledger.mark('p','ABCUSDT','100',boundary-1,boundary,'completed candle close, exclusive end minus 1ms')
        self.ledger.mark('p','ABCUSDT','102',boundary,boundary,'next candle open')
        self.order('opening-buy',quantity='1',price='102',fee='0',now=boundary)
        self.ledger.fill('p','opening-fill','opening-buy','1','102',boundary)
        state=self.state(boundary)
        self.assertEqual(state['positions'][0]['mark_asof'],boundary)
        self.assertEqual(state['equity'],'1000')

    def test_audit_reconstructs_base_quantity_from_immutable_fills(self):
        self.acquire()
        with self.ledger.connection(True) as db:
            db.execute("UPDATE sim_positions SET quantity='4' WHERE portfolio='p' AND symbol='ABCUSDT'")
        # Marked equity/unrealized identities alone would cancel the wrong quantity.
        with self.assertRaisesRegex(LedgerError,'quantity does not reconcile'):
            self.ledger.audit('p',T+100)


if __name__=='__main__':unittest.main()
