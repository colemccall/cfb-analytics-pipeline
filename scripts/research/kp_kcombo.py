# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import pandas as pd, numpy as np
from scipy.stats import pearsonr
P=r'C:/Users/colem/AppData/Local/Temp/claude/s/701311492343/scratchpad/'
fg=pd.read_pickle(P+'fg_kicks.pkl')
grp=[g for _,g in fg.groupby('ks') if len(g)>=10]
nk=lambda x,lo,hi: np.clip((x-lo)/(hi-lo),0,1)
def feats(g):
    mk=g.dist[g.made==1]
    return dict(fgpct=g.made.mean(), poe=g.poe.mean(), poet=g.poe.sum(), avgd=g.dist.mean(), lng=mk.max() if len(mk) else 17, n=len(g))
combos={
 'current composite (FG% .5, long .25, volume .1; no XP)': lambda f: (.5*nk(f['fgpct'],.6,.92)+.25*nk(f['lng'],40,65)+.1*nk(f['n']*12/12,0,46))/.85,
 'points over expected / attempt alone': lambda f: f['poe'],
 'POE .5 + longest make .25 + avg distance .25': lambda f: .5*nk(f['poe'],-0.9,0.9)+.25*nk(f['lng'],40,65)+.25*nk(f['avgd'],28,45),
 'POE .7 + longest make .3': lambda f: .7*nk(f['poe'],-0.9,0.9)+.3*nk(f['lng'],40,65),
}
for name,fn in combos.items():
    rs=[]
    for r in range(20):
        a=[];b=[]
        for g in grp:
            g=g.sample(frac=1,random_state=r); a.append(fn(feats(g.iloc[::2]))); b.append(fn(feats(g.iloc[1::2])))
        rs.append(pearsonr(a,b)[0])
    r=np.mean(rs); print(f"  {name:<58} {r:.3f} -> {2*r/(1+r):.3f}")
