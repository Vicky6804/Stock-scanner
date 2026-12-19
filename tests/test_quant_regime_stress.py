from copy import deepcopy
from decimal import Decimal
import unittest

from app.quant.regime_stress import contextual_regime_returns
from app.quant.portfolio_ledger import LedgerError
from test_quant_execution_model import T,D


class BaselineRegimeTests(unittest.TestCase):
    def points(self):return [dict(time=T+i*D,equity=value) for i,value in enumerate(['100','110','99','108'])]
    def observations(self):return [dict(end_time=T+D,regime_direction=1),dict(end_time=T+2*D,regime_direction=-1),dict(end_time=T+3*D,regime_direction=0)]

    def test_independent_pnl_and_global_drawdown_use_prior_confirmed_state(self):
        result=contextual_regime_returns(self.points(),self.observations(),'1m','direction','ABCUSDT')
        groups={g['state']:g for g in result['groups']}
        self.assertEqual(groups[None]['pnl_quote'],'10');self.assertEqual(groups[1]['pnl_quote'],'-11');self.assertEqual(groups[-1]['pnl_quote'],'9')
        self.assertEqual(groups[1]['mean_native_return_pct'],'-10');self.assertEqual(groups[1]['largest_global_close_drawdown_pct'],'10')
        self.assertEqual(result['reconciliation']['source_net_pnl_quote'],'8');self.assertEqual(result['reconciliation']['grouped_net_pnl_quote'],'8')
        self.assertEqual((result['known_periods'],result['unknown_periods']),(2,1))
        self.assertIsNone(groups[0]['pnl_quote']);self.assertIsNone(groups[0]['mean_native_return_pct'])
        self.assertTrue(all(p['state_observation_end']<=p['start'] for p in result['periods'] if p['state'] is not None))

    def test_current_and_future_confirmation_cannot_relabel_earlier_returns(self):
        rows=self.observations();before=contextual_regime_returns(self.points(),rows,'1m','direction','ABCUSDT')
        changed=deepcopy(rows);changed[-1]['regime_direction']=1;changed.append(dict(end_time=T+4*D,regime_direction=-1))
        self.assertEqual(before,contextual_regime_returns(self.points(),changed,'1m','direction','ABCUSDT'))
        self.assertIsNone(before['periods'][0]['state'])

    def test_previous_window_warmup_is_usable_but_stale_context_remains_unknown(self):
        rows=[dict(end_time=T,regime_direction=0)]
        result=contextual_regime_returns(self.points(),rows,'1m','direction','ABCUSDT')
        self.assertEqual([p['state'] for p in result['periods']],[0,None,None])
        self.assertEqual(result['unknown_periods'],2)

    def test_all_unknown_pnl_is_retained_and_invalid_accounting_is_rejected(self):
        result=contextual_regime_returns(self.points(),[],'1m','direction','ABCUSDT')
        unknown=next(g for g in result['groups'] if g['state'] is None)
        self.assertEqual(unknown['native_periods'],3);self.assertEqual(Decimal(unknown['pnl_quote']),Decimal('8'))
        self.assertTrue(all(g['pnl_quote'] is None for g in result['groups'] if g['state'] is not None))
        points=self.points();points[1]['time']+=1
        with self.assertRaises(LedgerError):contextual_regime_returns(points,[],'1m','direction','ABCUSDT')
        with self.assertRaises(LedgerError):contextual_regime_returns(self.points(),list(reversed(self.observations())),'1m','direction','ABCUSDT')
