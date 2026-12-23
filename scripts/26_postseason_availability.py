"""Who was missing from each bowl and playoff game, and who was coaching it, from data already on disk.

No outside source lists bowl opt-outs in a form a script can read (CFBD has no such endpoint, verified 2026-12-22 against its
data-availability page), so this derives availability from three things the pipeline already holds:

1. **Regulars missing from the box score.** A regular is a player who recorded a stat in at least 60% of his team's regular-season
   games and at least 6 of them. A regular with no row in his team's postseason box score was not on the field, or played without
   recording a stat. Box scores list only players who recorded something, so offensive linemen are excluded (they never appear) and
   a regular can be missed without being absent. The reason is not in the box score: an opt-out, an injury and a suspension look
   the same. That is the point of the next two tags.
2. **Why, where the data can say.** `drafted`: picked in the next NFL draft (draft_picks.college_athlete_id = players.cfb_api_id).
   `portal_before`: entered the transfer portal from this school on or before the game date (transfers.portal_date, 2021 onward).
   `portal_after`: entered it within 60 days after the game. That matters from the 2025-26 cycle, when the entries on disk are dated
   in January, after the bowls, for players who had already announced and sat out. Neither: `unknown`.
3. **The coach.** A team-season with a head coach hired after November 14 of that season, who coached 1 or 2 games, had its
   postseason coached by a new or interim coach (coaches.json; 151 team-seasons since 2008 carry two or more coaches).

A team's postseason game is only scored when that team has box-score rows for it; otherwise every regular would read as missing.
The same check runs by side: defenders are scored only when the team's postseason box score has at least 5 defensive rows. The 2022
bowl box scores on disk have almost no defensive rows (255 against about 1,500 in other seasons), and its offensive rows run short too
(39% of regulars read as missing), so every 2022 row carries box_score_reliable = false until that postseason is re-harvested. Before 2016 the box scores on disk carry no defensive rows at all, so those seasons score offence
only; compare shares, not counts, across that line.

Output: data/computed/postseason_availability.json — one row per (game, team), plus the player list behind each row.

Usage:
    python scripts/26_postseason_availability.py
"""

from __future__ import annotations

import datetime
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.json_utils import write_json
from utils.store import COMPUTED_DIR, RAW_DIR, read_ratings

MIN_SHARE = 0.60     # share of the team's regular-season games with a stat row
MIN_GAMES = 6
NO_BOX = {"OL"}      # never appear in a box score
DEFENSE = {"DL", "EDGE", "LB", "CB", "S", "DB"}
MIN_SIDE_ROWS = 5
PORTAL_AFTER_DAYS = 60
UNRELIABLE_BOX = {2022: "the 2022 postseason box scores on disk are incomplete (39% of regulars read as missing against 17-24% in "
                        "every other season since 2016); re-harvest /games/players for 2022 postseason before using it"}


def _load(name: str):
    """Read one raw JSON table as a list of dicts."""
    with open(RAW_DIR / f"{name}.json", encoding="utf-8") as f:
        d = json.load(f)
    return d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))


def _date(s) -> datetime.date | None:
    """The calendar date of an ISO timestamp or date string, or None."""
    if not s:
        return None
    return datetime.date.fromisoformat(str(s)[:10])


