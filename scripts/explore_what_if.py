"""What would a different result have done to a team's earned rank? Read-only, 0 requests.

Written for the owner's question of 2026-12-06: where would Boise State be had it beaten San Diego State instead of losing 22-20 at
home, and how much would Memphis and Western Michigan finishing stronger have lifted it? The earned order is one linear solve over the
season's games, so a changed result is solved again exactly, not estimated.

    python scripts/explore_what_if.py

(1) Reproduce the live earned order; stop if it differs by more than rounding.
(2) The named scenarios: earned, games-only power, and the headline rating's results share.
(3) Boise State's own games, each flipped alone (same margin, other winner).
(4) Every game Boise State did NOT play, flipped alone: which helped or hurt it most.
(5) Control for (2): the same number of close losses flipped for random teams that are not Boise State opponents.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


from utils import opponent_strength as ostr, results_rating as rr  # noqa: E402
from utils.store import fill_shutouts, read_raw  # noqa: E402

t10 = _module("10_compute_team_ratings.py", "t10")
SEASON, ME = 2026, "Boise State"
live = json.loads((ROOT.parent / "cfb-analytics-app" / "data" / f"live_{SEASON}.json").read_text(encoding="utf-8"))
LIVE = {t["team_id"]: t for t in live["teams"]}
ID = {t["school"]: t["team_id"] for t in live["teams"]}
NAME = {v: k for k, v in ID.items()}
g = fill_shutouts(read_raw("games"))
g = g[(g["season"] == SEASON) & (g["season_type"] == "regular") & g["home_score"].notna() & g["away_score"].notna()]
GAMES = g.to_dict("records")
PAIR = [i for i, x in enumerate(GAMES) if x["home_team_id"] in LIVE and x["away_team_id"] in LIVE]
teams = [(int(r.id), r.school, r.conference) for r in read_raw("teams").itertuples()]
_, _, CONF = t10._season_solve_inputs(SEASON, teams)
me = ID[ME]


def flip(idx):
    """The season with each game in `idx` won by the other side: the two scores trade places."""
    out = list(GAMES)
    for i in idx:
        out[i] = dict(out[i], home_score=GAMES[i]["away_score"], away_score=GAMES[i]["home_score"])
    return out


def earned(games):
    return rr.earned_ratings(games, LIVE, CONF, SEASON, {t[0]: t[1] for t in teams})


def power(games):
    parts, _ = rr.power_components(games, {t: 70.0 for t in LIVE}, CONF)
    return {t: p["power"] for t, p in parts.items()}


def headline(games):
    """The live headline with only its results reading re-solved; the roster and stats readings cannot know another game's box score."""
    s = ostr.team_strength(games, CONF, [t[0] for t in teams])
    return {t: LIVE[t]["overall_rating"] + t10.W_RESULTS_BLEND * (t10.results_to_ovr(s[t]["off"] + s[t]["dfn"]) - LIVE[t]["results_half"])
            for t in LIVE if t in s and LIVE[t]["results_half"] is not None}


def rank(S, t=me):
    return 1 + sum(v > S[t] for v in S.values())


def find(week, a, b):
    hit = [i for i in PAIR if GAMES[i]["week"] == week and {GAMES[i]["home_team_id"], GAMES[i]["away_team_id"]} == {ID[a], ID[b]}]
    assert len(hit) == 1, (week, a, b, hit)
    return hit[0]


def text(i):
    x = GAMES[i]
    return f"W{int(x['week'])} {x['away_team_name']} {int(x['away_score'])} at {x['home_team_name']} {int(x['home_score'])}"


