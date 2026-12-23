# Research only (2026-12-22): postseason availability (script 26, the v4.35 session) and the final pre-bowl AP poll as signals
# for the game model's bowls. Absence is read from the bowl box score itself, so only absences knowable before kickoff count
# (why = drafted or portal_before), and even those are an UPPER bound on what a pregame opt-out list would give.
import importlib.util, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("gp", ROOT / "scripts" / "25_game_probability.py"); gp = importlib.util.module_from_spec(spec); spec.loader.exec_module(gp)
from utils.store import fill_shutouts
from utils.game_grades import conf_lookup
raw = lambda n: pd.DataFrame(json.loads((ROOT / "data" / "raw" / n).read_text(encoding="utf-8")))
games = fill_shutouts(raw("games.json")); teams = raw("teams.json"); ids = [int(t) for t in teams["id"]]
cache = {}; cf = lambda s: cache.setdefault(s, conf_lookup(ROOT / "data", s, teams))
f = gp.pregame_features(games, range(2013, 2026), ids, cf)
fb = f[f.both_fbs & f.y.notna()].copy()
coef = gp.fit_logistic(fb[fb.season.isin(gp.TRAIN)][gp.FEATURES].values, fb[fb.season.isin(gp.TRAIN)].y.values)
fb["z"] = fb[gp.FEATURES].values @ coef
av = json.loads((ROOT / "data" / "computed" / "postseason_availability.json").read_text(encoding="utf-8"))
A = {}
for r in av["rows"]:
    known = [p for p in r["players"] if p["why"] in ("drafted", "portal_before")]
    known3 = [p for p in r["players"] if p["why"] in ("drafted", "portal_before", "portal_after")]
    A[(r["game_id"], r["team_id"])] = {"known_n": len(known), "k3_n": len(known3), "known_w": sum(max((p.get("rating") or 0) - 60, 0) for p in known),
                                       "coach": 1.0 if r.get("coach_change") else 0.0, "ok": r.get("box_score_reliable", True) and r.get("defense_scored", True)}
rk = raw("rankings.json"); ap = rk[(rk.poll == "AP Top 25") & (rk.season_type == "regular")]
last = ap.groupby("season").week.max(); ap = ap[ap.week == ap.season.map(last)]
APR = {(int(s), int(t)): int(k) for s, t, k in zip(ap.season, ap.team_id, ap["rank"]) if pd.notna(t)}
post = fb[(fb.season_type == "postseason") & fb.season.between(2016, 2025) & (fb.season != 2022)].copy()
rows = []
for r in post.itertuples():
    h, a = A.get((r.game_id, r.home_id)), A.get((r.game_id, r.away_id))
    if not h or not a or not (h["ok"] and a["ok"]):
        rows.append(None); continue
    rows.append({"known_n": h["known_n"] - a["known_n"], "k3_n": h["k3_n"] - a["k3_n"], "known_w": (h["known_w"] - a["known_w"]) / 10, "coach": h["coach"] - a["coach"],
                 "ap": (APR.get((r.season, r.away_id), 30) - APR.get((r.season, r.home_id), 30)) / 10})
keep = [i for i, x in enumerate(rows) if x]
post = post.iloc[keep].reset_index(drop=True); post = pd.concat([post, pd.DataFrame([rows[i] for i in keep])], axis=1)
sp = gp.market_spreads(raw("betting_lines.json"))
post["spread"] = post.cfb_id.map(lambda c: sp.get(int(c)) if pd.notna(c) else None).astype(float)
tr = fb[fb.season.isin(gp.TRAIN)].copy(); tr["spread"] = tr.cfb_id.map(lambda c: sp.get(int(c)) if pd.notna(c) else None).astype(float); tr = tr[tr.spread.notna()]
k = gp.fit_logistic((-tr.spread.values)[:, None], tr.y.values)[0]; post["p_mkt"] = gp.sigmoid(-k * post.spread)
def loso(cols, d):
    p = np.zeros(len(d))
    for s in sorted(d.season.unique()):
        m = (d.season == s).values
        X = d[["z"] + cols].values
        b = gp.fit_logistic(X[~m], d.y.values[~m], l2=1.0); p[m] = gp.sigmoid(X[m] @ b)
    return p
print(f"bowls 2016-2025 without 2022, both teams scored: {len(post)}; seasons {sorted(post.season.unique())}")
clean = post.season >= 2021
res = {"base, recalibrated": loso([], post), "+ knowable absences, rating-weighted": loso(["known_w"], post),
       "+ knowable absences, count": loso(["known_n"], post), "+ coaching change (script 26 rule)": loso(["coach"], post),
       "+ final pre-bowl AP rank": loso(["ap"], post), "+ absences (weighted) + AP": loso(["known_w", "ap"], post)}
sh = post.copy()
for c in ("known_w", "ap"): sh[c] = sh.groupby("season")[c].transform(lambda s: s.sample(frac=1, random_state=2).values)
res["PLACEBO absences + AP shuffled within season"] = loso(["known_w", "ap"], sh)
mk = post.p_mkt.notna()
print(f"{'':<46}{'all':>8}{'2021+':>8}   market all {gp.brier(post.p_mkt[mk], post.y[mk]):.4f} (n={mk.sum()}), 2021+ {gp.brier(post.p_mkt[mk & clean], post.y[mk & clean]):.4f}")
for n, p in res.items():
    print(f"{n:<46}{gp.brier(p, post.y):8.4f}{gp.brier(p[clean.values], post.y[clean]):8.4f}")
print("coin flip", round(gp.brier(np.full(len(post), 0.5), post.y), 4))
p_ac = loso(["known_n", "coach"], post); base = res["base, recalibrated"]; p_n = res["+ knowable absences, count"]
print(f"{'+ absences (count) + coaching change':<46}{gp.brier(p_ac, post.y):8.4f}{gp.brier(p_ac[clean.values], post.y[clean]):8.4f}")
y = post.y.values; rng = np.random.default_rng(7)
for name, p in (("absences count", p_n), ("absences + coach", p_ac)):
    d = (base - y) ** 2 - (p - y) ** 2
    bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(5000)]
    print(f"  gain over recalibrated base, {name}: {d.mean():.4f} Brier, 95% bootstrap [{np.percentile(bs, 2.5):.4f}, {np.percentile(bs, 97.5):.4f}]")
p3 = loso(["k3_n", "coach"], post); d = (base - y) ** 2 - (p3 - y) ** 2
bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(5000)]
print(f"{'+ absences incl. portal_after (count) + coach':<46}{gp.brier(p3, post.y):8.4f}{gp.brier(p3[clean.values], post.y[clean]):8.4f}  gain {d.mean():.4f} [{np.percentile(bs, 2.5):.4f}, {np.percentile(bs, 97.5):.4f}]")
