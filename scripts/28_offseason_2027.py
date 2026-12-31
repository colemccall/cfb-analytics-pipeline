"""The 2027 offseason, as it stands: who has entered the transfer portal, where they came from, where the committed ones are
going, and the 2027 high school class. The first piece of docs/PLAN_2027_OFFSEASON.md (item 2, the live pool) plus the class.

What it does NOT do: project anyone's 2027 rating, assemble a 2027 roster, or say what a move is worth. Those are items 1, 3 and 4
of the plan and each has its own backtest to pass first. Every rating in this file is a 2026 number, labelled as one.

Sources (CFBD, through utils/api_client, which caches):
    /player/portal?year=2027      every portal entry of the 2027 cycle: name, position, origin, destination (null until he
                                  commits), entry date
    /recruiting/players?year=2027 the 2027 high school class: stars, composite rating, the school he committed to

Linking a portal entry to a player: only against the 2026 roster of the school he left (cfb-analytics-app/data/rosters_2026.json),
by normalised name, exact first and then a close match (difflib, LINK_CUTOFF) inside that one roster. A player at an FCS school, or
one whose name is not on his school's roster, stays in the pool unlinked: he is listed, he has no 2026 rating. Restricting the
search to one roster is what keeps two players with the same name apart; the league-wide matcher in script 03 can link a name to
a player at another school when the name has one candidate.

Departures: only entries are counted. The roster's class year cannot say who is out of eligibility: 34-50% of fifth-year players
and 62-66% of fourth-years were on a roster the next season (2023-24, 2024-25, 2025-26). Those return rates are published beside
the count as context, never applied to a player.

Class rank: the same rule as script 18, the average composite of a school's best CLASS_TOP_N commits, unranked under CLASS_TOP_N.
Unlike script 18, the 2027 class is listed from the API directly rather than through our players table (a high school senior is
not in it yet), so its coverage is every committed recruit CFBD lists, not the ~80% script 18 can match.

Snapshots: each run freezes the raw API rows to data/raw/portal_2027/{date}.json and never rewrites a day already frozen, the same
rule as the weekly snapshots, so the pool can be replayed as it stood on any day of the window.

Output: cfb-analytics-app/data/offseason_2027.json

    python scripts/28_offseason_2027.py
    python scripts/28_offseason_2027.py --offline   # v4.46: no download; rebuild from the newest frozen portal day, keeping the
                                                   # class already in offseason_2027.json (for a change to the linking or the rosters)
"""

from __future__ import annotations

import difflib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from utils.json_utils import write_json  # noqa: E402
from utils.store import read_app_rosters  # noqa: E402

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
SNAP_DIR = ROOT / "data" / "raw" / "portal_2027"
CYCLE = 2027
ROSTER_SEASON = 2026
LINK_CUTOFF = 0.86        # difflib ratio for a close-name link inside one roster
CLASS_TOP_N = 15          # script 18's TOP_N: commits that count toward a class rank
PROSPECTS = 400           # best recruits listed in the class board
RETURN_SEASONS = [(2023, 2024), (2024, 2025), (2025, 2026)]
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def norm_name(name: str | None) -> str:
    """A name for matching: accents folded, lower case, punctuation dropped, a trailing Jr./III removed."""
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9 ]", " ", s.lower().replace("'", "")).split()
    while len(words) > 1 and words[-1] in SUFFIXES:
        words.pop()
    return " ".join(words)


