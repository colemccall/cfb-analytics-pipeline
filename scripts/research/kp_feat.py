# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import sys, numpy as np, pandas as pd
from scipy.stats import pearsonr
df = pd.read_pickle(sys.argv[1]); df = df[(df.season >= 2016) & (df.season <= 2025)]
def sp(s):
    try: a,b=str(s).split('/'); return float(a),float(b)
    except Exception: return np.nan,np.nan
df[['fgm','fga']]=df.kickingFG.apply(lambda s: pd.Series(sp(s))); df[['xpm','xpa']]=df.kickingXP.apply(lambda s: pd.Series(sp(s)))
for c in ['kickingLONG','puntingNO','puntingYDS','puntingIn 20']: df[c]=pd.to_numeric(df[c],errors='coerce')
def rel(d, feats, minN=6):
    out={k:([],[]) for k in feats}
    for _,g in d.groupby('psid'):
        if len(g)<minN: continue
        g=g.sample(frac=1,random_state=1); h=(g.iloc[::2],g.iloc[1::2])
        for k,f in feats.items():
            a,b=f(h[0]),f(h[1])
            if np.isfinite(a) and np.isfinite(b): out[k][0].append(a); out[k][1].append(b)
    for k,(a,b) in out.items():
        r=pearsonr(a,b)[0]; print(f"  {k:<14} split-half {r:.3f} -> reliability {2*r/(1+r):.3f}  (n={len(a)})")
k=df[df.fga.notna()|df.xpa.notna()]
print("K features"); rel(k,{'fg_pct':lambda g:g.fgm.sum()/g.fga.sum() if g.fga.sum() else np.nan,'fg_long':lambda g:g.kickingLONG.max(),'xp_pct':lambda g:g.xpm.sum()/g.xpa.sum() if g.xpa.sum() else np.nan,'fgm per game':lambda g:g.fgm.sum()/len(g),'fga per game':lambda g:g.fga.sum()/len(g)})
fga=k.groupby('psid').fga.sum(); print(f"  FGA per full season: median {fga[k.groupby('psid').size()>=6].median():.0f}")
p=df[df.puntingNO.fillna(0)>0]
print("P features"); rel(p,{'avg_yards':lambda g:g.puntingYDS.sum()/g.puntingNO.sum(),'inside_20_pct':lambda g:g['puntingIn 20'].sum()/g.puntingNO.sum(),'punts per game':lambda g:g.puntingNO.sum()/len(g)})
