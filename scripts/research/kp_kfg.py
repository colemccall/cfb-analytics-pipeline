# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import pandas as pd, numpy as np, re, json, sys
from scipy.stats import pearsonr, spearmanr
P=r'C:/Users/colem/AppData/Local/Temp/claude/s/701311492343/scratchpad/'
k=pd.read_pickle(P+'kick_plays.pkl')
fg=k[k.playType.isin(['Field Goal Good','Field Goal Missed','Blocked Field Goal','Missed Field Goal Return','Blocked Field Goal Touchdown'])].copy()
t=fg.playText.fillna('')
d=t.str.extract(r'(\d+)\s*(?:y[ar]?d|yard)',flags=re.I)[0].astype(float)
d2=t.str.extract(r'attempt from (\d+)',flags=re.I)[0].astype(float)
fg['dist']=d2.fillna(d).fillna(fg.yardsToGoal+17)
fg=fg[(fg.dist>=17)&(fg.dist<=70)]
def name(s):
    m=re.search(r'#\d+\s+([A-Za-z\.\'\- ]+?)\s+field goal attempt',s,re.I) or re.search(r'^\(?[\d:]*\)?\s*([A-Za-z\.\'\- ]+?)\s+\d+\s*(?:y[ar]?d|yard)',s,re.I)
    if not m: return None
    n=m.group(1).strip().replace('.',' ').split()
    if len(n)<2: return None
    return (n[0][0]+'.'+n[-1]).lower() if n[-1].lower() not in ('jr','ii','iii','sr') else (n[0][0]+'.'+n[-2]).lower()
fg['kicker']=t.map(name)
print('kicker parsed',round(fg.kicker.notna().mean(),3))
fg=fg[fg.kicker.notna()]
fg['made']=(fg.playType=='Field Goal Good').astype(int)
fg['blocked']=fg.playType.str.contains('Blocked').astype(int)
fg['ks']=fg.offense+'|'+fg.season.astype(int).astype(str)+'|'+fg.kicker
# make curve: pooled by yard, smoothed with a logistic in distance (fit on all seasons; leave-season-out to avoid leakage)
from sklearn.linear_model import LogisticRegression
fg['p']=np.nan
for s in fg.season.unique():
    tr=fg[fg.season!=s]; m=LogisticRegression().fit(np.c_[tr.dist,tr.dist**2],tr.made)
    idx=fg.season==s; fg.loc[idx,'p']=m.predict_proba(np.c_[fg.dist[idx],fg.dist[idx]**2])[:,1]
for lo,hi in ((17,30),(30,40),(40,50),(50,71)):
    x=fg[(fg.dist>=lo)&(fg.dist<hi)]; print(f"  {lo}-{hi-1} yds: {len(x):,} kicks, made {x.made.mean():.1%}, blocked {x.blocked.mean():.1%}")
fg['poe']=3*(fg.made-fg.p)
fg['poe_nb']=np.where(fg.blocked==1,np.nan,fg.poe)   # blocked kicks left out of the kicker's number
fg.to_pickle(P+'fg_kicks.pkl')
rng=np.random.default_rng(0)
grp=[g for _,g in fg.groupby('ks') if len(g)>=10]
print(f"kicker-seasons with 10+ attempts: {len(grp):,}; median attempts {int(np.median([len(g) for g in grp]))}")
def rel(fn, reps=20):
    rs=[]
    for r in range(reps):
        a=[];b=[]
        for g in grp:
            g=g.sample(frac=1,random_state=r); h1,h2=g.iloc[::2],g.iloc[1::2]
            x,y=fn(h1),fn(h2)
            if np.isfinite(x) and np.isfinite(y): a.append(x);b.append(y)
        rs.append(pearsonr(a,b)[0])
    r=np.mean(rs); return r, 2*r/(1+r)
metrics={
 'FG% (raw)': lambda g:g.made.mean(),
 'points over expected / attempt': lambda g:g.poe.mean(),
 'points over expected / attempt, blocks out': lambda g:g.poe_nb.mean(),
 'points over expected, season total': lambda g:g.poe.sum(),
 'average attempt distance': lambda g:g.dist.mean(),
 'longest make': lambda g:g.dist[g.made==1].max() if g.made.any() else np.nan,
}
print("split-half reliability (kicks split at random, 20 repeats; Spearman-Brown):")
for k_,f in metrics.items():
    r,sb=rel(f); print(f"  {k_:<44} {r:.3f} -> {sb:.3f}")
# placebo: shuffle each kick's expected make probability across all kicks (breaks the distance link)
fg2=fg.copy(); fg2['p']=rng.permutation(fg2.p.values); fg2['poe']=3*(fg2.made-fg2.p)
grp_s=[g for _,g in fg2.groupby('ks') if len(g)>=10]
grp_bak=grp; grp=grp_s
r,sb=rel(lambda g:g.poe.mean()); print(f"  PLACEBO (expected shuffled) poe/attempt       {r:.3f} -> {sb:.3f}")
grp=grp_bak
# year over year: same kicker, same team, next season
ks=pd.DataFrame([{'team':g.offense.iloc[0],'kicker':g.kicker.iloc[0],'season':int(g.season.iloc[0]),'n':len(g),'fgpct':g.made.mean(),'poe':g.poe.mean(),'poe_tot':g.poe.sum()} for g in grp])
m=ks.merge(ks.assign(season=ks.season-1),on=['kicker','season'],suffixes=('','_next'))
print(f"year over year, same kicker ({len(m)} pairs): FG% r {pearsonr(m.fgpct,m.fgpct_next)[0]:.3f}; points over expected / attempt r {pearsonr(m.poe,m.poe_next)[0]:.3f}")
# against CFBD PAAR
w=pd.DataFrame([x for x in json.load(open('data/raw/player_wepa.json')) if x['wepa_kind']=='kicking'])
w['kicker']=w.athleteName.map(lambda s:(s.split()[0][0]+'.'+s.split()[-1]).lower())
mm=ks.merge(w[['kicker','season','paar','attempts']],on=['kicker','season'])
print(f"vs CFBD PAAR ({len(mm)} matched): season total r {pearsonr(mm.poe_tot,mm.paar)[0]:.3f}; FG% r {pearsonr(mm.fgpct,mm.paar)[0]:.3f}")
ks.to_pickle(P+'ks.pkl')