def link_entry(name: str, roster: list[dict]) -> tuple[dict | None, str]:
    """The roster row a portal name belongs to, and how it was found ("exact", "duplicate", "close"), or (None, "none").

    An exact name shared by two roster rows is not guessed ("ambiguous") unless the rows look like one player held twice
    (v4.46): the same position group (ATH matches any), which is how all 7 of the 2026-12-29 cases look, a returning id beside a
    new freshman id. Then the row with the most 2026 games is linked, and on a tie in games the only one with a recruiting or
    rating history (stars, rating_prev); still tied stays "ambiguous". The 2026 games sit on the newer id as often as the older
    (Zion Jones at Nevada, Marcel Williams at Akron), so "prefer the returning id" would have linked the empty row. The other
    rows' ids are returned by also_ids() so every copy counts as gone. A close match must be the single best above LINK_CUTOFF.
    """
    if not roster:
        return None, "none"
    target = norm_name(name)
    exact = [p for p in roster if norm_name(p.get("name")) == target]
    if len(exact) == 1:
        return exact[0], "exact"
    if len(exact) > 1:
        groups = {p.get("position_group") for p in exact} - {"ATH", None}
        if len(groups) <= 1:
            key = lambda p: (p.get("live_games") or 0, p.get("stars") is not None or p.get("rating_prev") is not None)
            ranked = sorted(exact, key=key, reverse=True)
            if key(ranked[0]) != key(ranked[1]):
                return ranked[0], "duplicate"
        return None, "ambiguous"
    names = {norm_name(p.get("name")): p for p in roster}
    close = difflib.get_close_matches(target, list(names), n=2, cutoff=LINK_CUTOFF)
    if len(close) == 1 or (len(close) == 2 and difflib.SequenceMatcher(None, target, close[0]).ratio()
                           > difflib.SequenceMatcher(None, target, close[1]).ratio()):
        return names[close[0]], "close"
    return None, "none"


def also_ids(row: dict, name: str, roster: list[dict]) -> list:
    """The other roster ids under the same name as a "duplicate" link: the copies of one player the roster holds twice."""
    target = norm_name(name)
    return [p["player_id"] for p in roster if p is not row and norm_name(p.get("name")) == target]


def return_rates(rosters_by_season: dict[int, dict]) -> dict:
    """Share of each class year's players who were on any roster the next season, pooled over RETURN_SEASONS.

    {class_year: {"players": n, "returned": share}}, class year as a string; null class years are their own key.
    """
    n, back = Counter(), Counter()
    for a, b in RETURN_SEASONS:
        if a not in rosters_by_season or b not in rosters_by_season:
            continue
        nxt = {p["player_id"] for ps in rosters_by_season[b].values() for p in ps}
        for ps in rosters_by_season[a].values():
            for p in ps:
                cy = str(p.get("class_year")) if p.get("class_year") is not None else "unknown"
                n[cy] += 1
                back[cy] += p["player_id"] in nxt
    return {k: {"players": n[k], "returned": round(back[k] / n[k], 3)} for k in sorted(n)}


def rating_2026(p: dict) -> tuple[float | None, str | None]:
    """A player's 2026 number and what it is: earned to date when he was rated in the live season, else none.

    The preseason projection is never used here: a departing player's line should say what he did, not what was expected.
    """
    if p.get("live_status") == "rated" and p.get("live_rating") is not None:
        return round(float(p["live_rating"]), 1), "to_date"
    return None, None


def build_class(recruits: list[dict], team_id_of: dict) -> dict:
    """The 2027 class: the PROSPECTS best recruits and one summary row per FBS school, ranked as script 18 ranks."""
    def stars(r):
        return int(r["stars"]) if r.get("stars") is not None else None

    board = sorted([r for r in recruits if r.get("ranking") is not None], key=lambda r: r["ranking"])[:PROSPECTS]
    prospects = [{"name": r.get("name"), "position": r.get("position"), "stars": stars(r), "national_rank": r.get("ranking"),
                  "composite": r.get("rating"), "state": r.get("stateProvince"), "school": r.get("school"),
                  "team_id": team_id_of.get(r.get("committedTo") or ""), "team": r.get("committedTo")} for r in board]
    by_team = defaultdict(list)
    for r in recruits:
        tid = team_id_of.get(r.get("committedTo") or "")
        if tid is not None:
            by_team[tid].append(r)
    rows = []
    for tid, g in by_team.items():
        g = sorted(g, key=lambda r: -(r.get("rating") or 0))
        best = [r["rating"] for r in g if r.get("rating") is not None][:CLASS_TOP_N]
        rated = [r["rating"] for r in g if r.get("rating") is not None]
        rows.append({
            "team_id": tid, "commits": len(g),
            "five_stars": sum(stars(r) == 5 for r in g), "four_stars": sum(stars(r) == 4 for r in g),
            "avg_composite": round(sum(rated) / len(rated), 4) if rated else None,
            "top_avg": round(sum(best) / len(best), 4) if len(best) >= CLASS_TOP_N else None,
            "players": [{"name": r.get("name"), "position": r.get("position"), "stars": stars(r), "national_rank": r.get("ranking"),
                         "composite": r.get("rating"), "state": r.get("stateProvince")} for r in g[:30]],
        })
    ranked = sorted([x for x in rows if x["top_avg"] is not None], key=lambda x: -x["top_avg"])
    for i, x in enumerate(ranked):
        x["class_rank"] = i + 1
    for x in rows:
        x.setdefault("class_rank", None)
    rows.sort(key=lambda x: (x["class_rank"] is None, x["class_rank"] or 0, -x["commits"]))
    committed = sum(1 for r in recruits if r.get("committedTo"))
    return {"recruits": len(recruits), "committed": committed, "committed_fbs": sum(len(g) for g in by_team.values()),
            "top_n": CLASS_TOP_N, "prospects": prospects, "teams": rows}


