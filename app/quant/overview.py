"""Cross-sectional evidence with explicit universe scope, denominators and missingness."""
import math
from statistics import mean

from fastapi import HTTPException, Query

from app.quant.api import quant_router
from app.quant.market_data import Interval
from app.quant.scanner import scan_result


def numeric(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def correlation(left, right, minimum=30):
    a={row['time']:row['value'] for row in left if numeric(row.get('value'))}
    b={row['time']:row['value'] for row in right if numeric(row.get('value'))}
    times=sorted(a.keys() & b.keys())
    if len(times)<minimum:
        return dict(value=None,observations=len(times),reason=f'At least {minimum} aligned returns required')
    av,bv=mean(a[t] for t in times),mean(b[t] for t in times)
    covariance=sum((a[t]-av)*(b[t]-bv) for t in times)
    variance_a=sum((a[t]-av)**2 for t in times)
    variance_b=sum((b[t]-bv)**2 for t in times)
    denominator=math.sqrt(variance_a*variance_b)
    return dict(value=max(-1,min(1,covariance/denominator)) if denominator else None,
                observations=len(times),reason=None if denominator else 'Constant return series',
                first_return=times[0],last_return=times[-1])


def distribution(values):
    values=sorted(value for value in values if numeric(value))
    if not values:
        return dict(count=0,mean=None,minimum=None,maximum=None,median=None)
    middle=len(values)//2
    median=values[middle] if len(values)%2 else (values[middle-1]+values[middle])/2
    return dict(count=len(values),mean=mean(values),minimum=values[0],maximum=values[-1],median=median)


def summarize(scan, timeframe):
    if timeframe not in scan['config']['timeframes']:
        raise ValueError('This scan did not collect the requested feature timeframe')
    observations=[row for row in scan['rows']+scan['excluded'] if row.get('metrics')]
    observations=list({row['symbol']:row for row in observations}.values())
    size=len(scan['universe']['requested_symbols'])
    def usable(row):
        quality=row.get('datasets',{}).get(timeframe,{}).get('quality',{})
        return quality.get('missing_count')==0 and not quality.get('rejected')
    data=[row for row in observations if usable(row)]
    breadth={}
    for period in (20,50,200):
        valid=[row['metrics'][timeframe] for row in data if numeric(row['metrics'][timeframe].get('closed_price'))
               and numeric(row['metrics'][timeframe].get('ema_'+str(period)))]
        count=sum(row['closed_price']>row['ema_'+str(period)] for row in valid)
        breadth[str(period)]=dict(above=count,valid=len(valid),missing=size-len(valid),percent=100*count/len(valid) if valid else None)
    returns=[row['metrics'][timeframe].get('return_24h') for row in data]
    available=[value for value in returns if numeric(value)]
    advances=sum(value>0 for value in available);declines=sum(value<0 for value in available)
    rankings=sorted([dict(symbol=row['symbol'],return_24h=row['metrics'][timeframe]['return_24h']) for row in data
                     if numeric(row['metrics'][timeframe].get('return_24h'))],key=lambda r:r['return_24h'],reverse=True)
    symbols=[row['symbol'] for row in data]
    correlation_matrix=[]
    for left in data:
        correlation_matrix.append([correlation(left.get('return_series_1h',[]),right.get('return_series_1h',[])) for right in data])
    derivatives=[dict(symbol=row['symbol'],funding_rate=row['metrics'][timeframe].get('funding_rate'),
                      open_interest=row['metrics'][timeframe].get('open_interest'),
                      timestamps=row.get('derivative_times',{})) for row in data]
    avg_return=mean(available) if available else None
    high_values=[row['metrics'][timeframe].get('new_high_20') for row in data if row['metrics'][timeframe].get('new_high_20') is not None]
    low_values=[row['metrics'][timeframe].get('new_low_20') for row in data if row['metrics'][timeframe].get('new_low_20') is not None]
    volumes=[row['metrics'][timeframe]['quote_volume_24h'] for row in data if numeric(row['metrics'][timeframe].get('quote_volume_24h'))]
    return dict(status='ok' if data else 'unavailable',source=scan['source'],product=scan['product'],as_of=scan['as_of'],
                finished_at=scan['finished_at'],timeframe=timeframe,universe=scan['universe'],
                scoped_symbols=size,valid_data_symbols=len(data),missing_data_symbols=size-len(data),
                direction='positive trailing return' if avg_return is not None and avg_return>0 else 'negative trailing return' if avg_return is not None and avg_return<0 else 'flat' if avg_return==0 else None,
                equal_weight_return_24h=avg_return,breadth=breadth,
                advances=advances,declines=declines,unchanged=len(available)-advances-declines,
                advance_decline_ratio=advances/declines if declines else None,
                new_highs_20=dict(count=sum(value==1 for value in high_values) if high_values else None,valid=len(high_values),missing=size-len(high_values)),
                new_lows_20=dict(count=sum(value==1 for value in low_values) if low_values else None,valid=len(low_values),missing=size-len(low_values)),
                volume_distribution=distribution(row['metrics'][timeframe].get('volume_ratio') for row in data),
                volatility_distribution=distribution(row['metrics'][timeframe].get('realized_volatility_20_pct') for row in data),
                rolling_quote_volume=sum(volumes) if volumes else None,
                strongest=rankings[:5],weakest=list(reversed(rankings[-5:])),
                benchmark_conditions=[dict(symbol=row['symbol'],metrics=row['metrics'][timeframe]) for row in data if row['symbol'] in ('BTCUSDT','ETHUSDT')],
                correlations=dict(symbols=symbols,matrix=correlation_matrix,method='Pearson correlation of up to 90 timestamp-aligned completed hourly log returns; minimum 30; constant series unavailable. Correlation is not cointegration.'),
                derivatives=derivatives if scan['product']=='perpetual' else [],
                methods=['All statistics describe this selected current-universe sample, not global market capitalization or a complete market.',
                         'Breadth uses completed closes and same-timeframe EMAs, with separate valid denominators and unknown counts.',
                         'New highs/lows are completed closes breaking the preceding 20-bar high/low, excluding the current bar from its reference.',
                         'Direction is the sign of equal-weight trailing 24h returns; it is not a regime forecast or a confidence estimate.',
                         'Discretionary scan-filter rejection does not remove otherwise valid market data from this summary.',
                         'Rolling quote volumes are specific to this product and selected universe; spot and perpetual totals are not conflated.'])


@quant_router.get('/overview/{identifier}')
def overview(identifier: str, timeframe: Interval='1h'):
    run=scan_result(identifier)
    if run['status']!='complete':
        raise HTTPException(409,'Overview requires a completed research scan')
    try:
        return dict(summarize(run['result'],timeframe),scan_id=identifier)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
