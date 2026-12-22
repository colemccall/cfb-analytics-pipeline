"""Week-by-week ratings for a season being played: the live chain re-run as it stood after each week.

Script 17 rates a season to date. This script runs the same chain once per completed week N, in a private copy of the data in
which nothing after week N can be seen:

    games.json   scores of games after week N removed, and of every postseason game (the schedule stays, so the "season in
                 progress" test sees the season as it stood); before v4.25.1 the postseason scores stayed, and script 10's
                 results reading, which solves from every scored game on file, let a finished season's bowls and playoff into
                 every week of its replay
    stats.json   per-game stat rows after week N removed; for every week but the latest the season-total rows keep only their
                 usage / PPA / award fields, so script 07 rebuilds each player's production from his games through N (before
                 v4.24 it read the whole season's totals into every week, and rated players on games they had not yet
                 played), and postseason totals are removed. The latest week of a season in progress keeps its totals: they are
                 cumulative to it. A finished season keeps none at any week (they run through the postseason).
    computed/    the season's own edge rows in ratings.json and team_ratings.json removed, so nothing from a finished run
                 can survive in a snapshot (script 07 only replaces the players it re-rates)
    team_advanced_season.json   (the defenders' opportunity index) the season's rows removed for every week but the latest.
                 The API gives only season-to-date totals, with no per-game file for 2026 to rebuild a week from, and the
                 index's own rule is that a season with under 300 defensive plays per team is "too partial to normalise"
                 (multiplier 1.0). The latest week keeps them: they are cumulative to exactly that point.
    06           --in-progress --through-week N    player EDGE from the games through N
    07                                             player ratings
    10           --through-week N                  team readings; team statistics summed from the box scores of weeks 1..N
                                                   (utils/box_scores.py), no line unit (see limits)

and exports two files, beside live_{season}.json in data/computed/ and the app's data/:

    weekly_teams_{season}.json     per team and week: record, headline, power, the three readings, both ranks, that week's game
                                   and its single-game grade
    weekly_players_{season}.json   per player and week: rating, games, basis, that week's game and its single-game grade

Single-game grades (what the progression shows beside the cumulative number):

    team    the game as a strength: margin (capped at +-28, the cap power uses) less the home edge, plus the opponent's strength at
            that week (points above an average team, the same solve as the results reading), through the same absolute anchors
            as the results reading (script 10 results_to_ovr). It answers "how good would a team have to be to do this to
            this opponent", on the headline scale.
    player  the game's adjusted score through the player's position anchors as if the whole season looked like it
            (edge_to_ovr(sqrt(12) x score)): one game of a full 12-game schedule. Only for players who hold a rating that week.

Offline by design: the children get a dead proxy, any request they attempt is counted and the run fails if there is one.
Nothing in the real data/raw or data/computed is modified.

    python scripts/17b_weekly_progression.py --season 2026
"""

import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils import opponent_strength as ostr  # noqa: E402
from utils.store import fill_shutouts  # noqa: E402
from utils.seasons import REGULAR_SEASON_GAMES  # noqa: E402
from utils.stat_agg import META_KEYS, parse_stat_data  # noqa: E402

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
MARGIN_CAP = 28.0        # the cap power uses on a game's margin (utils/results_rating.CAP)
SEASON_GAMES = REGULAR_SEASON_GAMES   # a single game is graded as one game of this many


def _module(file_name: str, alias: str):
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / file_name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def team_game_grade(margin: float, opp_strength: float, home_edge: float, venue: str, results_to_ovr) -> float:
    """One game as a team grade on the headline scale.

    margin is the team's points scored less allowed; venue is "home", "away" or "neutral"; home_edge is power's home edge in
    points; opp_strength is the opponent's off + dfn from the results solve at that week. The margin is capped at +-28, the home
    edge is taken off a home team's margin and added to an away team's, and the opponent's strength is added back.
    """
    m = max(-MARGIN_CAP, min(MARGIN_CAP, float(margin)))
    m += {"home": -home_edge, "away": home_edge}.get(venue, 0.0)
    return float(results_to_ovr(m + opp_strength))


def player_game_grade(adj_score: float, position_group: str, edge_to_ovr) -> float:
    """One game's adjusted score as a rating: the whole season looking like it (sqrt(12) x the score) through the position anchors."""
    return float(edge_to_ovr(math.sqrt(SEASON_GAMES) * float(adj_score), position_group))


