"""Local JSON data store — the only persistence layer the pipeline uses.

Raw source data lives in data/raw/{table}.json, written by the harvest scripts
(01-05, 08).

Computed outputs live in data/computed/{table}.json (written by rating/export scripts).

Usage:
    from utils.store import read_raw, read_computed, write_computed

    players = read_raw("players")          # → pd.DataFrame
    ratings = read_computed("ratings")     # → pd.DataFrame
    write_computed("ratings", df)          # saves data/computed/ratings.json
"""

import json
import os
from decimal import Decimal
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from utils.json_utils import clean_nan

_ROOT     = Path(__file__).parent.parent
# CFB_DATA_DIR points the whole store at another data folder (raw/ and computed/
# inside it). It exists so an experiment or a provisional run — the in-season
# "live" ratings, the pace validation — can rate into a private copy and never
# write a partial season into the files every other script reads. Unset, nothing
# changes. Set before the process starts: the paths are read once at import.
_DATA     = Path(os.environ["CFB_DATA_DIR"]) if os.environ.get("CFB_DATA_DIR") else _ROOT / "data"
RAW_DIR   = _DATA / "raw"
COMPUTED_DIR  = _DATA / "computed"


class _Encoder(json.JSONEncoder):
    def default(self, o):
        """Decimal → float, date/datetime → ISO string, numpy scalar → Python; else defer to json."""
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        if hasattr(o, "item"):          # numpy scalar
            return o.item()
        return super().default(o)


