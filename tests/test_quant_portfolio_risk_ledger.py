"""Atomic ledger enforcement of the optional portfolio risk budget (M20.04)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
import sqlite3
from contextlib import closing
import tempfile
import unittest

from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError

T=1704067200000;H=3600000
FILTERS=dict(tick_size='0.01',step_size='0.01',min_quantity='0.01',min_notional='1')
S1='a'*64;S2='b'*64
POLICY=dict(max_portfolio_exposure_pct='90',max_symbol_exposure_pct='40',max_strategy_exposure_pct='60',
    max_cluster_exposure_pct='50',turnover_window_ms=24*H,max_turnover_pct='200',
    correlation=dict(window=10,min_observations=5,threshold='0.7',max_age_ms=2*H,interval_ms=H))


def history(closes,end):return [(end-(len(closes)-1-i)*H,str(c)) for i,c in enumerate(closes)]


class RiskLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'ledger.sqlite3'
        self.ledger=SpotPortfolioLedger(self.path);self.ledger.create('p','1000',T,risk_policy=POLICY)
        for symbol in ('AAAUSDT','BBBUSDT','CCCUSDT'):self.ledger.mark('p',symbol,'10',T,T,'fixture')

    def tearDown(self):self.temp.cleanup()

    def buy(self,oid,quantity,symbol='AAAUSDT',strategy=S1,price='10',now=T+1):
        return self.ledger.submit('p',oid,strategy,symbol,'buy',quantity,price,'0',FILTERS,now,quote_asset='USDT')

    def sell(self,oid,quantity,symbol='AAAUSDT',strategy=S1,now=T+1):
        return self.ledger.submit('p',oid,strategy,symbol,'sell',quantity,'10','0',FILTERS,now,quote_asset='USDT')

    def correlate(self,b_closes,now=T):
        a=[10,10.2,10.1,10.4,10.3,10.6,10.5]
        self.ledger.publish_correlation('p',{'AAAUSDT':history(a,now),'BBBUSDT':history(b_closes,now)},now,now)

    def test_policy_is_immutable_and_idempotently_compared(self):
        self.ledger.create('p','1000',T,risk_policy=POLICY)
        with self.assertRaises(LedgerError):self.ledger.create('p','1000',T,risk_policy={**POLICY,'max_turnover_pct':'500'})
        with self.assertRaises(LedgerError):self.ledger.create('p','1000',T)
        with closing(sqlite3.connect(self.path)) as db,self.assertRaises(sqlite3.DatabaseError):db.execute("UPDATE sim_risk_policies SET policy='{}'")

    def test_symbol_budget_blocks_at_submission(self):
        self.buy('ok','40')
        with self.assertRaises(LedgerError) as caught:self.buy('too-much','1')
        self.assertIn('symbol',str(caught.exception))

    def test_second_symbol_requires_correlation_evidence(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        with self.assertRaises(LedgerError) as caught:self.buy('b','10',symbol='BBBUSDT',now=T+3)
        self.assertIn('correlation_evidence',str(caught.exception))

    def test_correlated_cluster_is_capped_and_uncorrelated_is_not(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        self.correlate([20,20.4,20.2,20.8,20.6,21.2,21],now=T+2)  # same returns -> rho=1
        with self.assertRaises(LedgerError) as caught:self.buy('b','25',symbol='BBBUSDT',now=T+3)
        self.assertIn('cluster',str(caught.exception))
        self.buy('b-small','15',symbol='BBBUSDT',now=T+3)

    def test_uncorrelated_pair_uses_singleton_clusters(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        self.correlate([20,19.6,20.3,19.9,20.5,19.8,20.6],now=T+2)
        self.buy('b','35',symbol='BBBUSDT',strategy=S2,now=T+3)

    def test_stale_evidence_is_not_used(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        self.correlate([20,19.6,20.3,19.9,20.5,19.8,20.6],now=T+2)
        for symbol in ('AAAUSDT','BBBUSDT'):self.ledger.mark('p',symbol,'10',T+3*H,T+3*H,'fixture')
        with self.assertRaises(LedgerError):self.buy('b','10',symbol='BBBUSDT',now=T+3*H)

    def test_conflicting_or_backdated_correlation_is_rejected(self):
        self.correlate([20,20.4,20.2,20.8,20.6,21.2,21],now=T+5)
        self.correlate([20,20.4,20.2,20.8,20.6,21.2,21],now=T+5)  # idempotent
        with self.assertRaises(LedgerError):self.correlate([20,19.6,20.3,19.9,20.5,19.8,20.6],now=T+5)
        with self.assertRaises(LedgerError):self.correlate([20,20.4,20.2,20.8,20.6,21.2,21],now=T+4)

    def test_strategy_cannot_sell_other_strategys_units_and_sells_bypass_budgets(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        with self.assertRaises(LedgerError):self.sell('steal','5',strategy=S2,now=T+3)
        # Price collapse puts the book in breach; a reducing sell must still pass.
        self.ledger.mark('p','AAAUSDT','1',T+4,T+4,'fixture')
        self.sell('exit','30',now=T+5);self.ledger.fill('p','fx','exit','30','1',T+6)
        self.assertEqual(self.ledger.audit('p',T+7)['status'],'verified')

    def test_turnover_counts_exits_and_blocks_later_buys(self):
        for i in range(2):
            self.buy(f'b{i}','40',now=T+10*i+1);self.ledger.fill('p',f'fb{i}',f'b{i}','40','10',T+10*i+2)
            self.sell(f's{i}','40',now=T+10*i+3);self.ledger.fill('p',f'fs{i}',f's{i}','40','10',T+10*i+4)
        # 4 executions x 400 = 1600; +400 pending = 200% (allowed at the limit), +500 breaches.
        self.assertIsNotNone(self.buy('edge','40',now=T+100));self.ledger.cancel('p','edge',T+101)
        with self.assertRaises(LedgerError) as caught:self.buy('late','50',now=T+102)
        self.assertIn('turnover',str(caught.exception))

    def test_breaching_fill_rolls_back_atomically(self):
        self.buy('a','39');self.buy('a2','1')  # 400 = exactly 40% symbol budget at submission
        self.ledger.fill('p','fa','a','39','10',T+2)
        self.ledger.mark('p','AAAUSDT','11',T+3,T+3,'fixture')  # drift: 429 held + 10 pending over 1039 equity
        before=self.ledger.snapshot('p',T+4)
        with self.assertRaises(LedgerError) as caught:self.ledger.fill('p','fa2','a2','1','10',T+4)
        self.assertIn('symbol',str(caught.exception))
        after=self.ledger.snapshot('p',T+4)
        self.assertEqual((before['cash'],before['positions']),(after['cash'],after['positions']))
        self.assertEqual(self.ledger.order('p','a2')['remaining'],'1')
        self.assertEqual(self.ledger.audit('p',T+5)['status'],'verified')

    def test_concurrent_submissions_from_separate_ledger_instances_cannot_overcommit(self):
        barrier=Barrier(6)
        def attempt(i):
            ledger=SpotPortfolioLedger(self.path);barrier.wait()
            try:ledger.submit('p',f'c{i}',S1,'AAAUSDT','buy','15','10','0',FILTERS,T+1,quote_asset='USDT');return True
            except LedgerError:return False
        with ThreadPoolExecutor(6) as pool:results=list(pool.map(attempt,range(6)))
        self.assertEqual(sum(results),2)  # 2 x 150 = 300 <= 40% symbol budget; a third would breach

    def test_risk_report_and_legacy_portfolio_unchanged(self):
        self.buy('a','30');self.ledger.fill('p','fa','a','30','10',T+2)
        report=self.ledger.risk_report('p',T+3)
        self.assertTrue(report['enabled']);self.assertEqual(report['metrics']['symbol_pct'],'30')
        self.ledger.create('legacy','1000',T)
        self.assertEqual(self.ledger.risk_report('legacy',T),dict(enabled=False))


if __name__=='__main__':unittest.main()
