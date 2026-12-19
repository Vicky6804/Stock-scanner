from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from app.quant.market_data import Candle
from app.quant.execution_model import (TradingCosts,LiquidityBudget,EntryOrder,entry_attempt,
    adverse_price,long_bracket,next_trailing_stop)
from app.quant.portfolio_ledger import SpotPortfolioLedger,LedgerError

T=1704067200000;D=60000
F=dict(tick_size='0.01',step_size='0.01',min_quantity='0.01',min_notional='1')
FREE=TradingCosts('0','0','explicit zero-cost deterministic test')
COSTS=TradingCosts('20','10','explicit 20 bps spread and 10 bps slippage test')


def candle(opened=T,opening='100',high='110',low='90',close='105',volume='1000'):
    volume=Decimal(volume);close=Decimal(close)
    return Candle(open_time=opened,end_time=opened+D,open=opening,high=high,low=low,close=close,
        base_volume=volume,quote_volume=volume*close,trades=10,taker_buy_base=volume/2,
        taker_buy_quote=volume*close/2,closed=True)


def budget(buy='10',sell='10',asof=T-1):
    return LiquidityBudget(buy,sell,asof,'explicit test side capacity','explicit_assumption',1000)


def order(side='buy',kind='market',quantity='2',limit=None,cap='200',expiry=3):
    return EntryOrder(side,kind,quantity,T,'1m',expiry,limit,cap if side=='buy' else None)