def _load_json(path: Path) -> list[dict]:
    """Read a JSON list from `path`; a missing file or a non-list payload returns []."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def read_raw(table: str) -> pd.DataFrame:
    """Load data/raw/{table}.json → DataFrame. Empty DataFrame if file missing."""
    rows = _load_json(RAW_DIR / f"{table}.json")
    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    return fill_shutouts(df) if table == "games" else df


def fill_shutouts(games: pd.DataFrame) -> pd.DataFrame:
    """A game with exactly one score recorded is a shutout: the missing score is 0, not unknown.

    The harvest stores a team's 0 points as a missing value, so a played game with one score and one gap is
    a game the shut-out team scored nothing in. Measured 2026-10-29: 725 FBS games 2008-2025 (about 40 a
    season), and where the betting-lines table also has the game it records 0 for the gap in every case
    checked. Left as a gap the game had no result for the team that was shut out (it vanished from its
    record, its schedule result, its standings and every rating built on results). A game with BOTH scores
    missing is not played yet and is untouched.

    The rule assumes the API never returns half a score for a game: it reports both scores or neither, and
    since v4.22 the harvest keeps a 0 as 0, so new rows never need it. Old rows still do.
    """
    if games.empty or "home_score" not in games.columns:
        return games
    one = games["home_score"].isna() != games["away_score"].isna()
    if one.any():
        games = games.copy()
        games.loc[one, "home_score"] = games.loc[one, "home_score"].fillna(0.0)
        games.loc[one, "away_score"] = games.loc[one, "away_score"].fillna(0.0)
    return games


def read_computed(table: str) -> pd.DataFrame:
    """Load data/computed/{table}.json → DataFrame. Empty DataFrame if file missing."""
    rows = _load_json(COMPUTED_DIR / f"{table}.json")
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def read_ratings(engine: str = "edge") -> pd.DataFrame:
    """Load data/computed/ratings.json for a single engine.

    ratings.json holds every engine's output in one file (edge, engine_b, ...),
    keyed by (player_season_id, season, engine). Reading it unfiltered returns
    several rows per player-season, which silently double-counts players on
    export and contaminates any max()/mean() over overall_rating. Always filter.
    """
    df = read_computed("ratings")
    if df.empty or "engine" not in df.columns:
        return df
    return df[df["engine"] == engine].copy()


def write_raw(table: str, rows: list[dict], *, season_key: str | None = None,
              seasons: list[int] | None = None) -> int:
    """Write data/raw/{table}.json from a list of dicts, scrubbing NaN.

    When `season_key` and `seasons` are given the write is a per-season REPLACE:
    rows for those seasons are swapped out and every other season on disk is kept.
    That is the same rule script 06 uses for player_edge, and it is what makes a
    single-season re-harvest safe.

    Never append blindly. `player_seasons` was appended to for two years and
    accumulated 7,206 (player, season) pairs sitting on two teams at once,
    because a pure append cannot express "the API corrected this".
    """
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{table}.json"

    if season_key and seasons:
        kept = [r for r in _load_json(path) if r.get(season_key) not in set(seasons)]
        rows = kept + list(rows)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(clean_nan(rows), f, separators=(",", ":"), cls=_Encoder, allow_nan=False)
    size_kb = path.stat().st_size / 1024
    print(f"  Wrote data/raw/{table}.json ({len(rows)} rows, {size_kb:.1f} KB)")
    return len(rows)


def write_computed(table: str, df: pd.DataFrame) -> None:
    """Write DataFrame → data/computed/{table}.json.

    NaN is scrubbed via clean_nan rather than DataFrame.where: `where` cannot put
    None into a float64 column, so missing numerics survived as NaN and were
    written as the literal token `NaN` — invalid JSON that breaks any strict
    parser (including the browser's fetch().json()).
    """
    COMPUTED_DIR.mkdir(parents=True, exist_ok=True)
    path = COMPUTED_DIR / f"{table}.json"
    rows = clean_nan(df.where(pd.notna(df), other=None).to_dict(orient="records"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, separators=(",", ":"), cls=_Encoder, allow_nan=False)
    size_kb = path.stat().st_size / 1024
    print(f"  Wrote data/computed/{table}.json ({len(rows)} rows, {size_kb:.1f} KB)")


# ── The app's per-screen files (v4.44, docs/PLAN_2026-12_HUB_OVERHAUL.md phase 4) ─────────────────────────────────────────
#
# Three exports used to be one file each that every screen fetched whole: a team page downloaded the league's roster file
# (11.1 MB for 2026) to draw one team, and every screen downloaded team_ratings.json (3.5 MB, all seasons) and the live file's
# player list (1.8 MB) to draw a header. They are written here, and only here, as the pieces a screen asks for:
#
#   rosters/{season}/{team_id}.json   one team's roster, the rows rosters_{season}.json held under that team's key
#   team_ratings/{season}.json        one season's rows of team_ratings.json
#   live_{season}.json                the live file without "players"; live_players_{season}.json holds them
#
# The writers remove the whole file they replace, so the app can never read a stale copy beside a fresh one, and data/ does
# not grow. Pipeline scripts and tests that read these files from the app's data/ use the readers below.

APP_DATA_DIR = _ROOT.parent / "cfb-analytics-app" / "data"


def write_app_rosters(season: int, rosters: dict, app_data: Path = APP_DATA_DIR) -> int:
    """Write one file per team under app_data/rosters/{season}/, drop teams no longer present, and remove the whole
    rosters_{season}.json. Returns the number of team files written."""
    from utils.json_utils import write_json
    folder = Path(app_data) / "rosters" / str(season)
    folder.mkdir(parents=True, exist_ok=True)
    keep = {f"{k}.json" for k in rosters}
    for old in folder.glob("*.json"):
        if old.name not in keep:
            old.unlink()
    for team_key, rows in rosters.items():
        write_json(folder / f"{team_key}.json", rows, silent=True)
    (Path(app_data) / f"rosters_{season}.json").unlink(missing_ok=True)
    print(f"  Wrote rosters/{season}/ ({len(rosters)} team files, {sum(len(v) for v in rosters.values()):,} players)")
    hs = Path(app_data) / "headshots.json"
    if hs.exists() and json.loads(hs.read_text(encoding="utf-8")).get("season") == season:
        write_app_team_headshots(app_data)        # v4.49: the per-team photo files follow this season's rosters
    return len(rosters)


def write_app_schedules_slim(season: int, schedules: dict, app_data: Path = APP_DATA_DIR) -> None:
    """v4.49: schedules_slim_{season}.json, schedules_{season}.json in columns, written beside it by the same call (script 12):
    {season, fields, teams: {team_id: [[value per field], ...]}}, "~" for a field a game did not have. Every screen reads every
    team's schedule for the standings; the columns are 0.18 MB where the objects are 0.47 MB for 2026. Fields are in first-seen
    order, so a decoded game has the keys of the original in the same order."""
    from utils.json_utils import write_json
    fields: list = []
    for games in schedules.values():
        for g in games:
            for k in g:
                if k not in fields:
                    fields.append(k)
    teams = {tid: [[g.get(f, _ABSENT) if f in g else _ABSENT for f in fields] for g in games] for tid, games in schedules.items()}
    write_json(Path(app_data) / f"schedules_slim_{season}.json", {"season": season, "fields": fields, "teams": teams}, silent=True)


def write_app_team_headshots(app_data: Path = APP_DATA_DIR) -> int:
    """v4.49: headshots/{season}/{team_id}.json, the photo mapping (headshots.json, script 19) cut to one team's roster for the
    season it was matched on: {source, season, fetched, image, players: {player_id: espn_id}}. A team page and its roster drew a
    dozen photos from the whole 0.25 MB mapping. Called by script 19 after the mapping and by write_app_rosters after that season's
    rosters, so neither side can leave it stale. Every team gets a file, an empty mapping included. Returns the number written."""
    from utils.json_utils import write_json
    path = Path(app_data) / "headshots.json"
    if not path.exists():
        return 0
    hs = json.loads(path.read_text(encoding="utf-8"))
    rosters = read_app_rosters(int(hs["season"]), app_data)
    if not rosters:
        return 0
    folder = Path(app_data) / "headshots" / str(hs["season"])
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        if old.stem not in rosters:
            old.unlink()
    mapping = hs.get("players", {})
    for tid, rows in rosters.items():
        players = {str(r["player_id"]): mapping[str(r["player_id"])] for r in rows if str(r.get("player_id")) in mapping}
        write_json(folder / f"{tid}.json", {k: hs.get(k) for k in ("source", "season", "fetched", "image")} | {"players": players}, silent=True)
    return len(rosters)


def read_app_rosters(season: int, app_data: Path = APP_DATA_DIR) -> dict | None:
    """{team_key: [rows]} for a season, as rosters_{season}.json held it, or None when the season has no roster files."""
    folder = Path(app_data) / "rosters" / str(season)
    if not folder.is_dir():
        return None
    files = sorted(folder.glob("*.json"), key=lambda p: (not p.stem.isdigit(), int(p.stem) if p.stem.isdigit() else 0, p.stem))
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in files}


# A cell for a field the row did not have at all (as opposed to null): written as the string "~", which no slim field ever holds.
_ABSENT = "~"

# v4.46: the fields the list screens read (Players, Talent vs Production, This Week's storylines, a card's production percentile).
# players_slim_{season}.json is players_{season}.json cut to these, written beside it by the same call, so it cannot go stale.
# Stats, SHAP, archetypes and projection detail stay in the full file and on the per-team roster files the card reads.
PLAYERS_SLIM_FIELDS = (
    "id", "name", "season", "team", "team_abbr", "team_id", "team_color", "conference", "position", "position_group", "class_year",
    "height_in", "weight_lbs", "hometown_state", "stars", "games_played", "overall_rating", "rating_status", "rating_basis",
    "provenance", "projection_source", "edge_score", "live_rating", "live_status", "live_games", "live_through_week", "live_basis",
    "rating_prev", "rating_prev_status", "rating_prev_basis",
)


def write_app_players_slim(season: int, players: list, app_data: Path = APP_DATA_DIR) -> int:
    """Write players_slim_{season}.json: every row of the full player file, cut to PLAYERS_SLIM_FIELDS and stored by column,
    {"fields": [...], "rows": [[...], ...]}, so the 30 names are written once instead of on every row (2026: 8.9 MB as objects, the
    columnar form below). Only fields present in some row are listed, so a finished season carries no live_* column and the app's
    hasTrio() (live_status !== undefined) still tells it from a live one. dataLoader.fetchSeasonPlayersSlim() rebuilds the objects,
    leaving out a field that was absent from that row. Returns the bytes written."""
    present = [k for k in PLAYERS_SLIM_FIELDS if any(k in p for p in players)]
    rows = {"fields": present, "rows": [[p.get(k, _ABSENT) for k in present] for p in players]}
    from utils.json_utils import write_json   # the one writer: compact, NaN to null, allow_nan=False
    path = Path(app_data) / f"players_slim_{season}.json"
    write_json(path, rows, silent=True)
    write_app_players_slim_head(season, players, rows, app_data)
    return path.stat().st_size


# v4.63: Players drew nothing until the whole slim list had arrived (472 KB gzipped for 2026, 6.9 s on a throttled phone). The head
# file is the rows that can appear in its default view: the top PLAYERS_HEAD_PER_GROUP of each position group by the app's
# "best available" key (menuLeadRating: a to-date rating first, then the projection, then last season), ties at the cut kept. The
# app draws from it, loads the full list behind it and redraws, so a row the head missed costs a moment, not a wrong list.
PLAYERS_HEAD_PER_GROUP = 300


def _lead_key(p: dict):
    if p.get("live_rating") is not None:
        return 1000 + p["live_rating"]
    v = p.get("overall_rating")
    return v if v is not None else p.get("rating_prev")


def write_app_players_slim_head(season: int, players: list, slim: dict, app_data: Path = APP_DATA_DIR) -> int:
    """players_slim_head_{season}.json: the slim file's rows (same fields, same order) for the players who can appear in Players'
    default view, plus total_rows. Returns the number of rows kept."""
    from utils.json_utils import write_json
    by_group = {}
    for i, p in enumerate(players):
        if p.get("rating_status") == "not_rated":
            continue
        by_group.setdefault(p.get("position_group"), []).append((_lead_key(p), i))
    keep = set()
    for rows in by_group.values():
        keyed = sorted((t for t in rows if t[0] is not None), key=lambda t: -t[0])
        if len(keyed) >= PLAYERS_HEAD_PER_GROUP:
            cut = keyed[PLAYERS_HEAD_PER_GROUP - 1][0]
            keep.update(i for k, i in keyed if k >= cut)
        else:   # a short group: the app lists its players with no number after the rest, in file order (a stable sort)
            keep.update(i for _, i in keyed)
            keep.update([i for k, i in rows if k is None][:PLAYERS_HEAD_PER_GROUP - len(keyed)])
    head = {"fields": slim["fields"], "total_rows": len(slim["rows"]), "per_group": PLAYERS_HEAD_PER_GROUP,
            "rows": [r for i, r in enumerate(slim["rows"]) if i in keep]}
    write_json(Path(app_data) / f"players_slim_head_{season}.json", head, silent=True)
    return len(head["rows"])


def write_app_game_marks(season: int, power_games: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.47: game_marks_{season}.json, the two flags every screen needs from power_games_{season}.json (0.35 MB for 2026), written
    beside it by the same call: {team_id: [[opp_id, week, post, league, title], ...]}, only the games with a flag set, but every team
    that has any power game is listed (an independent with none flagged gets []), because the app treats a team absent from the
    file as unmarked and falls back to its derived conference rule. markScheduleGames() matches a schedule game on (opponent,
    week, postseason) exactly as it did against the full file.
    Returns the bytes written."""
    from utils.json_utils import write_json
    out = {}
    for tid, games in power_games.items():
        rows = [[g.get("opp_id"), g.get("week"), 1 if g.get("post") else 0, 1 if g.get("conf") else 0, 1 if g.get("title") else 0]
                for g in games if g.get("conf") or g.get("title")]
        if games:
            out[str(tid)] = rows
    path = Path(app_data) / f"game_marks_{season}.json"
    write_json(path, out, silent=True)
    return path.stat().st_size


def write_app_conferences(history: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.47: conferences.json, each team's conference by season, {season: {team_id: conference}}, written beside team_history.json
    by the same call. Every screen needs it (a season's conference labels and standings); the whole history is 0.42 MB.
    Returns the bytes written."""
    from utils.json_utils import write_json
    out: dict = {}
    for tid, rows in history.items():
        for r in rows or []:
            if r.get("conference") and r.get("season") is not None:
                out.setdefault(str(int(r["season"])), {})[str(tid)] = r["conference"]
    path = Path(app_data) / "conferences.json"
    write_json(path, {k: out[k] for k in sorted(out)}, silent=True)
    return path.stat().st_size


def write_app_team_ratings(rows: list, app_data: Path = APP_DATA_DIR) -> int:
    """Write team_ratings/{season}.json for every season in `rows`, drop seasons no longer present, and remove the whole
    team_ratings.json. Returns the number of season files written."""
    from utils.json_utils import write_json
    folder = Path(app_data) / "team_ratings"
    folder.mkdir(parents=True, exist_ok=True)
    by_season: dict = {}
    for r in rows:
        by_season.setdefault(int(r["season"]), []).append(r)
    keep = {f"{s}.json" for s in by_season}
    for old in folder.glob("*.json"):
        if old.name not in keep:
            old.unlink()
    for season, part in by_season.items():
        write_json(folder / f"{season}.json", part, silent=True)
    (Path(app_data) / "team_ratings.json").unlink(missing_ok=True)
    print(f"  Wrote team_ratings/ ({len(by_season)} season files, {len(rows):,} rows)")
    return len(by_season)


def read_app_team_ratings(app_data: Path = APP_DATA_DIR) -> list:
    """Every row of every season, oldest season first, as team_ratings.json held them; [] when there are none."""
    folder = Path(app_data) / "team_ratings"
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob("*.json"), key=lambda p: int(p.stem)):
        out.extend(json.loads(p.read_text(encoding="utf-8")))
    return out


def write_app_weekly_team_files(doc: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.48: weekly_teams/{season}/{team_id}.json, one team's weeks from weekly_teams_{season}.json, written beside it by the same
    callers (scripts 17b and refresh_earned): {season, weeks, generated_at, n_teams, team: {school, weeks}}. A team page draws one
    team's chart and read every team's (0.73 MB for 2026); n_teams is the count the chart's rank axis needs. Teams no longer in the
    doc lose their file. Returns the number written."""
    from utils.json_utils import write_json
    folder = Path(app_data) / "weekly_teams" / str(doc["season"])
    folder.mkdir(parents=True, exist_ok=True)
    teams = doc.get("teams", {})
    for old in folder.glob("*.json"):
        if old.stem not in teams:
            old.unlink()
    for tid, team in teams.items():
        write_json(folder / f"{tid}.json", {"season": doc["season"], "weeks": doc.get("weeks"), "generated_at": doc.get("generated_at"),
                                            "n_teams": len(teams), "team": team}, silent=True)
    write_app_weekly_ranks(doc, app_data)
    return len(teams)


WEEKLY_RANK_FIELDS = ("week", "w", "l", "head", "power", "blend", "earned")


def write_app_weekly_ranks(doc: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.61: weekly_ranks_{season}.json, the seven fields of weekly_teams_{season}.json that Rankings reads to rank every team after a
    week (and that Players reads only for the list of weeks), written beside it by the same call: {season, weeks, generated_at,
    fields, teams: {team_id: [[week, w, l, head, power, blend, earned], ...]}}. Rankings read the whole 0.73 MB file (2026) for them.
    Returns the bytes written."""
    from utils.json_utils import write_json
    teams = {tid: [[r.get(f) for f in WEEKLY_RANK_FIELDS] for r in team.get("weeks", [])] for tid, team in doc.get("teams", {}).items()}
    path = Path(app_data) / f"weekly_ranks_{doc['season']}.json"
    write_json(path, {"season": doc["season"], "weeks": doc.get("weeks"), "generated_at": doc.get("generated_at"),
                      "fields": list(WEEKLY_RANK_FIELDS), "teams": teams}, silent=True)
    return path.stat().st_size


def write_app_power_games_by_team(season: int, power_games: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.61: power_games/{season}/{team_id}.json, one team's list from power_games_{season}.json, written beside it by the same call.
    Rankings' side panel shows one team's games and read every team's (0.35 MB for 2026). Teams no longer in the file lose theirs.
    Returns the number written."""
    from utils.json_utils import write_json
    folder = Path(app_data) / "power_games" / str(season)
    folder.mkdir(parents=True, exist_ok=True)
    keep = {str(t) for t in power_games}
    for old in folder.glob("*.json"):
        if old.stem not in keep:
            old.unlink()
    for tid, games in power_games.items():
        write_json(folder / f"{tid}.json", games, silent=True)
    return len(keep)


# v4.63: a player card read six league-wide files for one player's rows (trajectory, its detail, transfers, the draft, and the
# season's weekly and live player files: 640 KB gzipped before the card drew and 1.7 MB after). Each is also written split by
# player beside the full file, by the same call: {folder}/NN.json, NN = key % PLAYER_SHARDS, every shard written (empty ones
# too) so none goes stale. The app's playerShardFile() names the same file. The full files stay: other screens read them whole.
PLAYER_SHARDS = 64


def write_app_player_shards(folder: str, by_key: dict, app_data: Path = APP_DATA_DIR, head: dict | None = None) -> int:
    """{key: value} split into {folder}/NN.json = {**head, "players": {key: value}}, NN = int(key) % PLAYER_SHARDS. Every shard
    is rewritten, so a key that left the full file leaves its shard. Returns the number of keys written."""
    from utils.json_utils import write_json
    out = Path(app_data) / folder
    out.mkdir(parents=True, exist_ok=True)
    buckets = [{} for _ in range(PLAYER_SHARDS)]
    for key, value in by_key.items():
        buckets[int(key) % PLAYER_SHARDS][str(key)] = value
    for i, bucket in enumerate(buckets):
        write_json(out / f"{i:02d}.json", {**(head or {}), "players": bucket}, silent=True)
    return len(by_key)


def write_app_weekly_by_week(doc: dict, app_data: Path = APP_DATA_DIR) -> int:
    """v4.64: weekly_players/{season}/wN.json, one file per week of weekly_players_{season}.json: {season, week, players:
    {player_id: [rating, games]}} for every player with a row that week. Players' week view (#/players/ALL/wN) reads one of these
    instead of the whole file (2026: 626 KB gzipped). Every week of doc["weeks"] is written. Returns the files written."""
    from utils.json_utils import write_json
    fields = doc["fields"]
    iw, ir, ig = fields.index("week"), fields.index("rating"), fields.index("games")
    out = Path(app_data) / "weekly_players" / str(doc["season"])
    out.mkdir(parents=True, exist_ok=True)
    by_week = {w: {} for w in doc["weeks"]}
    for pid, rows in doc["players"].items():
        for r in rows:
            if r[iw] in by_week:
                by_week[r[iw]][str(pid)] = [r[ir], r[ig]]
    for w, players in by_week.items():
        write_json(out / f"w{w}.json", {"season": doc["season"], "week": w, "players": players}, silent=True)
    return len(by_week)


LIVE_TOP_PLAYERS = 25
LIVE_TOP_FIELDS = ("player_id", "name", "team", "team_id", "position_group", "overall_rating")


def write_app_live(doc: dict, app_data: Path = APP_DATA_DIR) -> None:
    """Write a live season's file without its player list (live_{season}.json) and the list on its own
    (live_players_{season}.json: season, through_week, generated_at, players). `doc` is not changed."""
    season = doc["season"]
    head = {k: v for k, v in doc.items() if k != "players"}
    # v4.48: This Week's top-players panel shows the best 10; it read the whole player list (1.66 MB for 2026) to find them. The
    # head, which every screen already loads, carries the best LIVE_TOP_PLAYERS, in the order the app's stable sort would give
    # (rating descending, list order on a tie), so its top 10 are the list's top 10.
    rated = [p for p in doc.get("players", []) if p.get("overall_rating") is not None]
    head["top_players"] = [{k: p.get(k) for k in LIVE_TOP_FIELDS}
                           for p in sorted(rated, key=lambda p: -p["overall_rating"])[:LIVE_TOP_PLAYERS]]
    players = {"season": season, "through_week": doc.get("through_week"), "generated_at": doc.get("generated_at"),
               "players": doc.get("players", [])}
    Path(app_data).mkdir(parents=True, exist_ok=True)
    for name, part in ((f"live_{season}.json", head), (f"live_players_{season}.json", players)):
        (Path(app_data) / name).write_text(json.dumps(part, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    write_app_player_shards(f"live_players/{season}", {p["player_id"]: p for p in players["players"] if p.get("player_id") is not None},
                            app_data, head={k: players[k] for k in ("season", "through_week", "generated_at")})


def read_app_live(season: int, app_data: Path = APP_DATA_DIR, *, players: bool = False) -> dict | None:
    """A live season's file as the app reads it; with players=True the "players" list is put back from
    live_players_{season}.json. None when the season has no live file."""
    path = Path(app_data) / f"live_{season}.json"
    if not path.exists():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    if players:
        doc.pop("top_players", None)      # v4.48: derived from the players by write_app_live; the whole file never held it
        extra = Path(app_data) / f"live_players_{season}.json"
        doc["players"] = json.loads(extra.read_text(encoding="utf-8"))["players"] if extra.exists() else doc.get("players", [])
    return doc
