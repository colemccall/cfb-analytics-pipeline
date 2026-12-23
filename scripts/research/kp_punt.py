# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import json, glob, re, numpy as np, pandas as pd
from scipy.stats import pearsonr
P=r'C:/Users/colem/AppData/Local/Temp/claude/s/701311492343/scratchpad/'
rows={}
for f in glob.glob('.cache/*.json'):
    try: s=open(f,encoding='utf-8').read()
    except Exception: continue
    if '"playType"' not in s: continue
    d=json.loads(s); d=d.get('data',d) if isinstance(d,dict) else d
    if isinstance(d,list):
        for r in d:
            if isinstance(r,dict) and 'playType' in r: rows[r['id']]=(r['gameId'],int(r['id']),r['offense'],r['defense'],r.get('yardsToGoal'),r['playType'],r.get('playText') or '',r.get('period'),r.get('offenseScore'),r.get('defenseScore'))
a=pd.DataFrame(rows.values(),columns=['gameId','id','offense','defense','ytg','playType','text','period','os','ds']).sort_values(['gameId','id']).reset_index(drop=True)
skip={'Timeout','End Period','End of Half','End of Game','End of Regulation','placeholder','Uncategorized','Penalty'}
a['nx_off']=None; a['nx_ytg']=np.nan
b=a[~a.playType.isin(skip)].copy()
b['nx_off']=b.groupby('gameId').offense.shift(-1); b['nx_ytg']=b.groupby('gameId').ytg.shift(-1); b['nx_type']=b.groupby('gameId').playType.shift(-1)
p=b[b.playType.isin(['Punt','Punt Return'])].copy()
p=p[(p.nx_off==p.defense)&p.nx_ytg.notna()&p.ytg.between(30,99)&~p.nx_type.isin(['Kickoff'])]
p['start']=100-p.nx_ytg                     # receiving team's start, yards from its own goal (lower = better punt)
g=json.load(open('data/raw/games.json')); gi={int(x['cfb_api_id']):x['season'] for x in g if x.get('cfb_api_id')}
p['season']=p.gameId.map(gi)
def nm(s):
    m=re.search(r'#\d+\s+([A-Za-z\.\'\- ]+?)\s+punt',s,re.I) or re.search(r'^\(?[\d:]*\)?\s*([A-Za-z\.\'\- ]+?)\s+punt',s,re.I)
    if not m: return None
    n=m.group(1).replace('.',' ').split(); return (n[0][0]+'.'+n[-1]).lower() if len(n)>=2 else None
p['punter']=p.text.map(nm); p=p[p.punter.notna()]
p['gross']=p.text.str.extract(r'punt (?:for )?(\d+)\s*y',flags=re.I)[0].astype(float)
# expected start from the punt spot (leave-season-out, by yard line); expected gross the same way
p['exp']=np.nan; p['exp_g']=np.nan
for s in p.season.unique():
    tr=p[p.season!=s]; e=tr.groupby('ytg').start.mean(); eg=tr.groupby('ytg').gross.mean()
    i=p.season==s; p.loc[i,'exp']=p.loc[i,'ytg'].map(e); p.loc[i,'exp_g']=p.loc[i,'ytg'].map(eg)
p['yoe']=p.exp-p.start                      # yards of field position saved over expected
p['goe']=p.gross-p.exp_g                    # gross distance over expected from that spot
p['ps']=p.offense+'|'+p.season.astype(str)+'|'+p.punter
p.to_pickle(P+'punts.pkl')
print(f"punts with a next play: {len(p):,}; seasons {sorted(p.season.unique())}")
for lo,hi in ((30,50),(50,65),(65,80),(80,100)):
    x=p[(p.ytg>=lo)&(p.ytg<hi)]; print(f"  punt from {100-hi+1}-{100-lo} own yd line: {len(x):,}, gross {x.gross.mean():.1f}, receiving team starts at its own {x.start.mean():.1f}")
grp=[g for _,g in p.groupby('ps') if len(g)>=20]
print(f"punter-seasons with 20+ punts: {len(grp):,}")
def rel(fn,G=None,reps=20):
    G=G or grp; rs=[]
    for r in range(reps):
        x=[];y=[]
        for g in G:
            g=g.sample(frac=1,random_state=r); u,v=fn(g.iloc[::2]),fn(g.iloc[1::2])
            if np.isfinite(u) and np.isfinite(v): x.append(u);y.append(v)
        rs.append(pearsonr(x,y)[0])
    r=np.mean(rs); return r,2*r/(1+r)
for name,fn in {'gross average (raw)':lambda g:g.gross.mean(),'gross over expected from the spot':lambda g:g.goe.mean(),
                'opponent start (raw)':lambda g:-g.start.mean(),'field position over expected from the spot':lambda g:g.yoe.mean()}.items():
    r,sb=rel(fn); print(f"  {name:<44} {r:.3f} -> {sb:.3f}")
# placebo: shuffle punts across punters within the same punt-spot yard line (breaks who got which result)
q=p.copy(); q['yoe']=q.groupby('ytg').yoe.transform(lambda s: s.sample(frac=1,random_state=0).values); q['goe']=q.groupby('ytg').goe.transform(lambda s: s.sample(frac=1,random_state=0).values)
G=[g for _,g in q.groupby('ps') if len(g)>=20]
print(f"  PLACEBO field position over expected        {rel(lambda g:g.yoe.mean(),G)[0]:.3f}; gross over expected {rel(lambda g:g.goe.mean(),G)[0]:.3f}")
ps=p.groupby(['offense','season','punter']).agg(n=('yoe','size'),yoe=('yoe','mean'),goe=('goe','mean'),gross=('gross','mean')).reset_index(); ps=ps[ps.n>=20]
top=ps.sort_values('n').groupby(['offense','season']).tail(1)
m=top.merge(top.assign(season=top.season-1),on=['offense','season'],suffixes=('','_n'))
same=m[m.punter==m.punter_n]; new=m[m.punter!=m.punter_n]
mv=top.merge(top.assign(season=top.season-1),on=['punter','season'],suffixes=('','_n')); mv=mv[mv.offense!=mv.offense_n]
for f in ['gross','goe','yoe']:
    print(f"  {f:<5} next season same team: same punter r {pearsonr(same[f],same[f+'_n'])[0]:.3f} (n={len(same)}); NEW punter r {pearsonr(new[f],new[f+'_n'])[0]:.3f} (n={len(new)}); punter changed teams r {pearsonr(mv[f],mv[f+'_n'])[0]:.3f} (n={len(mv)})")
