from copy import deepcopy
from decimal import Decimal,localcontext
from math import sqrt
from pathlib import Path
import tempfile
import unittest

from app.quant.performance import equity_statistics,trade_statistics,monthly_returns,performance_report,DAY,YEAR
from app.quant.portfolio_ledger import LedgerError
from app.quant.backtest_runner import run_backtest
from app.quant.strategy_rules import RuleEvaluator,StrategyRisk,ExecutionSettings,PositionSizing,Predicate
from test_quant_execution_model import T,D,F,FREE,candle,budget
from test_quant_position_lifecycle import definition


class EquityAnalyticsTests(unittest.TestCase):
    def points(self,values,step=DAY,start=T):return [dict(time=start+i*step,equity=str(v)) for i,v in enumerate(values)]

    def compounded(self,returns):
        with localcontext() as context:
            context.prec=50;values=[Decimal('100')]
            for r in returns:values.append(values[-1]*(1+Decimal(r)))
        return self.points(values)

    def test_peak_trough_unrecovered_duration_and_negative_recovery(self):
        report=equity_statistics(self.points([100,110,88,99]),'1d');summary=report['summary']
        self.assertEqual(summary['max_drawdown_pct'],'20')
        self.assertEqual(summary['max_drawdown_quote'],'22')
        self.assertEqual(summary['max_drawdown_duration_ms'],2*DAY)
        self.assertEqual(summary['worst_drawdown'],dict(peak_time=T+DAY,trough_time=T+2*DAY))
        self.assertEqual(report['drawdown'][-1]['drawdown_pct'],'-10')
        self.assertTrue(report['drawdown_episodes'][0]['unrecovered'])
        self.assertAlmostEqual(float(summary['recovery_factor']['value']),-1/22)

    def test_recovery_at_equal_peak_closes_episode(self):
        report=equity_statistics(self.points([100,110,88,110,99,121]),'1d')
        self.assertEqual(len(report['drawdown_episodes']),2)
        self.assertEqual(report['drawdown_episodes'][0]['recovery_time'],T+3*DAY)
        self.assertFalse(report['drawdown_episodes'][1]['unrecovered'])
        self.assertEqual(report['summary']['max_drawdown_duration_ms'],2*DAY)

    def test_independent_sharpe_sortino_and_annualization_gate(self):
        report=equity_statistics(self.compounded(['.01','-.005']*20),'1d')
        expected_std=sqrt(40*.0075**2/39)
        self.assertAlmostEqual(float(report['summary']['sharpe']['value']),.0025/expected_std*sqrt(365),places=10)
        self.assertAlmostEqual(float(report['summary']['sortino']['value']),.0025/sqrt(.005**2/2)*sqrt(365),places=10)
        self.assertAlmostEqual(float(report['summary']['annualized_volatility_pct']['value']),100*expected_std*sqrt(365),places=10)
        self.assertIsNone(report['summary']['annualized_return_pct']['value'])
        short=equity_statistics(self.points([100]*41,step=D),'1m')
        self.assertIsNone(short['summary']['sharpe']['value'])
        self.assertIn('30 calendar days',short['summary']['sharpe']['reason'])

    def test_risk_free_target_is_geometric_not_annual_percentage_per_bar(self):
        report=equity_statistics(self.compounded(['.01','-.005']*20),'1d','10')
        target=1.1**(1/365)-1;expected_std=sqrt(40*.0075**2/39)
        self.assertAlmostEqual(float(report['summary']['sharpe']['value']),(.0025-target)/expected_std*sqrt(365),places=9)

    def test_cagr_exact_one_year_and_no_infinite_ratios(self):
        points=self.points([100]*365+[110])
        summary=equity_statistics(points,'1d')['summary']
        self.assertEqual(summary['annualized_return_pct']['value'],'10')
        self.assertIsNone(summary['calmar']['value'])
        flat=equity_statistics(self.points([100]*41),'1d')['summary']
        self.assertIsNone(flat['sharpe']['value']);self.assertIsNone(flat['sortino']['value'])
        self.assertEqual(flat['annualized_volatility_pct']['value'],'0')

    def test_fractional_empirical_tail_weight_and_type_seven_quantile(self):
        summary=equity_statistics(self.compounded(['-.05','-.04','-.03','-.02','-.01','0']+['.001']*95),'1d')['summary']
        self.assertAlmostEqual(float(summary['value_at_risk_95_pct']['value']),0,places=12)
        self.assertAlmostEqual(float(summary['expected_shortfall_95_pct']['value']),100*.15/5.05,places=10)

    def test_monthly_boundary_uses_exclusive_candle_end_and_labels_partial(self):
        points=self.points([100,101,102],step=3600000,start=T-3600000)
        months=monthly_returns(points,'1h')['months']
        self.assertEqual([m['month'] for m in months],['2023-12','2024-01'])
        self.assertTrue(all(m['partial'] for m in months))
        self.assertEqual(months[0]['return_pct'],'1')
        self.assertAlmostEqual(float(months[1]['return_pct']),100*(102/101-1))
        self.assertFalse(monthly_returns(points,'1w')['available'])

    def test_missing_time_and_invalid_numeric_values_rejected(self):
        with self.assertRaises(LedgerError):equity_statistics(self.points([100,101,102],step=DAY+1),'1d')
        with self.assertRaises(LedgerError):equity_statistics(self.points([100,'NaN',102]),'1d')
        with self.assertRaises(LedgerError):equity_statistics(self.points([100,0,102]),'1d')


