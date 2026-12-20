import copy
from decimal import Decimal
import math
from threading import BoundedSemaphore
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.quant.cross_section import CrossRequest,cross_study,cross_lab,ranks,pearson
from test_quant_research_labs import candles,START,STEP


class CrossSectionTests(unittest.TestCase):
    def request(self,**changes):
        values=dict(dataset={'interval':'1m','limit':40},symbols=['AAAUSDT','BBBUSDT','CCCUSDT'],
                    benchmark='BTCUSDT',lookbacks=[3,5],horizons=[1,3],regression_window=5,
                    min_quote_volume=0,order_quote=1,max_participation_pct=100)
        values.update(changes)
        return CrossRequest(**values)

    def data(self,n=40):
        return {symbol:candles(prices=[100*factor**i for i in range(n)])
                for symbol,factor in [('AAAUSDT',1.02),('BBBUSDT',1.015),('CCCUSDT',1.005),('BTCUSDT',1.01)]}

    def test_independent_returns_relative_ratios_ranks_and_costs(self):
        result=cross_study(self.data(),self.request())
        panel=next(p for p in result['timeline'] if p['eligible'])
        self.assertEqual(panel['decision_time'],START+6*STEP)
        self.assertEqual([r['symbol'] for r in panel['rankings']],['AAAUSDT','BBBUSDT','CCCUSDT'])
        best=panel['rankings'][0]
        self.assertAlmostEqual(best['momentum_pct']['3'],100*(1.02**3-1))
        self.assertAlmostEqual(best['relative_pct']['3'],100*((1.02/1.01)**3-1))
        self.assertIsNone(best['beta']) # Constant geometric benchmark returns, within numerical tolerance.
        self.assertEqual(best['rank'],1)
        self.assertEqual(best['percentile'],1)
        self.assertTrue(best['top'])
        outcome=best['outcomes']['3']['label']
        self.assertEqual(outcome['entry_time'],panel['decision_time'])
        self.assertAlmostEqual(outcome['gross_return_pct'],100*(1.02**2-1))
        self.assertLess(outcome['cost_adjusted_return_pct'],outcome['gross_return_pct'])
        self.assertEqual(result['summary']['3']['complete_decisions'],32)
        self.assertAlmostEqual(result['summary']['3']['means']['rank_information_coefficient'],1)

    def test_ols_beta_and_correlation_independent_known_relation(self):
        logs=[4+sum(.001*((j%7)-2) for j in range(i)) for i in range(40)]
        data=self.data()
        data['BTCUSDT']=candles(prices=[math.exp(x) for x in logs])
        data['AAAUSDT']=candles(prices=[math.exp(2*x-4) for x in logs])
        result=cross_study(data,self.request())
        row=next(r for r in result['timeline'][-1]['rankings'] if r['symbol']=='AAAUSDT')
        self.assertAlmostEqual(row['beta'],2,places=10)
        self.assertAlmostEqual(row['correlation'],1,places=10)

    def test_exact_ties_expand_groups_and_constant_ic_unavailable(self):
        self.assertEqual(ranks([3,3,1]),[1.5,1.5,3])
        self.assertIsNone(pearson([1,2],[2,3]))
        self.assertAlmostEqual(pearson([1e200,2e200,3e200],[1,2,3]),1)
        data={symbol:candles(prices=[100]*40) for symbol in self.data()}
        result=cross_study(data,self.request())
        panel=result['timeline'][-1]
        self.assertTrue(all(r['top'] and r['bottom'] for r in panel['rankings']))
        self.assertTrue(all(r['rank']==2 and r['percentile']==.5 for r in panel['rankings']))
        self.assertTrue(all(r['beta'] is None for r in panel['rankings']))
        self.assertIsNone(result['summary']['3']['means']['information_coefficient'])
        self.assertEqual(result['summary']['3']['means']['top_minus_bottom_pp'],0)

    def test_missing_history_and_capacity_do_not_shrink_universe(self):
        data=self.data();data['BBBUSDT']=data['BBBUSDT'][10:]
        result=cross_study(data,self.request())
        self.assertFalse(result['timeline'][10]['eligible'])
        self.assertEqual(result['timeline'][10]['rankings'],[])
        self.assertIn('BBBUSDT',result['timeline'][10]['excluded'])
        result=cross_study(self.data(),self.request(min_quote_volume=1000000))
        self.assertEqual(result['eligible_decisions'],0)
        self.assertEqual(result['summary']['3']['complete_decisions'],0)

    def test_future_gap_censors_panel_without_changing_decision_ranking(self):
        data=self.data();original=cross_study(data,self.request())
        data['BBBUSDT']=data['BBBUSDT'][:20]+data['BBBUSDT'][21:]
        revised=cross_study(data,self.request())
        a=original['timeline'][19];b=revised['timeline'][19]
        self.assertTrue(b['eligible'])
        self.assertEqual([(r['symbol'],r['score']) for r in a['rankings']],[(r['symbol'],r['score']) for r in b['rankings']])
        self.assertFalse(b['rankings'][0]['outcomes']['3']['complete_panel'])
        broken=next(r for r in b['rankings'] if r['symbol']=='BBBUSDT')
        self.assertEqual(broken['outcomes']['3']['unavailable_reason'],'data_gap')
        self.assertFalse(any(row['decision_time']==b['decision_time'] for row in revised['cohorts']['3']))

    def test_causal_prefix_invariance_excludes_only_retrospective_labels(self):
        full=cross_study(self.data(),self.request())
        truncated=cross_study({s:bars[:25] for s,bars in self.data().items()},self.request())
        def decisions(timeline):
            values=copy.deepcopy(timeline)
            for panel in values:
                panel.pop('forward_exclusions');panel.pop('benchmark_outcomes')
                for row in panel['rankings']:row.pop('outcomes')
            return values
        self.assertEqual(decisions(full['timeline'][:25]),decisions(truncated['timeline']))

    def test_api_hash_replay_product_and_partial_provider_failure(self):
        data=self.data()
        def fetch(query):
            return dict(bars=[c.model_dump(mode='json') for c in data[query.symbol]],start=query.start,end=query.end,
                        dataset_hash=query.product+query.symbol,source='fixture-only')
        request=self.request(dataset={'interval':'1m','start':START,'end':START+40*STEP,'limit':40})
        with patch('app.quant.cross_section.candles',side_effect=fetch):
            first=cross_lab(request);replay=cross_lab(CrossRequest.model_validate(first['settings']))
            perpetual=cross_lab(request.model_copy(update={'dataset':request.dataset.model_copy(update={'product':'perpetual'})}))
        self.assertEqual(first['analysis_hash'],replay['analysis_hash'])
        self.assertNotEqual(first['analysis_hash'],perpetual['analysis_hash'])
        def failed(query):
            if query.symbol=='BBBUSDT':raise HTTPException(503,'controlled provider failure')
            return fetch(query)
        with patch('app.quant.cross_section.candles',side_effect=failed):partial=cross_lab(request)
        self.assertEqual(partial['status'],'partial')
        self.assertEqual(partial['research']['eligible_decisions'],0)
        self.assertIn('BBBUSDT',partial['errors'])

    def test_validation_and_shared_capacity_release(self):
        for change in [dict(symbols=['AAAUSDT','AAAUSDT']),dict(benchmark='AAAUSDT'),dict(lookbacks=[True]),
                       dict(dataset={'limit':1001}),dict(horizons=[101]),dict(top_n=4)]:
            with self.assertRaises(ValueError):self.request(**change)
        slots=BoundedSemaphore(1)
        request=self.request(dataset={'interval':'1m','start':START,'end':START+1002*STEP})
        with patch('app.quant.cross_section._slots',slots):
            with self.assertRaises(HTTPException) as error:cross_lab(request)
            self.assertEqual(error.exception.status_code,422)
            self.assertTrue(slots.acquire(blocking=False))
            with self.assertRaises(HTTPException) as error:cross_lab(self.request())
            self.assertEqual(error.exception.status_code,429)
            slots.release()


class CrossBroadHorizonTests(CrossSectionTests):
    def test_six_lookbacks_and_horizons_each_produce_cohorts(self):
        request=self.request(lookbacks=[1,2,3,4,5,6],horizons=[1,2,3,4,5,6])
        result=cross_study(self.data(60),request)
        self.assertTrue(any(p['eligible'] for p in result['timeline']))
        text=repr(result)
        for horizon in range(1,7):self.assertIn(repr(str(horizon)),text)
        for change in [dict(horizons=[1,2,3,4,5,6,7]),dict(lookbacks=[1,2,3,4,5,6,7])]:
            with self.assertRaises(ValueError):self.request(**change)
