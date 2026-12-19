from pathlib import Path
from decimal import Decimal
import tempfile
import unittest
from unittest.mock import patch

from app.quant.event_broker import EventBroker
from app.quant.position_lifecycle import PositionLifecycle
from app.quant.position_sizing import size_position
from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError
from app.quant.strategy_rules import StrategyRisk,ExecutionSettings,RuleEvaluator
from app.quant.execution_model import EntryOrder
from test_quant_execution_model import T,D,F,FREE,candle,budget
from test_quant_position_lifecycle import definition


class StrategyBrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.ledger=SpotPortfolioLedger(Path(self.temp.name)/'ledger.sqlite3')
        self.ledger.create('p','10000',T-1)
        for symbol in ['ABCUSDT','XYZUSDT']:self.ledger.mark('p',symbol,'100',T-1,T-1,'synthetic bootstrap')
        self.model=definition(symbols=['ABCUSDT','XYZUSDT'],execution=ExecutionSettings(slippage_bps_per_side=0))
        self.life=PositionLifecycle(self.model,'a'*64,{'ABCUSDT':F,'XYZUSDT':F})
        self.broker=EventBroker(self.ledger,'p','USDT','1m',FREE,{'ABCUSDT':F,'XYZUSDT':F},self.life)

    def tearDown(self):self.temp.cleanup()

    def submit(self,identifier='entry',symbol='ABCUSDT',quantity='2',now=T,side='buy',allocations=None):
        return self.broker.submit(identifier,'a'*64,symbol,EntryOrder(side,'market',quantity,now,'1m',1,None,'110' if side=='buy' else None),
            '10',now,sell_reference='100',exit_allocations=allocations)

    def test_partial_fill_and_ioc_terminal_sync_immediately(self):
        self.submit()
        result=self.broker.process({'ABCUSDT':candle(high='103',low='99',close='101')},{'ABCUSDT':budget(buy='1')})
        self.assertEqual(self.life.positions['ABCUSDT']['quantity'],1)
        self.assertEqual(self.life.orders['entry']['status'],'cancelled')
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertEqual(result['lifecycle_reconciliation']['status'],'positions_reconciled')
        self.assertEqual(sum(self.life.entry_counts.values()),1)

    def test_daily_limit_is_checked_between_actual_financial_fills(self):
        self.model=definition(symbols=['ABCUSDT','XYZUSDT'],risk=StrategyRisk(max_daily_trades=1),execution=ExecutionSettings(slippage_bps_per_side=0))
        self.life=PositionLifecycle(self.model,'a'*64,{'ABCUSDT':F,'XYZUSDT':F})
        self.broker=EventBroker(self.ledger,'p','USDT','1m',FREE,{'ABCUSDT':F,'XYZUSDT':F},self.life)
        self.submit('a','ABCUSDT','1');self.submit('b','XYZUSDT','1')
        safe=candle(high='103',low='99',close='101')
        result=self.broker.process({'ABCUSDT':safe,'XYZUSDT':safe},{'ABCUSDT':budget(),'XYZUSDT':budget()})
        self.assertEqual([r['order_id'] for r in result['records'] if r['status']=='fill'],['a'])
        self.assertEqual(self.life.orders['b']['status'],'cancelled')
        self.assertEqual(result['capacity_used'],{'ABCUSDT:buy':'1'})
        self.assertEqual(result['portfolio']['cash'],'9899.9')

    def test_financial_admission_failure_releases_logical_intent(self):
        with self.assertRaises(LedgerError):self.submit(quantity='200')
        self.assertEqual(self.life.orders['entry']['status'],'rejected')
        self.assertEqual(self.broker.pending,{})
        self.assertEqual(self.life.ever_filled,set())
        self.assertIsNone(self.broker.failed_reason)

    def test_owned_exit_reconciles_closed_campaign_and_duplicate_group(self):
        self.submit();bar=candle(high='103',low='99',close='101')
        self.broker.process({'ABCUSDT':bar},{'ABCUSDT':budget()});self.life.complete_bar('ABCUSDT',bar)
        proposal=self.life.proposal('ABCUSDT',dict(decision_time=T+D,entry_passed=False,exit_passed=True))
        self.submit('exit',quantity='2',side='sell',now=T+D,allocations=proposal['allocations'])
        bars={'ABCUSDT':candle(T+D,opening='101',high='103',low='100',close='102')};budgets={'ABCUSDT':budget(asof=T+D-1)}
        result=self.broker.process(bars,budgets)
        self.assertEqual(self.life.closed[0]['realized_pnl'],'1.598')
        self.assertEqual(result['portfolio']['cash'],'10001.598')
        self.assertEqual(self.broker.process(bars,budgets),result)
        self.assertEqual(len(self.life.closed),1)

    def test_lifecycle_failure_after_financial_commit_fails_run_closed(self):
        self.submit(quantity='1')
        with patch.object(self.life,'fill',side_effect=RuntimeError('controlled lifecycle callback failure')):
            with self.assertRaises(RuntimeError):self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})
        self.assertIsNotNone(self.broker.failed_reason)
        self.assertEqual(self.ledger.audit('p',T)['snapshot']['cash'],'9899.9')
        with self.assertRaises(LedgerError):self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})

    def test_identity_fees_and_exit_ownership_cannot_be_silently_replaced(self):
        spec=EntryOrder('buy','market','1',T,'1m',1,None,'110')
        with self.assertRaises(LedgerError):self.broker.submit('wrong','b'*64,'ABCUSDT',spec,'10',T)
        with self.assertRaises(LedgerError):self.broker.submit('wrong','a'*64,'ABCUSDT',spec,'20',T)
        self.assertEqual(self.ledger.snapshot('p',T)['reserved_quote'],'0')

    def test_completed_rules_size_then_next_open_fill_uses_actual_entry(self):
        previous=candle(T-D,opening='100',high='102',low='99',close='101')
        self.life.complete_bar('ABCUSDT',previous)
        evaluator=RuleEvaluator({'1m':[dict(end_time=T,close=101)]})
        decision=evaluator.decision(self.model,T)
        self.assertEqual(self.life.proposal('ABCUSDT',decision)['action'],'enter')
        sized=size_position(self.model,'10000','10000','10000','110','107.8','101',F,FREE)
        self.assertEqual(sized['quantity'],'9.09')
        self.submit(quantity=sized['quantity'])
        result=self.broker.process({'ABCUSDT':candle(opening='105',high='106',low='104',close='105')},{'ABCUSDT':budget()})
        tranche=next(iter(self.life.positions['ABCUSDT']['tranches'].values()))
        self.assertEqual(tranche['entry_price'],105)
        self.assertEqual(tranche['stop'],self.life.filters['ABCUSDT']['tick_size']*10290)
        self.assertEqual(result['portfolio']['cash'],'9044.59555')
        self.life.reconcile(result['portfolio'])

    def test_same_bar_stop_first_has_independently_calculated_net_loss(self):
        self.submit()
        result=self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget()})
        # 10000 - 2*100*1.001 + 2*98*.999.
        self.assertEqual(result['portfolio']['cash'],'9995.604')
        self.assertEqual(self.life.closed[0]['realized_pnl'],'-4.396')
        self.assertEqual(result['capacity_used'],{'ABCUSDT:buy':'2','ABCUSDT:sell':'2'})
        self.assertFalse(self.life.positions)
        self.ledger.audit('p',T+D)

    def test_gap_stop_uses_actual_open(self):
        self.submit()
        self.broker.process({'ABCUSDT':candle(high='103',low='99',close='101')},{'ABCUSDT':budget()})
        result=self.broker.process({'ABCUSDT':candle(T+D,opening='90',high='92',low='88',close='91')},
            {'ABCUSDT':budget(asof=T+D-1)})
        self.assertEqual(result['portfolio']['cash'],'9979.62')
        self.assertEqual(self.life.closed[0]['realized_pnl'],'-20.38')

    def test_partial_stop_latches_and_retries_at_next_open(self):
        self.submit()
        first=self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget(sell='0.5')})
        self.assertEqual(first['portfolio']['cash'],'9848.751')
        self.assertEqual(self.life.positions['ABCUSDT']['quantity'],Decimal('1.5'))
        result=self.broker.process({'ABCUSDT':candle(T+D,opening='106',high='108',low='105',close='107')},
            {'ABCUSDT':budget(asof=T+D-1)})
        self.assertEqual(result['portfolio']['cash'],'10007.592')
        self.assertEqual(self.life.closed[0]['realized_pnl'],'7.592')
        self.assertFalse(self.life.positions)

    def test_no_capacity_does_not_fabricate_protective_fill(self):
        self.submit()
        result=self.broker.process({'ABCUSDT':candle()},{'ABCUSDT':budget(sell='0')})
        self.assertEqual(result['portfolio']['cash'],'9799.8')
        self.assertEqual(self.life.positions['ABCUSDT']['quantity'],2)
        self.assertTrue(any(r['status']=='protection_unfilled' for r in result['records']))
        self.assertTrue(all(t['exit_latched'] for t in self.life.positions['ABCUSDT']['tranches'].values()))

    def test_intrabar_entry_cannot_receive_earlier_target(self):
        spec=EntryOrder('buy','limit','1',T,'1m',3,'95','95')
        self.broker.submit('limit','a'*64,'ABCUSDT',spec,'10',T)
        result=self.broker.process({'ABCUSDT':candle(high='110',low='94',close='100')},{'ABCUSDT':budget()})
        self.assertEqual(result['portfolio']['cash'],'9904.905')
        self.assertEqual(self.life.positions['ABCUSDT']['quantity'],1)
        self.assertFalse(self.life.closed)

    def test_intrabar_entry_can_stop_out_after_its_limit(self):
        spec=EntryOrder('buy','limit','1',T,'1m',3,'95','95')
        self.broker.submit('limit','a'*64,'ABCUSDT',spec,'10',T)
        result=self.broker.process({'ABCUSDT':candle(high='110',low='92',close='100')},{'ABCUSDT':budget()})
        self.assertEqual(result['portfolio']['cash'],'9997.9119')
        self.assertEqual(self.life.closed[0]['realized_pnl'],'-2.0881')

    def test_closed_campaign_cancels_initial_limit_remainder(self):
        spec=EntryOrder('buy','limit','3',T,'1m',5,'95','95')
        self.broker.submit('limit','a'*64,'ABCUSDT',spec,'10',T)
        self.broker.process({'ABCUSDT':candle(opening='94',high='96',low='93',close='94')},
            {'ABCUSDT':budget(buy='1')})
        result=self.broker.process({'ABCUSDT':candle(T+D,opening='94',high='96',low='91',close='94')},
            {'ABCUSDT':budget(buy='1',asof=T+D-1)})
        self.assertFalse(self.life.positions)
        self.assertEqual(self.life.orders['limit']['status'],'cancelled')
        self.assertFalse(self.broker.pending)
        self.assertEqual(result['portfolio']['reserved_quote'],'0')
        self.assertEqual(sum(self.life.entry_counts.values()),1)