def _conf_lookup(sandbox: Path, season: int, teams_raw: pd.DataFrame):
    """conf_of(team_id) as script 10 builds it: the season's harvested conference, else the team's current one; FCS has none."""
    cur = dict(zip(teams_raw["id"], teams_raw["conference"]))
    season_conf = {}
    path = sandbox / "raw" / "team_records.json"
    if path.exists():
        rec = pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))
        if not rec.empty:
            for r in rec[rec["season"] == season].dropna(subset=["team_id", "conference"]).itertuples():
                season_conf[int(r.team_id)] = r.conference
    return lambda t: None if t == ostr.FCS else (season_conf.get(int(t)) or cur.get(int(t)))


def _run(script: str, args: list, sandbox: Path) -> int:
    """Run one pipeline script against the sandbox with no network; return the number of requests it tried to make."""
    env = dict(os.environ, CFB_DATA_DIR=str(sandbox), PYTHONIOENCODING="utf-8",
               HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9")
    env.pop("CFB_REFRESH_YEARS", None)
    cmd = [sys.executable, "-B", "-W", "ignore", str(ROOT / "scripts" / script)] + args
    out = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=ROOT)
    text = out.stdout + out.stderr
    if out.returncode != 0:
        raise RuntimeError(f"{script} {' '.join(args)} failed:\n{text[-1200:]}")
    return sum(1 for ln in text.splitlines() if ln.startswith("  GET"))


def season_finished(stats: list, season: int) -> bool:
    """A season is finished when its player totals include the postseason: script 01's full harvest writes postseason_aggregate
    rows, the in-season refresh (01b) never does. Until v4.33 this was "a postseason game is scored", which was the same thing while
    only script 01 fetched the postseason; once 01b fetched bowl scores (December 2026) one bowl would have dropped the regular-season
    totals from the latest week of a season still in progress."""
    return any(r.get("season") == season and r.get("stat_type") == "postseason_aggregate" for r in stats)


def limit_to_week(sandbox: Path, season: int, games: list, week: int, latest_week) -> dict:
    """Cut the sandbox's stats and computed files to what was known after regular-season `week`; return what was cut.
    `latest_week` is the newest complete week of a season IN PROGRESS: only there are the season's totals (player and team
    advanced stats, all cumulative to the day they were fetched) in range, so only there are they kept. It is None for a finished
    season: its totals run through the postseason, so they are in range at no week (v4.25.1; before it, week 15 of 2024 and 2025
    kept them).

    Per-game stat rows of later games go. A season-total row (the API's cumulative figures, fetched on one day) cannot be
    cut to a week, so only its usage / PPA / award fields stay (script 07 then sums the player's own game rows through the
    week), and the postseason totals go. The season's rated rows in computed/ go too, so a player who is not re-rated this
    week cannot keep a rating from a finished run.
    """
    week_of = {g["id"]: g.get("week") for g in games if g.get("season") == season and g.get("season_type") == "regular"}
    cut = {"game_rows": 0, "totals_trimmed": 0, "postseason_totals": 0, "advanced_rows": 0}
    totals_in_range = latest_week is not None and week >= latest_week
    if not totals_in_range:
        apath = sandbox / "raw" / "team_advanced_season.json"
        rows = json.loads(apath.read_text(encoding="utf-8"))
        left = [r for r in rows if r.get("season") != season]
        cut["advanced_rows"] = len(rows) - len(left)
        apath.write_text(json.dumps(left, separators=(",", ":")), encoding="utf-8")
    path = sandbox / "raw" / "stats.json"
    kept = []
    for r in json.loads(path.read_text(encoding="utf-8")):
        if r.get("season") != season:
            kept.append(r)
        elif r.get("game_id") is not None:
            if (week_of.get(r["game_id"]) or 99) <= week:
                kept.append(r)
            else:
                cut["game_rows"] += 1
        elif r.get("stat_type") == "season_aggregate" and not totals_in_range:
            data = parse_stat_data(r.get("data"))
            kept.append({**r, "data": {k: v for k, v in data.items() if k in META_KEYS}})
            cut["totals_trimmed"] += 1
        elif r.get("stat_type") == "postseason_aggregate" and not totals_in_range:
            cut["postseason_totals"] += 1
        else:
            kept.append(r)
    path.write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")
    del kept
    for name, key in (("ratings", "player_season_id"), ("team_ratings", "team_id")):
        cpath = sandbox / "computed" / f"{name}.json"
        rows = json.loads(cpath.read_text(encoding="utf-8"))
        left = [r for r in rows if not (r.get("season") == season and r.get("engine") == "edge")]
        cut[f"{name}_rows"] = len(rows) - len(left)
        cpath.write_text(json.dumps(left, separators=(",", ":")), encoding="utf-8")
    return cut


