"""Export the harvested tables no screen showed: polls, betting lines, game weather, expected wins,
returning production, head coaches, results against the spread, the NFL draft and per-player
WEPA and success rates.

v4.46 (owner, 2026-12-29: "finish building out all the data files that allow me to dive deep into
the weeds, stats, and ratings of players and teams"). Every value here is a harvested number,
joined to the app's own ids and written as it was harvested: nothing is modelled, rescaled or
filled. A value the source does not have is absent, never zero.

Reads data/raw/: rankings, betting_lines, game_weather, team_records, returning_production,
coaches, team_ats, draft_picks, player_wepa, player_success, games, players.

Writes the app's data/:
  team_extras/{season}.json  2008-2026, one file a season:
      polls  {poll: [{week, type, ranks: [[rank, team_id|null, school, points, first_place_votes]]}]}
             for the AP Top 25, the Coaches Poll and the Playoff Committee Rankings
      teams  {team_id: {expected_wins, coach, returning, ats, ap_pre, ap_final, ap_best, cfp_final}}
      games  {game_id: {line: [home_spread, over_under, provider], weather: [temp_f, wind_mph,
              precip_in, condition, indoors]}}  keyed by the app's game_id (schedules_{season}.json)
  team_extras/by_team.json  {fields, teams: {team_id: {season: [ap_final, cfp_final, coach, coach_season_n, expected_wins]}}},
      the per-season marks one team's History page draws, without its fetching every season
  draft.json  {players: {player_id: [year, round, pick, overall, nfl_team, position]},
               teams: {team_id: [[year, round, overall, name, player_id|null, position], ...]},
               linked, picks}
  story_sources.json  v4.47: the rows This Week's storylines choose from (breakout calls, graded classes, each season's best
               team performance), cut from trajectory.json, recruiting_roi.json and team_performance.json
  maps/{season}.json  2008-2026: {states: {ST: {players, rated, mean, elite, blue, top: [[ovr, player_id, name, team_id, pos]]}},
               teams_by_state: {ST: [team_id]}, unknown}, from the app's own roster files (read_app_rosters)
  player_extras/{season}.json  2014-2025: {player_id: {wepa: {passing|rushing|kicking: [wepa, plays]},
               success: {passing: [rate, plays], rushing: [rate, plays]}}}

Joins: a game by games.cfb_api_id (the source's game id) to games.id (the app's); a player by
players.cfb_api_id (the source's athlete id) to players.id. A draft pick whose athlete is not in
players.json keeps its school (team_id) and name but no player_id.

    python scripts/29_export_extras.py
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils.json_utils import write_json  # noqa: E402
from utils.store import APP_DATA_DIR, read_app_rosters, read_raw, write_app_player_shards  # noqa: E402

FIRST_SEASON, LAST_SEASON = 2008, 2026
POLLS = {"AP Top 25": "ap", "Coaches Poll": "coaches", "Playoff Committee Rankings": "cfp"}
# The line a game shows: the consensus where the source has one, else the first book in this order with a spread.
LINE_ORDER = ["consensus", "ESPN Bet", "DraftKings", "Draft Kings", "Bovada", "William Hill (New Jersey)", "teamrankings", "numberfire"]


def _num(v):
    """A finite float, or None for a missing or NaN value (missing is unknown, never zero)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _int(v):
    """An int, or None for a missing or NaN value."""
    f = _num(v)
    return None if f is None else int(f)


def _rows(table: str) -> list[dict]:
    """A raw table as a list of dicts (empty when the table is absent)."""
    try:
        df = read_raw(table)
    except FileNotFoundError:
        return []
    return df.to_dict("records") if len(df) else []


