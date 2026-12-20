"""Objective swings and break events, emitted only when confirmation is known."""
import math
from app.quant.market_data import adjacent


def confirmed_structure(candles, left=2, right=2):
    if min(left,right)<1:
        raise ValueError('Swing confirmation requires positive left and right windows')
    highs, lows, output = [], [], []
    last_bos = None
    for i, candle in enumerate(candles):
        pivots = []
        if i >= left+right:
            p = i-right
            window = [j for j in range(p-left,p+right+1) if j != p]
            for side, history in (('high',highs),('low',lows)):
                price = getattr(candles[p],side)
                confirmed = all(price>candles[j].high for j in window) if side=='high' else all(price<candles[j].low for j in window)
                if confirmed:
                    history.append(price)
                    pivots.append(dict(side=side,price=str(price),pivot_time=candles[p].open_time,
                                       confirmed_at=candle.end_time))
        hh = int(highs[-1]>highs[-2]) if len(highs)>=2 else None
        lh = int(highs[-1]<highs[-2]) if len(highs)>=2 else None
        hl = int(lows[-1]>lows[-2]) if len(lows)>=2 else None
        ll = int(lows[-1]<lows[-2]) if len(lows)>=2 else None
        up = int(i>0 and candles[i-1].close<=highs[-1]<candle.close) if highs else None
        down = int(i>0 and candles[i-1].close>=lows[-1]>candle.close) if lows else None
        choch_up = int(bool(up) and last_bos==-1)
        choch_down = int(bool(down) and last_bos==1)
        if up:
            last_bos = 1
        elif down:
            last_bos = -1
        direction = (1 if hh and hl else -1 if lh and ll else 0) if None not in (hh,lh,hl,ll) else None
        output.append(dict(pivot_events=pivots,higher_high=hh,lower_high=lh,higher_low=hl,lower_low=ll,
            last_swing_high=float(highs[-1]) if highs else None,last_swing_low=float(lows[-1]) if lows else None,
            structure_direction=direction,bos_up=up,bos_down=down,choch_up=choch_up,choch_down=choch_down,
            last_bos_direction=last_bos))
    return output


def add_structure_context(candles, observations, parameters):
    """Freeze ATR zones at actual pivot confirmation and track later zone breaks."""
    if len(candles)!=len(observations) or any(c.end_time!=r['end_time'] for c,r in zip(candles,observations)):
        raise ValueError('Structure observations must align with candles')
    support=resistance=None
    pending={'up':None,'down':None}
    previous=None;previous_direction=None
    for candle,row in zip(candles,observations):
        if previous is None or not adjacent(previous,candle):
            support=resistance=None;pending={'up':None,'down':None};previous_direction=None
        events=[]
        # Existing breaks retain their original zones even if a new pivot confirms.
        for side,active in list(pending.items()):
            if active is None:continue
            active['age']+=1
            if active['age']>parameters.retest_bars:
                events.append(dict(kind='expired',side=side,confirmed_at=candle.end_time,**active))
                pending[side]=None
                continue
            low,high=float(candle.low),float(candle.high);close=float(candle.close)
            retest=low<=active['upper'] and close>active['upper'] if side=='up' else high>=active['lower'] and close<active['lower']
            failed=close<active['lower'] if side=='up' else close>active['upper']
            if retest or failed:
                events.append(dict(kind='retest' if retest else 'failure',side=side,confirmed_at=candle.end_time,**active))
                pending[side]=None
        for pivot in row['pivot_events']:
            atr=row.get('research_atr')
            price=float(pivot['price'])
            zone=dict(center=price,lower=max(0,price-parameters.structure_zone_atr*atr),
                upper=price+parameters.structure_zone_atr*atr,pivot_time=pivot['pivot_time'],
                confirmed_at=pivot['confirmed_at'],atr_at_confirmation=atr) if atr is not None else None
            if pivot['side']=='low':support=zone
            else:resistance=zone
        breaks={}
        for side,zone in [('up',resistance),('down',support)]:
            known=zone is not None and previous is not None and adjacent(previous,candle)
            broke=bool(float(previous.close)<=zone['upper']<float(candle.close)) if known and side=='up' else bool(float(previous.close)>=zone['lower']>float(candle.close)) if known else None
            breaks[side]=int(broke) if broke is not None else None
            if broke and pending[side] is None:
                pending[side]=dict(lower=zone['lower'],upper=zone['upper'],zone_pivot_time=zone['pivot_time'],
                    zone_confirmed_at=zone['confirmed_at'],break_time=candle.end_time,age=0)
                events.append(dict(kind='break',side=side,confirmed_at=candle.end_time,**pending[side]))
        direction=row['structure_direction']
        transition=int(direction!=previous_direction) if direction is not None and previous_direction is not None else None
        row.update(structure_support_zone=support,structure_resistance_zone=resistance,structure_zone_events=events,
            structure_support_lower=support['lower'] if support else None,structure_support_upper=support['upper'] if support else None,
            structure_resistance_lower=resistance['lower'] if resistance else None,structure_resistance_upper=resistance['upper'] if resistance else None,
            structure_zone_break_up=breaks['up'],structure_zone_break_down=breaks['down'],structure_transition=transition)
        for side in ('up','down'):
            for kind in ('retest','failure'):
                row['structure_zone_'+kind+'_'+side]=int(any(e['side']==side and e['kind']==kind for e in events))
        if any(isinstance(value,float) and not math.isfinite(value) for value in row.values()):
            raise ValueError('Structure measurement exceeds finite precision')
        previous=candle;previous_direction=direction
    return observations
