"""CFB Data API client — fetches teams, rosters, stats, PPA, and more.
Includes file-based caching so re-runs don't re-fetch the same endpoints.

Adapted from cfb-analytics-v1-archived/data-pipeline/api_client.py.
Cache lives in cfb-analytics-pipeline/.cache/ (gitignored).
"""

import hashlib
import json
import os
import time

import requests
from dotenv import load_dotenv

BASE_URL = "https://api.collegefootballdata.com"
# Cache lives next to the pipeline root, not next to this file
CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", ".cache")

# TLS verification is on. It was previously hardcoded off to work around a cert
# failure on some Windows venvs; that no longer reproduces (the chain validates
# against certifi). If you hit SSLError behind a corporate proxy that rewrites
# certificates, prefer pointing requests at your proxy's CA bundle:
#     REQUESTS_CA_BUNDLE=/path/to/corp-ca.pem
# and only as a last resort set CFB_API_INSECURE=1, which disables verification
# for this process.
VERIFY_TLS = os.getenv("CFB_API_INSECURE", "").strip() not in ("1", "true", "True")


def refresh_years() -> set:
    """Seasons whose cached responses must not be trusted, from CFB_REFRESH_YEARS.

    The cache has no expiry, which is right for a finished season and wrong for
    one being played: 2026 was cached in August (rosters, a schedule with no
    results) and a re-harvest in October would silently have returned August.
    Setting CFB_REFRESH_YEARS=2026 (comma-separated for several) makes every
    request whose `year` parameter is listed skip the cache and overwrite it.
    Unset by default, so nothing changes for a played season.
    """
    raw = os.getenv("CFB_REFRESH_YEARS", "")
    return {int(x) for x in raw.replace(" ", "").split(",") if x.isdigit()}


def load_api_key() -> str:
    """Load CFB_API_KEY from .env. Raises RuntimeError if missing."""
    load_dotenv()
    key = os.getenv("CFB_API_KEY")
    if not key:
        raise RuntimeError("CFB_API_KEY not found in .env")
    return key


def _headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}


def _cache_key(path: str, params: dict | None) -> str:
    key_str = path + json.dumps(params or {}, sort_keys=True)
    return hashlib.md5(key_str.encode()).hexdigest()


def cache_path(path: str, params: dict | None) -> str:
    """The cache file that holds the response to `path` with `params` (it may not exist yet)."""
    return os.path.join(CACHE_DIR, f"{_cache_key(path, params)}.json")


def cache_read(path: str, params: dict | None) -> list | dict | None:
    """The cached response to `path` with `params`, or None when there is none. Never touches the network.

    A file that does not parse (a run killed while writing, before writes were atomic) counts as no response, so
    the next request fetches it again instead of failing on it for ever.
    """
    f = cache_path(path, params)
    if not os.path.exists(f):
        return None
    try:
        with open(f) as fh:
            return json.load(fh)
    except ValueError:
        print(f"  [cache] {path} {params or ''}: unreadable file ignored")
        return None


