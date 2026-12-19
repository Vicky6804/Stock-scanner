"""Seeded finite-domain Gaussian-process expected-improvement proposals.

Only earlier eligible training scores enter the surrogate. A fixed declared
pool bounds acquisition work; rejected attempts still consume the job budget.
Financial accounting remains Decimal in the shared executor, not in this model.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
from math import erfc, exp, isfinite, pi, prod, sqrt
from random import Random
from typing import Literal

from pydantic import Field, model_validator

from app.quant.parameter_search import ParameterDimension, decode_rank, parameter_target
from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.strategy_rules import StrictModel

BAYESIAN_ENGINE='finite-gaussian-process-ei/1'
LENGTH_SCALE=.35
NOISE=1e-6
IMPROVEMENT_MARGIN=.01


class BayesianSearchPlan(StrictModel):
    method:Literal['bayesian']='bayesian'
    dimensions:list[ParameterDimension]=Field(min_length=1,max_length=6)
    max_candidates:int=Field(default=16,ge=1,le=32,strict=True)
    seed:int=Field(default=0,ge=0,le=4294967295,strict=True)
    initial_points:int=Field(default=3,ge=2,le=8,strict=True)
    acquisition_pool_size:int=Field(default=512,ge=32,le=2048,strict=True)

    @model_validator(mode='after')
    def bounded(self):
        total=prod(len(d.values) for d in self.dimensions)
        if len({d.path for d in self.dimensions})!=len(self.dimensions):raise ValueError('Parameter paths must be unique')
        if total>10**9:raise ValueError('Discrete search space exceeds one billion combinations')
        if self.max_candidates>total:raise ValueError('Bayesian budget exceeds distinct combinations')
        return self


def prepare_bayesian(definition,plan):
    for dimension in plan.dimensions:parameter_target(definition.model_dump(mode='json'),dimension.path)
    total=prod(len(d.values) for d in plan.dimensions)
    # Full small domains, otherwise seeded sampling without Cartesian allocation.
    pool=Random(plan.seed).sample(range(total),min(total,plan.acquisition_pool_size))
    return dict(engine=BAYESIAN_ENGINE,method='bayesian',seed=plan.seed,space_combinations=total,
        planned_candidates=plan.max_candidates,plan=plan.model_dump(mode='json'),pool_ranks=pool,
        policy=dict(surrogate='zero-mean GP on standardized eligible earlier training scores',
            kernel='RBF on normalized numeric coordinates and categorical mismatch distances',length_scale=LENGTH_SCALE,
            observation_noise=NOISE,acquisition='expected improvement',improvement_margin=IMPROVEMENT_MARGIN,
            warmup='Seeded pool order until initial_points eligible observations; invalid/failed/ineligible attempts consume budget',
            tie_policy='Maximum expected improvement, then ascending Cartesian rank',
            pool_coverage='entire_declared_space' if len(pool)==total else 'seeded_fixed_subset',
            outcome_scope='Earlier eligible training results in this job only; no tuning/final outcomes'))


def numeric_coordinates(value):
    if isinstance(value,bool) or value is None:return None
    values=value if isinstance(value,list) else [value]
    try:coordinates=[Decimal(str(v)) for v in values]
    except (InvalidOperation,ValueError):return None
    return coordinates if all(v.is_finite() for v in coordinates) else None


def dimension_distances(dimension):
    values=dimension.values;numbers=[numeric_coordinates(v) for v in values]
    numeric=all(v is not None for v in numbers) and len({len(v) for v in numbers})==1
    if numeric:
        widths=[max(v[i] for v in numbers)-min(v[i] for v in numbers) for i in range(len(numbers[0]))]
        return [[sum(float((a[i]-b[i])/width)**2 if width else 0. for i,width in enumerate(widths))/len(widths)
                 for b in numbers] for a in numbers]
    return [[0. if digest(a)==digest(b) else 1. for b in values] for a in values]


def covariance(left,right,distances):
    return exp(-.5*sum(d[a][b] for d,a,b in zip(distances,left,right))/(LENGTH_SCALE**2))


def cholesky(matrix):
    n=len(matrix);lower=[[0.]*n for _ in range(n)]
    for i in range(n):
        for j in range(i+1):
            residual=matrix[i][j]-sum(lower[i][k]*lower[j][k] for k in range(j))
            if i==j:
                if residual<=0 or not isfinite(residual):raise LedgerError('Bayesian covariance is not positive definite')
                lower[i][j]=sqrt(residual)
            else:lower[i][j]=residual/lower[j][j]
    return lower


def forward_solve(lower,values):
    result=[]
    for i,value in enumerate(values):result.append((value-sum(lower[i][j]*result[j] for j in range(i)))/lower[i][i])
    return result


def backward_solve(lower,values):
    result=[0.]*len(values)
    for i in reversed(range(len(values))):result[i]=(values[i]-sum(lower[j][i]*result[j] for j in range(i+1,len(values))))/lower[i][i]
    return result


def expected_improvement(mean,variance,best,margin=IMPROVEMENT_MARGIN):
    if not all(isfinite(v) for v in (mean,variance,best,margin)):raise LedgerError('Nonfinite Bayesian acquisition input')
    if variance<=1e-14:return max(0.,mean-best-margin)
    sigma=sqrt(variance);delta=mean-best-margin;z=delta/sigma
    return max(0.,delta*.5*erfc(-z/sqrt(2))+sigma*exp(-.5*z*z)/sqrt(2*pi))


def propose_bayesian(prepared,observations,attempted):
    """Pure proposal from committed policy and explicit earlier observations."""
    plan=BayesianSearchPlan.model_validate(prepared['plan']);attempted=list(attempted);observations=deepcopy(observations)
    if len(attempted)!=len(set(attempted)) or any(r not in prepared['pool_ranks'] for r in attempted):raise LedgerError('Invalid Bayesian attempt history')
    if len(attempted)>=plan.max_candidates:raise LedgerError('Bayesian candidate budget is exhausted')
    if len({o['cartesian_rank'] for o in observations})!=len(observations):raise LedgerError('Repeated Bayesian training observation')
    if any(o['cartesian_rank'] not in attempted or not isfinite(float(o['score'])) for o in observations):raise LedgerError('Bayesian observations require finite earlier attempted scores')
    remaining=[r for r in prepared['pool_ranks'] if r not in attempted]
    evidence=dict(index=len(attempted)+1,prior_attempts=list(attempted),observations=observations,
        observations_hash=digest(observations),policy_engine=BAYESIAN_ENGINE)
    if len(observations)<plan.initial_points:
        return dict(**evidence,cartesian_rank=remaining[0],phase='seeded_warmup',expected_improvement=None,posterior_mean=None,posterior_variance=None)
    with localcontext() as context:
        context.prec=50
        scores=[Decimal(o['score']) for o in observations];center=sum(scores)/len(scores)
        scale=max(Decimal('1e-12'),(sum((s-center)**2 for s in scores)/len(scores)).sqrt())
        normalized=[float((s-center)/scale) for s in scores]
    center=float(center);scale=float(scale)
    if not all(isfinite(s) for s in normalized):raise LedgerError('Bayesian score normalization is nonfinite')
    coordinates=[decode_rank(o['cartesian_rank'],plan.dimensions) for o in observations]
    distances=[dimension_distances(d) for d in plan.dimensions]
    matrix=[[covariance(a,b,distances)+(NOISE if i==j else 0.) for j,b in enumerate(coordinates)] for i,a in enumerate(coordinates)]
    lower=cholesky(matrix);alpha=backward_solve(lower,forward_solve(lower,normalized));best=max(normalized)
    proposals=[]
    for rank in remaining:
        point=decode_rank(rank,plan.dimensions);kernel=[covariance(point,old,distances) for old in coordinates]
        mean=sum(k*a for k,a in zip(kernel,alpha));solved=forward_solve(lower,kernel)
        variance=max(0.,1.-sum(v*v for v in solved));ei=expected_improvement(mean,variance,best)
        proposals.append((ei,rank,mean,variance))
    ei,rank,mean,variance=min(proposals,key=lambda p:(-p[0],p[1]))
    return dict(**evidence,cartesian_rank=rank,phase='expected_improvement',expected_improvement=ei,
        posterior_mean=mean,posterior_variance=variance,score_center=center,score_scale=scale,
        acquisition_candidates=len(remaining),posterior_units='standardized training objective')
