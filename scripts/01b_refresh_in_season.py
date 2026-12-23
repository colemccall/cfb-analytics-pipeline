"""Refresh a season that is being played with the newest week only — not the whole season again.

Script 01 harvests a season end to end: every roster and every team's box scores, about 400 requests. In the middle of
a season only the newest week and the season totals have changed, so this script asks for exactly those:

    /games                  year, regular          every result of the season in one call (late corrections included)
    /games                  year, postseason       bowls and the playoff, scheduled and played (v4.33: the earned order counts them)
    /games/players          year, week, regular    the week's player box scores, all teams in one call
    /games/teams            year, week, regular    the week's team box scores (script 10 sums them through a week)
    /stats/player/season    year, regular          season totals: the API cannot slice these by week, so they are
    /ppa/players/season     year                     refreshed whole (one call each)
    /player/usage           year, regular
    /stats/season           year                   team season totals (script 10's live stats half)
    /stats/season/advanced  year                   team advanced totals (script 09 → the line unit)
    /records                year                   conferences and records (scripts 06, 10, 17b)
    /ratings/sp             year                   SP+, a reference column only

Postseason games go into games.json with season_type "postseason". Since 2026-12-22 (owner: bowls count in player and team ratings
now, every week) their box scores are fetched too, for every postseason week the API has listed:

    /games/players          year, week, postseason   bowl and playoff player box scores -> per-game stat rows (script 06's EDGE)
    /games/teams            year, week, postseason   bowl and playoff team box scores   -> script 10's live stats half

earned_rating counts the games x1.5; earned_pre and power leave them out; the weekly replay (17b) drops them. Postseason season
TOTALS (/stats/player/season postseason) are still not fetched: script 01's full harvest adds them, and that is what marks a season
finished for script 17b.

Rosters and /teams are NOT fetched. Rosters come from the cache (the last full harvest); a week whose box scores name
players the roster does not know shows up in the validation as unlinked entries, which is the signal to re-harvest
rosters. /teams is left alone because a fresh team harvest once silently changed 95 colours and the logo host.

Two steps, so nothing reaches data/raw or the cache before it has been checked:

    python scripts/01b_refresh_in_season.py --season 2026 --weeks 9 --stage    # fetch into data/staging/2026/
    python scripts/validate_week_ingest.py  --season 2026 --weeks 9            # schema, counts, uniqueness, consistency
    python scripts/01b_refresh_in_season.py --season 2026 --weeks 9 --merge    # into the cache and data/raw/

--stage makes the requests and writes only data/staging/{season}/. --merge makes no requests: it installs each staged
response in the cache (so scripts 06, 09 and 10 read it) and upserts games, the week's per-game player stats and the
season totals with script 01's own save functions. Running --merge twice changes nothing; it prints the hashes of
games.json and stats.json so that can be checked. Then re-derive the supplemental tables from the cache (0 requests):

    python scripts/09_harvest_supplemental.py --dataset team_advanced_season team_records --seasons 2026
"""

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils.api_client import cache_read, cache_write, fetch_fresh, load_api_key  # noqa: E402
from utils.store import RAW_DIR  # noqa: E402

_spec = importlib.util.spec_from_file_location("harvest01", ROOT / "scripts" / "01_harvest_games_players_stats.py")
h01 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h01)


def staging_dir(season: int) -> Path:
    """Where --stage writes and --merge and the validator read: data/staging/{season}/."""
    return ROOT / "data" / "staging" / str(season)