# v4.50: a portal row's earlier seasons, read from the app's slim season files (utils.store.write_app_players_slim): one
# [season, rating, team_abbr, games, basis] per season before ROSTER_SEASON that has a row for him, oldest first. rating is the
# season's published overall (null for a withheld lineman), basis its rating_basis, so a recruiting-only year says so.
CAREER_FIELDS = ("season", "overall_rating", "team_abbr", "games_played", "rating_basis")
# No one in the 2026 portal played before 2020: five seasons of eligibility plus the 2020 COVID year is seven seasons ending in 2026.
# An earlier row under the same player id is another person (measured: 1 of 1,119 careers, an FAU id with 2016-2019 and 2024-2025).
CAREER_FIRST_SEASON = ROSTER_SEASON - 6


def careers(player_ids: set, app_data: Path = APP_DATA) -> dict:
    """{player_id: [[season, rating, team_abbr, games, basis], ...]} over the slim season files from CAREER_FIRST_SEASON to the one
    before ROSTER_SEASON."""
    out: dict = {}
    for path in sorted(Path(app_data).glob("players_slim_[0-9]*.json")):
        season = int(path.stem.rsplit("_", 1)[1])
        if season >= ROSTER_SEASON or season < CAREER_FIRST_SEASON:
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        at = {f: i for i, f in enumerate(doc["fields"])}
        for row in doc["rows"]:
            pid = row[at["id"]]
            if pid in player_ids:
                out.setdefault(pid, []).append([None if row[at[f]] == "~" else row[at[f]] for f in CAREER_FIELDS])
    for rows in out.values():
        rows.sort(key=lambda r: r[0])
    return out


def projections(cycle: int = CYCLE, app_data: Path = APP_DATA) -> dict:
    """{player_id: [predicted, low, high, from_rating, label, confidence]} from trajectory.json, only when it predicts `cycle`.

    v4.54: the Portal and the Board show each entrant's projection for the coming season. trajectory.json is 2.8 MB, so the few
    fields a row needs travel in this file instead. A trajectory for another season (before script 15 runs from the finished
    season) gives none: a projection for the wrong season must not look like one for this one.
    """
    path = Path(app_data) / "trajectory.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if (doc.get("_meta") or {}).get("predicts_season") != cycle:
        return {}
    r1 = lambda v: None if v is None else round(float(v), 1)  # noqa: E731
    return {x["player_id"]: [r1(x["predicted_ovr"]), r1(x.get("proj_low")), r1(x.get("proj_high")), r1(x.get("current_ovr")),
                             x.get("trajectory_label"), x.get("confidence")]
            for x in doc.get("predictions", []) if x.get("predicted_ovr") is not None}


def write_team_projections(rosters: dict, proj: dict, app_data: Path = APP_DATA) -> int:
    """v4.56: projections_{CYCLE}/{team_id}.json, {player_id: [predicted, low, high, from_rating, label, confidence]} for each
    player on the team's ROSTER_SEASON roster that script 15 projects. The 2027 depth chart orders returners by it; one team's file
    is a few KB where trajectory.json is 2.8 MB. A cycle with no projection writes nothing and removes nothing."""
    if not proj:
        return 0
    out_dir = Path(app_data) / f"projections_{CYCLE}"
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for team_id, roster in rosters.items():
        rows = {str(p["player_id"]): proj[p["player_id"]] for p in roster if p.get("player_id") in proj}
        (out_dir / f"{team_id}.json").write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
        n += len(rows)
    return n


