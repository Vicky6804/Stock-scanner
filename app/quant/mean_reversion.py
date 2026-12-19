"""Trailing statistical diagnostics, never a promise that a price will recover."""
import math
import warnings
from statistics import mean, stdev

import numpy as np
from statsmodels.tsa.stattools import adfuller


def equilibrium_statistics(values, lags=1):
    """Centered AR(1) OLS and constant-only fixed-lag ADF on log prices."""
    result = dict(mr_ar1_phi=None,mr_half_life_bars=None,mr_equilibrium_log_price=None,
                  mr_adf_statistic=None,mr_adf_pvalue=None,mr_adf_nobs=None,
                  mr_statistics_reason=None)
    if len(values)<max(20,2*lags+5):
        result['mr_statistics_reason']='insufficient observations'
        return result
    x = np.asarray(values,dtype=float)
    # Center before regression to avoid price-level cancellation.
    x = x-x.mean()
    previous,current = x[:-1],x[1:]
    centered = previous-previous.mean()
    denominator = float(centered@centered)
    if denominator<=np.finfo(float).eps*len(x):
        result['mr_statistics_reason']='constant or numerically degenerate log prices'
        return result
    phi = float(centered@(current-current.mean())/denominator)
    result['mr_ar1_phi']=phi
    if 0<phi<1 and not math.isclose(phi,1,rel_tol=0,abs_tol=1e-12):
        result['mr_half_life_bars']=-math.log(2)/math.log(phi)
        intercept = float(current.mean()-phi*previous.mean())
        result['mr_equilibrium_log_price']=mean(values)+intercept/(1-phi)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',RuntimeWarning)
            statistic,pvalue,_,nobs,*_ = adfuller(x,maxlag=lags,regression='c',autolag=None)
        if math.isfinite(statistic) and math.isfinite(pvalue):
            result.update(mr_adf_statistic=float(statistic),mr_adf_pvalue=float(pvalue),mr_adf_nobs=int(nobs))
        else:
            result['mr_statistics_reason']='nonfinite stationarity estimate'
    except (ValueError,np.linalg.LinAlgError,RuntimeWarning):
        result['mr_statistics_reason']='singular or invalid stationarity regression'
    return result


def hurst_variogram(values):
    """Slope of log standard deviation of lag differences vs log lag (2..20)."""
    x = np.asarray(values,dtype=float)
    lags = list(range(2,min(20,len(x)//4)+1))
    if len(lags)<4:
        return None
    scales = [float(np.std(x[lag:]-x[:-lag],ddof=1)) for lag in lags]
    if any(scale<=1e-14 for scale in scales):
        return None
    slope = float(np.polyfit(np.log(lags),np.log(scales),1)[0])
    return slope if math.isfinite(slope) else None


def add_mean_reversion(candles, observations, parameters):
    if len(candles)!=len(observations):
        raise ValueError('Mean reversion observations must align with candles')
    p = parameters
    segment = []
    previous_end = None
    for candle,row in zip(candles,observations):
        if row['end_time']!=candle.end_time:
            raise ValueError('Mean reversion observation time mismatch')
        if previous_end!=candle.open_time:
            segment=[]
        segment.append(float(candle.close));previous_end=candle.end_time
        window = segment[-p.mr_window:]
        complete = len(window)==p.mr_window
        logs = [math.log(value) for value in window]
        returns = [math.log(b/a) for a,b in zip(window,window[1:])]
        price_std = stdev(window) if complete else None
        return_std = stdev(returns) if complete else None
        statistics = equilibrium_statistics(logs,p.mr_adf_lags) if complete else dict(
            mr_ar1_phi=None,mr_half_life_bars=None,mr_equilibrium_log_price=None,
            mr_adf_statistic=None,mr_adf_pvalue=None,mr_adf_nobs=None,mr_statistics_reason='window warm-up')
        vwap = row.get('vwap')
        adx = row.get('adx')
        guard = adx<=p.mr_max_adx if adx is not None else None
        row.update(statistics,mr_hurst=hurst_variogram(logs) if complete else None,
            mr_price_std=price_std,mr_price_zscore=(window[-1]-mean(window))/price_std if price_std else None,
            mr_return_zscore=(returns[-1]-mean(returns))/return_std if return_std else None,
            mr_distance_sma_pct=100*(window[-1]/mean(window)-1) if complete else None,
            mr_distance_vwap_pct=100*(window[-1]/vwap-1) if vwap else None,
            mr_trend_guard=int(guard) if guard is not None else None,
            mr_stationarity_rejected=int(statistics['mr_adf_pvalue']<p.mr_adf_alpha)
                if statistics['mr_adf_pvalue'] is not None else None)
        if any(isinstance(value,float) and not math.isfinite(value) for value in row.values()):
            raise ValueError('Mean reversion measurement exceeds finite precision')
    return observations