def snapshot(season: int, week: int, latest_week: int, live17, t10, t07, mutate=None) -> dict:
    """Run the chain as of `week` and return that week's teams, players and game grades.

    `mutate(games)` (a test hook, never used by a run) alters the sandbox's game rows in place BEFORE the cut: the invariance
    validator scrambles the postseason with it to prove a snapshot cannot see it.
    """
    sandbox = Path(tempfile.mkdtemp(prefix=f"wk{week}_"))
    try:
        for sub in ("raw", "computed"):
            shutil.copytree(ROOT / "data" / sub, sandbox / sub)
        gpath = sandbox / "raw" / "games.json"
        games = json.loads(gpath.read_text(encoding="utf-8"))
        if mutate is not None:
            mutate(games)
        # A FINISHED season's totals (player and team) include the postseason, so no week of it has totals in range
        # (limit_to_week). The scores of every non-regular game go with the later weeks' either way.
        finished = season_finished(json.loads((sandbox / "raw" / "stats.json").read_text(encoding="utf-8")), season)
        for g in games:
            # Postseason weeks are numbered 1, 2, ... again, so they must be matched on the type, not the week: before v4.25.1
            # their scores stayed in every snapshot and script 10 (which solves results from every scored game on file) read them.
            if g.get("season") == season and (g.get("season_type") != "regular" or (g.get("week") or 99) > week):
                g["home_score"] = g["away_score"] = None
        gpath.write_text(json.dumps(games, separators=(",", ":")), encoding="utf-8")
        limit_to_week(sandbox, season, games, week, None if finished else latest_week)
        gdf = fill_shutouts(pd.DataFrame(games))     # a game's 0 is stored as missing; later weeks' scores are both missing and stay so

        gets = _run("06_compute_edge_scores.py", ["--season", str(season), "--in-progress", "--through-week", str(week)], sandbox)
        # Every EDGE row of this snapshot must have been cut at this week: its games and its team's game count are
        # the ones through week N (scripts/validate_snapshot_invariance.py checks the counts themselves).
        edge = json.loads((sandbox / "raw" / "player_edge.json").read_text(encoding="utf-8"))
        uncut = sum(1 for r in edge if r.get("season") == season and r.get("through_week") != week)
        if uncut:
            raise RuntimeError(f"week {week}: {uncut} EDGE rows were not cut at week {week}")
        gets += _run("07_compute_player_ratings.py", ["--season", str(season)], sandbox)
        # A live season is in progress at every week, as in script 17; a finished one lets script 10 decide from the schedule.
        live_flag = [] if finished else ["--in-progress"]
        gets += _run("10_compute_team_ratings.py", ["--season", str(season), "--through-week", str(week), *live_flag], sandbox)
        if gets:
            raise RuntimeError(f"week {week}: the children made {gets} request(s); the weekly run must be cache-only")

        fbs = set(pd.DataFrame(json.loads((ROOT / "data" / "raw" / "teams.json").read_text(encoding="utf-8")))["id"])
        progress = live17.season_progress(gdf, season, fbs)
        export = live17.build_export(season, sandbox, progress)
        export.pop("_roster", None)

        scores = pd.DataFrame(json.loads((sandbox / "raw" / "player_game_scores.json").read_text(encoding="utf-8")))
        ps = pd.DataFrame(json.loads((sandbox / "raw" / "player_seasons.json").read_text(encoding="utf-8")))
        ps = ps[ps["season"] == season][["id", "player_id"]].rename(columns={"id": "player_season_id"})
        teams_raw = pd.DataFrame(json.loads((ROOT / "data" / "raw" / "teams.json").read_text(encoding="utf-8")))
        conf_of = _conf_lookup(sandbox, season, teams_raw)
        scored = gdf[(gdf["season"] == season) & gdf["home_score"].notna() & gdf["away_score"].notna()].to_dict("records")
        # every team script 10 knows (not only the ones with a row this week): a game's opponent may have results and no rating yet
        strength = ostr.solve(scored, conf_of, [int(t) for t in teams_raw["id"]])
        return {"week": week, "export": export, "progress": progress, "strength": strength,
                "scores": scores.merge(ps, on="player_season_id"), "games": gdf[(gdf["season"] == season) & (gdf["week"] == week) & (gdf["season_type"] == "regular")]}
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def weekly_team_rows(snap: dict, t10) -> dict:
    """{team_id: row} for one snapshot: record, readings, ranks and the week's game with its grade."""
    ex, week = snap["export"], snap["week"]
    teams = ex["teams"]
    rk_head = {t["team_id"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -(t["overall_rating"] or -1e9)))}
    rk_pow = {t["team_id"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -(t["power_rating"] if t["power_rating"] is not None else -1e9)))}
    rk_blend = {t["team_id"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -(t["power_blend"] if t["power_blend"] is not None else -1e9)))}
    rk_earned = {t["team_id"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -(t["earned_rating"] if t["earned_rating"] is not None else -1e9)))}
    by_id = {t["team_id"]: t for t in teams}
    strength = snap["strength"]
    played = {}
    for g in snap["games"].to_dict("records"):
        if pd.isna(g["home_score"]) or pd.isna(g["away_score"]):
            continue
        for me, opp, mine, theirs, venue in ((g["home_team_id"], g["away_team_id"], g["home_score"], g["away_score"], "home"),
                                             (g["away_team_id"], g["home_team_id"], g["away_score"], g["home_score"], "away")):
            if pd.isna(me):
                continue
            me = int(me)
            opp_key = int(opp) if not pd.isna(opp) and int(opp) in strength else ostr.FCS
            opp_s = strength[opp_key]["off"] + strength[opp_key]["dfn"]
            home_edge = (by_id.get(me) or {}).get("home_edge") or 0.0
            v = "neutral" if g.get("neutral_site") == True else venue   # noqa: E712
            played[me] = {"gid": int(g["id"]), "pf": int(mine), "pa": int(theirs),
                          "opp": int(opp) if not pd.isna(opp) and int(opp) in by_id else None,
                          "venue": v,
                          "grade": round(team_game_grade(mine - theirs, opp_s, home_edge, v, t10.results_to_ovr), 1)}
    out = {}
    for t in teams:
        tid = t["team_id"]
        row = {"week": week, "w": t["wins"], "l": t["losses"],
               "head": _r(t["overall_rating"]), "power": _r(t["power_rating"], 2),
               "roster": _r(t["roster_half"]), "stats": _r(t["stats_half"]), "results": _r(t["results_half"]),
               "off": _r(t["offense_rating"]), "def": _r(t["defense_rating"]), "groups": t.get("roster_groups"),
               "blend": _r(t["power_blend"], 2), "earned": _r(t["earned_rating"], 2),
               "rk_head": rk_head[tid], "rk_power": rk_pow[tid], "rk_blend": rk_blend[tid], "rk_earned": rk_earned[tid]}
        row.update(played.get(tid, {}))
        out[tid] = row
    return out


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def weekly_player_rows(snap: dict, t07) -> dict:
    """{player_id: [week, rating, games, basis, game_id, grade]} for the players who hold a rating that week."""
    sc = snap["scores"]
    gids = set(int(g) for g in snap["games"]["id"])
    this_week = sc[sc["game_id"].isin(gids)]
    adj = {}
    for r in this_week.itertuples():
        adj.setdefault(int(r.player_id), {})[int(r.game_id)] = float(r.adj_score)
    out = {}
    for p in snap["export"]["players"]:
        pid = p["player_id"]
        game = next(iter(adj.get(pid, {}).items()), None)
        grade = round(player_game_grade(game[1], p["position_group"], t07.edge_to_ovr), 1) if game else None
        out[pid] = [snap["week"], p["overall_rating"], p["games_played"], "P" if p["rating_basis"] == "production" else "B",
                    game[0] if game else None, grade]
    return out


