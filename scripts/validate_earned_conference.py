"""Should the earned order know how strong a conference is? Conference-term variants against four tests. Read-only.

Written for the owner's request of 2026-12-06: results between conferences, postseason included, should count for more, and Boise State
belongs at 20-25 as played, 15-20 had either it beaten San Diego State or its opponents finished stronger, 10-15 with both.

    python scripts/validate_earned_conference.py <folder holding rankings_YYYY.json from CFBD /rankings>

Per variant: (a) the owner's three targets; (b) later regular-season games, rated through week 10; (c) postseason games, rated on
the whole regular season (nearly all are between conferences, which is what the term claims to know); (d) the committee's last top 25 of
2024-2026, a reference and never an input. The placebo deals conference labels out at random, so the term exists and means nothing.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("ver", ROOT / "scripts" / "validate_earned_ranking.py")
ver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ver)
rr, vos, conf, NAMES, SID, SEASONS = ver.rr, ver.vos, ver.conf, ver.NAMES, ver.SID, ver.SEASONS
BIG = ver.BIG


def power_team(t, c, season):
    """SEC, Big Ten, Big 12, ACC and Notre Dame; the Pac-12 through 2023."""
    return c in BIG or NAMES.get(t) == "Notre Dame" or (c == "Pac-12" and season <= 2023)


def solve(games, season, cf=None, cap=7.0, bonus=12.0, lam=2.0, lam_conf=1e9, cross=1.0, lam_tier=1e9):
    """(earned by team, levels): the shipped solve plus a ridge on a conference level, on one power/non-power level (lam_tier), and a weight
    on cross-conference games. Both levels are measured from the games; no conference is given points."""
    ids = ver.fbs(season)
    cf = cf or {t: conf[(t, season)] for t in ids}
    gs = rr._clean(games, ids)
    cs = sorted(set(cf.values()))
    n, nc = len(ids), len(cs)
    pw = {t: float(power_team(t, cf[t], season)) for t in ids}
    ix, cx = {t: i for i, t in enumerate(ids)}, {c: n + i for i, c in enumerate(cs)}
    A, y, w = np.zeros((len(gs), n + nc + 2)), np.zeros(len(gs)), np.ones(len(gs))
    for k, (h, a, m, neutral, *_) in enumerate(gs):
        A[k, ix[h]] += 1; A[k, ix[a]] -= 1; A[k, cx[cf[h]]] += 1; A[k, cx[cf[a]]] -= 1
        A[k, -2] = pw[h] - pw[a]
        A[k, -1] = 0 if neutral else 1
        y[k] = rr.game_value(m, cap, bonus)
        w[k] = cross if cf[h] != cf[a] else 1.0
    reg = np.r_[np.full(n, lam), np.full(nc, lam_conf), lam_tier, 1e-6]
    s = np.linalg.solve(A.T @ (A * w[:, None]) + np.diag(reg), A.T @ (y * w))
    played = {t for g in gs for t in g[:2]}
    return {t: s[ix[t]] + s[cx[cf[t]]] + s[-2] * pw[t] for t in ids if t in played}, {"power tier": s[-2], **{c: s[cx[c]] for c in cs}}


def rank(S, t):
    return 1 + sum(v > S[t] for v in S.values())


V = [("shipped (no term)", {})] + [(f"conference {r}", dict(lam_conf=r)) for r in (50, 25, 15, 8, 3, 1)] + [
    (f"tier {r}", dict(lam_tier=r)) for r in (100, 50, 25, 10, 1)] + [
    ("tier 50 + conference 50", dict(lam_tier=50, lam_conf=50)), ("tier 25 + conference 25", dict(lam_tier=25, lam_conf=25)), ("tier 10 + conference 50", dict(lam_tier=10, lam_conf=50)),
    ("conference 3, cap 14", dict(lam_conf=3, cap=14)), ("conference 3, cross x1.5", dict(lam_conf=3, cross=1.5)), ("tier 10, cap 14", dict(lam_tier=10, cap=14)), ("tier 10, bonus 20", dict(lam_tier=10, bonus=20))]


def backtest(kw, post, rng=None):
    """(winner share, mean miss, games, power against non-power games) on later games or the postseason; rng deals the labels out (placebo)."""
    rows = []
    for s in SEASONS:
        g = ver.reg(s)
        early = g if post else [x for x in g if x["week"] <= 10]
        late = [x for x in ver.by[s] if x["season_type"] == "postseason"] if post else [x for x in g if x["week"] > 10]
        cf = None
        if rng is not None:
            ids = ver.fbs(s)
            cf = dict(zip(ids, rng.permutation([conf[(t, s)] for t in ids])))
        S, _ = solve(early, s, cf, **kw)
        rows += ver.later_rows(S, late, s, ver.record(early)[2])
    mixed = [r for r in rows if (conf[(r["h"], r["season"])] in BIG) != (conf[(r["a"], r["season"])] in BIG)]
    acc, mae, _ = ver.loso(rows, ["gap", "home"])
    return acc, mae, len(rows), len(mixed)


CFP = {}
for s in (2024, 2025, 2026):
    d = json.load(open(Path(sys.argv[1]) / f"rankings_{s}.json"))
    weeks = [(w["seasonType"] == "postseason", w["week"], p["ranks"]) for w in d for p in w["polls"] if "Playoff" in p["poll"] and "FCS" not in p["poll"]]
    if weeks:
        last = max(weeks, key=lambda x: x[:2])
        CFP[s] = {SID[r["school"]]: r["rank"] for r in last[2] if r["school"] in SID}
        print(f"CFP {s}: postseason={last[0]} week {last[1]}, {len(CFP[s])} teams: " + ", ".join(f"{k} {NAMES[t]}" for t, k in sorted(CFP[s].items(), key=lambda x: x[1])))

g26 = ver.reg(2026)
print("2026 weeks", max(x["week"] for x in g26), "games", len(g26))


def flipped(pairs):
    """2026 with each (week, team, team) game won by the other side."""
    out = []
    for x in g26:
        hit = any(x["week"] == w and {x["home_team_id"], x["away_team_id"]} == {SID[a], SID[b]} for w, a, b in pairs)
        out.append(dict(x, home_score=x["away_score"], away_score=x["home_score"]) if hit else x)
    assert sum(a is not b for a, b in zip(out, g26)) == len(pairs)
    return out


SD = [(12, "Boise State", "San Diego State")]
OP = [(12, "Memphis", "Navy"), (13, "Memphis", "Temple"), (13, "Western Michigan", "Miami (OH)")]
SCEN = [g26, flipped(SD), flipped(OP), flipped(SD + OP)]
b = SID["Boise State"]
print(f"\n{'variant':<24}{'Boise: played/SDSU/opps/both':>30}  {'later games':>16}{'postseason':>16}   CFP overlap top 25 and mean places off, 2024-2026")
for label, kw in V:
    R = [int(rank(solve(g, 2026, **kw)[0], b)) for g in SCEN]
    l, p = backtest(kw, False), backtest(kw, True)
    c = []
    for s in CFP:
        S, _ = solve(ver.reg(s), s, **kw)
        c.append(f"{sum(rank(S, t) <= len(CFP[s]) for t in CFP[s])} / {np.mean([abs(rank(S, t) - k) for t, k in CFP[s].items()]):.1f}")
    print(f"{label:<24}{str(R):>30}  {l[0]:>8.2%}{l[1]:>7.2f}{p[0]:>9.2%}{p[1]:>7.2f}   {'   '.join(c)}")
print(f"later games {l[2]}, postseason {p[2]} ({p[3]} between a power and a non-power conference)")
rng = np.random.default_rng(0)
for kw in (dict(lam_conf=8), dict(lam_tier=10)):
    P = [(backtest(kw, False, rng), backtest(kw, True, rng)) for _ in range(10)]
    print("placebo (labels dealt at random, 10 draws)", kw, f"later {np.mean([x[0][0] for x in P]):.2%} {np.mean([x[0][1] for x in P]):.2f}; postseason {np.mean([x[1][0] for x in P]):.2%} {np.mean([x[1][1] for x in P]):.2f}")

for label, kw in [v for v in V if v[0] in ("shipped (no term)", "conference 25", "tier 25", "tier 10", "tier 1", "tier 25 + conference 25")]:
    print(f"\n{label}")
    for s in (2024, 2025, 2026):
        S, L = solve(ver.reg(s), s, **kw)
        W = ver.record(ver.reg(s))
        o = sorted(S, key=S.get, reverse=True)
        print(f"  {s}: " + ", ".join(f"{i+1} {NAMES[t]} {W[0][t]}-{W[1][t]}" for i, t in enumerate(o[:25])))
        if kw:
            print("     levels " + ", ".join(f"{c} {v:+.1f}" for c, v in sorted(L.items(), key=lambda x: -x[1]) if abs(v) > .05))
print()
for s in (2024, 2025, 2026):
    for kind in ("regular", "postseason"):
        r = {}
        for x in ver.by[s]:
            p = vos.fbs_pair(x, conf, s)
            if x["season_type"] != kind or not p:
                continue
            ch, ca = conf[(p[0], s)], conf[(p[1], s)]
            if ch != ca:
                m = ver.margin(x)
                r.setdefault(ch, [0, 0])[m < 0] += 1; r.setdefault(ca, [0, 0])[m > 0] += 1
        print(s, kind, "out of conference:", ", ".join(f"{c} {w}-{l}" for c, (w, l) in sorted(r.items(), key=lambda z: -z[1][0] / sum(z[1]))))

print("the postseason counted as games (conference 8): levels before and after, and the top 12 after")
for s in (2024, 2025):
    a, b_ = solve(ver.reg(s), s, lam_conf=8), solve(ver.by[s], s, lam_conf=8)
    print(f"  {s}: " + ", ".join(f"{c} {a[1][c]:+.1f} to {b_[1][c]:+.1f}" for c in ("SEC", "Big Ten", "Big 12", "ACC")))
    print("     " + ", ".join(f"{i+1} {NAMES[t]}" for i, t in enumerate(sorted(b_[0], key=b_[0].get, reverse=True)[:12])))