def main() -> None:
    """Build the per-game availability rows and write them."""
    games = {g["id"]: g for g in _load("games")}
    post = {gid for gid, g in games.items() if g.get("season_type") == "postseason"}
    regular_games = defaultdict(set)              # (team, season) -> regular-season game ids
    for gid, g in games.items():
        if g.get("season_type") == "regular":
            for t in (g["home_team_id"], g["away_team_id"]):
                regular_games[(t, g["season"])].add(gid)

    ps = {r["id"]: r for r in _load("player_seasons")}
    players = {p["id"]: p for p in _load("players")}
    played = defaultdict(set)                     # player_season_id -> game ids with a stat row
    for r in _load("stats"):
        if r.get("stat_type") == "game_aggregate" and r.get("game_id") in games and r.get("player_season_id"):
            played[r["player_season_id"]].add(r["game_id"])

    box_teams = defaultdict(set)                  # postseason game -> teams with any box-score row
    def_rows = defaultdict(int)                   # (postseason game, team) -> defenders with a row
    for psid, gids in played.items():
        r = ps.get(psid, {})
        for gid in gids & post:
            box_teams[gid].add(r.get("team_id"))
            if r.get("position_group") in DEFENSE:
                def_rows[(gid, r.get("team_id"))] += 1

    ratings = read_ratings("edge")
    ratings = ratings[(ratings.provenance != "projected") & ratings.overall_rating.notna()]
    rating = dict(zip(ratings.player_season_id, ratings.overall_rating))

    drafted = defaultdict(set)                    # draft year -> CFBD athlete ids
    for d in _load("draft_picks"):
        if d.get("college_athlete_id") is not None:
            drafted[int(d["year"])].add(str(d["college_athlete_id"]))
    portal = defaultdict(list)                    # (player_id, from_team) -> portal dates
    for t in _load("transfers"):
        if t.get("portal_date") and t.get("player_id"):
            portal[(t["player_id"], t.get("from_team_id"))].append(_date(t["portal_date"]))

    coach_change = {}                             # (school, season) -> interim/new coach name
    by_team = defaultdict(list)
    for c in _load("coaches"):
        by_team[(c["school"], c["season"])].append(c)
    for (school, season), rows in by_team.items():
        cutoff = datetime.date(season, 11, 15)
        for c in rows:
            h = _date(c.get("hire_date"))
            if len(rows) > 1 and h and h >= cutoff and (c.get("games") or 0) <= 2:
                coach_change[(school, season)] = c["coach_name"]

    roster = defaultdict(list)                    # (team, season) -> player_season rows
    for r in ps.values():
        roster[(r["team_id"], r["season"])].append(r)

    out, skipped = [], 0
    for gid in sorted(post):
        g = games[gid]
        season, day = g["season"], _date(g.get("game_date"))
        for team, opp, school in ((g["home_team_id"], g["away_team_id"], g["home_team_name"]),
                                  (g["away_team_id"], g["home_team_id"], g["away_team_name"])):
            if team not in box_teams.get(gid, ()):
                skipped += 1
                continue
            reg = regular_games[(team, season)]
            defense_scored = def_rows[(gid, team)] >= MIN_SIDE_ROWS
            rows = []
            for r in roster[(team, season)]:
                if r.get("position_group") in NO_BOX or not reg:
                    continue
                if r.get("position_group") in DEFENSE and not defense_scored:
                    continue
                n = len(played[r["id"]] & reg)
                if n < MIN_GAMES or n / len(reg) < MIN_SHARE:
                    continue
                absent = gid not in played[r["id"]]
                p = players.get(r["player_id"], {})
                why = None
                if absent:
                    if str(p.get("cfb_api_id")) in drafted.get(season + 1, ()):
                        why = "drafted"
                    elif day and any(d and d <= day for d in portal.get((r["player_id"], team), ())):
                        why = "portal_before"
                    elif day and any(d and 0 < (d - day).days <= PORTAL_AFTER_DAYS for d in portal.get((r["player_id"], team), ())):
                        why = "portal_after"
                    else:
                        why = "unknown"
                rows.append({"player_id": r["player_id"], "name": p.get("name"), "pos": r.get("position_group"),
                             "rating": rating.get(r["id"]), "games": n, "absent": absent, "why": why})
            miss = [x for x in rows if x["absent"]]
            rated_miss = sorted((x["rating"] for x in miss if x["rating"] is not None), reverse=True)
            out.append({
                "game_id": gid, "season": season, "date": str(day) if day else None, "team_id": team, "opponent_id": opp,
                "school": school, "regulars": len(rows), "missing": len(miss),
                "missing_drafted": sum(x["why"] == "drafted" for x in miss),
                "missing_portal_before": sum(x["why"] == "portal_before" for x in miss),
                "missing_portal_after": sum(x["why"] == "portal_after" for x in miss),
                "defense_scored": defense_scored,
                "box_score_reliable": season not in UNRELIABLE_BOX,
                "missing_unknown": sum(x["why"] == "unknown" for x in miss),
                "missing_top_rating": rated_miss[0] if rated_miss else None,
                "missing_rating_sum": round(sum(rated_miss), 1),
                "coach_change": coach_change.get((school, season)),
                "players": sorted(miss, key=lambda x: -(x["rating"] or 0)),
                "present": [[x["player_id"], x["name"], x["pos"]] for x in rows if not x["absent"]],
            })

    write_json(COMPUTED_DIR / "postseason_availability.json", {
        "built": str(datetime.date.today()),
        "rule": {"min_share": MIN_SHARE, "min_games": MIN_GAMES, "excluded": sorted(NO_BOX),
                 "coach_change": "a head coach hired on or after Nov 15 of the season who coached 1-2 games",
                 "portal_after_days": PORTAL_AFTER_DAYS, "min_defensive_rows": MIN_SIDE_ROWS,
                 "offense_only_before": 2016, "unreliable_seasons": UNRELIABLE_BOX},
        "team_games": len(out), "team_games_without_box_score": skipped, "rows": out,
    })
    by = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for r in out:
        b = by[r["season"]]
        b[0] += 1; b[1] += r["missing"]; b[2] += r["regulars"]
        b[3] += r["missing_drafted"] + r["missing_portal_before"] + r["missing_portal_after"]; b[4] += bool(r["coach_change"])
        b[5] += not r["defense_scored"]
    for s in sorted(by):
        n, m, reg, k, c, nd = by[s]
        print(f"{s}: {n} team-games, {m / max(reg, 1):.1%} of {reg} regulars missing, {k} with a known reason, "
              f"{c} with a new coach, {nd} without defensive rows")


if __name__ == "__main__":
    main()
