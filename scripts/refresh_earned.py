"""Recompute only the earned order, everywhere it is stored, without rerunning the chain. 0 requests (v4.29).

The earned number reads games and conferences and nothing else, so a change to its constants does not need scripts 06 to 17b (nine
hours with the 2024 and 2025 replays). Rewrites EARNED_FIELDS in computed/team_ratings.json, computed/live_*.json and the weekly
files' `earned` and `rk_earned`, with the same functions the chain calls. Then run script 12 (all seasons), 21 and 22.

    python scripts/refresh_earned.py --check-v427     # prove the reading of every file: the v4.27 solve must reproduce what is stored
    python scripts/refresh_earned.py                  # write
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils.results_rating import EARNED_FIELDS, earned_ratings, season_earned  # noqa: E402
from utils.store import fill_shutouts, read_raw, write_app_live, write_app_weekly_team_files  # noqa: E402

COMPUTED = ROOT / "data" / "computed"
APP = ROOT.parent / "cfb-analytics-app" / "data"


def main() -> None:
    """Solve every stored season (and replayed week) again and write it, or with --check-v427 only compare the old solve with the files."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-v427", action="store_true")
    check = ap.parse_args().check_v427
    teams, recs, games = read_raw("teams"), read_raw("team_records"), fill_shutouts(read_raw("games"))
    names, cur = dict(zip(teams["id"], teams["school"])), dict(zip(teams["id"], teams["conference"]))
    worst = {}

    def solve(season, ids, week=None):
        sc = {int(r.team_id): r.conference for r in recs[recs["season"] == season].dropna(subset=["team_id", "conference"]).itertuples()}
        gs = games[(games["season"] == season) & games["season_type"].isin(["regular", "postseason"])].to_dict("records")
        if week is not None:      # as script 17b cuts a week: the schedule stays, later scores do not
            gs = [g if g["season_type"] == "regular" and (g["week"] or 99) <= week else {**g, "home_score": None, "away_score": None} for g in gs]
        conf = lambda t: sc.get(int(t)) or cur.get(int(t))   # noqa: E731
        if check:
            old = earned_ratings([g for g in gs if g["season_type"] == "regular"], ids, conf)
            return {t: {"earned_rating": v} for t, v in old.items()}
        return season_earned(gs, ids, conf, season, names)

    def compare(label, stored, new):
        pairs = [(stored[t], new.get(t, {}).get("earned_rating")) for t in stored]
        missing = sum((a is None) != (b is None) for a, b in pairs)
        gap = max((abs(a - b) for a, b in pairs if a is not None and b is not None), default=0.0)
        worst[label] = (round(gap, 4), missing, len(pairs))

    path = COMPUTED / "team_ratings.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    live = {int(p.stem.split("_")[1]) for p in COMPUTED.glob("live_2*.json")}      # a live season's earned number lives in its live file
    for season in sorted({r["season"] for r in rows} - live):
        mine = [r for r in rows if r["season"] == season and r.get("engine") == "edge" and r.get("power_rating") is not None]
        if not mine:
            continue
        new = solve(season, [r["team_id"] for r in mine])
        compare(f"season {season}", {r["team_id"]: r.get("earned_rating") for r in mine}, new)
        for r in mine:
            r.update(new.get(r["team_id"]) or dict.fromkeys(EARNED_FIELDS))
    if not check:
        path.write_text(json.dumps(rows, separators=(",", ":"), allow_nan=False), encoding="utf-8")

    for path in sorted(COMPUTED.glob("live_2*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        new = solve(doc["season"], [t["team_id"] for t in doc["teams"] if t["power_rating"] is not None])
        compare(path.name, {t["team_id"]: t["earned_rating"] for t in doc["teams"]}, new)
        for t in doc["teams"]:
            t.update(new.get(t["team_id"]) or dict.fromkeys(EARNED_FIELDS))
        if not check:
            path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
            write_app_live(doc, APP)              # v4.44: the app's copy is split, live_{season}.json + live_players_{season}.json

    for path in sorted(COMPUTED.glob("weekly_teams_*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for week in doc["weeks"]:
            at = {int(t): r for t, d in doc["teams"].items() for r in d["weeks"] if r["week"] == week}
            new = solve(doc["season"], [t for t, r in at.items() if r["power"] is not None], week)
            compare(f"{path.stem} w{week}", {t: r["earned"] for t, r in at.items()}, new)
            for t, r in at.items():
                r["earned"] = new.get(t, {}).get("earned_rating")
            for i, t in enumerate(sorted(at, key=lambda t: -(at[t]["earned"] if at[t]["earned"] is not None else -1e9))):
                at[t]["rk_earned"] = i + 1
        if not check:
            for dest in (COMPUTED, APP):
                (dest / path.name).write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
            write_app_weekly_team_files(doc, APP)   # v4.48: the per-team copies a team page reads
    for k, (gap, missing, n) in worst.items():
        if not check or gap > 0.006 or missing:
            print(f"  {k}: largest difference {gap}, {missing} of {n} with a number on one side only")
    print(f"{len(worst)} sets; largest difference {max(v[0] for v in worst.values())}" + ("; nothing written" if check else "; written"))


if __name__ == "__main__":
    main()
