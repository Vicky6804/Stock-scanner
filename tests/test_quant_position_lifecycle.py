from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from app.quant.position_lifecycle import PositionLifecycle
from app.quant.position_sizing import size_position
from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError
from app.quant.execution_model import TradingCosts
from app.quant.strategy_rules import StrategyDefinition,Predicate,PositionSizing,StrategyRisk,ExecutionSettings
from test_quant_execution_model import T,D,F,FREE,candle


def definition(**changes):
    body=dict(name='Lifecycle verification',hypothesis='Deterministic verification, not a trading edge.',
        symbols=['ABCUSDT'],timeframe='1m',entry=Predicate(timeframe='1m',field='close',value=0),
        assumptions=['Synthetic lifecycle verification.'],failure_scenarios=['No profitability claim.'])
    body.update(changes);return StrategyDefinition(**body)


class PositionLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.ledger=SpotPortfolioLedger(Path(self.temp.name)/'ledger.sqlite3')
        self.ledger.create('p','10000',T-1);self.ledger.mark('p','ABCUSDT','100',T-1,T-1,'synthetic close')
        self.definition=definition();self.book=PositionLifecycle(self.definition,'a'*64,{'ABCUSDT':F})

    def tearDown(self):self.temp.cleanup()

    def entry_order(self,identifier='entry',quantity='2',now=T):
        self.book.register_entry(identifier,'ABCUSDT',quantity,now)
        self.ledger.submit('p',identifier,'a'*64,'ABCUSDT','buy',quantity,'110','10',F,now,quote_asset='USDT')

    def entry_fill(self,identifier='entry',quantity='2',price='100',opened=T,phase='open',fill_id='entry-fill'):
        now=opened if phase=='open' else opened+D-1
        self.assertTrue(self.book.entry_fill_permission(identifier,now)[0])
        receipt=self.ledger.fill('p',fill_id,identifier,quantity,price,now)
        self.book.fill(receipt,opened,phase);return receipt

    def exit_order(self,identifier,allocations,now,reason='rule_exit'):
        self.book.register_exit(identifier,'ABCUSDT',allocations,now,reason)
        quantity=sum((Decimal(v) for v in allocations.values()),Decimal(0))
        self.ledger.submit('p',identifier,'a'*64,'ABCUSDT','sell',quantity,'100','10',F,now,quote_asset='USDT')

    def exit_fill(self,identifier,quantity,price,opened,phase='open',fill_id='exit-fill'):
        now=opened if phase=='open' else opened+D-1
        receipt=self.ledger.fill('p',fill_id,identifier,quantity,price,now)
        self.book.fill(receipt,opened,phase);return receipt

    def proposal(self,time,entry=True,exit=False):
        return self.book.proposal('ABCUSDT',dict(decision_time=time,entry_passed=entry,exit_passed=exit))

    def test_actual_fill_brackets_campaign_pnl_and_idempotence(self):
        self.entry_order();receipt=self.entry_fill()
        self.book.fill(receipt,T,'open')
        position=self.book.positions['ABCUSDT'];tranche=position['tranches']['entry-fill']
        self.assertEqual((tranche['stop'],tranche['target']),(Decimal('98'),Decimal('104')))
        self.assertEqual(position['quantity'],2)
        trigger=self.book.bracket_candidates('ABCUSDT',candle(low='97',high='106'),FREE)[0]
        self.assertEqual(trigger['reason'],'stop_first')
        self.exit_order('stop',{'entry-fill':'2'},T+D-1,'stop')
        self.exit_fill('stop','2','98',T,'intrabar_assumed')
        self.assertEqual(self.book.closed[0]['realized_pnl'],'-4.396')
        self.assertEqual(self.book.closed[0]['fees_quote'],'0.396')
        self.assertEqual(self.book.positions,{})
        self.assertEqual(self.ledger.audit('p',T+D)['snapshot']['cash'],'9995.604')
        self.assertEqual(self.book.reconcile(self.ledger.snapshot('p',T+D))['status'],'positions_reconciled')

    def test_partial_entry_continuation_is_not_an_extra_pyramid_or_daily_trade(self):
        self.entry_order(quantity='3');self.entry_fill(quantity='1')
        self.book.complete_bar('ABCUSDT',candle())
        self.entry_fill(quantity='1',opened=T+D,fill_id='second-partial')
        self.assertEqual(self.book.positions['ABCUSDT']['additions'],0)
        self.assertEqual(sum(self.book.entry_counts.values()),1)
        self.assertEqual(len(self.book.positions['ABCUSDT']['tranches']),2)

    def test_partial_exit_latches_remainder_after_ioc_cancellation(self):
        self.entry_order();self.entry_fill()
        self.exit_order('stop',{'entry-fill':'2'},T+D-1,'stop')
        with self.assertRaises(LedgerError):self.book.register_exit('double','ABCUSDT',{'entry-fill':'1'},T+D-1,'stop')
        self.exit_fill('stop','1','98',T,'intrabar_assumed')
        self.ledger.cancel('p','stop',T+D-1);self.book.terminal('stop','cancelled',T+D-1)
        self.book.complete_bar('ABCUSDT',candle())
        result=self.proposal(T+D)
        self.assertEqual(result['action'],'exit');self.assertEqual(result['reason'],'latched_exit')
        self.assertEqual(result['allocations'],{'entry-fill':'1'})
        self.assertEqual(self.book.positions['ABCUSDT']['quantity'],1)

    def test_maximum_holding_exit_overrides_new_entry_truth(self):
        self.book=PositionLifecycle(definition(risk=StrategyRisk(max_holding_bars=1)),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill();self.book.complete_bar('ABCUSDT',candle())
        result=self.proposal(T+D)
        self.assertEqual((result['action'],result['reason']),('exit','time_exit'))

    def test_cooldown_counts_complete_bars_after_open_exit(self):
        self.book=PositionLifecycle(definition(cooldown_bars=2),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill();self.book.complete_bar('ABCUSDT',candle())
        self.exit_order('exit',{'entry-fill':'2'},T+D)
        self.exit_fill('exit','2','101',T+D)
        self.book.complete_bar('ABCUSDT',candle(T+D))
        self.assertEqual(self.proposal(T+2*D)['action'],'wait')
        self.book.complete_bar('ABCUSDT',candle(T+2*D))
        self.assertEqual(self.proposal(T+3*D)['action'],'enter')

    def test_reentry_disabled_and_old_entry_remainder_cannot_reopen_campaign(self):
        self.book=PositionLifecycle(definition(allow_reentry=False,cooldown_bars=0),'a'*64,{'ABCUSDT':F})
        self.entry_order(quantity='3');self.entry_fill(quantity='2')
        self.exit_order('exit',{'entry-fill':'2'},T+D-1)
        self.exit_fill('exit','2','101',T,'intrabar_assumed')
        self.book.complete_bar('ABCUSDT',candle())
        self.assertFalse(self.book.entry_fill_permission('entry',T+D)[0])
        self.ledger.cancel('p','entry',T+D);self.book.terminal('entry','cancelled',T+D)
        self.assertIn('Re-entry disabled',self.proposal(T+D)['reason'])

    def test_pyramiding_first_fill_counts_once_and_limit_is_enforced_before_fill(self):
        self.book=PositionLifecycle(definition(pyramiding_additions=1),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill();self.book.complete_bar('ABCUSDT',candle())
        self.assertEqual(self.proposal(T+D)['action'],'add')
        self.entry_order('add','2',T+D);self.entry_fill('add','1',opened=T+D,fill_id='addition-one')
        self.book.complete_bar('ABCUSDT',candle(T+D))
        self.entry_fill('add','1',opened=T+2*D,fill_id='addition-two')
        self.book.complete_bar('ABCUSDT',candle(T+2*D))
        self.assertEqual(self.book.positions['ABCUSDT']['additions'],1)
        self.assertIn('Pyramiding',self.proposal(T+3*D)['reason'])

    def test_daily_entry_order_limit_preserves_partial_continuation(self):
        self.book=PositionLifecycle(definition(pyramiding_additions=2,risk=StrategyRisk(max_daily_trades=1)),'a'*64,{'ABCUSDT':F})
        self.entry_order(quantity='3');self.entry_fill(quantity='1')
        self.assertTrue(self.book.entry_fill_permission('entry',T+1)[0])
        self.ledger.cancel('p','entry',T+1);self.book.terminal('entry','cancelled',T+1)
        self.book.register_entry('new','ABCUSDT','1',T+D)
        self.assertFalse(self.book.entry_fill_permission('new',T+D)[0])
        self.assertTrue(self.book.entry_fill_permission('new',T+86400000)[0])

    def test_intrabar_entry_does_not_use_pre_entry_high_for_target_or_trailing(self):
        self.book=PositionLifecycle(definition(risk=StrategyRisk(trailing_stop_pct=1)),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill(price='100',phase='intrabar_assumed')
        bar=candle(high='120',low='99',close='101')
        self.assertEqual(self.book.bracket_candidates('ABCUSDT',bar,FREE),[])
        self.book.complete_bar('ABCUSDT',bar)
        self.assertEqual(self.book.positions['ABCUSDT']['tranches']['entry-fill']['stop'],98)
        with self.assertRaises(LedgerError):self.book.bracket_candidates('ABCUSDT',bar,FREE)

    def test_duplicate_bars_and_revised_receipts_do_not_mutate_history(self):
        self.entry_order();receipt=self.entry_fill();bar=candle(high='101',low='99',close='100')
        self.book.complete_bar('ABCUSDT',bar);self.book.complete_bar('ABCUSDT',bar)
        self.assertEqual(self.book.positions['ABCUSDT']['holding_bars'],1)
        with self.assertRaises(LedgerError):self.book.fill(dict(receipt,price='101'),T,'open')
        with self.assertRaises(LedgerError):self.book.complete_bar('ABCUSDT',candle(close='106'))
        with self.assertRaises(LedgerError):self.book.complete_bar('ABCUSDT',candle(T+2*D))

    def test_trailing_updates_after_existing_bar_brackets_and_next_bar_uses_new_stop(self):
        self.book=PositionLifecycle(definition(risk=StrategyRisk(trailing_stop_pct=5,take_profit_pct=None)),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill();bar=candle(high='110',low='99',close='108')
        self.assertEqual(self.book.bracket_candidates('ABCUSDT',bar,FREE),[])
        self.book.complete_bar('ABCUSDT',bar)
        nextbar=candle(T+D,opening='108',high='110',low='103',close='109')
        self.assertEqual(self.book.bracket_candidates('ABCUSDT',nextbar,FREE)[0]['reference'],'104.5')

    def test_position_cannot_age_inside_the_candle_before_its_entry(self):
        self.entry_order();self.entry_fill()
        with self.assertRaises(LedgerError):self.book.complete_bar('ABCUSDT',candle(T-D))
        with self.assertRaises(LedgerError):self.book.register_entry('midbar','ABCUSDT','1',T+1)

    def test_independent_reconciliation_catches_tranche_corruption(self):
        self.entry_order();self.entry_fill()
        self.assertEqual(self.book.reconcile(self.ledger.snapshot('p',T))['status'],'positions_reconciled')
        self.book.positions['ABCUSDT']['tranches']['entry-fill']['quantity']=Decimal('1')
        with self.assertRaises(LedgerError):self.book.reconcile(self.ledger.snapshot('p',T))

    def test_pending_addition_cannot_become_unintended_reentry_after_exit(self):
        self.book=PositionLifecycle(definition(pyramiding_additions=1,cooldown_bars=0),'a'*64,{'ABCUSDT':F})
        self.entry_order();self.entry_fill();self.book.complete_bar('ABCUSDT',candle())
        self.entry_order('add','1',T+D)
        self.exit_order('exit',{'entry-fill':'2'},T+D)
        self.exit_fill('exit','2','101',T+D)
        allowed,reason=self.book.entry_fill_permission('add',T+D)
        self.assertFalse(allowed);self.assertIn('closed campaign',reason)
        self.ledger.cancel('p','add',T+D);self.book.terminal('add','cancelled',T+D)
        self.book.reconcile(self.ledger.snapshot('p',T+D))

    def test_first_fill_permission_enforces_actual_position_count(self):
        model=definition(symbols=['ABCUSDT','XYZUSDT'],risk=StrategyRisk(max_positions=1))
        self.book=PositionLifecycle(model,'a'*64,{'ABCUSDT':F,'XYZUSDT':F})
        self.entry_order();self.entry_fill()
        self.book.register_entry('other','XYZUSDT','1',T)
        allowed,reason=self.book.entry_fill_permission('other',T)
        self.assertFalse(allowed);self.assertIn('position limit',reason)


class PositionSizingTests(unittest.TestCase):
    def model(self,method,value,fee='0',gross='100'):
        return definition(sizing=PositionSizing(method=method,value=value,max_quote='100000'),
            risk=StrategyRisk(max_gross_exposure_pct=gross),execution=ExecutionSettings(fee_bps_per_side=fee,slippage_bps_per_side=0))

    def size(self,model,**changes):
        args=dict(equity='10000',available_cash='10000',gross_available='10000',entry_cap='100',stop='98',mark='100',filters=F,costs=FREE)
        args.update(changes);return size_position(model,**args)

    def test_fixed_percent_risk_and_volatility_formulas_independently(self):
        self.assertEqual(self.size(self.model('fixed_quote','1000'))['quantity'],'10')
        self.assertEqual(self.size(self.model('equity_percent','25'))['quantity'],'25')
        risk=self.size(self.model('risk_percent','1'))
        self.assertEqual(risk['quantity'],'50');self.assertEqual(risk['modeled_loss_quote'],'100')
        self.assertEqual(self.size(self.model('volatility_target','10'),annualized_vol_pct='20')['quantity'],'50')
        with self.assertRaises(LedgerError):self.size(self.model('volatility_target','10'))

    def test_atr_risk_sizing(self):
        model=definition(sizing=PositionSizing(method='atr_risk',value='1',max_quote='100000',atr_multiple='2'),
            execution=ExecutionSettings(fee_bps_per_side=0,slippage_bps_per_side=0))
        # 1% of 10000 = 100 risk over 2 x ATR 2.5 = 5 per unit -> 20 units at cap 100.
        self.assertEqual(self.size(model,atr='2.5')['quantity'],'20')
        self.assertEqual(self.size(model,atr='1.25')['quantity'],'40')  # half the volatility, twice the size
        with self.assertRaises(LedgerError):self.size(model)
        fee=definition(sizing=PositionSizing(method='atr_risk',value='1',max_quote='100000',atr_multiple='2'),
            execution=ExecutionSettings(fee_bps_per_side=10,slippage_bps_per_side=0))
        self.assertEqual(self.size(fee,atr='2.5')['quantity'],'19.23')  # 100 / (5 + 2 x 0.1% x 100) x 100 = 1923.08 notional

    def test_risk_sizing_includes_both_fees(self):
        result=self.size(self.model('risk_percent','1',fee='10'))
        self.assertEqual(result['quantity'],'45.49')
        self.assertEqual(result['modeled_loss_quote'],'99.98702') # 45.49 * (100.1 - 97.902).
        self.assertLessEqual(Decimal(result['modeled_loss_quote']),Decimal(result['risk_budget_quote']))

    def test_cash_budget_includes_entry_fee_and_exchange_minimums(self):
        result=self.size(self.model('fixed_quote','1000',fee='10'),available_cash='1000')
        self.assertEqual(result['quantity'],'9.99');self.assertEqual(result['reserved_quote'],'999.999')
        self.assertEqual(self.size(self.model('fixed_quote','1000'),available_cash='0.1')['status'],'rejected')

    def test_gross_headroom_leaves_room_for_fees_and_fills_the_real_ledger(self):
        fine=dict(F,step_size='0.00000001',min_quantity='0.00000001')
        result=self.size(self.model('fixed_quote','1000',fee='10',gross='50'),equity='1000',available_cash='1000',gross_available='500',filters=fine)
        self.assertEqual(result['quantity'],'4.99750124')
        with tempfile.TemporaryDirectory() as directory:
            ledger=SpotPortfolioLedger(Path(directory)/'ledger.sqlite3');ledger.create('p','1000',T,max_gross_pct='50')
            ledger.mark('p','ABCUSDT','100',T,T,'sizing verification')
            ledger.submit('p','entry','a'*64,'ABCUSDT','buy',result['quantity'],'100','10',fine,T,quote_asset='USDT')
            ledger.fill('p','entry-fill','entry',result['quantity'],'100',T)
            self.assertEqual(ledger.audit('p',T)['status'],'verified')


if __name__=='__main__':unittest.main()