def build_pool(entries: list[dict], rosters: dict, team_id_of: dict) -> tuple[list[dict], dict]:
    """Every portal entry, linked to its 2026 roster row where it can be, and the linking counts."""
    pool, how = [], Counter()
    for e in entries:
        name = f"{e.get('firstName') or ''} {e.get('lastName') or ''}".strip()
        from_id, to_id = team_id_of.get(e.get("origin") or ""), team_id_of.get(e.get("destination") or "")
        row, kind = link_entry(name, rosters.get(str(from_id), [])) if from_id is not None else (None, "fcs")
        how[kind] += 1
        rating, basis = rating_2026(row) if row else (None, None)
        pool.append({
            "name": name, "position": e.get("position"), "from_team_id": from_id, "from_school": e.get("origin"),
            "to_team_id": to_id, "to_school": e.get("destination"),
            "portal_date": (e.get("transferDate") or "")[:10] or None, "eligibility": e.get("eligibility"),
            "stars": e.get("stars"), "player_id": row["player_id"] if row else None,
            **({"also_ids": also_ids(row, name, rosters.get(str(from_id), []))} if kind == "duplicate" else {}),
            "position_group": row.get("position_group") if row else None, "class_year": row.get("class_year") if row else None,
            "rating_2026": rating, "rating_basis": basis, "games_2026": row.get("live_games") if row else None,
        })
    history = careers({p["player_id"] for p in pool if p["player_id"] is not None})
    proj = projections()
    for p in pool:
        if p["player_id"] is not None:
            p["career"] = history.get(p["player_id"], [])
            if p["player_id"] in proj:
                p["proj"] = proj[p["player_id"]]
    pool.sort(key=lambda p: (p["portal_date"] or "9999"), reverse=True)
    return pool, dict(how)


def build_teams(pool: list[dict], rosters: dict, klass: dict, team_ids: list[int]) -> dict:
    """Per FBS school: its 2026 roster size, who has left for the portal, who has committed in, and its 2027 class line."""
    cls = {c["team_id"]: c for c in klass["teams"]}
    out = {}
    for tid in team_ids:
        roster = rosters.get(str(tid), [])
        rated = [p for p in roster if rating_2026(p)[0] is not None]
        left = [p for p in pool if p["from_team_id"] == tid]
        came = [p for p in pool if p["to_team_id"] == tid]
        lr = [p["rating_2026"] for p in left if p["rating_2026"] is not None]
        c = cls.get(tid)
        out[str(tid)] = {
            "roster_2026": len(roster), "rated_2026": len(rated),
            "out": len(left), "out_rated": len(lr), "out_rated_mean": round(sum(lr) / len(lr), 1) if lr else None,
            "in": len(came),
            "class_commits": c["commits"] if c else 0, "class_rank": c["class_rank"] if c else None,
        }
    return out


def freeze_snapshot(rows: list[dict], day: str, snap_dir: Path = SNAP_DIR) -> bool:
    """Writes the day's raw API rows once. True when written, False when the day was already frozen (never rewritten)."""
    path = snap_dir / f"{day}.json"
    if path.exists():
        return False
    snap_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
    return True


