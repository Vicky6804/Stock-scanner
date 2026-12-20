"""Fixed-universe, timestamp-aligned ranking research. Never historical universe inference."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
import math
from statistics import mean
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.quant.api import candles,quant_router
from app.quant.event_study import forward_label
from app.quant.labs_api import _slots
from app.quant.market_data import adjacent,Candle,CandleQuery,INTERVAL_MS,encoded,utc_ms

ENGINE='cross-sectional-research/2'


class CrossRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    dataset:CandleQuery=Field(default_factory=CandleQuery)
    symbols:list[Annotated[str,Field(pattern=r'^[A-Z0-9]{2,30}$')]]=Field(default_factory=lambda:['ETHUSDT','SOLUSDT'],min_length=2,max_length=10)
    benchmark:str=Field(default='BTCUSDT',pattern=r'^[A-Z0-9]{2,30}$')
    lookbacks:list[Annotated[int,Field(strict=True,ge=1,le=250)]]=Field(default_factory=lambda:[5,20,50],min_length=1,max_length=6)
    horizons:list[Annotated[int,Field(strict=True,ge=1,le=100)]]=Field(default_factory=lambda:[1,5,20],min_length=1,max_length=6)
    ranking:Literal['momentum','relative']='relative'
    top_n:int=Field(default=1,ge=1,le=5,strict=True)
    regression_window:int=Field(default=20,ge=5,le=100,strict=True)
    min_quote_volume:Decimal=Field(default=Decimal('100000'),ge=0,le=Decimal('1e12'))
    order_quote:Decimal=Field(default=Decimal('1000'),gt=0,le=Decimal('1e9'))
    max_participation_pct:Decimal=Field(default=Decimal('1'),gt=0,le=100)
    fee_bps_per_side:Decimal=Field(default=Decimal('10'),ge=0,le=200)
    slippage_bps_per_side:Decimal=Field(default=Decimal('5'),ge=0,le=1000)

    @model_validator(mode='after')
    def bounds(self):
        if not self.dataset.closed_only or self.dataset.limit>1000:
            raise ValueError('Cross-sectional studies require closed candles and at most 1000 bars')
        if len(set(self.symbols))!=len(self.symbols) or self.benchmark in self.symbols:
            raise ValueError('Universe must be unique and exclude the benchmark')
        if self.top_n>len(self.symbols):raise ValueError('Top group exceeds universe size')
        self.lookbacks=sorted(set(self.lookbacks));self.horizons=sorted(set(self.horizons))
        return self


def ranks(values):
    """Descending average ranks, exact equal-value ties; no ticker tie breaker."""
    ordered=sorted(values,reverse=True)
    return [mean(i+1 for i,v in enumerate(ordered) if v==value) for value in values]


def pearson(left,right):
    if len(left)<3:return None
    scale_a=max(abs(value) for value in left);scale_b=max(abs(value) for value in right)
    if not scale_a or not scale_b:return None
    left=[value/scale_a for value in left];right=[value/scale_b for value in right]
    a,b=mean(left),mean(right)
    covariance=sum((x-a)*(y-b) for x,y in zip(left,right))
    va=sum((x-a)**2 for x in left);vb=sum((y-b)**2 for y in right)
    if math.sqrt(va)*scale_a<=math.sqrt(len(left))*1e-12 or math.sqrt(vb)*scale_b<=math.sqrt(len(right))*1e-12:return None
    denominator=math.sqrt(va*vb)
    return max(-1,min(1,covariance/denominator)) if denominator else None


def contiguous(series,index,length,duration):
    if index<length:return None
    window=series[index-length:index+1]
    if any(not adjacent(a,b) or b.end_time-b.open_time!=duration for a,b in zip(window,window[1:])):return None
    return window


def cross_study(data,request):
    duration=INTERVAL_MS[request.dataset.interval]
    symbols=request.symbols;benchmark=request.benchmark
    positions={symbol:{c.end_time:i for i,c in enumerate(bars)} for symbol,bars in data.items()}
    times=sorted({c.end_time for bars in data.values() for c in bars})
    needed=max(max(request.lookbacks),request.regression_window)
    timeline=[];cohorts={str(h):[] for h in request.horizons}
    for timestamp in times:
        features={};excluded={}
        b_index=positions.get(benchmark,{}).get(timestamp)
        b_window=contiguous(data[benchmark],b_index,needed,duration) if b_index is not None else None
        for symbol in symbols:
            index=positions.get(symbol,{}).get(timestamp)
            window=contiguous(data[symbol],index,needed,duration) if index is not None else None
            if b_window is None or window is None:
                excluded[symbol]='missing aligned contiguous lookback or benchmark warm-up'
                continue
            current=window[-1]
            participation=100*request.order_quote/current.quote_volume if current.quote_volume else None
            if current.quote_volume<request.min_quote_volume or participation is None or participation>request.max_participation_pct:
                excluded[symbol]='mandatory quote-volume/order participation gate'
                continue
            momentum={str(h):float(100*(current.close/window[-h-1].close-1)) for h in request.lookbacks}
            relative={str(h):float(100*((current.close/window[-h-1].close)/(b_window[-1].close/b_window[-h-1].close)-1)) for h in request.lookbacks}
            a=[math.log(float(y.close/x.close)) for x,y in zip(window[-request.regression_window-1:],window[-request.regression_window:])]
            b=[math.log(float(y.close/x.close)) for x,y in zip(b_window[-request.regression_window-1:],b_window[-request.regression_window:])]
            am,bm=mean(a),mean(b);variance=sum((v-bm)**2 for v in b)
            beta=sum((x-am)*(y-bm) for x,y in zip(a,b))/variance if variance>len(b)*1e-24 else None
            if any(not math.isfinite(v) for v in list(momentum.values())+list(relative.values())+a+b+([beta] if beta is not None else [])):
                raise ValueError('Cross-sectional statistics exceed finite precision')
            features[symbol]=dict(momentum_pct=momentum,relative_pct=relative,
                score=mean((momentum if request.ranking=='momentum' else relative).values()),
                correlation=pearson(a,b),beta=beta,regression_observations=len(a),
                order_participation_pct=str(participation),quote_volume=str(current.quote_volume))
        panel=dict(decision_time=timestamp,eligible=len(features)==len(symbols),valid_symbols=len(features),
                   requested_symbols=len(symbols),excluded=excluded,rankings=[],forward_exclusions={},benchmark_outcomes={})
        timeline.append(panel)
        if not panel['eligible']:continue
        values=[features[s]['score'] for s in symbols];average_ranks=ranks(values)
        ordered=sorted(values,reverse=True);top=ordered[request.top_n-1];bottom=ordered[-request.top_n]
        for symbol,rank in zip(symbols,average_ranks):
            row=dict(symbol=symbol,**features[symbol],rank=rank,percentile=(len(symbols)-rank)/(len(symbols)-1),
                     top=features[symbol]['score']>=top,bottom=features[symbol]['score']<=bottom,outcomes={})
            panel['rankings'].append(row)
        panel['rankings'].sort(key=lambda row:(row['rank'],row['symbol']))
        for horizon in request.horizons:
            labels={};reasons={}
            for symbol in symbols+[benchmark]:
                label,reason=forward_label(data[symbol],positions[symbol][timestamp],horizon,
                    request.fee_bps_per_side,request.slippage_bps_per_side)
                labels[symbol]=label
                if reason:reasons[symbol]=reason
            panel['forward_exclusions'][str(horizon)]=reasons
            panel['benchmark_outcomes'][str(horizon)]=dict(label=labels[benchmark],unavailable_reason=reasons.get(benchmark))
            for row in panel['rankings']:
                row['outcomes'][str(horizon)]=dict(label=labels[row['symbol']],unavailable_reason=reasons.get(row['symbol']),
                    complete_panel=not reasons)
            if reasons:continue # Label missingness never changes the original decision ranking.
            net={s:labels[s]['cost_adjusted_return_pct'] for s in symbols}
            top_mean=mean(net[r['symbol']] for r in panel['rankings'] if r['top'])
            bottom_mean=mean(net[r['symbol']] for r in panel['rankings'] if r['bottom'])
            cohorts[str(horizon)].append(dict(decision_time=timestamp,top_mean_net_pct=top_mean,bottom_mean_net_pct=bottom_mean,
                universe_mean_net_pct=mean(net.values()),benchmark_net_pct=labels[benchmark]['cost_adjusted_return_pct'],
                top_minus_bottom_pp=top_mean-bottom_mean,
                information_coefficient=pearson(values,[net[s] for s in symbols]),
                rank_information_coefficient=pearson(average_ranks,ranks([net[s] for s in symbols]))))
    summaries={}
    for horizon,rows in cohorts.items():
        fields=['top_mean_net_pct','bottom_mean_net_pct','universe_mean_net_pct','benchmark_net_pct','top_minus_bottom_pp','information_coefficient','rank_information_coefficient']
        summaries[horizon]=dict(complete_decisions=len(rows),
            excluded_forward_panels=sum(p['eligible'] for p in timeline)-len(rows),
            means={key:mean(r[key] for r in rows if r[key] is not None) if any(r[key] is not None for r in rows) else None for key in fields},
            ic_valid_decisions=sum(r['information_coefficient'] is not None for r in rows))
    return dict(timeline=timeline,cohorts=cohorts,summary=summaries,
                eligible_decisions=sum(p['eligible'] for p in timeline),total_decisions=len(timeline))


@quant_router.post('/labs/cross-sectional')
def cross_lab(request:CrossRequest):
    from app.quant.market_data import use_calendar;use_calendar(request.dataset.product)
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Two research studies are already running')
    try:
        try:start,end=request.dataset.bounds(utc_ms())
        except ValueError as error:raise HTTPException(422,str(error)) from None
        if (end-start+INTERVAL_MS[request.dataset.interval]-1)//INTERVAL_MS[request.dataset.interval]>1001:
            raise HTTPException(422,'Cross-sectional window exceeds 1000 bars')
        query=request.dataset.model_copy(update={'symbol':request.benchmark,'start':start,'end':end})
        datasets={};errors={}
        def collect(symbol):
            try:return symbol,candles(query.model_copy(update={'symbol':symbol})),None
            except HTTPException as error:return symbol,None,dict(status=error.status_code,detail=error.detail)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for symbol,dataset,error in pool.map(collect,request.symbols+[request.benchmark]):
                if dataset is not None:datasets[symbol]=dataset
                else:errors[symbol]=error
        data={s:[Candle.model_validate(c) for c in datasets[s]['bars']] if s in datasets else [] for s in request.symbols+[request.benchmark]}
        effective=request.model_copy(update={'dataset':query.model_copy(update={'refresh':False})})
        try:research=cross_study(data,effective)
        except ValueError as error:raise HTTPException(422,str(error)) from None
        identity=dict(engine=ENGINE,settings=effective.model_dump(mode='json'),
            datasets={s:d['dataset_hash'] for s,d in sorted(datasets.items())},unavailable_symbols=sorted(errors))
        return dict(engine=ENGINE,status='partial' if errors else 'ok',calculated_at=utc_ms(),
            analysis_hash=hashlib.sha256(encoded(identity).encode()).hexdigest(),settings=effective.model_dump(mode='json'),
            datasets=datasets,errors=errors,research=research,methods=[
                'Fixed user-selected universe, not historical exchange membership. Current selection may introduce survivorship bias.',
                'Every ranking requires all requested assets and benchmark at the same completed candle time with contiguous trailing history and asset capacity gates. Missing data never silently shrinks the universe.',
                'Score is the equal-weight mean of configured trailing price returns or geometric benchmark-relative returns, in percent. Average ranks preserve exact ties; top/bottom cutoff ties expand both groups and may overlap.',
                'Beta is OLS covariance with benchmark divided by benchmark variance on aligned log returns; correlation is Pearson, not cointegration. Constant references are unavailable.',
                'Labels enter at next contiguous open with explicit per-side fees/slippage. Future missingness cannot change decision rankings. Summary panels require complete forward paths for all assets and benchmark.',
                'Top/bottom are descriptive equal-weight averages of asset outcome labels. Their difference is percentage points, not an executed long/short portfolio. IC and rank IC require at least three assets and nonconstant values.',
                'Overlapping outcomes and repeated parameter selection are exploratory. No multiple-testing correction, funding, leverage, account execution or historical book model is included.'])
    finally:_slots.release()
