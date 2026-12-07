"""How much more should a conference championship, bowl or playoff game count in the earned order? Read-only, 0 requests (v4.29).

The owner's rule of 2026-12-06: they "absolutely count, and in some ways should count more than regular season". A weight of w makes such a
game count as w games in the solve. Per weight: Boise State's four scenarios (validate_earned_conference.py), the playoff field the
committee chose for 2024 and 2025, postseason games predicted from the regular season, and where the national champion finishes.
The weight is the owner's judgement about what to reward; this says what each choice does.

    python scripts/validate_earned_big_games.py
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
rr, NAMES, SID, conf = ver.rr, ver.NAMES, ver.SID, ver.conf
CHAMP = {2014: "Ohio State", 2015: "Alabama", 2016: "Clemson", 2017: "Alabama", 2018: "Clemson", 2019: "LSU", 2020: "Alabama", 2021: "Georgia",
         2022: "Georgia", 2023: "Michigan"}
parts_2425 = json.loads((ROOT / "data" / "raw" / "cfp_participants.json").read_text(encoding="utf-8"))
for p in parts_2425:
    if p["outcome"] not in ("eliminated", "runner_up", "runner-up"):
        CHAMP[p["season"]] = p["school"]
print("champions", CHAMP)


def earned(games, s, w, lam=rr.EARNED_LAM_TIER):
    return rr.earned_ratings(games, ver.fbs(s), lambda t: conf.get((int(t), s)), s, NAMES, big_game=w, lam_tier=lam)


def rank(S, t):
    return int(1 + sum(v > S[t] for v in S.values()))


g26 = ver.reg(2026)


def flipped(pairs):
    hit = lambda x: any(x["week"] == w and {x["home_team_id"], x["away_team_id"]} == {SID[a], SID[b]} for w, a, b in pairs)   # noqa: E731
    return [dict(x, home_score=x["away_score"], away_score=x["home_score"]) if hit(x) else x for x in g26]


SD = [(12, "Boise State", "San Diego State")]
OP = [(12, "Memphis", "Navy"), (13, "Memphis", "Temple"), (13, "Western Michigan", "Miami (OH)")]
for lam in (100.0, 75.0, 50.0):
    print(f"\npower gap ridge {lam:.0f}\n weight  Boise as played / SDSU / opponents / both   field in our top 12 (2024, 2025)   postseason winners, miss   champion's final rank")
    for w in (1.0, 1.25, 1.5, 2.0, 3.0):
        B = [rank(earned(g, 2026, w, lam), SID["Boise State"]) for g in (g26, flipped(SD), flipped(OP), flipped(SD + OP))]
        field = []
        for s in (2024, 2025):
            S = earned(ver.reg(s), s, w, lam)
            field.append(sum(rank(S, p["team_id"]) <= 12 for p in parts_2425 if p["season"] == s))
        rows = []
        for s in ver.SEASONS:
            rows += ver.later_rows(earned(ver.reg(s), s, w, lam), [x for x in ver.by[s] if x["season_type"] == "postseason"], s, ver.record(ver.reg(s))[2])
        acc, mae, _ = ver.loso(rows, ["gap", "home"])
        ch = {s: rank(earned(ver.by[s], s, w, lam), SID[c]) for s, c in sorted(CHAMP.items()) if s in ver.by}
        print(f"  {w:<6}{str(B):<45}{str(field):<36}{acc:.2%} {mae:.2f}          {list(ch.values())}  first in {sum(v == 1 for v in ch.values())} of {len(ch)}")
    S = earned(g26, 2026, 1.5, lam)
    print("  2026 at 1.5: " + ", ".join(f"{i + 1} {NAMES[t]}" for i, t in enumerate(sorted(S, key=S.get, reverse=True)[:27])))
print("\nregular season only, champion's rank:", [rank(earned(ver.reg(s), s, 1.0), SID[c]) for s, c in sorted(CHAMP.items()) if s in ver.by])
for s in (2024, 2025):
    for w in (1.0, 1.5, 2.0):
        S = earned(ver.by[s], s, w)
        print(s, "final, weight", w, ", ".join(f"{i + 1} {NAMES[t]}" for i, t in enumerate(sorted(S, key=S.get, reverse=True)[:12])))