def main():
    """Fetches the 2027 portal and class, freezes today's portal rows, links them to 2026 rosters, writes offseason_2027.json."""
    now = datetime.now(timezone.utc)
    offline = "--offline" in sys.argv
    if offline:
        snap = sorted(SNAP_DIR.glob("*.json"))[-1]
        doc = json.loads(snap.read_text(encoding="utf-8"))
        entries = doc.get("rows", doc) if isinstance(doc, dict) else doc
        prev = json.loads((APP_DATA / f"offseason_{CYCLE}.json").read_text(encoding="utf-8"))
        print(f"  offline: portal {CYCLE} from {snap.name}, {len(entries):,} entries; class kept from the current file")
    else:
        load_dotenv()
        # v4.51: the portal and the class change daily, and the API cache has no expiry, so this cycle's requests always skip it.
        # Without this a second day's run returned the first day's rows and froze them under the new date (2026-12-30).
        years = {y for y in os.getenv("CFB_REFRESH_YEARS", "").replace(" ", "").split(",") if y}
        os.environ["CFB_REFRESH_YEARS"] = ",".join(sorted(years | {str(CYCLE)}))
        from utils.api_client import load_api_key, fetch_transfer_portal, fetch_recruiting
        key = load_api_key()
        entries = fetch_transfer_portal(key, CYCLE)
        recruits = fetch_recruiting(key, CYCLE)
        # v4.59: the day is the local calendar day, not UTC. An evening run in US Eastern time is already tomorrow in UTC, so it froze
        # "tomorrow" and the next daytime run found that day taken and kept nothing (2026-12-30, a 20:03 run wrote 2026-12-31.json).
        froze = freeze_snapshot(entries, now.astimezone().strftime("%Y-%m-%d"))
        print(f"  portal {CYCLE}: {len(entries):,} entries ({'frozen' if froze else 'day already frozen'}); class: {len(recruits):,} recruits")

    teams = json.loads((APP_DATA / "teams.json").read_text(encoding="utf-8"))
    team_id_of = {t["school"]: t["id"] for t in teams}
    # v4.44: the app's rosters are one file per team (rosters/{season}/{team_id}.json); read_app_rosters assembles a season.
    rosters_by_season = {y: r for y in {s for pair in RETURN_SEASONS for s in pair}
                         if (r := read_app_rosters(y, APP_DATA)) is not None}
    rosters = rosters_by_season[ROSTER_SEASON]

    pool, how = build_pool(entries, rosters, team_id_of)
    n_proj = write_team_projections(rosters, projections())
    print(f"  projections_{CYCLE}/: {n_proj:,} roster players projected, {len(rosters)} teams")
    klass = prev["class"] if offline else build_class(recruits, team_id_of)
    by_team = build_teams(pool, rosters, klass, [t["id"] for t in teams])
    months = Counter((p["portal_date"] or "")[:7] or "undated" for p in pool)
    fbs = [p for p in pool if p["from_team_id"] is not None]
    out = {
        "cycle": CYCLE, "roster_season": ROSTER_SEASON, "generated_at": now.isoformat(timespec="seconds"),
        "source": "CFBD /player/portal and /recruiting/players",
        "portal": {
            "entries": len(pool), "from_fbs": len(fbs), "linked": sum(p["player_id"] is not None for p in fbs),
            "rated_2026": sum(p["rating_2026"] is not None for p in fbs), "committed": sum(p["to_school"] is not None for p in pool),
            "projected": sum("proj" in p for p in pool),
            "committed_to_fbs": sum(p["to_team_id"] is not None for p in pool), "link_kinds": how,
            "by_month": dict(sorted(months.items())), "latest_entry": max((p["portal_date"] for p in pool if p["portal_date"]), default=None),
        },
        "return_rates": return_rates(rosters_by_season),
        "pool": pool, "class": klass, "teams": by_team,
    }
    write_json(APP_DATA / f"offseason_{CYCLE}.json", out)
    # v4.47: the landing page shows two counts and the followed team's line; it read the whole 1.2 MB file for them.
    head = {"cycle": CYCLE, "generated_at": out["generated_at"], "portal": out["portal"],
            "class": {"committed_fbs": klass["committed_fbs"]}, "teams": by_team}
    write_json(APP_DATA / f"offseason_{CYCLE}_head.json", head)
    pt = out["portal"]
    print(f"  from FBS {pt['from_fbs']:,}: linked {pt['linked']:,} ({pt['linked'] / max(pt['from_fbs'], 1):.1%}), "
          f"rated in 2026 {pt['rated_2026']:,}; committed {pt['committed']:,}; links {how}")
    print(f"  class: {klass['committed_fbs']:,} committed to FBS schools, {sum(1 for t in klass['teams'] if t['class_rank'])} ranked")


if __name__ == "__main__":
    main()
