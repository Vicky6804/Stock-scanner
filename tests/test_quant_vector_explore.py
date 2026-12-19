import unittest
import numpy as np

from app.quant.vector_explore import explore

H=3600000


def market(rows):
    return dict(open_time=np.arange(len(rows),dtype=np.int64)*H,open=np.array([r[0] for r in rows],float),high=np.array([r[1] for r in rows],float),
        low=np.array([r[2] for r in rows],float),close=np.array([r[3] for r in rows],float))


FLAT=(100,101,99,100)


class ExplorerTests(unittest.TestCase):
    def test_next_open_entry_and_rule_exit(self):
        a=market([FLAT,(100,101,99,100),(110,111,109,110),FLAT])
        out=explore(a,np.array([1,0,0,0],bool),np.array([0,1,0,0],bool))
        t=out['trades'][0];self.assertEqual((t['entry_time'],t['exit_time'],t['exit_reason']),(H,2*H,'rule_exit'));self.assertAlmostEqual(t['gross_return_pct'],10)

    def test_time_exit_after_max_holding_bars(self):
        a=market([FLAT]*8)
        t=explore(a,np.array([1]+[0]*7,bool),np.zeros(8,bool),max_holding_bars=3)['trades'][0]
        self.assertEqual((t['entry_time'],t['exit_time'],t['exit_reason'],t['bars']),(H,4*H,'time_exit',3))

    def test_stop_first_and_gap_fill(self):
        a=market([FLAT,FLAT,(100,120,80,100),FLAT])
        t=explore(a,np.array([1,0,0,0],bool),np.zeros(4,bool),stop_pct=10,target_pct=10)['trades'][0]
        self.assertEqual(t['exit_reason'],'stop_first');self.assertEqual(t['exit_time'],3*H-1);self.assertAlmostEqual(t['gross_return_pct'],-10)
        gap=market([FLAT,FLAT,(80,81,79,80),FLAT])
        t=explore(gap,np.array([1,0,0,0],bool),np.zeros(4,bool),stop_pct=10)['trades'][0]
        self.assertAlmostEqual(t['gross_return_pct'],-20)

    def test_costs_and_cooldown(self):
        a=market([FLAT]*8)
        e=np.ones(8,bool);x=np.array([0,1,0,1,0,1,0,0],bool)
        out=explore(a,e,x,cooldown_bars=2,fee_bps=10,slippage_bps=5,spread_bps=10)
        # Engine: exit at bar 2 open + 2 cooldown bars -> allowed from bar 4 open (decision at bar 3 close).
        self.assertEqual([t['entry_time']//H for t in out['trades']],[1,4])
        buy=100*1.001;sell=100*0.999
        self.assertAlmostEqual(out['trades'][0]['net_return_pct'],100*(sell*0.999/(buy*1.001)-1))

    def test_no_reentry(self):
        a=market([FLAT]*6);e=np.ones(6,bool);x=np.array([0,1,0,0,0,0],bool)
        self.assertEqual(explore(a,e,x,allow_reentry=False)['summary']['trades'],1)


if __name__=='__main__':unittest.main()