def build_polls(rankings: list[dict]) -> dict:
    """{season: {poll: [{week, type, ranks}]}} for the three polls the site shows, weeks in order, postseason last."""
    out: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rankings:
        key = POLLS.get(r.get("poll"))
        season = _int(r.get("season"))
        if not key or season is None:
            continue
        wk = (0 if r.get("season_type") == "regular" else 1, _int(r.get("week")) or 0)
        out[season][r["poll"]][wk].append([_int(r.get("rank")), _int(r.get("team_id")), r.get("school"),
                                           _int(r.get("points")), _int(r.get("first_place_votes"))])
    polls: dict = {}
    for season, by_poll in out.items():
        polls[season] = {}
        for poll, by_week in by_poll.items():
            polls[season][poll] = [{"week": wk[1], "type": "regular" if wk[0] == 0 else "postseason",
                                    "ranks": sorted(rows, key=lambda x: (x[0] is None, x[0] or 0))}
                                   for wk, rows in sorted(by_week.items())]
    return polls


def poll_marks(polls_season: dict) -> dict:
    """{team_id: {ap_pre, ap_final, ap_best, cfp_final}} from one season's polls: the first and last AP poll, the best AP rank
    in any week, and the committee's last ranking."""
    marks: dict = defaultdict(dict)
    ap = polls_season.get("AP Top 25", [])
    if ap:
        for rank, tid, *_ in ap[0]["ranks"]:
            if tid is not None:
                marks[tid]["ap_pre"] = rank
        for rank, tid, *_ in ap[-1]["ranks"]:
            if tid is not None:
                marks[tid]["ap_final"] = rank
        for week in ap:
            for rank, tid, *_ in week["ranks"]:
                if tid is not None and rank is not None and rank < marks[tid].get("ap_best", 99):
                    marks[tid]["ap_best"] = rank
    cfp = polls_season.get("Playoff Committee Rankings", [])
    if cfp:
        for rank, tid, *_ in cfp[-1]["ranks"]:
            if tid is not None:
                marks[tid]["cfp_final"] = rank
    return marks


def build_games(games: list[dict], lines: list[dict], weather: list[dict]) -> dict:
    """{season: {game_id: {line, weather}}} keyed by the app's game id. A game with neither is left out."""
    app_id = {_int(g.get("cfb_api_id")): (_int(g.get("id")), _int(g.get("season"))) for g in games if _int(g.get("cfb_api_id"))}
    by_game: dict = defaultdict(list)
    for b in lines:
        if _num(b.get("spread")) is not None or _num(b.get("over_under")) is not None:
            by_game[_int(b.get("game_cfb_id"))].append(b)
    rank = {p: i for i, p in enumerate(LINE_ORDER)}
    out: dict = defaultdict(dict)
    for cfb, books in by_game.items():
        if cfb not in app_id:
            continue
        gid, season = app_id[cfb]
        books.sort(key=lambda b: (_num(b.get("spread")) is None, rank.get(b.get("provider"), len(LINE_ORDER))))
        b = books[0]
        out[season].setdefault(gid, {})["line"] = [_num(b.get("spread")), _num(b.get("over_under")), b.get("provider") or "unnamed"]
    for w in weather:
        cfb = _int(w.get("game_cfb_id"))
        if cfb not in app_id:
            continue
        gid, season = app_id[cfb]
        cell = [_num(w.get("temperature")), _num(w.get("windSpeed")), _num(w.get("precipitation")),
                w.get("weatherCondition") or None, bool(w.get("gameIndoors"))]
        if any(v is not None for v in cell[:4]) or cell[4]:
            out[season].setdefault(gid, {})["weather"] = cell
    return out


def build_coaches(coaches: list[dict]) -> dict:
    """{season: {team_id: {name, season_n, record, career_at_school, hired}}}: the head coach of each team-season, which of his
    seasons at the school this is, and his record there through it. A team with two coaches in a season keeps the one with more
    games (the other is listed by name only)."""
    rows = sorted((c for c in coaches if _int(c.get("team_id")) is not None), key=lambda c: (_int(c["coach_id"]), _int(c["team_id"]), _int(c["season"])))
    run: dict = {}
    per: dict = defaultdict(dict)
    for c in rows:
        key = (_int(c["coach_id"]), _int(c["team_id"]))
        n, w, l = run.get(key, (0, 0, 0))
        n, w, l = n + 1, w + (_int(c.get("wins")) or 0), l + (_int(c.get("losses")) or 0)
        run[key] = (n, w, l)
        season, tid = _int(c["season"]), _int(c["team_id"])
        cell = {"name": c.get("coach_name"), "season_n": n, "record": [_int(c.get("wins")), _int(c.get("losses"))],
                "at_school": [w, l], "hired": str(c.get("hire_date") or "")[:4] or None, "games": _int(c.get("games")) or 0}
        prev = per[season].get(tid)
        if prev is None or cell["games"] > prev["games"]:
            if prev is not None:
                cell["also"] = prev["name"]
            per[season][tid] = cell
        else:
            prev["also"] = cell["name"]
    for season in per.values():
        for cell in season.values():
            cell.pop("games", None)
    return per


