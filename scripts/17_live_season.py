"""Earned-to-date ratings for a season that is being played, kept out of everything else.

A season half-way through has results but no final numbers. Rating it with the
normal chain would write partial-season rows into the files every other script
trusts: script 15 trains its career curves on engine="edge", and a 2026 row built
from eight games would be read as a finished season. So this script does not.

It copies data/raw and data/computed into a private folder, points the store at it
(CFB_DATA_DIR), and runs the ordinary chain there:

    06 --in-progress   EDGE, each team rescaled to full-season pace (see 06's
                       team_pace; validate_pace.py measures the correction)
    07                 player ratings, engine="edge"
    10                 team ratings

then reads the private results, joins them to the preseason projection that
script 16 wrote, and exports ONE file — data/computed/live_{season}.json, also
copied to the app's data/. Production ratings.json, team_ratings.json and
player_edge.json are never opened for writing. Run the harvest first:

    CFB_REFRESH_YEARS=2026 python scripts/01_harvest_games_players_stats.py --year 2026
    CFB_REFRESH_YEARS=2026 python scripts/09_harvest_supplemental.py --dataset team_advanced_season --seasons 2026
    CFB_REFRESH_YEARS=2026 python scripts/17_live_season.py --season 2026

What the numbers are: players with a production or blended rating (at least 3
games with a countable stat) and every team, as of the last completed week. A
player with fewer games has no earned rating yet and is simply absent. Part-season
ratings are provisional: week-8 rank agrees with the final rank at Spearman
0.86 to 0.95 depending on position, and the pace rescale leaves paced EDGE about
7% above the eventual value at the median (data/computed/pace_validation.json).
"""

import argparse
import json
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
from utils.results_rating import EARNED_FIELDS  # noqa: E402
from utils.store import fill_shutouts, write_app_live  # noqa: E402

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
EARNED_BASES = ("production", "blended")

# What a rostered player's live rating is, and why when it is absent. Written to
# live_roster_{season}.json for script 12, which puts it on every roster row so a
# card can say "2 games - not yet rated" instead of showing a bare dash.
#   rated          earned-to-date rating (production or blended basis)
#   too_few_games  has played, but not enough countable games for an EDGE yet
#   no_games       no game on record this season
#   not_rated      a position we do not rate per player (offensive line)
LIVE_STATUSES = ("rated", "too_few_games", "no_games", "not_rated")


def _run(script: str, args: list, data_dir: Path, season: int, offline: bool = False) -> None:
    """Run one pipeline script against the private data folder.

    The child sees CFB_DATA_DIR (so it reads and writes only the copy) and
    CFB_REFRESH_YEARS=<season> (so SP+ and team stats are fetched fresh rather than
    served from a cache written before the games were played). Raises on a
    non-zero exit, with the tail of its output.

    offline=True is for a run after scripts/01b_refresh_in_season.py has refreshed
    exactly the keys that changed: the child reads the cache only (no
    CFB_REFRESH_YEARS, and a dead proxy so a cache miss cannot reach the API), and
    any request it attempts fails the run — a cache miss would otherwise come back
    as an empty list and silently drop data.
    """
    env = dict(os.environ, CFB_DATA_DIR=str(data_dir), PYTHONIOENCODING="utf-8")
    if offline:
        env.pop("CFB_REFRESH_YEARS", None)
        env.update(HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9")
    else:
        env["CFB_REFRESH_YEARS"] = str(season)
    cmd = [sys.executable, "-B", "-W", "ignore", str(ROOT / "scripts" / script)] + args
    print(f"  {script} {' '.join(args)}")
    out = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=ROOT)
    if out.returncode != 0:
        raise RuntimeError(f"{script} failed:\n{(out.stdout + out.stderr)[-800:]}")
    gets = sum(1 for ln in (out.stdout + out.stderr).splitlines() if ln.startswith("  GET"))
    if offline and gets:
        raise RuntimeError(f"{script}: {gets} request(s) attempted in an offline run (a cache key is missing)")


def _load(path: Path) -> pd.DataFrame:
    """Read a JSON list file into a DataFrame (empty if the file is missing)."""
    if not path.exists():
        return pd.DataFrame()
    return pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))


# A week is complete — it gets a weekly snapshot, and the live file is labelled through it — only when at least this
# share of its FBS-involved games have a result (the shutout rule applies). A week's Tuesday-to-Friday games come
# before its Saturday: until v4.24 a refresh on a Friday labelled the season "through week 9" on 7 of 314 games.
# Complete weeks of 2026 run 0.95 to 1.0 (a cancelled game, an FCS score the API never wrote).
COMPLETE_WEEK_SHARE = 0.9