class ExecutionModelTests(unittest.TestCase):
    def attempt(self,spec=None,bar=None,liquidity=None,costs=FREE,**kwargs):
        return entry_attempt(spec or order(),bar or candle(),liquidity or budget(),costs,F,previous_bar_end=kwargs.pop('previous_bar_end',T),**kwargs)

    def bracket(self,bar=None,stop='95',target='105',costs=FREE,**kwargs):
        return long_bracket(bar or candle(),'1m',stop,target,costs,'0.01',entry_time=kwargs.pop('entry_time',T-D),
            entry_phase=kwargs.pop('entry_phase','open'),previous_bar_end=kwargs.pop('previous_bar_end',T),**kwargs)

    def test_independent_half_spread_slippage_and_adverse_tick_rounding(self):
        self.assertEqual(adverse_price('100','buy',COSTS,'0.01'),Decimal('100.20'))
        self.assertEqual(adverse_price('100','sell',COSTS,'0.01'),Decimal('99.80'))
        small=TradingCosts('1','1','explicit test')
        self.assertEqual(adverse_price('100','buy',small,'0.01'),Decimal('100.02'))
        self.assertEqual(adverse_price('100','sell',small,'0.01'),Decimal('99.98'))
        with self.assertRaises(LedgerError):adverse_price('0.001','sell',COSTS,'0.01')

    def test_next_open_only_and_no_use_of_signal_close_fill(self):
        before=candle(T-D,opening='90',high='100',low='80',close='95')
        self.assertEqual(self.attempt(bar=before)['status'],'inactive')
        opening=self.attempt(costs=COSTS)
        self.assertEqual(opening['price'],'100.2');self.assertEqual(opening['execution_time'],T)
        self.assertEqual(opening['available_at'],T);self.assertFalse(opening['time_is_assumed'])
        late=self.attempt(bar=candle(T+D),previous_bar_end=T+D,liquidity=budget(asof=T+D-1))
        self.assertEqual(late['status'],'cancel')

    def test_market_partial_and_shared_side_capacity(self):
        first=self.attempt(liquidity=budget(buy='0.355'))
        self.assertEqual(first['status'],'partial');self.assertEqual(first['quantity'],'0.35')
        self.assertEqual(first['residual_policy'],'cancel')
        second=self.attempt(liquidity=budget(buy='0.355'),consumed_base='0.30')
        self.assertEqual(second['quantity'],'0.05')
        third=self.attempt(liquidity=budget(buy='0.355'),consumed_base='0.35')
        self.assertEqual(third['status'],'no_fill')
        with self.assertRaises(LedgerError):self.attempt(liquidity=budget(buy='0.355'),consumed_base='0.36')
        sell=self.attempt(spec=order(side='sell'),liquidity=budget(buy='0',sell='1'))
        self.assertEqual(sell['quantity'],'1')

    def test_missing_future_and_stale_capacity_are_not_fabricated(self):
        missing=entry_attempt(order(),candle(),None,FREE,F,previous_bar_end=T)
        self.assertEqual(missing['status'],'unavailable')
        for asof in [T+1,T-1001]:
            self.assertEqual(self.attempt(liquidity=budget(asof=asof))['status'],'unavailable')

    def test_current_candle_volume_and_later_prices_cannot_change_opening_fill(self):
        first=self.attempt(bar=candle(high='110',low='90',volume='1'))
        revised=self.attempt(bar=candle(high='1000',low='1',volume='100000000'))
        self.assertEqual(first,revised)

    def test_buy_price_cap_and_exchange_precision(self):
        self.assertEqual(self.attempt(spec=order(cap='100.01'),costs=COSTS)['status'],'cancel')
        with self.assertRaises(LedgerError):self.attempt(spec=order(quantity='0.001'))
        with self.assertRaises(LedgerError):self.attempt(spec=order(cap='100.001'))
        with self.assertRaises(LedgerError):order(cap=None)

    def test_limits_need_strict_trade_through_and_use_conservative_limit_price(self):
        spec=order(kind='limit',limit='95',cap='95')
        touched=self.attempt(spec,bar=candle(low='95'))
        self.assertEqual(touched['status'],'resting')
        result=self.attempt(spec,bar=candle(low='94'))
        self.assertEqual(result['price'],'95');self.assertEqual(result['phase'],'intrabar_assumed')
        self.assertEqual(result['execution_time'],T+D-1);self.assertEqual(result['available_at'],T+D)
        self.assertTrue(result['time_is_assumed'])
        self.assertEqual(self.attempt(spec,bar=candle(low='94.9'),costs=COSTS)['status'],'resting')

    def test_marketable_limits_can_improve_at_open_without_violating_limit(self):
        buy=self.attempt(order(kind='limit',limit='95',cap='95'),candle(opening='94',low='90'))
        self.assertEqual((buy['price'],buy['phase']),('94','open'))
        sell=self.attempt(order(side='sell',kind='limit',limit='105'),candle(opening='109'))
        self.assertEqual((sell['price'],sell['phase']),('109','open'))
        intrabar=self.attempt(order(side='sell',kind='limit',limit='105'))
        self.assertEqual((intrabar['price'],intrabar['phase']),('105','intrabar_assumed'))

    def test_limit_lifetime_gap_and_remaining_quantity(self):
        spec=order(kind='limit',limit='105',cap='105',expiry=3)
        last=self.attempt(spec,candle(T+2*D),budget(asof=T+2*D-1),previous_bar_end=T+2*D,already_filled='1.5')
        self.assertEqual(last['quantity'],'0.5')
        expired=self.attempt(spec,candle(T+3*D),budget(asof=T+3*D-1),previous_bar_end=T+3*D)
        self.assertEqual(expired['status'],'expired')
        self.assertEqual(self.attempt(spec,candle(T+D))['status'],'cancel')
        with self.assertRaises(LedgerError):self.attempt(spec,previous_bar_end=T+D)

    def test_forming_misaligned_and_invalid_orders_are_rejected(self):
        with self.assertRaises(LedgerError):self.attempt(bar=candle().model_copy(update={'closed':False}))
        with self.assertRaises(LedgerError):self.attempt(bar=candle(T+1))
        with self.assertRaises(LedgerError):EntryOrder('buy','limit','1',T,'1m',3,None,'100')
        with self.assertRaises(LedgerError):TradingCosts('1','1','')

    def test_opening_gap_through_stop_uses_open_not_stop(self):
        result=self.bracket(candle(opening='90',low='85',close='95'),costs=COSTS)
        self.assertEqual(result['reason'],'stop_gap');self.assertEqual(result['reference'],'90')
        self.assertEqual(result['price'],'89.82');self.assertEqual(result['execution_time'],T)

    def test_both_intrabar_brackets_stop_first(self):
        result=self.bracket()
        self.assertEqual(result['reason'],'stop_first');self.assertEqual(result['price'],'95')
        self.assertEqual(result['execution_time'],T+D-1)
        self.assertEqual(result['available_at'],T+D)

    def test_known_opening_target_precedes_later_stop(self):
        result=self.bracket(candle(opening='108'))
        self.assertEqual(result['reason'],'target_gap');self.assertEqual(result['reference'],'108')
        self.assertEqual(result['execution_time'],T)

    def test_same_bar_intrabar_entry_cannot_receive_an_earlier_target(self):
        result=self.bracket(candle(low='96'),entry_time=T+D-1,entry_phase='intrabar_assumed')
        self.assertEqual(result['status'],'no_trigger')
        stopped=self.bracket(entry_time=T+D-1,entry_phase='intrabar_assumed')
        self.assertEqual(stopped['reason'],'stop_first')
        with self.assertRaises(LedgerError):self.bracket(entry_time=T+1000,entry_phase='open')

    def test_missing_price_path_does_not_invent_a_stop_fill(self):
        result=self.bracket(candle(T+D),previous_bar_end=T)
        self.assertEqual(result['status'],'unavailable')
        with self.assertRaises(LedgerError):self.bracket(entry_time=T+D)

    def test_trailing_stop_update_is_for_the_next_bar_and_never_lowers(self):
        bar=candle(opening='100',high='110',low='99',close='108')
        self.assertEqual(self.bracket(bar,stop='95',target=None)['status'],'no_trigger')
        next_stop=next_trailing_stop('95',bar.high,'5','0.01')
        self.assertEqual(next_stop,Decimal('104.50'))
        nextbar=candle(T+D,opening='108',high='112',low='103',close='110')
        self.assertEqual(self.bracket(nextbar,stop=next_stop,target=None,previous_bar_end=T+D)['reference'],'104.5')
        self.assertEqual(next_trailing_stop('104.5','100','5','0.01'),Decimal('104.5'))

    def test_raised_trailing_stop_may_overtake_an_unfilled_target(self):
        # Thin liquidity can leave a residual after an earlier target trigger.
        result=self.bracket(candle(opening='108',high='112',low='100',close='110'),stop='109',target='105')
        self.assertEqual(result['reason'],'stop_gap');self.assertEqual(result['reference'],'108')
        with self.assertRaises(LedgerError):self.bracket(entry_phase='unknown')

    def test_candidate_commits_through_ledger_with_independent_cash_result(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=SpotPortfolioLedger(Path(directory)/'ledger.sqlite3')
            ledger.create('p','1000',T-1);ledger.mark('p','ABCUSDT','100',T,T,'synthetic opening mark')
            ledger.submit('p','entry','a'*64,'ABCUSDT','buy','2','110','10',F,T,quote_asset='USDT')
            candidate=self.attempt(costs=COSTS,liquidity=budget(buy='1.25'))
            receipt=ledger.fill('p','entry-fill','entry',candidate['quantity'],candidate['price'],candidate['execution_time'])
            self.assertEqual(receipt['quantity'],'1.25');self.assertEqual(receipt['fee_quote'],'0.12525')
            self.assertEqual(receipt['cash_after'],'874.62475') # 1000 − 1.25*100.2 − .1% fee.
            ledger.cancel('p','entry',T)
            self.assertEqual(ledger.audit('p',T)['snapshot']['reserved_quote'],'0')


if __name__=='__main__':unittest.main()