def build_team_marks(records, returning, ats) -> dict:
    """{season: {team_id: {expected_wins, returning, ats}}} from the source's team records, returning production and ATS tables."""
    out: dict = defaultdict(lambda: defaultdict(dict))
    for r in records:
        season, tid = _int(r.get("year")), _int(r.get("team_id"))
        if season is None or tid is None or _num(r.get("expectedWins")) is None:
            continue
        out[season][tid]["expected_wins"] = round(_num(r["expectedWins"]), 2)
    for r in returning:
        season, tid = _int(r.get("season")), _int(r.get("team_id"))
        if season is None or tid is None:
            continue
        out[season][tid]["returning"] = {k: _num(r.get(src)) for k, src in
                                         [("ppa", "percentPPA"), ("pass_ppa", "percentPassingPPA"), ("rush_ppa", "percentRushingPPA"),
                                          ("rec_ppa", "percentReceivingPPA"), ("usage", "usage")]}
    for r in ats:
        season, tid = _int(r.get("season")), _int(r.get("team_id"))
        if season is None or tid is None:
            continue
        out[season][tid]["ats"] = [_int(r.get("atsWins")), _int(r.get("atsLosses")), _int(r.get("atsPushes")), _num(r.get("avgCoverMargin"))]
    return out


def _name_key(name) -> str:
    """A name reduced to letters, without a suffix: "B.J. Raji Jr." and "BJ Raji" meet."""
    import re
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", str(name or "").lower()))


def roster_names(rosters_by_season: dict) -> dict:
    """{(season, team_id, name key): {player_id}} over the app's rosters, for the draft's name fallback."""
    out: dict = defaultdict(set)
    for season, teams in rosters_by_season.items():
        for key, rows in (teams or {}).items():
            tid = _int(key)
            for r in rows or []:
                if tid is not None and r.get("player_id") is not None:
                    out[(season, tid, _name_key(r.get("name")))].add(r["player_id"])
    return out


def build_draft(picks: list[dict], athlete: dict, names: dict | None = None) -> dict:
    """draft.json: each linked player's pick, and each school's picks by year (linked or not).

    v4.59: a pick whose athlete id is not in players (or has none) falls back to its name on its school's roster in either of the two
    seasons before the draft, when exactly one player matches and that player holds no pick of his own. On the 3,909 picks the id
    links and that have a school, the same match names the same player 3,904 times (99.9%); it reached 89 of 848 unlinked picks."""
    names = names or {}
    ordered = sorted(picks, key=lambda d: (_int(d.get("year")) or 0, _int(d.get("overall")) or 0))
    by_id = {d_i: athlete.get(str(_int(d.get("collegeAthleteId")))) for d_i, d in enumerate(ordered)}
    taken = {pid for pid in by_id.values() if pid is not None}
    players, teams, linked, by_name = {}, defaultdict(list), 0, 0
    for d_i, d in enumerate(ordered):
        pid = by_id[d_i]
        year = _int(d.get("year"))
        tid0 = _int(d.get("team_id"))
        if pid is None and tid0 is not None and year is not None:
            hits = set().union(*(names.get((s, tid0, _name_key(d.get("name"))), set()) for s in (year - 1, year - 2)))
            if len(hits) == 1 and next(iter(hits)) not in taken:
                pid = next(iter(hits))
                taken.add(pid)
                by_name += 1
        if pid is not None:
            linked += 1
            players[str(pid)] = [year, _int(d.get("round")), _int(d.get("pick")), _int(d.get("overall")), d.get("nflTeam"), d.get("position")]
        tid = _int(d.get("team_id"))
        if tid is not None:
            teams[str(tid)].append([year, _int(d.get("round")), _int(d.get("overall")), d.get("name"), pid, d.get("position")])
    return {"players": players, "teams": dict(teams), "linked": linked, "linked_by_name": by_name, "picks": len(picks)}


