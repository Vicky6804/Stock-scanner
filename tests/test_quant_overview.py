import unittest
from app.quant.overview import correlation, distribution, summarize


class OverviewTests(unittest.TestCase):
 def row(self,symbol,close,average,ret):
  metrics=dict(closed_price=close,price=999,ema_20=average,ema_50=average,ema_200=None,
               return_24h=ret,volume_ratio=2,realized_volatility_20_pct=40,quote_volume_24h=100,
               new_high_20=int(close>average),new_low_20=0)
  return dict(symbol=symbol,metrics={'1h':metrics},datasets={'1h':{'quality':{'missing_count':0,'rejected':[]}}},
              return_series_1h=[{'time':i,'value':i} for i in range(40)])

 def test_denominators_closed_prices_and_filter_rejections(self):
  a,b=self.row('A',90,100,10),self.row('B',110,100,-5)
  scan=dict(rows=[a],excluded=[b,{'symbol':'UNKNOWN'}],source='fixture://test',product='spot',as_of=1,finished_at=2,
            config={'timeframes':['1h']},universe={'requested_symbols':['A','B','UNKNOWN']})
  result=summarize(scan,'1h')
  self.assertEqual(result['valid_data_symbols'],2)
  self.assertEqual(result['breadth']['20'],dict(above=1,valid=2,missing=1,percent=50))
  self.assertIsNone(result['breadth']['200']['percent'])
  self.assertEqual(result['equal_weight_return_24h'],2.5)
  self.assertEqual(result['advance_decline_ratio'],1)
  self.assertEqual(result['new_highs_20']['count'],1)
  self.assertEqual(result['rolling_quote_volume'],200)

 def test_correlation_alignment_and_constant_unavailable(self):
  a=[{'time':i,'value':i} for i in range(40)]
  b=[{'time':i,'value':-i*2+3} for i in range(10,50)]
  self.assertAlmostEqual(correlation(a,b)['value'],-1)
  self.assertEqual(correlation(a,b)['observations'],30)
  self.assertIsNone(correlation(a,b[1:])['value'])
  flat=[{'time':i,'value':1} for i in range(40)]
  self.assertIsNone(correlation(a,flat)['value'])

 def test_no_data_is_not_zero_volume_or_false_extremes(self):
  scan=dict(rows=[],excluded=[],source='fixture://test',product='spot',as_of=1,finished_at=2,
            config={'timeframes':['1h']},universe={'requested_symbols':['A']})
  result=summarize(scan,'1h')
  self.assertEqual(result['status'],'unavailable')
  self.assertIsNone(result['rolling_quote_volume'])
  self.assertIsNone(result['new_highs_20']['count'])
  self.assertIsNone(result['equal_weight_return_24h'])
  self.assertEqual(distribution([])['count'],0)
  with self.assertRaises(ValueError):summarize(scan,'4h')


if __name__=='__main__':unittest.main()