def complete_weeks(games: pd.DataFrame, season: int, fbs: set) -> list:
    """The regular-season weeks of `season` (1 and up) with at least COMPLETE_WEEK_SHARE of their FBS-involved games scored.

    `games` must already have been read through fill_shutouts; `fbs` is the set of team ids in teams.json.
    """
    g = games[(games["season"] == season) & (games["season_type"] == "regular")]
    g = g[g["home_team_id"].isin(fbs) | g["away_team_id"].isin(fbs)]
    weeks = []
    for wk, grp in g.groupby("week"):
        if pd.isna(wk) or wk < 1:
            continue
        scored = int((grp["home_score"].notna() & grp["away_score"].notna()).sum())
        if scored >= COMPLETE_WEEK_SHARE * len(grp):
            weeks.append(int(wk))
    return weeks


def season_progress(games: pd.DataFrame, season: int, fbs: set) -> dict:
    """Where a season stands: games scheduled and completed, the last complete week, the games already played after
    it, and each team's regular-season record so far (every completed game counts). Postseason games are ignored.
    """
    g = games[(games["season"] == season) & (games["season_type"] == "regular")]
    done = g[g["home_score"].notna() & g["away_score"].notna()]
    rec = {}
    for _, r in done.iterrows():
        hw = r["home_score"] > r["away_score"]
        for tid, won in ((r["home_team_id"], hw), (r["away_team_id"], not hw)):
            if pd.isna(tid):          # an FCS opponent with no team row
                continue
            w, l = rec.get(int(tid), (0, 0))
            rec[int(tid)] = (w + won, l + (not won))
    weeks = complete_weeks(games, season, fbs)
    through = max(weeks) if weeks else 0
    # The postseason is counted by the earned order only (v4.33); these say how much of it the file has seen.
    post = games[(games["season"] == season) & (games["season_type"] == "postseason")
                 & (games["home_team_id"].isin(fbs) | games["away_team_id"].isin(fbs))]
    post_done = post[post["home_score"].notna() & post["away_score"].notna()]
    return {"scheduled": len(g), "completed": len(done), "through_week": through,
            "games_after_through_week": int((done["week"] > through).sum()), "records": rec,
            "postseason_completed": len(post_done), "postseason_scheduled": len(post),
            "postseason_through": (str(post_done["game_date"].max()) if len(post_done) else None)}


def live_roster(earned: pd.DataFrame, ps_all: pd.DataFrame, edge: pd.DataFrame) -> list:
    """One row per rostered player: games played, live rating (or None) and why.

    The 5,468 rated players are a third of a 16,882-player roster; the rest are
    reserves, players with 1 or 2 games, and linemen. Without a row for each, a
    roster card cannot tell "not rated yet" from "missing".
    """
    games = dict(zip(edge["player_season_id"], edge["games_played"]))
    rating = {int(r.player_season_id): (float(r.overall_rating), r.rating_basis) for r in earned.itertuples()}
    out = []
    for r in ps_all.itertuples():
        psid = int(r.player_season_id)
        g = games.get(psid)
        # None = no per-game rows for him (a player rated from his season aggregate):
        # the count is unknown, which is not the same as zero.
        g = int(g) if g is not None and pd.notna(g) else None
        if r.position_group == "OL":
            status, val, basis = "not_rated", None, None
        elif psid in rating:
            status = "rated"
            val, basis = rating[psid]
            val = round(val, 1)
        else:
            status, val, basis = ("too_few_games" if (g or 0) > 0 else "no_games"), None, None
        out.append({"player_id": int(r.player_id), "player_season_id": psid, "games": g,
                    "live_rating": val, "live_basis": basis, "status": status})
    return out


