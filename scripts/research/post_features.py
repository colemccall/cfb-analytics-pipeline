# Research only (2026-12-22): do portal entries before the bowl, likely opt-outs (next draft) and coaching changes explain
# postseason results beyond script 25's game model? Leave-one-season-out on 2021-2025 bowls (portal dates start in the 2021 window).
import importlib.util, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("gp", ROOT / "scripts" / "25_game_probability.py"); gp = importlib.util.module_from_spec(spec); spec.loader.exec_module(gp)
from utils.store import fill_shutouts
from utils.game_grades import conf_lookup
raw = lambda n: pd.DataFrame(json.loads((ROOT / "data" / "raw" / n).read_text(encoding="utf-8")))
games = fill_shutouts(raw("games.json")); teams = raw("teams.json"); ids = [int(t) for t in teams["id"]]
cache = {}
cf = lambda s: cache.setdefault(s, conf_lookup(ROOT / "data", s, teams))
f = gp.pregame_features(games, range(2013, 2026), ids, cf)
fb = f[f.both_fbs & f.y.notna()].copy()
tr = fb[fb.season.isin(gp.TRAIN)]; coef = gp.fit_logistic(tr[gp.FEATURES].values, tr.y.values)
fb["z"] = fb[gp.FEATURES].values @ coef
post = fb[(fb.season_type == "postseason") & fb.season.between(2021, 2025)].copy()
post["date"] = pd.to_datetime(post.game_date)
# ratings of season S (for weighting portal entrants)
rat = {}
for s in range(2021, 2026):
    d = json.load(open(ROOT.parent / "cfb-analytics-app" / "data" / f"players_{s}.json")); d = d["players"] if isinstance(d, dict) else d
    rat[s] = {int(p["id"]): p.get("overall_rating") for p in d if p.get("overall_rating") is not None and p.get("provenance") != "projected"}
t = raw("transfers.json"); t["d"] = pd.to_datetime(t.portal_date, errors="coerce")
dr = raw("draft_picks.json"); co = raw("coaches.json")
main = co.sort_values("games").groupby(["season", "team_id"]).tail(1).set_index(["season", "team_id"]).coach_name
nrows = co.groupby(["season", "team_id"]).size()
def side(team, season, date):
    x = t[(t.from_team_id == team) & (t.transfer_year == season + 1) & (t.d < date)]
    r = [rat[season].get(int(p)) for p in x.player_id.dropna()]
    good = sum(1 for v in r if v is not None and v >= 70)
    drafted = int(((dr.team_id == team) & (dr.draft_year == season + 1) & (dr["round"] <= 3)).sum())
    c0, c1 = main.get((season, team)), main.get((season + 1, team))
    coach = 1.0 if (nrows.get((season, team), 1) > 1) or (c0 is not None and c1 is not None and c0 != c1) else 0.0
    return good, drafted, coach
rows = []
for r in post.itertuples():
    h = side(r.home_id, r.season, r.date); a = side(r.away_id, r.season, r.date)
    rows.append({"portal": h[0] - a[0], "drafted": h[1] - a[1], "coach": h[2] - a[2]})
post = pd.concat([post.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
spreads = gp.market_spreads(raw("betting_lines.json"))
post["spread"] = post.cfb_id.map(lambda c: spreads.get(int(c)) if pd.notna(c) else None).astype(float)
trm = fb[fb.season.isin(gp.TRAIN)].copy(); trm["spread"] = trm.cfb_id.map(lambda c: spreads.get(int(c)) if pd.notna(c) else None).astype(float); trm = trm[trm.spread.notna()]
k = gp.fit_logistic((-trm.spread.values)[:, None], trm.y.values)[0]
post["p_base"] = gp.sigmoid(post.z); post["p_mkt"] = gp.sigmoid(-k * post.spread)
print(f"postseason games 2021-2025: {len(post)}; portal entrants (70+) per game side mean {np.mean([abs(v) for v in post.portal]):.2f}; drafted r1-3 diff sd {post.drafted.std():.2f}; coach change share {np.mean(post.coach!=0):.2f}")
def loso(cols, data):
    p = np.zeros(len(data))
    for s in sorted(data.season.unique()):
        m = data.season == s
        X = np.c_[data.loc[~m, "z"], data.loc[~m, cols]] if cols else data.loc[~m, ["z"]].values
        b = gp.fit_logistic(X, data.loc[~m, "y"].values, l2=1.0)
        Xt = np.c_[data.loc[m, "z"], data.loc[m, cols]] if cols else data.loc[m, ["z"]].values
        p[m.values] = gp.sigmoid(Xt @ b)
    return p
rng = np.random.default_rng(0)
res = {"base model (as fitted on 2014-2020)": post.p_base, "base, recalibrated on postseason (LOSO)": loso([], post)}
for name, cols in (("+ portal entrants before the bowl", ["portal"]), ("+ drafted next spring (opt-out proxy)", ["drafted"]),
                   ("+ coaching change", ["coach"]), ("+ all three", ["portal", "drafted", "coach"])):
    res[name] = loso(cols, post)
sh = post.copy()
for c in ("portal", "drafted", "coach"):
    sh[c] = sh.groupby("season")[c].transform(lambda s: s.sample(frac=1, random_state=1).values)
res["PLACEBO all three shuffled within season"] = loso(["portal", "drafted", "coach"], sh)
mk = post.p_mkt.notna()
print(f"{'method':<46} {'Brier':>7} {'acc':>6}   (market on same {mk.sum()} games: {gp.brier(post.p_mkt[mk], post.y[mk]):.4f})")
for n, p in res.items():
    p = np.asarray(p); print(f"{n:<46} {gp.brier(p, post.y):7.4f} {gp.accuracy(p, post.y):6.3f}")
print("home-always/coin:", round(gp.brier(np.where(post.home == 1, 0.58, 0.5), post.y), 4))
