# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import pandas as pd, numpy as np
from scipy.stats import pearsonr
P=r'C:/Users/colem/AppData/Local/Temp/claude/s/701311492343/scratchpad/'
fg=pd.read_pickle(P+'fg_kicks.pkl')
ks=fg.groupby(['offense','season','kicker']).agg(n=('made','size'),avgd=('dist','mean'),poe=('poe','mean'),lng=('dist',lambda s: s[fg.loc[s.index,'made']==1].max())).reset_index()
ks=ks[ks.n>=10]
top=ks.sort_values('n').groupby(['offense','season']).tail(1)   # main kicker per team-season
nxt=top.assign(season=top.season-1)
m=top.merge(nxt,on=['offense','season'],suffixes=('','_n'))
same=m[m.kicker==m.kicker_n]; diff=m[m.kicker!=m.kicker_n]
for f in ['avgd','lng','poe']:
    print(f"  {f:<5} next season, same team: same kicker r {pearsonr(same[f],same[f+'_n'])[0]:.3f} (n={len(same)}); NEW kicker r {pearsonr(diff[f],diff[f+'_n'])[0]:.3f} (n={len(diff)})")
# kicker who changed teams
mv=top.merge(top.assign(season=top.season-1),on=['kicker','season'],suffixes=('','_n')); mv=mv[mv.offense!=mv.offense_n]
print(f"  kickers who changed teams: {len(mv)} (name match, so a few may be different people)")
if len(mv)>=10:
    for f in ['avgd','lng','poe']: print(f"    {f:<5} r {pearsonr(mv[f],mv[f+'_n'])[0]:.3f}")