def build_export(season: int, sandbox: Path, progress: dict) -> dict:
    """Join the sandbox's earned-to-date results to the real preseason projection.

    Teams: earned overall/offense/defense beside the preseason projected overall, with the roster, stats and results readings
    the headline is made of.
    Players: only those with an earned (production or blended) rating, with the
    preseason projection where one exists for the same player-season.
    """
    teams_raw = _load(ROOT / "data" / "raw" / "teams.json")
    school = dict(zip(teams_raw["id"], teams_raw["school"]))
    conf = dict(zip(teams_raw["id"], teams_raw.get("conference", pd.Series(dtype=object))))

    s_tr = _load(sandbox / "computed" / "team_ratings.json")
    r_tr = _load(ROOT / "data" / "computed" / "team_ratings.json")
    live_t = s_tr[(s_tr["season"] == season) & (s_tr["engine"] == "edge")]
    pre_t = r_tr[(r_tr["season"] == season) & (r_tr["engine"] == "projected")]
    pre_ovr = dict(zip(pre_t["team_id"], pre_t["overall_rating"]))

    teams = []
    for _, t in live_t.iterrows():
        tid = int(t["team_id"])
        w, l = progress["records"].get(tid, (0, 0))
        pre = pre_ovr.get(tid)
        ovr = float(t["overall_rating"]) if pd.notna(t["overall_rating"]) else None
        sub = t.get("sub_ratings")
        sub = json.loads(sub) if isinstance(sub, str) else (sub or {})
        reading = lambda k: (float(sub[k]) if sub.get(k) is not None else None)   # noqa: E731
        teams.append({
            "team_id": tid, "school": school.get(tid), "conference": conf.get(tid),
            "wins": int(w), "losses": int(l),
            "overall_rating": ovr,
            "power_rating": float(t["power_rating"]) if "power_rating" in t and pd.notna(t["power_rating"]) else None,
            **{k: float(t[k]) if k in t and pd.notna(t[k]) else None for k in EARNED_FIELDS},
            "results_rating": float(t["results_rating"]) if "results_rating" in t and pd.notna(t["results_rating"]) else None,
            "rating_part": float(t["rating_part"]) if "rating_part" in t and pd.notna(t["rating_part"]) else None,
            "conf_part": float(t["conf_part"]) if "conf_part" in t and pd.notna(t["conf_part"]) else None,
            "home_edge": float(t["home_edge"]) if "home_edge" in t and pd.notna(t["home_edge"]) else None,
            "results_games": int(t["results_games"]) if "results_games" in t and pd.notna(t["results_games"]) else 0,
            "offense_rating": float(t["offense_rating"]) if pd.notna(t["offense_rating"]) else None,
            "defense_rating": float(t["defense_rating"]) if pd.notna(t["defense_rating"]) else None,
            # The three readings the headline is made of (and the points strength under the results reading), so the
            # Compare screen can lay them beside the ranking. None when a reading is absent, never a default.
            "roster_half": reading("roster_half"), "stats_half": reading("stats_half"),
            "results_half": reading("results_half"), "results_points": reading("results_points"),
            "play_rating": reading("play_rating"),
            # The position groups the roster reading is made of, and the rating-weighted power (a second ranking method, v4.23).
            "roster_groups": sub.get("roster_groups"),
            "power_blend": float(t["power_blend"]) if "power_blend" in t and pd.notna(t["power_blend"]) else None,
            "rating_part_blend": float(t["rating_part_blend"]) if "rating_part_blend" in t and pd.notna(t["rating_part_blend"]) else None,
            "results_blend": float(t["results_blend"]) if "results_blend" in t and pd.notna(t["results_blend"]) else None,
            "preseason_overall": float(pre) if pre is not None and pd.notna(pre) else None,
            "change": round(ovr - float(pre), 1) if ovr is not None and pre is not None and pd.notna(pre) else None,
        })
    teams.sort(key=lambda x: x["overall_rating"] or 0, reverse=True)

    s_r = _load(sandbox / "computed" / "ratings.json")
    r_r = _load(ROOT / "data" / "computed" / "ratings.json")
    live_p = s_r[(s_r["season"] == season) & (s_r["engine"] == "edge")]
    earned = live_p[live_p["rating_basis"].isin(EARNED_BASES) & live_p["overall_rating"].notna()]
    pre_p = r_r[(r_r["season"] == season) & (r_r["engine"] == "projected") & r_r["overall_rating"].notna()]
    pre_by_ps = dict(zip(pre_p["player_season_id"], pre_p["overall_rating"]))

    ps = _load(sandbox / "raw" / "player_seasons.json")
    ps = ps[ps["season"] == season][["id", "player_id", "team_id", "position_group"]].rename(columns={"id": "player_season_id"})
    ps_all = ps.copy()          # every rostered player, for live_roster()
    names = _load(sandbox / "raw" / "players.json")[["id", "name"]].rename(columns={"id": "player_id"})
    edge = _load(sandbox / "raw" / "player_edge.json")
    edge = edge[edge["season"] == season][["player_season_id", "games_played", "pace_factor"]]
    roster = live_roster(earned, ps_all, edge)
    m = earned.merge(ps, on="player_season_id").merge(names, on="player_id", how="left").merge(edge, on="player_season_id", how="left")

    players = []
    for _, p in m.iterrows():
        pre = pre_by_ps.get(p["player_season_id"])
        ovr = float(p["overall_rating"])
        players.append({
            "player_id": int(p["player_id"]), "name": p["name"],
            "team_id": int(p["team_id"]) if pd.notna(p["team_id"]) else None,
            "team": school.get(p["team_id"]), "position_group": p["position_group"],
            "overall_rating": round(ovr, 1), "rating_basis": p["rating_basis"],
            "games_played": int(p["games_played"]) if pd.notna(p["games_played"]) else None,
            "preseason_overall": round(float(pre), 1) if pre is not None and pd.notna(pre) else None,
            "change": round(ovr - float(pre), 1) if pre is not None and pd.notna(pre) else None,
        })
    players.sort(key=lambda x: x["overall_rating"], reverse=True)

    pace = edge["pace_factor"].dropna()
    validation = {}
    vpath = ROOT / "data" / "computed" / "pace_validation.json"
    if vpath.exists():
        validation = json.loads(vpath.read_text(encoding="utf-8"))
    return {
        "season": season, "through_week": progress["through_week"],
        "games_after_through_week": progress["games_after_through_week"],   # already counted, in a week not yet complete
        "games_completed": progress["completed"], "games_scheduled": progress["scheduled"],
        "postseason_completed": progress["postseason_completed"], "postseason_scheduled": progress["postseason_scheduled"],
        "postseason_through": progress["postseason_through"],   # date of the latest scored FBS bowl or playoff game (UTC date)
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "median_pace_factor": round(float(pace.median()), 3) if len(pace) else None,
        "players_rated": len(players),
        "players_on_rosters": int(len(ps)),
        "validation": validation,
        "teams": teams, "players": players,
        "_roster": roster,          # popped by main(): written to its own computed-only file
    }


