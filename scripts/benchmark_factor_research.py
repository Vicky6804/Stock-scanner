"""Reproducible synthetic bounded-work measurement, not a trading SLA."""
import ctypes
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from app.quant.factor_research import factor_study
from app.quant.market_data import encoded
import test_quant_factor_research as fixtures


def memory():
    if sys.platform!='win32':return None
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(name,ctypes.c_size_t) for name in
            ['peak_working_set','working_set','peak_paged_pool','paged_pool','peak_nonpaged_pool','nonpaged_pool','pagefile','peak_pagefile']]
    counters=Counters();counters.cb=ctypes.sizeof(counters)
    ctypes.windll.kernel32.GetCurrentProcess.restype=wintypes.HANDLE
    reader=ctypes.windll.psapi.GetProcessMemoryInfo
    reader.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
    if not reader(ctypes.windll.kernel32.GetCurrentProcess(),ctypes.byref(counters),counters.cb):return None
    return dict(working_set_bytes=counters.working_set,process_lifetime_peak_working_set_bytes=counters.peak_working_set)


def main():
    fixture=fixtures.FactorResearchTests();symbols=['S'+str(i).zfill(2)+'USDT' for i in range(10)]
    request=fixture.request(symbols=symbols,model=dict(name='Synthetic bounded-work profile',factors=[
        dict(factor=f,direction='lower' if f=='volatility' else 'higher') for f in ['momentum','trend','volume','volatility']]),
        horizons=[1,3,5,10,20])
    data=fixture.data(n=500,symbols=symbols);before=memory();start=perf_counter()
    result=factor_study(data,request);calculate_seconds=perf_counter()-start
    start=perf_counter();payload=encoded(result).encode();serialize_seconds=perf_counter()-start
    assert result['work_units']==255000
    assert result['eligible_decisions']>400
    count=result['matched_horizon_decay']['complete_decisions']
    assert all(summary['model']['complete_outcome_decisions']==count for summary in result['matched_horizon_decay']['summary'].values())
    report=dict(status='measured_and_functional_assertions_passed',scope='Synthetic10asset+benchmark,500bars,4factors,5horizons; no provider calls or orders. Concurrent regression/browser may affect wall time; not API latency, throughput SLA or production load certification.',
        work_units=result['work_units'],work_limit=300000,source_candles=sum(len(b) for b in data.values()),
        eligible_decisions=result['eligible_decisions'],matched_decay_decisions=count,
        calculation_seconds=calculate_seconds,serialization_seconds=serialize_seconds,response_research_bytes=len(payload),
        memory_before=before,memory_after=memory(),settings=request.model_dump(mode='json'))
    out=Path('artifacts/factor-lab');out.mkdir(parents=True,exist_ok=True)
    (out/'performance.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
