"""Independent causal state machines; confidence means evidence agreement, not profit."""

from app.quant.market_data import adjacent

LABELS = {
    'direction': {-1:'bearish',0:'neutral',1:'bullish'},
    'trend': {0:'range-bound',1:'weak trend',2:'strong trend'},
    'volatility': {-1:'low',0:'normal',1:'high'},
    'volatility_motion': {-1:'contracting',0:'stable',1:'expanding'},
    'liquidity': {-1:'insufficient',0:'deteriorating',1:'healthy'},
}


def candidates(row, states, p):
    slope=row.get('trend_slope_pct');distance=row.get('regime_ema_distance_pct')
    adx=row.get('adx');rank=row.get('volatility_percentile');motion=row.get('volatility_expansion_pct')
    rvol=row.get('volume_quote_rvol');capacity=row.get('volume_capacity_pass')
    direction=None
    if slope is not None and distance is not None:
        if states['direction']==1 and slope>=p.regime_slope_exit and distance>=p.regime_distance_exit:
            direction=1
        elif states['direction']==-1 and slope<=-p.regime_slope_exit and distance<=-p.regime_distance_exit:
            direction=-1
        else:
            direction=1 if slope>=p.regime_slope_enter and distance>=p.regime_distance_enter else -1 if slope<=-p.regime_slope_enter and distance<=-p.regime_distance_enter else 0
    trend=None
    if adx is not None:
        trend=2 if states['trend']==2 and adx>=p.regime_adx_exit else 0 if states['trend']==0 and adx<=p.regime_range_exit else 2 if adx>=p.regime_adx_enter else 0 if adx<=p.regime_range_enter else 1
    volatility=None
    if rank is not None:
        volatility=-1 if states['volatility']==-1 and rank<=p.volatility_low_percentile+p.regime_vol_hysteresis else 1 if states['volatility']==1 and rank>=p.volatility_high_percentile-p.regime_vol_hysteresis else -1 if rank<=p.volatility_low_percentile else 1 if rank>=p.volatility_high_percentile else 0
    volatility_motion=None
    if motion is not None:
        volatility_motion=1 if states['volatility_motion']==1 and motion>=p.regime_motion_exit else -1 if states['volatility_motion']==-1 and motion<=-p.regime_motion_exit else 1 if motion>=p.regime_motion_enter else -1 if motion<=-p.regime_motion_enter else 0
    liquidity=None
    if capacity==0:
        liquidity=-1
    elif capacity==1 and rvol is not None:
        liquidity=0 if states['liquidity']==0 and rvol<p.regime_liquidity_recover else 0 if rvol<p.regime_liquidity_deteriorate else 1
    return dict(direction=direction,trend=trend,volatility=volatility,volatility_motion=volatility_motion,liquidity=liquidity)


def add_regimes(candles,observations,p):
    if len(candles)!=len(observations) or any(c.end_time!=r['end_time'] for c,r in zip(candles,observations)):
        raise ValueError('Regime observations must align with candles')
    states={name:None for name in LABELS}
    pending={name:None for name in LABELS};counts={name:0 for name in LABELS}
    since={name:None for name in LABELS};ages={name:0 for name in LABELS}
    transitions=[];previous=None
    for candle,row in zip(candles,observations):
        gap=previous is not None and not adjacent(previous,candle)
        if gap:
            for name in LABELS:
                if states[name] is not None:
                    transitions.append(dict(dimension=name,previous=states[name],current=None,
                        confirmed_at=candle.end_time,effective_since=candle.end_time,reason='data gap'))
                states[name]=pending[name]=since[name]=None;counts[name]=ages[name]=0
        ema=row.get('trend_ema')
        row['regime_ema_distance_pct']=100*(float(candle.close)/ema-1) if ema else None
        targets=candidates(row,states,p)
        details={}
        for name,target in targets.items():
            old=states[name]
            immediate=name=='liquidity' and target==-1
            if target is None:
                if old is not None:
                    transitions.append(dict(dimension=name,previous=old,current=None,
                        confirmed_at=candle.end_time,effective_since=candle.end_time,reason='unavailable evidence'))
                states[name]=pending[name]=since[name]=None;counts[name]=ages[name]=0
            elif target==old:
                pending[name]=None;counts[name]=0;ages[name]+=1
            else:
                counts[name]=counts[name]+1 if pending[name]==target else 1
                pending[name]=target
                if immediate or counts[name]>=p.regime_persistence:
                    states[name]=target;since[name]=candle.end_time;ages[name]=1
                    transitions.append(dict(dimension=name,previous=old,current=target,
                        confirmed_at=candle.end_time,effective_since=candle.end_time,
                        reason='immediate insufficient capacity' if immediate else 'consecutive candidate confirmations'))
                    pending[name]=None;counts[name]=0
                elif old is not None:
                    ages[name]+=1
            state=states[name]
            row['regime_'+name]=state
            details[name]=dict(value=state,label=LABELS[name].get(state,'unavailable'),
                candidate=target,pending=pending[name],pending_bars=counts[name],since=since[name],
                duration_bars=ages[name],duration_ms=candle.end_time-since[name] if since[name] is not None else None,
                evidence_agreement=1 if state is not None and state==target else 0 if state is not None else None)
        known=[d for d in details.values() if d['value'] is not None]
        # Fraction of dimensions known and currently supporting their held state.
        agreement=sum(d['evidence_agreement'] or 0 for d in details.values())/len(LABELS)
        row.update(regime_evidence=details,regime_evidence_agreement=agreement,
            regime_evidence_coverage=len(known)/len(LABELS),
            regime_inputs={key:row.get(key) for key in ('trend_slope_pct','regime_ema_distance_pct','adx',
                'volatility_percentile','volatility_expansion_pct','volume_quote_rvol',
                'volume_order_participation_pct','volume_capacity_pass')})
        previous=candle
    return transitions
