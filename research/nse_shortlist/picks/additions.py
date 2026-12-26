"""Which additions help the SMA test on the 9:55 shortlist? Replays 2,880 set-ups (stops, trailing, targets, VWAP and Nifty filters, timeframes, shorts,
one trade per stock) and compares two periods, so a set-up that only looks good on one of them shows up.

python additions.py          (needs the 09:55 lists from lists.py for days in 2026 and in 2025; uses six processes)
"""
import pickle, sys
from collections import defaultdict
from datetime import date
from multiprocessing import Pool
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent)); from lists import STORE
PAIR=[(1,5,10),(1,20,50),(3,5,10),(5,5,10),(5,9,21)]; TP=[.6,1.,2.,None]; ST=['none','0.3','0.5','1.0','trail','cross']; FI=['none','vwap','nifty','both','top5','before12']; MX=[99,1]
def sma(c,n): s=np.cumsum(np.r_[0,c]); o=np.full(len(c),np.nan); o[n-1:]=(s[n:]-s[:-n])/n; return o


def work(days):
    OUT=defaultdict(lambda:[0.,0,0]); BASE=[]
    for d in days:
        R=pickle.loads((STORE/f'{d}.pkl').read_bytes()); nx,npv=R['index']['NIFTY 50']; nc=nx[:,3].astype(float)
        last=np.nan; nf=np.full(375,np.nan)
        for i in range(375):
            if np.isfinite(nc[i]): last=nc[i]
            nf[i]=last/npv-1
        for rk,q0 in enumerate(R['lists'][40]):
            sym=q0['symbol']; raw=R['bars'][sym].astype(float); day=raw[1]; ok=np.where(np.isfinite(day[:,3]))[0]
            if len(ok)<60: continue
            b=day[ok]; o,h,l,c=b[:,0],b[:,1],b[:,2],b[:,3]; v=np.nan_to_num(b[:,4]); vw=np.cumsum((h+l+c)/3*v)/np.maximum(np.cumsum(v),1)
            end=int(np.searchsorted(ok,360)); endpx=o[end] if end<len(ok) else c[-1]; end=min(end,len(ok))
            for tf,f,s in PAIR:
                pk=np.where(np.isfinite(raw[0][:,3]))[0]; g=np.r_[pk//tf-1000,ok//tf]; cc=np.r_[raw[0][pk,3],c]; e=np.where(np.r_[g[1:]!=g[:-1],True])[0]; gc=cc[e]; gg=g[e]
                df=sma(gc,f)-sma(gc,s); up=(df[1:]>1e-9)&(df[:-1]<=1e-9); dn=(df[1:]<-1e-9)&(df[:-1]>=-1e-9)
                def bars(x):
                    m=(gg[1:][x]+1)*tf; m=m[gg[1:][x]>=0]; i=np.searchsorted(ok,m); return i[i<len(ok)]
                U,D=bars(up),bars(dn)
                for side,sg,op in((1,U,D),(-1,D,U)):
                    sg=[i for i in dict.fromkeys(sg.tolist()) if 45<=ok[i]<=345 and i<end]
                    if not sg: continue
                    ex={}
                    for i in sg:
                        p=o[i]; hi=(h[i:end] if side>0 else 2*p-l[i:end]); lo=(l[i:end] if side>0 else 2*p-h[i:end]); oo=(o[i:end] if side>0 else 2*p-o[i:end]); ep=endpx if side>0 else 2*p-endpx; L=end-i
                        best=np.maximum.accumulate(np.r_[p,hi[:-1]]); tr=np.where(best>=p*1.004-1e-9,best*.997,-1e9)
                        nx_=op[op>i]; x=int(nx_[0])-i if len(nx_) else L
                        J=[]
                        for st in ST:
                            if st=='none': J.append((L,ep))
                            elif st=='cross': J.append((x,oo[x]) if x<L else (L,ep))
                            else:
                                lv=tr if st=='trail' else np.full(L,p*(1-float(st)/100)); q=lo<=lv; a=int(q.argmax()); J.append((a,min(oo[a],lv[a])) if q[a] else (L,ep))
                        K=[]
                        for tp in TP:
                            if tp is None: K.append((L+9,0)); continue
                            q=hi>=p*(1+tp/100); a=int(q.argmax()); K.append((a,max(oo[a],p*(1+tp/100))) if q[a] else (L+9,0))
                        q=int(50000//p); 
                        for a,(ka,kp) in enumerate(K):
                            for z,(ja,jp) in enumerate(J):
                                w,px=(ka,kp) if ka<ja else (ja,jp); ex[i,a,z]=(i+w,q*(px-p),w<L)
                    nif={i:side*nf[max(0,ok[i]-1)]>0 for i in sg}; vwp={i:side*(c[i-1]-vw[i-1])>0 for i in sg}
                    for fi in FI:
                        S=sg if fi=='none' else [i for i in sg if vwp[i]] if fi=='vwap' else [i for i in sg if nif[i]] if fi=='nifty' else [i for i in sg if nif[i] and vwp[i]] if fi=='both' else (sg if rk<5 else []) if fi=='top5' else [i for i in sg if ok[i]<165]
                        for a in range(4):
                            for z in range(6):
                                free=-1; n=0
                                for i in S:
                                    if i<free or i<=free and ST[z]!='cross': continue
                                    j,g_,hit=ex[i,a,z]; free=j; n+=1; T=(d,tf,f,s,side,fi,a,z)
                                    for m in MX:
                                        if n<=m: u=OUT[T+(m,)]; u[0]+=g_; u[1]+=1; u[2]+=g_>0
                                    if (tf,f,side,fi,a,z)==(1,5,1,'none',0,0): BASE.append((d,sym,int(ok[i]),int(ok[j]) if j<len(ok) else 374,o[i],int(50000//o[i]),g_,c[i:min(j,end)].copy(),ok[i:min(j,end)].copy()))
    return days,dict(OUT),BASE


def report(parts):
    O={};B=[];D=[]
    for a,b,c in parts: D+=a;O.update(b);B+=c
    D=sorted(D); ix={d:i for i,d in enumerate(D)}; new=np.array([d>=date(2026,1,1) for d in D]); V={}
    for k,(g,n,w) in O.items(): V.setdefault(k[1:],np.zeros((3,len(D))))[:,ix[k[0]]]=(g,n,w)
    TP=['0.6','1','2','none']; ST=['none','0.3','0.5','1.0','trail','cross']
    nm=lambda k:f"{k[0]}m {k[1]}/{k[2]} {'long' if k[3]>0 else 'short'} filt={k[4]} tp={TP[k[5]]} stop={ST[k[6]]} max={k[7]}"
    def r(k):
        x=V[k]; o=[]
        for m in(new,~new): g,n,w=x[:,m].sum(1); o+=[int(n),round(w/max(n,1)*100),round(g),round(g-53.16*n),int((x[0,m]-53.16*x[1,m]>0).sum())]
        return o
    print('days',new.sum(),(~new).sum(),'| n win% gross net green : 30d | 2025')
    b=(1,5,10,1,'none',0,0,99); print('BASE',r(b))
    for i,vals in((6,range(1,6)),(5,range(1,4)),(4,['vwap','nifty','both','top5','before12']),(7,[1]),(3,[-1])):
        for v in vals: k=list(b);k[i]=v; print(nm(tuple(k)),r(tuple(k)))
    for p in((1,20,50),(3,5,10),(5,5,10),(5,9,21)): print(nm(p+b[3:]),r(p+b[3:]))
    K=list(V); net=np.array([V[k][0]-53.16*V[k][1] for k in K]); gr=np.array([V[k][0] for k in K]); a,c=net[:,new].sum(1),net[:,~new].sum(1); ga,gc=gr[:,new].sum(1),gr[:,~new].sum(1)
    print('variants',len(K),'net>0 30d',(a>0).sum(),'net>0 2025',(c>0).sum(),'both',((a>0)&(c>0)).sum(),'gross both',((ga>0)&(gc>0)).sum(),'rank corr',round(pd.Series(a/30).corr(pd.Series(c),method='spearman'),2))
    for t,q in(('best on 30d',a),('best on 2025',c)):
        print(t)
        for j in np.argsort(-q)[:8]: print('  ',nm(K[j]),r(K[j]))
    j=[i for i in range(len(K)) if a[i]>0 and c[i]>0]
    print('BOTH');
    for i in sorted(j,key=lambda i:-min(a[i]/30,c[i]/(~new).sum()))[:8]:
        y=net[i][~new]; print('  ',nm(K[i]),r(K[i]),'t25',round(y.mean()/(y.std()/len(y)**.5),2))
    # scrambled signs: how good does the best of all variants look by luck
    rng=np.random.default_rng(1); M=net[:,new]; C=M-M.mean(1,keepdims=True); best=[(C@rng.choice([-1,1],30)).max() for _ in range(500)]; print('luck: best of all, zero-edge, 30 days: median',round(np.median(best)),'95%',round(np.quantile(best,.95)))
    # whole-account day limits on base
    for lim in((None,None),(2500,None),(5000,None),(10000,None),(None,2500),(None,5000),(5000,5000),(2500,5000)):
        res=np.zeros(len(D)); cnt=np.zeros(len(D))
        for d in D:
            T=[x for x in B if x[0]==d]; cur=np.zeros(375); 
            for _,s,e,x,p,q,g,cl,mm in T:
                pth=np.full(375,np.nan); pth[mm]=(cl-p)*q; pth=pd.Series(pth).ffill().to_numpy().copy(); pth[:e]=0; pth[x:]=g; cur+=pth
            h=np.where(((cur<=-lim[0]) if lim[0] else False)|((cur>=lim[1]) if lim[1] else np.zeros(375,bool)))[0]; t=h[0] if len(h) else 374; res[ix[d]]=cur[t]; cnt[ix[d]]=sum(x[2]<=t for x in T)
        n=res-53.16*cnt; print('account loss/profit limit',lim,'30d gross',round(res[new].sum()),'net',round(n[new].sum()),'worst',round(res[new].min()),'green',(res[new]>0).sum(),'| 2025',round(res[~new].sum()),round(n[~new].sum()),'worst',round(res[~new].min()))


if __name__=='__main__':
    days=[d for d in (date.fromisoformat(f.stem) for f in sorted(STORE.glob('*.pkl'))) if 40 in pickle.loads((STORE/f'{d}.pkl').read_bytes())['lists'] and (d<date(2026,1,1) or d>=date(2026,11,12))]
    with Pool(6) as pool: report(pool.map(work,[days[i::6] for i in range(6)]))