def cache_write(path: str, params: dict | None, data: list | dict) -> None:
    """Store `data` as the cached response to `path` with `params`, replacing what was there.

    Written to a temporary file and renamed over the target, so a run killed mid-write leaves the old response (or
    none), never a truncated one.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    target = cache_path(path, params)
    tmp = f"{target}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, target)


def _request(api_key: str, path: str, params: dict | None, retries: int = 5) -> list | dict:
    """One GET to the CFB API with back-off on 429; no cache read or write. Raises on any other HTTP error."""
    print(f"  GET {path} {params or ''}")
    for attempt in range(retries):
        resp = requests.get(
            f"{BASE_URL}{path}",
            headers=_headers(api_key),
            params=params,
            timeout=30,
            verify=VERIFY_TLS,
        )
        if resp.status_code == 429:
            wait = 5 * (2**attempt)  # 5, 10, 20, 40, 80s
            print(f"  Rate limited, waiting {wait}s... (attempt {attempt+1}/{retries})")
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Still rate-limited after {retries} retries: {path}")


def fetch_fresh(api_key: str, path: str, params: dict | None = None) -> list | dict:
    """GET `path` from the API whatever the cache holds, and leave the cache alone.

    For a refresh that stages a response for checking before anything reads it
    (scripts/01b_refresh_in_season.py): the cache is only replaced once the
    staged response has passed validation.
    """
    data = _request(api_key, path, params)
    n = len(data) if isinstance(data, list) else "ok"
    print(f"  -> {n} records (not cached)")
    return data


def _get(api_key: str, path: str, params: dict | None = None, retries: int = 5) -> list | dict:
    """Make a GET request to the CFB API, serving from file cache when available.

    Args:
        api_key: Bearer token from CFB_API_KEY.
        path: API path, e.g. "/teams/fbs".
        params: Query parameters dict.
        retries: Number of retry attempts on 429 rate-limit responses.

    Returns:
        Parsed JSON response as list or dict.
    """
    year = (params or {}).get("year")
    refresh = year is not None and str(year).isdigit() and int(year) in refresh_years()

    cached = None if refresh else cache_read(path, params)
    if cached is not None:
        print(f"  [cache] {path} {params or ''}")
        return cached

    data = _request(api_key, path, params, retries)
    n = len(data) if isinstance(data, list) else "ok"
    print(f"  -> {n} records, cached.")
    cache_write(path, params, data)
    return data


def _get_list(api_key: str, path: str, params: dict | None = None) -> list:
    """Like _get but guarantees a list return: [] when the API has nothing there (HTTP 404, or a response that is
    not a list), and an exception for anything else.

    Until v4.24 every failure returned [] too, so a 500, a dropped connection or exhausted rate-limit retries read as
    "this season has no data" and a harvest that replaces a season wrote nothing over the stored rows.
    """
    try:
        result = _get(api_key, path, params)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            print(f"  {path} {params}: not found (404), treated as no data")
            return []
        raise
    return result if isinstance(result, list) else []


# ── PUBLIC FETCH FUNCTIONS ──────────────────────────────────────────────────

def fetch_teams(api_key: str, year: int) -> list:
    """Fetch all FBS teams for a given season."""
    return _get(api_key, "/teams/fbs", {"year": year})


def fetch_roster(api_key: str, team_name: str, year: int) -> list:
    """Fetch roster for one team and year. Returns [] on error."""
    return _get_list(api_key, "/roster", {"team": team_name, "year": year})


def fetch_all_rosters(api_key: str, team_names: list[str], year: int) -> dict:
    """Fetch rosters for all teams. Returns {team_name: [player_dicts]}."""
    rosters = {}
    for i, name in enumerate(team_names):
        print(f"  Roster {i+1}/{len(team_names)}: {name}")
        rosters[name] = fetch_roster(api_key, name, year)
        time.sleep(0.75)
    return rosters


def fetch_player_stats(api_key: str, year: int) -> list:
    """Season-level player stats (regular season only to avoid double-counting)."""
    return _get_list(api_key, "/stats/player/season", {"year": year, "seasonType": "regular"})


def fetch_player_stats_postseason(api_key: str, year: int) -> list:
    """Postseason (bowl/CFP) player stats for a given year."""
    return _get_list(api_key, "/stats/player/season", {"year": year, "seasonType": "postseason"})


def fetch_ppa(api_key: str, year: int) -> list:
    """Predicted Points Added per player per season."""
    return _get_list(api_key, "/ppa/players/season", {"year": year})


def fetch_team_stats(api_key: str, year: int) -> list:
    """Season-level team aggregate stats."""
    return _get_list(api_key, "/stats/season", {"year": year})


def fetch_sp_ratings(api_key: str, year: int) -> list:
    """SP+ schedule-adjusted team quality ratings."""
    return _get_list(api_key, "/ratings/sp", {"year": year})


def fetch_talent(api_key: str, year: int) -> list:
    """Recruiting talent composite score per team."""
    return _get_list(api_key, "/talent", {"year": year})


def fetch_recruiting(api_key: str, year: int) -> list:
    """Individual player recruiting data (stars, composite score, position, etc.)."""
    return _get_list(api_key, "/recruiting/players", {"year": year})


def fetch_player_usage(api_key: str, year: int) -> list:
    """Snap percentages and games played per player."""
    return _get_list(api_key, "/player/usage", {"year": year, "seasonType": "regular"})


def fetch_awards(api_key: str, year: int) -> list:
    """All-American, All-Conference, Heisman finalist awards."""
    return _get_list(api_key, "/awards", {"year": year})


def fetch_game_team_stats(api_key: str, year: int) -> dict:
    """Per-game team-level box score stats for all games in a season.

    Fetches week-by-week (the API requires week or team parameter).
    Returns nested dict: {game_cfb_id: {team_db_id_or_cfb_id: {stat_category: value, ...}}}

    Stat keys present: netPassingYards, rushingYards, completions, attempts, points,
    turnovers, interceptions, passesDeflected, totalYards, etc.
    """
    all_games: dict = {}
    for week in range(1, 16):
        rows = _get_list(api_key, "/games/teams", {"year": year, "week": week, "seasonType": "regular"})
        for game in rows:
            game_id = game.get("id")
            if not game_id:
                continue
            all_games[game_id] = {}
            for team in game.get("teams", []):
                tid = team.get("teamId")
                if not tid:
                    continue
                stats = {s["category"]: s["stat"] for s in team.get("stats", [])}
                stats["_points"] = team.get("points")
                stats["_homeAway"] = team.get("homeAway")
                all_games[game_id][tid] = stats
    # Postseason
    for week in range(1, 8):
        rows = _get_list(api_key, "/games/teams", {"year": year, "week": week, "seasonType": "postseason"})
        for game in rows:
            game_id = game.get("id")
            if not game_id:
                continue
            all_games[game_id] = {}
            for team in game.get("teams", []):
                tid = team.get("teamId")
                if not tid:
                    continue
                stats = {s["category"]: s["stat"] for s in team.get("stats", [])}
                stats["_points"] = team.get("points")
                stats["_homeAway"] = team.get("homeAway")
                all_games[game_id][tid] = stats
    return all_games


def fetch_games(api_key: str, year: int) -> list:
    """All games (regular + postseason) for a given year."""
    regular = _get_list(api_key, "/games", {"year": year, "seasonType": "regular"})
    postseason = _get_list(api_key, "/games", {"year": year, "seasonType": "postseason"})
    for g in postseason:
        g["_seasonType"] = "postseason"
    return regular + postseason


def fetch_game_player_stats(api_key: str, team: str, year: int) -> list:
    """Per-game box score stats for one team (regular + postseason)."""
    regular = _get_list(api_key, "/games/players", {"year": year, "seasonType": "regular", "team": team})
    postseason = _get_list(api_key, "/games/players", {"year": year, "seasonType": "postseason", "team": team})
    return regular + postseason


def fetch_all_game_player_stats(api_key: str, team_names: list[str], year: int) -> list:
    """Game player stats for all teams; deduplicates by gameId."""
    seen_game_ids: set = set()
    results = []
    for i, team in enumerate(team_names):
        print(f"  Game stats {i+1}/{len(team_names)}: {team}")
        for entry in fetch_game_player_stats(api_key, team, year):
            gid = entry.get("id")
            if gid not in seen_game_ids:
                seen_game_ids.add(gid)
                results.append(entry)
        time.sleep(0.5)
    return results


def fetch_transfer_portal(api_key: str, year: int) -> list:
    """Transfer portal entries for a given year."""
    return _get_list(api_key, "/player/portal", {"year": year})


def fetch_sp_ratings_all(api_key: str, year: int) -> dict:
    """Return {team_lower: sp_rating} for a year. Used for opponent quality adjustment."""
    raw = fetch_sp_ratings(api_key, year)
    result = {}
    for r in raw:
        team = (r.get("team") or "").lower()
        rating = r.get("rating") or r.get("sp") or 0
        if team:
            result[team] = float(rating)
    return result


# ── SUPPLEMENTAL ENDPOINTS ──────────────────────────────────────────────────
#
# Everything below was surveyed by scripts/explore_api.py and recorded in
# docs/API_INVENTORY.md before being wired up here. The survey found 74 endpoints
# answering and 13 in use; these close most of that gap. Each one notes the
# season where its history actually begins, because "the endpoint exists" and
# "the endpoint has 2009 data" are different claims and we have been burned by
# conflating them twice (usage starts 2013, hurries start 2015).
#
# All of them are season-sliced and go through the same cache as everything else,
# so a re-harvest costs zero requests.


def fetch_coaches(api_key: str, year: int) -> list:
    """Coaches with full tenure: per-season W/L, SRS, and SP+ overall/off/def.

    Confirmed 2010–2024 (123 rows in 2010, 152 in 2024), schools matching ours at
    100%. This is what unblocks the coaching-change event study — the local
    coaching table was 22 hand-seeded rows.
    """
    return _get_list(api_key, "/coaches", {"year": year})


def fetch_draft_picks(api_key: str, year: int) -> list:
    """NFL draft picks with `collegeAthleteId`, round, overall, and preDraftGrade.

    Confirmed 2010–2024 at ~255/yr, joining to our player ids at 94.5%. The only
    independent, historical, backtestable check on our ratings that exists.
    """
    return _get_list(api_key, "/draft/picks", {"year": year})


def fetch_advanced_season_stats(api_key: str, year: int) -> list:
    """Season advanced team stats — offense AND defense.

    Carries the line metrics (`lineYards`, `stuffRate`, `powerSuccess`,
    `secondLevelYards`, `openFieldYards`), `havoc.frontSeven` / `havoc.db`,
    success rate, explosiveness, PPA, and standard/passing-down splits.
    Confirmed back to 2010 (120 teams). Source for the OL line-unit rating and
    for the defensive opportunity denominator.
    """
    return _get_list(api_key, "/stats/season/advanced", {"year": year})


def fetch_advanced_game_stats(api_key: str, year: int) -> list:
    """The same advanced splits, per game. Confirmed 2010+."""
    return _get_list(api_key, "/stats/game/advanced", {"year": year})


def fetch_game_havoc(api_key: str, year: int) -> list:
    """Per-game havoc rates, offense and defense, split front-seven vs DB.

    Thin before 2016 (2 rows in 2010) — the season endpoint is the reliable one
    for the whole archive.
    """
    return _get_list(api_key, "/stats/game/havoc", {"year": year})


def fetch_returning_production(api_key: str, year: int) -> list:
    """Returning PPA and usage share per team-season. Confirmed 2016+, zero in 2010."""
    return _get_list(api_key, "/player/returning", {"year": year})


def fetch_ratings_core(api_key: str, year: int) -> list:
    """Model-versioned team ratings with offense/defense splits. 2016+."""
    return _get_list(api_key, "/ratings/core", {"year": year})


def fetch_ratings_elo(api_key: str, year: int) -> list:
    """Elo team ratings. Confirmed 2010+."""
    return _get_list(api_key, "/ratings/elo", {"year": year})


def fetch_ratings_fpi(api_key: str, year: int) -> list:
    """ESPN FPI with resume ranks and efficiency splits. Confirmed 2010+."""
    return _get_list(api_key, "/ratings/fpi", {"year": year})


def fetch_ratings_srs(api_key: str, year: int) -> list:
    """Expanded SRS — includes non-FBS, so it is filtered on classification."""
    return _get_list(api_key, "/ratings/srs/expanded", {"year": year})


def fetch_lines(api_key: str, year: int) -> list:
    """Betting lines with final scores — the market baseline any predictive model must beat."""
    return _get_list(api_key, "/lines", {"year": year})


def fetch_pregame_wp(api_key: str, year: int) -> list:
    """Pregame win probability and spread per game. 2016+."""
    return _get_list(api_key, "/metrics/wp/pregame", {"year": year})


def fetch_rankings(api_key: str, year: int) -> list:
    """Every poll for every week of a season, regular and postseason: AP, Coaches, FCS polls, and the CFP committee
    rankings from 2014. One entry per (season type, week), each holding a list of polls with their ranked schools.
    Harvested v4.35 for the playoff model: the committee's own ranking is what selects the field."""
    return _get_list(api_key, "/rankings", {"year": year, "seasonType": "both"})