def build_player_extras(wepa: list[dict], success: list[dict], athlete: dict) -> dict:
    """{season: {player_id: {wepa, success}}}: WEPA by kind with its play count, success rate by kind with its play count."""
    out: dict = defaultdict(lambda: defaultdict(dict))
    for w in wepa:
        pid, season = athlete.get(str(w.get("athleteId"))), _int(w.get("season"))
        if pid is None or season is None or _num(w.get("wepa")) is None:
            continue
        out[season][str(pid)].setdefault("wepa", {})[w.get("wepa_kind") or "other"] = [_num(w["wepa"]), _int(w.get("plays"))]
    for s in success:
        pid, season = athlete.get(str(s.get("athlete_id"))), _int(s.get("season"))
        if pid is None or season is None:
            continue
        cell = {}
        for kind in ("passing", "rushing"):
            plays = _int(s.get(f"{kind}_plays"))
            if plays:
                cell[kind] = [_num(s.get(f"{kind}_successRate")), plays]
        if cell:
            out[season][str(pid)]["success"] = cell
    return out


# v4.47: the rows This Week's storylines choose from, cut out of three files the page otherwise reads whole for one row each
# (trajectory.json 2.8 MB, recruiting_roi.json 1.8 MB, team_performance.json 0.9 MB). Each list is a superset of what its story
# selects, so menuStorylines.js keeps its own selection and gives the same answer; tests/test_export_contract.py re-derives this
# file from the three and fails if it is stale (scripts 13, 14 and 15 rewrite them; run 29 after).
STORY_BREAKOUT_FIELDS = ("player_id", "team_id", "name", "position_group", "season", "current_ovr", "predicted_ovr", "proj_low",
                         "proj_high", "vs_cohort", "trajectory_label")
STORY_ROI_FIELDS = ("team_id", "school", "recruit_year", "n_recruits", "maturing", "hit_rate_pct", "hit_rate_shrunk_pct",
                    "hit_rate_low_pct", "hit_rate_high_pct")
STORY_PERF_FIELDS = ("team_id", "season", "school", "performance_residual", "performance_percentile")
STORY_GEM_FIELDS = ("id", "team_id", "name", "team", "position_group", "season", "stars", "overall_rating")


def build_story_sources(app_data: Path = APP_DATA_DIR) -> dict:
    """story_sources.json: {trajectory: {meta: {predicts_season, model_mae}, rows: the breakout calls the story counts (rated 60+,
    with a cohort comparison)}, roi: [the graded class of 15+ with the best shrunk hit rate], team_performance: {season: the row with
    the largest residual}}. A tie keeps the first row in file order, as the page's reduce does."""
    load = lambda f: json.loads((app_data / f).read_text(encoding="utf-8")) if (app_data / f).exists() else None
    cut = lambda row, fields: {k: row.get(k) for k in fields}
    traj = load("trajectory.json") or {}
    meta = traj.get("_meta", {}) if isinstance(traj, dict) else {}
    rows = traj.get("predictions", []) if isinstance(traj, dict) else traj
    rate = lambda r: r["hit_rate_shrunk_pct"] if r.get("hit_rate_shrunk_pct") is not None else r["hit_rate_pct"]
    top_roi = None
    for r in load("recruiting_roi.json") or []:
        if r.get("maturing") or (r.get("n_recruits") or 0) < 15 or r.get("hit_rate_pct") is None:
            continue
        if top_roi is None or rate(r) > rate(top_roi):
            top_roi = r
    best: dict = {}
    for r in load("team_performance.json") or []:
        if r.get("performance_residual") is None:
            continue
        k = str(r["season"])
        if k not in best or r["performance_residual"] > best[k]["performance_residual"]:
            best[k] = cut(r, STORY_PERF_FIELDS)
    return {
        "trajectory": {"meta": {"predicts_season": meta.get("predicts_season"), "model_mae": meta.get("model_mae")},
                       "rows": [cut(r, STORY_BREAKOUT_FIELDS) for r in rows if r.get("trajectory_label") == "breakout"
                                and (r.get("current_ovr") or 0) >= 60 and r.get("vs_cohort") is not None]},
        "roi": [cut(top_roi, STORY_ROI_FIELDS)] if top_roi else [],
        "team_performance": best,
        # Hidden gems: of a season's players recruited at one or two stars and rated 75 or more, how many, and the best (highest
        # rating, the first in file order on a tie, as the page's stable sort picks).
        "gems": {str(y): _gems(players) for y in range(FIRST_SEASON, LAST_SEASON + 1) if (players := load(f"players_{y}.json")) is not None},
    }


