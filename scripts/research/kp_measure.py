# Research only (2026-12-22, docs/IDEAS.md 'Kicker and punter'). Reads scratchpad pickles built from .cache play-by-play; not part of the pipeline.
import importlib.util, sys, numpy as np, pandas as pd
from scipy.stats import spearmanr, pearsonr
sys.path.insert(0, '.')
spec = importlib.util.spec_from_file_location('t07', 'scripts/07_compute_player_ratings.py'); t07 = importlib.util.module_from_spec(spec); spec.loader.exec_module(t07)
df = pd.read_pickle(sys.argv[1]); df = df[(df.season >= 2016) & (df.season <= 2025)]
def split(s):
    try: a, b = str(s).split('/'); return float(a), float(b)
    except Exception: return np.nan, np.nan
df[['fgm','fga']] = df.kickingFG.apply(lambda s: pd.Series(split(s)))
df[['xpm','xpa']] = df.kickingXP.apply(lambda s: pd.Series(split(s)))
for c in ['kickingLONG','puntingNO','puntingYDS','puntingIn 20']: df[c] = pd.to_numeric(df[c], errors='coerce')
W = t07.WEIGHTS
def comp_k(g, games):
    fga, xpa = max(g.fga.sum(),1), max(g.xpa.sum(),1)
    f = {'fg_pct': g.fgm.sum()/fga, 'fg_long': g.kickingLONG.max(), 'xp_pct': g.xpm.sum()/xpa, 'volume_score': g.fgm.sum()*12/games}
    return sum(W['K'][k]*t07.normalize_feature(k, f[k], 'K') for k in W['K'])
def comp_p(g, games):
    n = max(g.puntingNO.sum(),1)
    f = {'avg_yards': g.puntingYDS.sum()/n, 'inside_20_pct': g['puntingIn 20'].sum()/n, 'volume_score': g.puntingNO.sum()*12/games}
    return sum(W['P'][k]*t07.normalize_feature(k, f[k], 'P') for k in W['P'])
ovr = lambda c, pg: float(t07.composite_to_ovr(np.array([c]), pg)[0])
rng = np.random.default_rng(0)
for pg, mask, comp, minN in (('K', df.fga.notna() | df.xpa.notna(), comp_k, 6), ('P', df.puntingNO.fillna(0) > 0, comp_p, 6)):
    d = d0 = df[mask].copy()
    if pg == 'K':
        print(f"K games {len(d):,}: FGA per game share 0={np.mean(d.fga.fillna(0)==0):.0%} 1={np.mean(d.fga==1):.0%} 2={np.mean(d.fga==2):.0%} 3+={np.mean(d.fga>=3):.0%}")
    else:
        print(f"P games {len(d):,}: punts per game median {d.puntingNO.median():.0f}, share <=2 {np.mean(d.puntingNO<=2):.0%}")
    # player-seasons with enough games
    grp = [g for _, g in d.groupby('psid') if len(g) >= minN]
    # 1) one game vs the rest of his season (leave-one-out), on the OVR scale
    one, rest = [], []
    for g in grp:
        for i in range(len(g)):
            gi, gr = g.iloc[[i]], g.drop(g.index[i])
            one.append(ovr(comp(gi,1), pg)); rest.append(ovr(comp(gr,len(gr)), pg))
    one, rest = np.array(one), np.array(rest)
    r = spearmanr(one, rest).correlation
    # placebo: pair each game grade with a random other player-season's rest
    perm = rng.permutation(len(rest)); rp = spearmanr(one, rest[perm]).correlation
    print(f"  {pg} one-game grade vs rest of season: Spearman {r:.3f} (shuffled {rp:.3f}); n={len(one):,}, {len(grp):,} player-seasons")
    print(f"  {pg} one-game grade spread: p10 {np.percentile(one,10):.0f}, median {np.median(one):.0f}, p90 {np.percentile(one,90):.0f}; share at 30-floor {np.mean(one<=30.5):.0%}, share >=87 {np.mean(one>=87):.0%}")
    # 2) split-half reliability of the season rating itself (odd vs even games), Spearman-Brown
    a = []; b = []
    for g in grp:
        g = g.sample(frac=1, random_state=1)
        h1, h2 = g.iloc[::2], g.iloc[1::2]
        a.append(ovr(comp(h1,len(h1)), pg)); b.append(ovr(comp(h2,len(h2)), pg))
    rh = pearsonr(a, b)[0]; sb = 2*rh/(1+rh)
    print(f"  {pg} season rating split-half r {rh:.3f} -> full-season reliability {sb:.3f}")