def fetch_cfp_participants(api_key: str, year: int) -> list:
    """Playoff field with seed, committee rank, bid type and outcome.

    Structured ground truth for a playoff backtest. Twelve-team era only —
    earlier years return nothing rather than the four-team field.
    """
    return _get_list(api_key, "/playoffs/cfp/participants", {"year": year})


def fetch_player_success_rates(api_key: str, year: int) -> list:
    """Per-player play counts and success rates. OFFENCE ONLY. 2016+.

    The play counts are the honest denominator for RB/WR/QB rate stats. There is
    no defensive equivalent — see the verified-absent list in API_INVENTORY.md.
    """
    return _get_list(api_key, "/stats/player/success", {"year": year})


def fetch_player_wepa(api_key: str, year: int, kind: str) -> list:
    """Opponent-adjusted EPA per player. kind ∈ {passing, rushing, kicking}.

    Sparse by design (≈2 qualifying rushers per team), and offence only, so this
    is a benchmark to check our ordering against — never a rating input.
    """
    return _get_list(api_key, f"/wepa/players/{kind}", {"year": year})


def fetch_game_weather(api_key: str, year: int) -> list:
    """Per-game weather, including a dome/indoors flag."""
    return _get_list(api_key, "/games/weather", {"year": year})


def fetch_venues(api_key: str) -> list:
    """Every venue: capacity, dome, elevation, lat/long. Season-agnostic."""
    return _get_list(api_key, "/venues", None)