def planned_calls(season: int, weeks: list[int]) -> list[tuple[str, str, dict]]:
    """(name, path, params) for every request a refresh makes. The params are exactly those the reading scripts use,
    so a staged response lands on the cache key they look up."""
    calls = [("games_regular", "/games", {"year": season, "seasonType": "regular"}),
             ("games_postseason", "/games", {"year": season, "seasonType": "postseason"})]
    for w in weeks:
        calls.append((f"games_players_w{w}", "/games/players", {"year": season, "week": w, "seasonType": "regular"}))
        calls.append((f"games_teams_w{w}", "/games/teams", {"year": season, "week": w, "seasonType": "regular"}))
    calls += [
        ("player_season_stats", "/stats/player/season", {"year": season, "seasonType": "regular"}),
        ("ppa", "/ppa/players/season", {"year": season}),
        ("usage", "/player/usage", {"year": season, "seasonType": "regular"}),
        ("team_season_stats", "/stats/season", {"year": season}),
        ("team_advanced_season", "/stats/season/advanced", {"year": season}),
        ("records", "/records", {"year": season}),
        ("sp", "/ratings/sp", {"year": season}),
    ]
    return calls


def postseason_box_calls(season: int, post_games: list) -> list[tuple[str, str, dict]]:
    """(name, path, params) for the postseason box scores: one player and one team call per postseason week that has a game."""
    weeks = sorted({int(g["week"]) for g in post_games if g.get("week") is not None})
    calls = []
    for w in weeks:
        calls.append((f"games_players_post_w{w}", "/games/players", {"year": season, "week": w, "seasonType": "postseason"}))
        calls.append((f"games_teams_post_w{w}", "/games/teams", {"year": season, "week": w, "seasonType": "postseason"}))
    return calls


def stage(season: int, weeks: list[int]) -> None:
    """Fetch every planned call fresh and write it to the staging folder with a manifest. Touches nothing else."""
    api_key = load_api_key()
    out = staging_dir(season)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"season": season, "weeks": weeks, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "calls": []}
    calls = planned_calls(season, weeks)
    post_games = fetch_fresh(api_key, "/games", {"year": season, "seasonType": "postseason"})
    calls += postseason_box_calls(season, post_games)
    for name, path, params in calls:
        data = post_games if name == "games_postseason" else fetch_fresh(api_key, path, params)
        (out / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        manifest["calls"].append({"name": name, "path": path, "params": params,
                                  "records": len(data) if isinstance(data, list) else None})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"\nstaged {len(manifest['calls'])} responses in {out} ({len(manifest['calls'])} requests)")


def load_staged(season: int) -> tuple[dict, dict]:
    """(manifest, {name: payload}) from the staging folder."""
    folder = staging_dir(season)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    payloads = {c["name"]: json.loads((folder / f"{c['name']}.json").read_text(encoding="utf-8")) for c in manifest["calls"]}
    return manifest, payloads


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def local_date(start: str) -> str:
    """The calendar date of a kickoff in US time: the API's startDate is UTC, so a late game on the 20th is dated the 21st. Eight
    hours back puts every US kickoff (Hawaii's excepted) on its own evening."""
    t = datetime.fromisoformat(start.replace("Z", "+00:00"))
    return (t - timedelta(hours=8)).date().isoformat()


def cut_after(games: list, through: str) -> tuple[list, int]:
    """The games with the scores of those played after `through` (YYYY-MM-DD, US date) removed; the schedule stays. Returns the count cut."""
    out, cut = [], 0
    for g in games:
        if g.get("startDate") and local_date(g["startDate"]) > through and (g.get("homePoints") is not None or g.get("awayPoints") is not None):
            g = {**g, "homePoints": None, "awayPoints": None}
            cut += 1
        out.append(g)
    return out, cut


