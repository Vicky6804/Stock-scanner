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


def category_performance(data, timeframe, categories=None, source=None):
    """Equal-weight category returns from a user-declared mapping; never an inferred taxonomy."""
    if not categories:
        return dict(status='unavailable',reason='The exchange publishes no authoritative sector/category taxonomy for this universe. '
            'Declare a categories mapping with its source to compute category performance.',categories=[])
    returns={row['symbol']:row['metrics'][timeframe].get('return_24h') for row in data}
    out=[];assigned=set()
    for name,symbols in sorted(categories.items()):
        members=sorted(set(symbols));assigned|=set(members)
        valid=[returns[s] for s in members if numeric(returns.get(s))]
        out.append(dict(category=name,members=len(members),valid=len(valid),missing=len(members)-len(valid),
            equal_weight_return_24h=mean(valid) if valid else None,advances=sum(v>0 for v in valid),declines=sum(v<0 for v in valid),
            best=max(((s,returns[s]) for s in members if numeric(returns.get(s))),key=lambda x:x[1],default=None),
            worst=min(((s,returns[s]) for s in members if numeric(returns.get(s))),key=lambda x:x[1],default=None)))
    return dict(status='ok',source=source,categories=sorted(out,key=lambda c:(c['equal_weight_return_24h'] is None,-(c['equal_weight_return_24h'] or 0))),
        unassigned=sorted(set(returns)-assigned),method='Equal-weight mean of available 24h returns per declared category; symbols outside this scan count as missing. The mapping is a user assumption, not exchange data.')


ADX_STRONG, ADX_RANGE, VOL_LOW, VOL_HIGH = 25, 15, 20, 80  # Market Regime Engine default thresholds


def snapshot_regime(m):
    """Latest-bar labels from scan metrics; no hysteresis, so unlike the Regime Engine this is a snapshot, not a state."""
    close, ema50, align = m.get('closed_price'), m.get('ema_50'), m.get('ema_alignment')
    direction = None
    if numeric(close) and numeric(ema50) and align is not None:
        direction = 'bullish' if align == 1 and close > ema50 else 'bearish' if align == -1 and close < ema50 else 'neutral'
    adx = m.get('adx')
    trend = None if not numeric(adx) else 'strong trend' if adx >= ADX_STRONG else 'range-bound' if adx <= ADX_RANGE else 'weak trend'
    vp = m.get('volatility_percentile')
    volatility = None if not numeric(vp) else 'low' if vp <= VOL_LOW else 'high' if vp >= VOL_HIGH else 'normal'
    return dict(direction=direction, trend=trend, volatility=volatility)


def market_regime(per_symbol, size):
    out = {}
    for dimension in ('direction', 'trend', 'volatility'):
        labels = [r[dimension] for r in per_symbol if r[dimension] is not None]
        counts = {label: labels.count(label) for label in sorted(set(labels))}
        top = max(counts.items(), key=lambda kv: kv[1]) if counts else None
        share = top[1]/len(labels) if top else None
        out[dimension] = dict(counts=counts, valid=len(labels), missing=size-len(labels), dominant=top[0] if top and share >= .6 else 'mixed' if top else None, dominant_share=share)
    return out


def momentum_summary(data, timeframe, size):
    out = {}
    for horizon in ('1h', '4h', '24h', '7d'):
        values = [row['metrics'][timeframe].get('return_'+horizon) for row in data if numeric(row['metrics'][timeframe].get('return_'+horizon))]
        out['positive_'+horizon] = dict(count=sum(v > 0 for v in values), valid=len(values), missing=size-len(values), percent=100*sum(v > 0 for v in values)/len(values) if values else None)
    for key in ('rsi', 'roc_10_pct', 'momentum_score', 'volatility_percentile'):
        values = sorted(row['metrics'][timeframe].get(key) for row in data if numeric(row['metrics'][timeframe].get(key)))
        out['median_'+key] = (values[len(values)//2] if len(values) % 2 else (values[len(values)//2-1]+values[len(values)//2])/2) if values else None
    return out


def summarize(scan, timeframe, categories=None, category_source=None):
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
                      open_interest_change_24h_pct=row['metrics'][timeframe].get('open_interest_change_24h_pct'),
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
                heatmap=[dict(symbol=symbol,return_24h=next((r['return_24h'] for r in rankings if r['symbol']==symbol),None)) for symbol in scan['universe']['requested_symbols']],
                benchmark_conditions=[dict(symbol=row['symbol'],metrics=row['metrics'][timeframe],regime=snapshot_regime(row['metrics'][timeframe])) for row in data if row['symbol'] in ('BTCUSDT','ETHUSDT')],
                symbol_regimes=[dict(symbol=row['symbol'],**snapshot_regime(row['metrics'][timeframe])) for row in data],
                market_regime=market_regime([snapshot_regime(row['metrics'][timeframe]) for row in data],size),
                momentum=momentum_summary(data,timeframe,size),
                correlations=dict(symbols=symbols,matrix=correlation_matrix,method='Pearson correlation of up to 90 timestamp-aligned completed hourly log returns; minimum 30; constant series unavailable. Correlation is not cointegration.'),
                derivatives=derivatives if scan['product']=='perpetual' else [],
                category_performance=category_performance(data,timeframe,categories,category_source),
                methods=['All statistics describe this selected current-universe sample, not global market capitalization or a complete market.',
                         'Breadth uses completed closes and same-timeframe EMAs, with separate valid denominators and unknown counts.',
                         'New highs/lows are completed closes breaking the preceding 20-bar high/low, excluding the current bar from its reference.',
                         'Direction is the sign of equal-weight trailing 24h returns; it is not a regime forecast or a confidence estimate.',
                         'Discretionary scan-filter rejection does not remove otherwise valid market data from this summary.',
                         'Rolling quote volumes are specific to this product and selected universe; spot and perpetual totals are not conflated.',
                         f'Regime snapshot: direction bullish when EMA 20>50>200 and close above EMA 50, bearish when reversed, otherwise neutral; trend strong at ADX>={ADX_STRONG}, range-bound at ADX<={ADX_RANGE}; volatility low/high at own volatility percentile <={VOL_LOW}/>={VOL_HIGH}. Latest completed bar only, without the Regime Engine hysteresis. The market label is dominant only when at least 60% of valid symbols agree, otherwise mixed.',
                         'Market-wide momentum: share of valid symbols with positive returns per horizon and cross-sectional medians; momentum score medians are within-scan ranks.'])


@quant_router.get('/overview/{identifier}')
def overview(identifier: str, timeframe: Interval='1h', categories: str|None=None, category_source: str|None=None):
    """``categories``: optional JSON object {category: [SYMBOL, ...]} declared by the user, with ``category_source``."""
    run=scan_result(identifier)
    if run['status']!='complete':
        raise HTTPException(409,'Overview requires a completed research scan')
    mapping=None
    if categories:
        import json,re
        try:mapping=json.loads(categories)
        except ValueError:raise HTTPException(422,'categories must be a JSON object') from None
        if (not isinstance(mapping,dict) or len(mapping)>50 or any(not isinstance(k,str) or not 0<len(k)<=40 or not isinstance(v,list) or len(v)>200
                or any(not isinstance(x,str) or not re.fullmatch(r'[A-Z0-9]{3,30}',x) for x in v) for k,v in mapping.items())):
            raise HTTPException(422,'categories must map up to 50 names to lists of exchange symbols')
        if not category_source or len(category_source.strip())<5:raise HTTPException(422,'category_source is required with a categories mapping')
    try:
        return dict(summarize(run['result'],timeframe,mapping,category_source),scan_id=identifier)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
