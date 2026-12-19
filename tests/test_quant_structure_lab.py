from decimal import Decimal
import math
import unittest
from unittest.mock import patch

from app.quant.structure import add_structure_context
from app.quant.research_features import research_features,ResearchParameters
from app.quant.research_contract import ResearchRequest
from app.quant.labs_api import research_lab
from test_quant_research_labs import candles,START,STEP


class StructureLabTests(unittest.TestCase):
    def rows(self,bars,side='high'):
        result=[dict(end_time=c.end_time,research_atr=4,pivot_events=[],structure_direction=0) for c in bars]
        result[0]['pivot_events']=[dict(side=side,price='100',pivot_time=START-STEP,confirmed_at=bars[0].end_time)]
        return result

    def test_frozen_zone_and_later_retest_preserve_original_evidence(self):
        bars=candles(prices=[99,103,104,105])
        bars[2]=bars[2].model_copy(update={'low':Decimal(101)})
        rows=self.rows(bars)
        rows[1]['research_atr']=40
        rows[2]['pivot_events']=[dict(side='high',price='200',pivot_time=START,confirmed_at=bars[2].end_time)]
        result=add_structure_context(bars,rows,ResearchParameters(structure_zone_atr=.5))
        self.assertEqual(result[1]['structure_resistance_upper'],102)
        self.assertEqual(result[1]['structure_zone_break_up'],1)
        self.assertEqual(result[1]['structure_zone_retest_up'],0)
        event=result[2]['structure_zone_events'][0]
        self.assertEqual(event['kind'],'retest')
        self.assertEqual((event['lower'],event['upper']),(98,102))
        self.assertEqual(event['break_time'],bars[1].end_time)
        self.assertEqual(event['zone_confirmed_at'],bars[0].end_time)
        self.assertEqual(event['confirmed_at'],bars[2].end_time)
        self.assertEqual(result[2]['structure_resistance_upper'],202)

    def test_failure_uses_opposite_frozen_edge(self):
        bars=candles(prices=[99,103,104,101,97])
        result=add_structure_context(bars,self.rows(bars),ResearchParameters(structure_zone_atr=.5))
        self.assertEqual(result[3]['structure_zone_failure_up'],0)
        self.assertEqual(result[4]['structure_zone_failure_up'],1)
        self.assertEqual(result[4]['structure_zone_events'][0]['break_time'],bars[1].end_time)

    def test_downward_retest_and_failure_are_symmetric(self):
        bars=candles(prices=[101,97,96])
        bars[2]=bars[2].model_copy(update={'high':Decimal(99)})
        result=add_structure_context(bars,self.rows(bars,'low'),ResearchParameters(structure_zone_atr=.5))
        self.assertEqual(result[1]['structure_zone_break_down'],1)
        self.assertEqual(result[2]['structure_zone_retest_down'],1)
        bars[2]=bars[2].model_copy(update={'close':Decimal(103),'high':Decimal(104)})
        result=add_structure_context(bars,self.rows(bars,'low'),ResearchParameters(structure_zone_atr=.5))
        self.assertEqual(result[2]['structure_zone_failure_down'],1)

    def test_expiry_gap_and_unknown_atr(self):
        bars=candles(prices=[99,103,104,105,106])
        result=add_structure_context(bars,self.rows(bars),ResearchParameters(structure_zone_atr=.5,retest_bars=2))
        self.assertEqual(result[4]['structure_zone_events'][0]['kind'],'expired')
        rows=self.rows(bars);rows[0]['research_atr']=None
        result=add_structure_context(bars,rows,ResearchParameters())
        self.assertTrue(all(r['structure_resistance_upper'] is None for r in result))
        gap=bars[:2]+candles(prices=[104,101,97],start=START+3*STEP)
        result=add_structure_context(gap,self.rows(gap),ResearchParameters())
        self.assertIsNone(result[2]['structure_resistance_upper'])
        self.assertEqual(result[4]['structure_zone_events'],[])

    def test_real_pivot_pipeline_prefix_invariance_and_confirmation(self):
        bars=candles(prices=[100+10*math.sin(i*.7)+i*.1 for i in range(120)])
        p=ResearchParameters(swing_left=2,swing_right=3)
        full=research_features(bars,'1m',p)
        self.assertEqual(full[:75],research_features(bars[:75],'1m',p))
        zones=[r['structure_resistance_zone'] for r in full if r['structure_resistance_zone']]
        self.assertTrue(zones)
        for row in full:
            for event in row['pivot_events']:
                self.assertEqual(event['confirmed_at']-event['pivot_time'],4*STEP)
            for event in row['structure_zone_events']:
                self.assertLess(event['zone_pivot_time'],event['zone_confirmed_at'])
                self.assertLessEqual(event['zone_confirmed_at'],event['break_time'])
                self.assertEqual(event['confirmed_at'],row['end_time'])
                if event['kind']!='break':self.assertGreater(event['confirmed_at'],event['break_time'])

    def test_api_effective_settings_and_replay(self):
        bars=candles(prices=[100+10*math.sin(i*.7)+i*.1 for i in range(120)])
        dataset=dict(bars=[c.model_dump(mode='json') for c in bars],start=START,end=bars[-1].end_time,dataset_hash='fixture')
        request=ResearchRequest(module='structure',dataset={'interval':'1m'},metric='last_swing_high',threshold=0,trigger='level')
        with patch('app.quant.labs_api.candles',return_value=dataset):
            first=research_lab(request)
            replay=research_lab(ResearchRequest.model_validate(first['research']['settings']))
        self.assertEqual(first['analysis_hash'],replay['analysis_hash'])
        self.assertGreater(first['research']['event_count'],0)
        self.assertTrue(any(row['structure_resistance_zone'] for row in first['research']['observations']))