base = earned(GAMES)
gap = max(abs(base[t] - LIVE[t]["earned_rating"]) for t in base)
hgap = max(abs(v - LIVE[t]["overall_rating"]) for t, v in headline(GAMES).items())
pgap = max(abs(v - LIVE[t]["power_rating"]) for t, v in power(GAMES).items())
print(f"(1) through week {live['through_week']}: {len(PAIR)} FBS games; largest gap to the live file: earned {gap:.3f}, power {pgap:.3f}, headline {hgap:.3f}")
assert max(gap, pgap, hgap) < 0.05, "the solve does not reproduce the live file"
order = sorted(base, key=lambda t: -base[t])
print("    " + ", ".join(f"{i + 1} {NAME[t]} {LIVE[t]['wins']}-{LIVE[t]['losses']} {base[t]:.2f}" for i, t in enumerate(order[:25])))

sdsu = [find(12, ME, "San Diego State")]
mem = [find(12, "Memphis", "Navy"), find(13, "Memphis", "Temple")]
wmu = [find(13, "Western Michigan", "Miami (OH)")]
SC = [("as played", []), ("beat San Diego State in week 12 (22-20)", sdsu), ("Memphis beats Navy and Temple", mem),
      ("Western Michigan beats Miami (OH)", wmu), ("Memphis and Western Michigan both", mem + wmu), ("all of it", sdsu + mem + wmu),
      ("beat Oregon in week 1 (34-27)", [find(1, ME, "Oregon")]), ("beat Oregon and San Diego State", [find(1, ME, "Oregon")] + sdsu)]
print(f"\n(2) {ME}:{'':<33}earned  rank    power  rank   headline  rank   Memphis  W Mich (earned rank)")
for label, idx in SC:
    G = flip(idx)
    E, P, H = earned(G), power(G), headline(G)
    print(f"    {label:<42}{E[me]:>6.2f}{rank(E):>6}{P[me]:>9.2f}{rank(P):>6}{H[me]:>11.2f}{rank(H):>6}{rank(E, ID['Memphis']):>10}{rank(E, ID['Western Michigan']):>8}")

one = {i: earned(flip([i])) for i in PAIR}
print(f"\n(3) each of {ME}'s games flipped alone")
for i in PAIR:
    if me in (GAMES[i]["home_team_id"], GAMES[i]["away_team_id"]):
        print(f"    {text(i):<52}{one[i][me] - base[me]:+6.2f}   #{rank(base)} to #{rank(one[i])}")

rest = sorted((i for i in PAIR if me not in (GAMES[i]["home_team_id"], GAMES[i]["away_team_id"])), key=lambda i: one[i][me])
d = np.array([one[i][me] - base[me] for i in rest])
moved = [i for i in rest if rank(one[i]) != rank(base)]
print(f"\n(4) {len(rest)} games {ME} did not play, each flipped alone: median size {np.median(np.abs(d)):.3f}, largest {np.abs(d).max():.2f}; "
      f"{len(moved)} change its rank, best #{min(rank(one[i]) for i in rest)}, worst #{max(rank(one[i]) for i in rest)}")
for lab, part in (("would have helped most", rest[::-1][:8]), ("would have hurt most", rest[:8])):
    print(f"    {lab}")
    for i in part:
        print(f"      {text(i):<56}{one[i][me] - base[me]:+6.2f}   to #{rank(one[i])}")

opp = {GAMES[i][k] for i in PAIR for k in ("home_team_id", "away_team_id") if me in (GAMES[i]["home_team_id"], GAMES[i]["away_team_id"])}
far = [i for i in PAIR if GAMES[i]["home_team_id"] not in opp and GAMES[i]["away_team_id"] not in opp
       and abs(GAMES[i]["home_score"] - GAMES[i]["away_score"]) <= 7 and GAMES[i]["week"] >= 12]
rng = np.random.default_rng(0)
ctl = [earned(flip(rng.choice(far, 3, replace=False)))[me] - base[me] for _ in range(500)]
both = earned(flip(mem + wmu))[me] - base[me]
print(f"\n(5) control: 3 close late games among teams {ME} never played ({len(far)} to draw from), 500 draws: "
      f"mean size {np.mean(np.abs(ctl)):.3f}, 95th percentile {np.percentile(np.abs(ctl), 95):.3f}; Memphis and Western Michigan: {both:+.3f}")
