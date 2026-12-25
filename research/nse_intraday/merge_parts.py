"""Joins the parts written by parallel runs of run_pass.py. usage: python merge_parts.py TAG N   (parts are TAG_p0 .. TAG_p<N-1>)"""
import json, shutil, sys
import pandas as pd
import engine as E
tag, n = sys.argv[1], int(sys.argv[2]); src = [E.STORE / f'cand_{tag}_p{i}' for i in range(n)]; out = E.STORE / f'cand_{tag}'; out.mkdir(exist_ok=True)
specs = [json.load(open(p / 'specs.json')) for p in src]; assert all(s == specs[0] for s in specs), 'the parts used different settings'
for st in specs[0]:
    parts = [pd.read_pickle(p / f'{st}.pkl') for p in src]; parts = [x.assign(sym=x.sym.astype(str)) for x in parts if len(x)]
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if len(df): df['sym'] = df['sym'].astype('category')
    df.to_pickle(out / f'{st}.pkl'); print(f'{st:12} {len(df):>9,} candidate trades')
json.dump(specs[0], open(out / 'specs.json', 'w'))
pd.concat([pd.read_pickle(E.STORE / f'dayinfo_{tag}_p{i}.pkl') for i in range(n)], ignore_index=True).to_pickle(E.STORE / f'dayinfo_{tag}.pkl')
for i, p in enumerate(src): shutil.rmtree(p); (E.STORE / f'dayinfo_{tag}_p{i}.pkl').unlink()
