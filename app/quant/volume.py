"""Causal candle participation; no historical book or fill assumptions."""
from decimal import Decimal
import math
from statistics import mean

from app.quant.market_data import INTERVAL_MS
from app.quant.market_data import adjacent

ZERO = Decimal(0)
DAY = 86400000


def candle_profile(bars, bins):
    """Approximation: assign each whole candle's base volume at typical price."""
    lower=min(c.low for c in bars);upper=max(c.high for c in bars)
    width=(upper-lower)/bins if upper>lower else ZERO
    volumes=[ZERO for _ in range(bins if width else 1)]
    for candle in bars:
        typical=(candle.high+candle.low+candle.close)/3
        index=min(bins-1,max(0,int((typical-lower)/width))) if width else 0
        volumes[index]+=candle.base_volume
    total=sum(volumes,ZERO)
    poc=volumes.index(max(volumes)) if total else None # lower bin wins ties
    levels=[dict(lower=str(lower+i*width),upper=str(lower+(i+1)*width) if width else str(upper),
                 base_volume=str(value)) for i,value in enumerate(volumes)]
    return dict(approximation=True,method='Whole candle base volume assigned at HLC/3; not trade-level volume at price.',
                start=bars[0].open_time,end=bars[-1].end_time,total_base_volume=str(total),bins=levels,
                poc_price=str(lower+(Decimal(poc)+Decimal('.5'))*width) if poc is not None and width else str(lower) if poc is not None else None,
                poc_base_fraction=float(volumes[poc]/total) if poc is not None else None)


def add_volume(candles,observations,interval,p):
    if len(candles)!=len(observations) or any(c.end_time!=r['end_time'] for c,r in zip(candles,observations)):
        raise ValueError('Volume observations must align with candles')
    duration=INTERVAL_MS[interval]
    anchor=p.volume_anchor_ms or (candles[0].open_time if candles else None)
    anchor_seen=False
    anchor_valid=False
    anchor_base=anchor_quote=ZERO
    previous=None
    segment=[];typicals=[];flows=[];positive=[];negative=[];slots={}
    obv=ad=ZERO
    latest_profile=None
    for candle,row in zip(candles,observations):
        if previous is None or not adjacent(previous,candle):
            segment=[];typicals=[];flows=[];positive=[];negative=[];slots={};obv=ad=ZERO
            if anchor_seen:
                anchor_valid=False
        typical=(candle.high+candle.low+candle.close)/3
        prev_typical=typicals[-1] if typicals else None
        flow=typical*candle.base_volume
        positive.append(flow if prev_typical is not None and typical>prev_typical else ZERO)
        negative.append(flow if prev_typical is not None and typical<prev_typical else ZERO)
        multiplier=(2*candle.close-candle.low-candle.high)/(candle.high-candle.low) if candle.high>candle.low else ZERO
        flows.append(multiplier*candle.base_volume)
        ad+=flows[-1]
        if segment:
            obv+=candle.base_volume*(1 if candle.close>segment[-1].close else -1 if candle.close<segment[-1].close else 0)
        prior_volumes=[float(c.base_volume) for c in segment[-p.volume_window:]]
        base_mean=mean(prior_volumes) if len(prior_volumes)==p.volume_window else None
        quote_prior=[float(c.quote_volume) for c in segment[-p.volume_window:]]
        quote_mean=mean(quote_prior) if len(quote_prior)==p.volume_window else None
        prior_slot=slots.get(candle.open_time%DAY,[])
        tod_available=duration<DAY and DAY%duration==0 and len(prior_slot)>=p.volume_tod_sessions
        tod_mean=mean(prior_slot[-p.volume_tod_sessions:]) if tod_available else None
        if candle.open_time==anchor:
            anchor_seen=anchor_valid=True
        if anchor_valid:
            anchor_base+=candle.base_volume;anchor_quote+=candle.quote_volume
        anchored=anchor_quote/anchor_base if anchor_valid and anchor_base else None
        segment.append(candle);typicals.append(typical)
        n=len(segment)
        window=segment[-p.volume_window:]
        total_base=sum((c.base_volume for c in window),ZERO)
        plus=sum(positive[-p.volume_window:],ZERO);minus=sum(negative[-p.volume_window:],ZERO)
        mfi=float(100*plus/(plus+minus)) if n>p.volume_window and plus+minus else None
        profile=candle_profile(segment[-p.volume_profile_window:],p.volume_profile_bins) if n>=p.volume_profile_window else None
        latest_profile=profile
        poc=Decimal(profile['poc_price']) if profile and profile['poc_price'] is not None else None
        quote=candle.quote_volume
        participation=Decimal(str(p.volume_order_quote))/quote*100 if quote else None
        passes=bool(quote>=Decimal(str(p.volume_min_quote)) and participation is not None and
                    participation<=Decimal(str(p.volume_max_participation_pct)))
        row.update(volume_base=float(candle.base_volume),volume_quote=float(quote),
            volume_obv=float(obv),volume_ad=float(ad),
            volume_cmf=float(sum(flows[-p.volume_window:],ZERO)/total_base) if n>=p.volume_window and total_base else None,
            volume_mfi=mfi,
            volume_base_rvol=float(candle.base_volume)/base_mean if base_mean else None,
            volume_quote_rvol=float(quote)/quote_mean if quote_mean else None,
            volume_tod_rvol=float(quote)/tod_mean if tod_mean else None,
            volume_acceleration_pct=100*(float(quote)/float(previous.quote_volume)-1)
                if previous and n>1 and previous.quote_volume else None,
            volume_anchored_vwap=float(anchored) if anchored else None,
            volume_anchor_time=anchor,volume_anchor_available=anchor_valid,
            volume_distance_anchor_pct=float(100*(candle.close/anchored-1)) if anchored else None,
            volume_session_vwap=row.get('vwap'),
            volume_profile_poc=float(poc) if poc else None,
            volume_profile_concentration_pct=100*profile['poc_base_fraction'] if profile and profile['poc_base_fraction'] is not None else None,
            volume_distance_poc_pct=float(100*(candle.close/poc-1)) if poc else None,
            volume_order_participation_pct=float(participation) if participation is not None else None,
            volume_capacity_pass=int(passes))
        if any(isinstance(v,float) and not math.isfinite(v) for v in row.values()):
            raise ValueError('Volume measurement exceeds finite precision')
        slots.setdefault(candle.open_time%DAY,[]).append(float(quote))
        previous=candle
    return latest_profile