def main() -> None:
    """Snapshot every completed week (or --weeks), assemble the two weekly files and write them beside live_{season}.json.

    Prints how the last snapshot compares with the live file (players should be identical; teams differ by the line unit).
    """
    ap = argparse.ArgumentParser(description="Week-by-week ratings for a season in progress")
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--weeks", type=int, nargs="*", help="only these weeks (default: every complete week)")
    ap.add_argument("--through-week", type=int, default=None,
                    help="treat this as the last week: later complete weeks are ignored (a replay of a finished season stops at the "
                         "last week whose team box scores are cached)")
    args = ap.parse_args()

    live17 = _module("17_live_season.py", "live17")
    t10 = _module("10_compute_team_ratings.py", "t10")
    t07 = _module("07_compute_player_ratings.py", "t07")
    games = fill_shutouts(pd.DataFrame(json.loads((ROOT / "data" / "raw" / "games.json").read_text(encoding="utf-8"))))
    fbs = set(pd.DataFrame(json.loads((ROOT / "data" / "raw" / "teams.json").read_text(encoding="utf-8")))["id"])
    # Only COMPLETE weeks get a snapshot (live17.COMPLETE_WEEK_SHARE of a week's FBS-involved games scored): a Tuesday-to-Friday
    # week with 7 of its 314 games played is not a week, and a snapshot of it would be a different, thinner number than the
    # one the next refresh replaces it with.
    complete = [w for w in live17.complete_weeks(games, args.season, fbs) if args.through_week is None or w <= args.through_week]
    if not complete:
        sys.exit(f"No completed regular-season weeks for {args.season}.")
    latest_week = max(complete)
    weeks = [w for w in complete if not args.weeks or w in args.weeks]
    if not weeks:
        sys.exit(f"None of the requested weeks is complete for {args.season} (complete: {complete}).")
    print(f"{args.season}: weeks {weeks[0]}-{weeks[-1]} (latest complete week {latest_week})")

    team_weeks: dict = {}
    player_weeks: dict = {}
    snaps = {}
    for wk in weeks:
        print(f"  week {wk} ...", flush=True)
        snap = snapshot(args.season, wk, latest_week, live17, t10, t07)
        snaps[wk] = snap
        for tid, row in weekly_team_rows(snap, t10).items():
            team_weeks.setdefault(tid, []).append(row)
        for pid, row in weekly_player_rows(snap, t07).items():
            player_weeks.setdefault(pid, []).append(row)
        print(f"    {len(snap['export']['teams'])} teams, {len(snap['export']['players'])} rated players", flush=True)

    # How far the last snapshot sits from the live file: players should be identical (same games, same chain), teams differ
    # only by the line unit, which the weekly run leaves out.
    live_path = ROOT / "data" / "computed" / f"live_{args.season}.json"
    check = {}
    if live_path.exists():
        live = json.loads(live_path.read_text(encoding="utf-8"))
        if live["through_week"] == weeks[-1]:
            lt = {t["team_id"]: t["overall_rating"] for t in live["teams"]}
            d = [abs(r[-1]["head"] - lt[tid]) for tid, r in team_weeks.items() if tid in lt and r[-1]["head"] is not None and lt[tid] is not None]
            lp = {p["player_id"]: p["overall_rating"] for p in live["players"]}
            pd_ = [abs(r[-1][1] - lp[pid]) for pid, r in player_weeks.items() if pid in lp]
            check = {"live_week": live["through_week"], "teams_compared": len(d),
                     "headline_mean_abs_diff": round(sum(d) / len(d), 3), "headline_max_abs_diff": round(max(d), 2),
                     "players_compared": len(pd_), "player_max_abs_diff": round(max(pd_), 2) if pd_ else None}
            print("  against live_%d.json: %s" % (args.season, check))

    names = {t["team_id"]: t["school"] for t in snaps[weeks[-1]]["export"]["teams"]}
    doc_t = {"season": args.season, "weeks": weeks, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "check_vs_live": check,
             "teams": {str(tid): {"school": names.get(tid), "weeks": rows} for tid, rows in sorted(team_weeks.items())}}
    doc_p = {"season": args.season, "weeks": weeks, "generated_at": doc_t["generated_at"],
             "fields": ["week", "rating", "games", "basis", "game_id", "grade"],
             "players": {str(pid): rows for pid, rows in sorted(player_weeks.items())}}
    for name, doc in ((f"weekly_teams_{args.season}.json", doc_t), (f"weekly_players_{args.season}.json", doc_p)):
        text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        for dest in (ROOT / "data" / "computed", APP_DATA):
            dest.mkdir(parents=True, exist_ok=True)
            (dest / name).write_text(text, encoding="utf-8")
        print(f"wrote {name} ({len(text) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