def _gems(players: list[dict]) -> dict:
    """{n, best} for the hidden-gem story: players with 1-2 stars rated 75+, and the highest rated of them."""
    found = [p for p in players if 1 <= (p.get("stars") or 0) <= 2 and (p.get("overall_rating") or 0) >= 75]
    best = max(found, key=lambda p: p["overall_rating"], default=None)   # max keeps the first of equals, as a stable sort does
    return {"n": len(found), "best": {k: best.get(k) for k in STORY_GEM_FIELDS} if best else None}


def build_map(season: int, teams: list[dict]) -> dict | None:
    """maps/{season}.json: per home state, the season's rostered players (count, rated, mean rating of the rated, 90+, four- and
    five-star recruits), its eight best by rating, and the FBS teams that play there. From the app's own roster files, so the
    numbers are the ones the roster screens show. None for a season with no rosters."""
    rosters = read_app_rosters(season)
    if not rosters:
        return None
    states: dict = defaultdict(lambda: {"players": 0, "rated": 0, "sum": 0.0, "elite": 0, "blue": 0, "top": []})
    unknown = 0
    for tid, rows in rosters.items():
        for r in rows:
            st = (r.get("hometown_state") or "").strip().upper()
            if len(st) != 2:
                unknown += 1
                continue
            cell = states[st]
            cell["players"] += 1
            ovr = _num(r.get("overall_rating"))
            if ovr is not None and r.get("rating_status") != "not_rated":
                cell["rated"] += 1
                cell["sum"] += ovr
                cell["elite"] += ovr >= 90
                cell["top"].append([round(ovr, 1), _int(r.get("player_id")), r.get("name"), _int(tid), r.get("position_group")])
            cell["blue"] += (_int(r.get("stars")) or 0) >= 4
    out = {}
    for st, c in states.items():
        c["top"].sort(key=lambda x: -x[0])
        out[st] = {"players": c["players"], "rated": c["rated"], "mean": round(c["sum"] / c["rated"], 1) if c["rated"] else None,
                   "elite": c["elite"], "blue": c["blue"], "top": c["top"][:8]}
    fbs = {str(t["id"]) for t in teams}
    venues: dict = defaultdict(list)
    for t in _rows("teams"):
        if str(_int(t.get("id"))) in fbs and t.get("state"):
            venues[str(t["state"]).upper()].append(_int(t["id"]))
    return {"season": season, "states": out, "teams_by_state": dict(venues), "unknown": unknown}