def merge(season: int, weeks: list[int], through: str | None = None) -> None:
    """Install the staged responses in the cache and upsert them into data/raw/ (no requests). With `through`, postseason scores
    of games played after that date are left out of games.json (the cache keeps the response as fetched)."""
    manifest, staged = load_staged(season)
    if manifest["season"] != season or sorted(manifest["weeks"]) != sorted(weeks):
        sys.exit(f"staging holds season {manifest['season']} weeks {manifest['weeks']}, not {season} {weeks}")

    # With --through, the postseason games played after the date leave the box-score payloads before anything is installed, so
    # the cache that scripts 06 and 10 read holds exactly the games games.json scores.
    late = set()
    if through:
        late = {g["id"] for g in staged.get("games_postseason", [])
                if g.get("startDate") and local_date(g["startDate"]) > through}
        for c in manifest["calls"]:
            if c["name"].startswith(("games_players_post_", "games_teams_post_")):
                staged[c["name"]] = [g for g in staged[c["name"]] if g.get("id") not in late]
    for c in manifest["calls"]:
        cache_write(c["path"], c["params"], staged[c["name"]])
    print(f"cache: {len(manifest['calls'])} keys replaced" + (f" ({len(late)} postseason games after {through} cut from the box scores)" if through else ""))

    teams = json.loads((RAW_DIR / "teams.json").read_text(encoding="utf-8"))
    team_id_map = {t["school"].lower(): t["id"] for t in teams if t.get("school")}
    players = json.loads((RAW_DIR / "players.json").read_text(encoding="utf-8"))
    player_id_map = {p["cfb_api_id"]: p["id"] for p in players if p.get("cfb_api_id")}

    print("games ...")
    post = [{**g, "_seasonType": "postseason"} for g in staged.get("games_postseason", [])]   # as fetch_games() tags them
    if through:
        post, n_cut = cut_after(post, through)
        print(f"  postseason scores after {through} left out: {n_cut}")
    game_id_map = h01.save_games(staged["games_regular"] + post, team_id_map, season)
    print(f"  postseason: {len(post)} games, {sum(1 for g in post if g.get('homePoints') is not None)} scored")

    for w in weeks:
        print(f"per-game player stats, week {w} ...")
        h01.save_game_stats(staged[f"games_players_w{w}"], player_id_map, team_id_map, game_id_map, season)
    for c in manifest["calls"]:
        if c["name"].startswith("games_players_post_"):
            print(f"per-game player stats, postseason week {c['params']['week']} ({len(staged[c['name']])} games) ...")
            h01.save_game_stats(staged[c["name"]], player_id_map, team_id_map, game_id_map, season)

    print("season totals (rosters from the cache) ...")
    rosters = {}
    for t in teams:
        roster = cache_read("/roster", {"team": t["school"], "year": season})
        if roster is not None:
            rosters[t["school"]] = roster
    ps = json.loads((RAW_DIR / "player_seasons.json").read_text(encoding="utf-8"))
    ps_id_map = {r["player_id"]: r["id"] for r in ps if r.get("season") == season}
    # /awards is not refreshed: it has no 2026 response (never cached) and awards are a season-end fact, so award_tier
    # stays 0 exactly as the last full harvest wrote it.
    h01.save_season_stats(staged["player_season_stats"], staged["ppa"], staged["usage"], [],
                          player_id_map, ps_id_map, rosters, team_id_map, season)

    print(f"\nrosters read from the cache: {len(rosters)} teams")
    print(f"games.json  sha256 {_sha256(RAW_DIR / 'games.json')}")
    print(f"stats.json  sha256 {_sha256(RAW_DIR / 'stats.json')}")


def main() -> None:
    """--stage or --merge for one season's newest week(s); see the module docstring for the order."""
    ap = argparse.ArgumentParser(description="Refresh a season in progress with its newest week(s)")
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--weeks", type=int, nargs="+", required=True, help="the regular-season week(s) to refresh")
    step = ap.add_mutually_exclusive_group(required=True)
    step.add_argument("--stage", action="store_true", help="fetch into data/staging/{season}/ (makes the requests)")
    step.add_argument("--merge", action="store_true", help="install the staged responses (no requests)")
    ap.add_argument("--through", help="with --merge: leave out postseason scores of games played after this US date (YYYY-MM-DD)")
    args = ap.parse_args()
    if args.stage:
        stage(args.season, args.weeks)
    else:
        merge(args.season, args.weeks, args.through)


if __name__ == "__main__":
    main()
