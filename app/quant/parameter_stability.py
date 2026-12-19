"""Conservative tested-neighborhood selection on training objectives only.

Numeric scalar axes use adjacent distinct values in numeric order; other axes
use every alternative categorical choice. No score is interpolated into a hole.
This is local parameter sensitivity, not temporal or out-of-sample stability.
"""
from decimal import Decimal,InvalidOperation

from pydantic import Field

from app.quant.portfolio_ledger import LedgerError,decimal_math,digest,text
from app.quant.strategy_rules import StrictModel
from app.quant.walk_forward import choose_training_candidate

STABILITY_ENGINE='tested-parameter-neighborhood/1'


class RobustRegionPolicy(StrictModel):
    min_neighbors:int=Field(default=2,ge=1,le=300,strict=True)
    max_score_range:Decimal=Field(default=Decimal('10'),ge=0,le=1000000)
    min_worst_score:Decimal|None=Field(default=Decimal('0'),ge=-1000000,le=1000000)


def scalar_number(value):
    if value is None or isinstance(value,(bool,list)):return None
    try:result=Decimal(str(value))
    except (InvalidOperation,ValueError):return None
    return result if result.is_finite() else None


def stability_axes(dimensions):
    axes=[]
    for dimension in dimensions:
        values=dimension['values'];numbers=[scalar_number(v) for v in values]
        numeric=all(n is not None for n in numbers)
        unique=sorted(set(numbers)) if numeric else list(dict.fromkeys(digest(v) for v in values))
        keys=numbers if numeric else [digest(v) for v in values]
        mapping=[unique.index(v) for v in keys]
        representatives=[values[mapping.index(i)] for i in range(len(unique))]
        neighbors=[]
        for i in range(len(unique)):
            neighbors.append([j for j in (i-1,i+1) if 0<=j<len(unique)] if numeric else [j for j in range(len(unique)) if j!=i])
        axes.append(dict(path=dimension['path'],geometry='adjacent_distinct_numeric' if numeric else 'all_categorical_alternatives',
            mapping=mapping,values=representatives,neighbors=neighbors))
    return axes


def point_key(rank,dimensions,axes):
    total=1
    for d in dimensions:total*=len(d['values'])
    if isinstance(rank,bool) or not isinstance(rank,int) or not 0<=rank<total:raise LedgerError('Stability configuration rank lies outside declared space')
    # Local mixed-radix decode accepts the recorded JSON dimensions.
    indices=[]
    for d in reversed(dimensions):indices.append(rank%len(d['values']));rank//=len(d['values'])
    return tuple(a['mapping'][i] for a,i in zip(axes,reversed(indices)))


def adjacent_points(point,axes):
    neighbors=[]
    for axis_index,axis in enumerate(axes):
        for choice in axis['neighbors'][point[axis_index]]:
            other=list(point);other[axis_index]=choice;neighbors.append(tuple(other))
    return neighbors


@decimal_math
def analyze_stability(configurations,dimensions,selection,policy):
    if not 1<=len(dimensions)<=6 or len(configurations)>32:raise LedgerError('Stability analysis exceeds optimizer bounds')
    axes=stability_axes(dimensions);points={};scored={};regions=[]
    for row in configurations:
        key=point_key(row['cartesian_rank'],dimensions,axes)
        points.setdefault(key,[]).append(row)
        if row['status']=='completed':
            result=choose_training_candidate([{k:row[k] for k in ('request_id','candidate','status','summary','trades')}],selection)['candidates'][0]
            if result['eligible']:
                score=Decimal(result['score'])
                if not score.is_finite():raise LedgerError('Stability objective must be finite')
                if key in scored and (scored[key]['score']!=score or scored[key]['row']['content_hash']!=row['content_hash']):
                    raise LedgerError('Conflicting evidence for the same parameter coordinate')
                scored[key]=dict(score=score,row=row)
    for point,source in sorted(points.items()):
        center=scored.get(point);neighbors=adjacent_points(point,axes);required=[point,*neighbors];values=[];evidence=[]
        for key in required:
            known=scored.get(key)
            assignments={axis['path']:axis['values'][i] for axis,i in zip(axes,key)}
            evidence.append(dict(assignments=assignments,available=known is not None,score=text(known['score']) if known else None,
                training_request_id=known['row']['request_id'] if known else None,
                attempted_indices=[r['index'] for r in points.get(key,[])],
                unavailable_reason=None if known else 'No verified gate-eligible training outcome at this declared coordinate'))
            if known:values.append(known['score'])
        full=len(values)==len(required);worst=min(values) if full else None;spread=max(values)-min(values) if full else None
        reason=None
        if center is None:reason='Center has no verified gate-eligible training outcome'
        elif len(neighbors)<policy.min_neighbors:reason='Too few distinct neighbors in the declared domain'
        elif not full:reason='Required neighbor evidence is missing, failed or gate-ineligible'
        elif spread>policy.max_score_range:reason='Neighborhood score range exceeds the declared stability gate'
        elif policy.min_worst_score is not None and worst<policy.min_worst_score:reason='Worst neighborhood score is below the declared gate'
        representative=center['row'] if center else source[0]
        regions.append(dict(center_index=representative['index'],candidate=representative.get('candidate'),
            assignments={a['path']:a['values'][i] for a,i in zip(axes,point)},
            center_score=text(center['score']) if center else None,required_neighbors=len(neighbors),
            verified_neighbors=sum(key in scored for key in neighbors),coverage_complete=full,
            worst_score=text(worst) if worst is not None else None,score_range=text(spread) if spread is not None else None,
            mean_score=text(sum(values)/len(values)) if full else None,eligible=reason is None,reason=reason,evidence=evidence))
    eligible=sorted((r for r in regions if r['eligible']),key=lambda r:(-Decimal(r['worst_score']),Decimal(r['score_range']),
        -Decimal(r['mean_score']),r['candidate']['strategy_id'],r['candidate']['version'],r['candidate']['content_hash']))
    selected=eligible[0] if eligible else None
    return dict(engine=STABILITY_ENGINE,policy=policy.model_dump(mode='json'),axes=[{k:v for k,v in a.items() if k!='mapping'} for a in axes],
        regions=regions,selected=selected['candidate'] if selected else None,
        selected_center_index=selected['center_index'] if selected else None,selected_score=selected['worst_score'] if selected else None,
        objective=selection.objective,
        tie_policy='Highest worst-neighborhood objective, lowest score range, highest mean, then ascending saved strategy ID/version/content hash',
        limitations=['Local training parameter neighborhoods only; not temporal, regime, cross-symbol or out-of-sample stability.',
            'Every required neighbor must have a verified gate-eligible outcome. Missing cells are not interpolated or scored as zero.',
            'Numeric scalar neighbors are adjacent distinct declared values; categorical and numeric-pair choices require every alternative on that axis.',
            'Full local coverage does not imply full Cartesian coverage. Diagonal and more distant interactions can remain untested.',
            'The declared domain and stability thresholds are research assumptions; expanding the domain can change neighborhood eligibility.',
            'Selecting a stable neighborhood does not correct repeated-testing bias, validate future profitability or authorize deployment.'])