def main() -> None:
    """Build every file and print what each holds."""
    games, players = _rows("games"), _rows("players")
    athlete = {str(_int(p.get("cfb_api_id"))): _int(p.get("id")) for p in players if _int(p.get("cfb_api_id")) is not None}
    polls = build_polls(_rows("rankings"))
    game_cells = build_games(games, _rows("betting_lines"), _rows("game_weather"))
    coaches = build_coaches(_rows("coaches"))
    marks = build_team_marks(_rows("team_records"), _rows("returning_production"), _rows("team_ats"))

    (APP_DATA_DIR / "team_extras").mkdir(exist_ok=True)
    by_team: dict = defaultdict(dict)
    for season in range(FIRST_SEASON, LAST_SEASON + 1):
        teams: dict = defaultdict(dict)
        for tid, m in marks.get(season, {}).items():
            teams[tid].update(m)
        for tid, m in poll_marks(polls.get(season, {})).items():
            teams[tid].update(m)
        for tid, c in coaches.get(season, {}).items():
            teams[tid]["coach"] = c
        # Only games a schedule lists (an FBS team's games): the source also covers FCS-only games no screen draws.
        sched_path = APP_DATA_DIR / f"schedules_{season}.json"
        listed = {g.get("game_id") for v in json.loads(sched_path.read_text(encoding="utf-8")).values() for g in v} if sched_path.exists() else set()
        doc = {"season": season, "polls": polls.get(season, {}), "teams": {str(k): v for k, v in sorted(teams.items())},
               "games": {str(k): v for k, v in sorted(game_cells.get(season, {}).items()) if k in listed}}
        write_json(APP_DATA_DIR / "team_extras" / f"{season}.json", doc, silent=True)
        for tid, m in doc["teams"].items():
            c = m.get("coach") or {}
            by_team[tid][str(season)] = [m.get("ap_final"), m.get("cfp_final"), c.get("name"), c.get("season_n"), m.get("expected_wins")]
        g = doc["games"]
        print(f"  team_extras/{season}.json  polls {len(doc['polls'])}  teams {len(doc['teams'])}  "
              f"games with a line {sum('line' in v for v in g.values())}  with weather {sum('weather' in v for v in g.values())}")

    write_json(APP_DATA_DIR / "team_extras" / "by_team.json", {"fields": ["ap_final", "cfp_final", "coach", "coach_season_n", "expected_wins"],
                                                             "teams": by_team}, silent=True)
    print(f"  team_extras/by_team.json  {len(by_team)} teams")

    picks = _rows("draft_picks")
    seasons = {s for d in picks if _int(d.get("year")) for s in (_int(d["year"]) - 1, _int(d["year"]) - 2) if s >= 2008}
    rosters = {s: read_app_rosters(s) for s in sorted(seasons)}
    draft = build_draft(picks, athlete, roster_names({s: r for s, r in rosters.items() if r}))
    write_json(APP_DATA_DIR / "draft.json", draft, silent=True)
    write_app_player_shards("draft_players", draft["players"], APP_DATA_DIR)   # v4.63: one player's pick, for his card
    print(f"  draft.json  {draft['picks']} picks, {draft['linked']} linked to a player ({draft['linked'] / max(1, draft['picks']):.1%}),"
          f" {draft['linked_by_name']} of them by name on the school's roster")

    stories = build_story_sources()
    write_json(APP_DATA_DIR / "story_sources.json", stories, silent=True)
    print(f"  story_sources.json  {len(stories['trajectory']['rows'])} breakout calls, {len(stories['roi'])} best graded class, "
          f"{len(stories['team_performance'])} seasons of team performance, "
          f"{sum(v['n'] for v in stories['gems'].values())} hidden gems over {len(stories['gems'])} seasons")

    (APP_DATA_DIR / "maps").mkdir(exist_ok=True)
    app_teams = json.loads((APP_DATA_DIR / "teams.json").read_text(encoding="utf-8"))
    app_teams = app_teams if isinstance(app_teams, list) else app_teams.get("teams", [])
    for season in range(FIRST_SEASON, LAST_SEASON + 1):
        doc = build_map(season, app_teams)
        if doc:
            write_json(APP_DATA_DIR / "maps" / f"{season}.json", doc, silent=True)
            print(f"  maps/{season}.json  {len(doc['states'])} states, {doc['unknown']} players with no state")

    (APP_DATA_DIR / "player_extras").mkdir(exist_ok=True)
    for season, rows in sorted(build_player_extras(_rows("player_wepa"), _rows("player_success"), athlete).items()):
        write_json(APP_DATA_DIR / "player_extras" / f"{season}.json", {str(k): v for k, v in rows.items()}, silent=True)
        print(f"  player_extras/{season}.json  {len(rows)} players")


if __name__ == "__main__":
    main()