class TradeAnalyticsTests(unittest.TestCase):
    def campaigns(self,values):return [dict(realized_pnl=str(p),entry_time=T+i*D,exit_time=T+(i+1)*D) for i,p in enumerate(values)]

    def test_independent_win_loss_expectancy_and_streak_formulas(self):
        summary=trade_statistics(self.campaigns([10,20,-5,-10,0,5]))
        self.assertEqual(summary['win_rate_pct']['value'],'50')
        self.assertAlmostEqual(float(summary['profit_factor']['value']),35/15)
        self.assertAlmostEqual(float(summary['expectancy_quote']['value']),20/6)
        self.assertAlmostEqual(float(summary['payoff_ratio']['value']),(35/3)/7.5)
        self.assertEqual(summary['max_consecutive_wins'],2);self.assertEqual(summary['max_consecutive_losses'],2)
        self.assertEqual(summary['average_holding_ms']['value'],str(D))

    def test_all_wins_and_no_closed_trades_are_unavailable_denominators(self):
        self.assertIsNone(trade_statistics(self.campaigns([1,2]))['profit_factor']['value'])
        self.assertIsNone(trade_statistics([])['win_rate_pct']['value'])
        self.assertIsNone(trade_statistics(self.campaigns([0]))['payoff_ratio']['value'])


class IntegratedPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.model=definition(cooldown_bars=0,risk=StrategyRisk(min_quote_volume=0),
            execution=ExecutionSettings(slippage_bps_per_side=0),sizing=PositionSizing(value='1000'))

    def tearDown(self):self.temp.cleanup()

    def result(self,bars,model=None,name='run'):
        model=model or self.model;evaluator=RuleEvaluator({'1m':[dict(end_time=b.end_time,close=float(b.close)) for b in bars]})
        return run_backtest(Path(self.temp.name)/(name+'.sqlite3'),model,'a'*64,{'ABCUSDT':bars},{'ABCUSDT':evaluator},{'ABCUSDT':F},FREE,
            {b.open_time:{'ABCUSDT':budget(asof=b.open_time-1)} for b in bars})

    def test_open_positions_in_portfolio_not_closed_trade_win_rate(self):
        result=self.result([candle(T+i*D,high='101',low='99',close='100') for i in range(4)])
        report=performance_report(result)
        self.assertEqual(report['summary']['net_profit_quote'],'-0.99')
        self.assertEqual(report['summary']['gross_profit_before_fees_quote'],'0')
        self.assertEqual(report['execution']['fees_quote'],'0.99')
        self.assertEqual(report['trades']['closed_campaigns'],0)
        self.assertIsNone(report['trades']['win_rate_pct']['value'])
        self.assertEqual(report['benchmark_analysis']['gross_return_pct'],'0')
        self.assertIsNone(report['benchmark_analysis']['beta']['value'])
        self.assertEqual(report['tranche_excursions'][0]['observed_mfe_pct'],'1')
        self.assertEqual(report['tranche_excursions'][0]['observed_mae_pct'],'-1')
        self.assertEqual(report,performance_report(result))

    def test_partial_bar_extremes_cannot_inflate_excursions(self):
        model=self.model.model_copy(update={'execution':ExecutionSettings(order_type='limit',limit_offset_bps='500',slippage_bps_per_side=0)})
        result=self.result([candle(T,high='101',low='99',close='100'),candle(T+D,opening='100',high='150',low='92',close='100')],model)
        report=performance_report(result);tranche=report['tranche_excursions'][0]
        self.assertEqual(tranche['entry_price'],'95')
        self.assertEqual(tranche['observed_mfe_pct'],'0')
        self.assertEqual(tranche['observed_mae_pct'],'-2')
        self.assertEqual(tranche['fully_exposed_candles'],0)
        self.assertEqual(tranche['ambiguous_boundary_candles'],1)
        self.assertEqual(report['execution']['excluded_intrabar_limit_fills'],1)

    def test_closed_campaign_breakdown_and_financial_corruption_rejected(self):
        model=self.model.model_copy(update={'exit':Predicate(timeframe='1m',field='close',operator='gt',value=100),'allow_reentry':False})
        result=self.result([candle(T,high='101',low='99',close='100'),candle(T+D,high='102',low='99',close='101'),
            candle(T+2*D,opening='102',high='103',low='101',close='102')],model)
        report=performance_report(result)
        self.assertEqual(report['summary']['net_profit_quote'],'17.8002')
        self.assertEqual(report['trades']['realized_pnl_quote'],'17.8002')
        self.assertEqual(report['breakdowns']['symbol'][0]['group'],'ABCUSDT')
        self.assertEqual(report['breakdowns']['entry_regime'][0]['group'],'unavailable')
        corrupted=deepcopy(result);corrupted['portfolio']['cash']='10000'
        with self.assertRaisesRegex(LedgerError,'cash/fees'):performance_report(corrupted)
        with self.assertRaisesRegex(LedgerError,'Benchmark'):performance_report(result,benchmark='NOTSTORED')

    def test_reconstructed_average_cost_and_exit_allocations_with_pyramiding(self):
        model=self.model.model_copy(update={'pyramiding_additions':1})
        result=self.result([candle(T,high='101',low='99',close='100'),candle(T+D,high='101',low='99',close='100'),
            candle(T+2*D,opening='101',high='102',low='100',close='101'),
            candle(T+3*D,opening='101',high='102',low='97',close='100'),
            candle(T+4*D,opening='100',high='101',low='99',close='100')],model)
        report=performance_report(result)
        self.assertEqual(report['trades']['closed_campaigns'],1)
        self.assertEqual(len(report['tranche_excursions']),2)
        self.assertEqual({p['entry_price']:p['observed_mae_pct'] for p in report['tranche_excursions']},{'100':'-3','101':'-2'})
        self.assertIn('average cost',report['execution']['accounting_check'])
        corrupted=deepcopy(result)
        first=next(e for e in corrupted['order_events'] if e['status']=='fill')
        first['receipt']['realized_pnl']='1'
        with self.assertRaisesRegex(LedgerError,'per-fill realized'):performance_report(corrupted)