def _script_module(file_name: str, alias: str):
    """Import a numbered pipeline script as a module, for its anchor functions (results_to_ovr, edge_to_ovr)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / file_name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def postseason_grades(season: int, sandbox: Path, export: dict) -> dict:
    """{"teams": {team_id: {game_id: grade}}, "players": {player_id: {game_id: grade}}} for every scored bowl and playoff game, on
    the scale and by the formulas of the weekly replay's game grades (utils/game_grades.py). v4.34.2: the replay covers the regular
    season only, so a POST row had no grade; the live run already scores these games, so it grades them. The opponent's strength is
    the live results solve (postseason included), as a week row uses that week's solve."""
    from utils import game_grades as gg
    games = fill_shutouts(_load(sandbox / "raw" / "games.json"))
    games = games[games["season"] == season]
    post = games[(games["season_type"] == "postseason") & games["home_score"].notna() & games["away_score"].notna()]
    if post.empty:
        return {"teams": {}, "players": {}}
    t10 = _script_module("10_compute_team_ratings.py", "t10_post")
    t07 = _script_module("07_compute_player_ratings.py", "t07_post")
    teams_raw = _load(ROOT / "data" / "raw" / "teams.json")
    scored = games[games["home_score"].notna() & games["away_score"].notna()].to_dict("records")
    strength = ostr.solve(scored, gg.conf_lookup(sandbox, season, teams_raw), [int(t) for t in teams_raw["id"]])
    by_id = {t["team_id"]: t for t in export["teams"]}
    teams_out = {}
    for g in post.to_dict("records"):
        for me, opp, mine, theirs, venue in ((g["home_team_id"], g["away_team_id"], g["home_score"], g["away_score"], "home"),
                                             (g["away_team_id"], g["home_team_id"], g["away_score"], g["home_score"], "away")):
            if pd.isna(me) or int(me) not in by_id:
                continue
            opp_key = int(opp) if not pd.isna(opp) and int(opp) in strength else ostr.FCS
            opp_s = strength[opp_key]["off"] + strength[opp_key]["dfn"]
            v = "neutral" if g.get("neutral_site") == True else venue   # noqa: E712
            home_edge = by_id[int(me)].get("home_edge") or 0.0
            teams_out.setdefault(str(int(me)), {})[str(int(g["id"]))] = round(
                gg.team_game_grade(mine - theirs, opp_s, home_edge, v, t10.results_to_ovr), 1)
    players_out = {}
    spath = sandbox / "raw" / "player_game_scores.json"
    if spath.exists():
        sc = pd.DataFrame(json.loads(spath.read_text(encoding="utf-8")))
        sc = sc[sc["game_id"].isin(set(int(x) for x in post["id"]))]
        ps = _load(sandbox / "raw" / "player_seasons.json")
        ps = ps[ps["season"] == season][["id", "player_id"]].rename(columns={"id": "player_season_id"})
        pg = {p["player_id"]: p["position_group"] for p in export["players"]}
        for r in sc.merge(ps, on="player_season_id").itertuples():
            pid = int(r.player_id)
            if pid in pg:                                   # graded only for a player who holds a rating, as in a week row
                players_out.setdefault(str(pid), {})[str(int(r.game_id))] = round(gg.player_game_grade(r.adj_score, pg[pid], t07.edge_to_ovr), 1)
    return {"teams": teams_out, "players": players_out}