def fetch_team_records(api_key: str, year: int) -> list:
    """Team records split home/away/neutral/conference/postseason."""
    return _get_list(api_key, "/records", {"year": year})


def fetch_team_ats(api_key: str, year: int) -> list:
    """Against-the-spread records and average cover margin."""
    return _get_list(api_key, "/teams/ats", {"year": year})


def fetch_play_stats(api_key: str, year: int, team: str | None = None,
                     week: int | None = None) -> list:
    """Per-play, per-athlete stat events with full situational context.

    **Capped at 2,000 records per response**, which a bare year request hits
    immediately — so this must be sliced. Pass `team` (≈2,450 calls for the full
    archive) or `week`. A caller that ignores the cap gets a silently truncated
    season, which is worse than getting nothing.
    """
    params: dict = {"year": year}
    if team:
        params["team"] = team
    if week:
        params["week"] = week
    return _get_list(api_key, "/plays/stats", params)


def fetch_sp_ratings_breakdown(api_key: str, year: int) -> dict:
    """Return {team_lower: {overall, offense, defense}} SP+ ratings for a year.

    Used by EDGE: defenders are quality-adjusted by opp's *offensive* SP+,
    offensive players by opp's *defensive* SP+. Overall is a fallback.
    """
    raw = fetch_sp_ratings(api_key, year)
    result: dict = {}
    for r in raw:
        team = (r.get("team") or "").lower()
        if not team:
            continue
        overall = r.get("rating") or r.get("sp") or 0
        off = (r.get("offense") or {}).get("rating", 0)
        def_rating = (r.get("defense") or {}).get("rating", 0)
        result[team] = {
            "overall": float(overall or 0),
            "offense": float(off or 0),
            "defense": float(def_rating or 0),
        }
    return result