def main() -> None:
    """Run the live chain in a private data copy and write live_{season}.json.

    Nothing in the real data/raw or data/computed is modified. The private copy is
    deleted afterwards unless --keep-sandbox is given (for inspection).
    """
    ap = argparse.ArgumentParser(description="Earned-to-date ratings for a season in progress")
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--keep-sandbox", action="store_true")
    ap.add_argument("--offline", action="store_true",
                    help="read the API cache only (after scripts/01b_refresh_in_season.py); fail on any request")
    args = ap.parse_args()

    # Through fill_shutouts, as every other reader of games does: the harvest stored a shutout's 0 as missing, and read raw the
    # live file's records left out every game a team won 40-0 (Oklahoma showed 3-3 for 4-3 before v4.22).
    games = fill_shutouts(_load(ROOT / "data" / "raw" / "games.json"))
    fbs = set(_load(ROOT / "data" / "raw" / "teams.json")["id"])
    progress = season_progress(games, args.season, fbs)
    if not progress["completed"]:
        sys.exit(f"No completed regular-season games for {args.season} — harvest first (script 01).")
    if progress["completed"] >= progress["scheduled"]:
        print(f"Note: every {args.season} regular-season game is complete; the normal chain (06, 07, 10) applies.")
    print(f"{args.season}: {progress['completed']:,} of {progress['scheduled']:,} regular-season games "
          f"complete, through week {progress['through_week']}"
          + (f" (+{progress['games_after_through_week']} games of a week not yet complete)" if progress["games_after_through_week"] else ""))

    sandbox = Path(tempfile.mkdtemp(prefix="live_"))
    try:
        print(f"private data copy: {sandbox}")
        for sub in ("raw", "computed"):
            shutil.copytree(ROOT / "data" / sub, sandbox / sub)
        _run("06_compute_edge_scores.py", ["--season", str(args.season), "--in-progress"], sandbox, args.season, args.offline)
        _run("07_compute_player_ratings.py", ["--season", str(args.season)], sandbox, args.season, args.offline)
        _run("10_compute_team_ratings.py", ["--season", str(args.season), "--in-progress"], sandbox, args.season, args.offline)
        export = build_export(args.season, sandbox, progress)
        export["postseason_grades"] = postseason_grades(args.season, sandbox, export)
    finally:
        if not args.keep_sandbox:
            shutil.rmtree(sandbox, ignore_errors=True)

    roster = export.pop("_roster")
    roster_doc = {"season": args.season, "through_week": export["through_week"],
                  "generated_at": export["generated_at"], "players": roster}
    (ROOT / "data" / "computed" / f"live_roster_{args.season}.json").write_text(
        json.dumps(roster_doc, separators=(",", ":")), encoding="utf-8")
    by = {k: sum(1 for p in roster if p["status"] == k) for k in LIVE_STATUSES}
    print(f"roster statuses: {by}")
    text = json.dumps(export, separators=(",", ":"), ensure_ascii=False)
    (ROOT / "data" / "computed").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "computed" / f"live_{args.season}.json").write_text(text, encoding="utf-8")
    write_app_live(export, APP_DATA)          # v4.44: the app's copy is split, live_{season}.json + live_players_{season}.json
    print(f"\nwrote live_{args.season}.json: {len(export['teams'])} teams, {export['players_rated']:,} rated players "
          f"of {export['players_on_rosters']:,} on rosters ({len(text) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
