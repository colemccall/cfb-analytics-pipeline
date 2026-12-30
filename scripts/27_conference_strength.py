"""Strength of conference, week by week: how good each conference is, what its members did against power and Group of Six teams,
and its bowl record, as it stood after every completed week and today.

The score
    strength = the mean, over the conference's FBS members, of off + dfn from utils/opponent_strength.solve on the season's games
               through the week: points per game better than an average FBS team. It is the same solve the results reading, the
               game grades and the game model use, so a conference is exactly as strong as its teams are measured to be. What ties
               one conference to another is the cross-conference games; with few of them, the score is uncertain, and the interval
               says how much (the games resampled with replacement and re-solved, BOOT draws, today only).
    rating  = the mean of the members' team ratings (the site's headline) at the same point, for comparison: the rating also
               reads rosters and stats, the strength only results.

Records, from scored games between members and teams outside the conference, both FBS where named:
    vs P4 (SEC, Big Ten, Big 12, ACC and Notre Dame: utils/results_rating.power_teams), vs G6 (every other FBS team), vs FCS,
    and the postseason (bowls and the playoff).

Backtest (finished seasons 2016-2025): does the end-of-regular-season strength gap between two conferences pick the winner of a bowl
between them, and does it add anything once the two teams' own strengths are known? Written beside the numbers either way.

Independents (v4.57, owner 2026-12-30: "Independents aren't a conference") play in the solve, so every game still counts, but are not
ranked, listed or averaged as a conference.

Output: cfb-analytics-app/data/conference_strength_{season}.json, and conference_history.json rebuilt from every season's file on disk
(each season's final order, for the year-by-year view). The backtest is written only into the latest season's file.

    python scripts/27_conference_strength.py [--season 2026]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils import opponent_strength as ostr  # noqa: E402
from utils.game_grades import conf_lookup  # noqa: E402
from utils.results_rating import power_teams  # noqa: E402
from utils.store import fill_shutouts  # noqa: E402

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
BOOT = 200
SEED = 20261227
BACKTEST = range(2016, 2026)
INDEPENDENTS = {"FBS Independents"}     # v4.57: not a conference: solved, never ranked


def _load(name: str) -> pd.DataFrame:
    """A raw table as a DataFrame."""
    return pd.DataFrame(json.loads((ROOT / "data" / "raw" / name).read_text(encoding="utf-8")))


def _script(name: str, alias: str):
    """A numbered pipeline script as a module."""
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def conference_strength(solved: dict, members: dict) -> dict:
    """{conference: {strength, off, dfn, teams}} as the mean of its members' solved off and dfn."""
    out = {}
    for c, ids in members.items():
        vals = [solved[t] for t in ids if t in solved]
        if not vals:
            continue
        off = float(np.mean([v["off"] for v in vals]))
        dfn = float(np.mean([v["dfn"] for v in vals]))
        out[c] = {"strength": off + dfn, "off": off, "dfn": dfn, "teams": len(vals)}
    return out


def records(games: list[dict], conf_of, power: set) -> dict:
    """{conference: {vs_p4: [w, l], vs_g6: [w, l], vs_fcs: [w, l], post: [w, l], cross_games: n}} from scored games between a
    member and a team outside its conference. A tie counts in neither column."""
    out = {}

    def row(c):
        return out.setdefault(c, {"vs_p4": [0, 0], "vs_g6": [0, 0], "vs_fcs": [0, 0], "post": [0, 0], "cross_games": 0})

    for g in games:
        hs, as_ = g.get("home_score"), g.get("away_score")
        if hs is None or as_ is None or hs != hs or as_ != as_ or hs == as_:
            continue
        h, a = g.get("home_team_id"), g.get("away_team_id")
        h = None if h is None or h != h else int(h)
        a = None if a is None or a != a else int(a)
        ch, ca = (conf_of(h) if h is not None else None), (conf_of(a) if a is not None else None)
        if ch == ca:
            continue
        for me, mc, opp, oc, won in ((h, ch, a, ca, hs > as_), (a, ca, h, ch, as_ > hs)):
            if me is None or mc is None:
                continue
            r = row(mc)
            col = "vs_fcs" if opp is None or oc is None else ("vs_p4" if opp in power else "vs_g6")
            r[col][0 if won else 1] += 1
            if col != "vs_fcs":
                r["cross_games"] += 1
            if g.get("season_type") == "postseason":
                r["post"][0 if won else 1] += 1
    return out


def cross_games(games: list[dict], conf_of, names: dict) -> list[list]:
    """Every scored game between members of two different conferences (or a member and an independent), oldest first, as
    [week, postseason (0/1), home, home conference, home score, away, away conference, away score, neutral (0/1)]. The page
    builds any head-to-head record from these, as of any week."""
    out = []
    for g in sorted(games, key=lambda g: (g.get("season_type") == "postseason", g.get("week") or 0, str(g.get("game_date") or ""))):
        hs, as_ = g.get("home_score"), g.get("away_score")
        h, a = g.get("home_team_id"), g.get("away_team_id")
        if hs is None or as_ is None or hs != hs or as_ != as_ or h is None or a is None or h != h or a != a:
            continue
        h, a = int(h), int(a)
        ch, ca = conf_of(h), conf_of(a)
        if not ch or not ca or ch == ca:
            continue
        out.append([int(g.get("week") or 0), 1 if g.get("season_type") == "postseason" else 0, names.get(h, str(h)), ch, int(hs),
                    names.get(a, str(a)), ca, int(as_), 1 if g.get("neutral_site") in (True, 1) else 0])
    return out


def bootstrap(games: list[dict], conf_of, team_ids, members: dict, draws: int = BOOT, seed: int = SEED) -> dict:
    """{conference: (p10, p90)} of strength over games resampled with replacement and re-solved."""
    rng = np.random.default_rng(seed)
    acc = {c: [] for c in members}
    n = len(games)
    for _ in range(draws):
        pick = [games[i] for i in rng.integers(0, n, n)]
        cs = conference_strength(ostr.solve(pick, conf_of, team_ids), members)
        for c, v in cs.items():
            acc[c].append(v["strength"])
    return {c: (float(np.percentile(v, 10)), float(np.percentile(v, 90))) for c, v in acc.items() if v}


def fbs_in(season: int) -> set | None:
    """v4.57: the team ids CFBD classes as FBS in `season` (team_records.json), or None when the season has no records. Without it a
    team that moved up later (Liberty, James Madison) carries its FCS league into the years before (Big South, CAA in 2015)."""
    path = ROOT / "data" / "raw" / "team_records.json"
    if not path.exists():
        return None
    ids = {int(r["team_id"]) for r in json.loads(path.read_text(encoding="utf-8"))
           if r.get("season") == season and r.get("classification") == "fbs" and r.get("team_id") is not None}
    return ids or None


def members_of(conf_of, team_ids, fbs: set | None = None) -> dict:
    """{conference: [team ids]} for the FBS teams the season's conference lookup places (only `fbs` ids when given)."""
    out = {}
    for t in team_ids:
        if fbs is not None and t not in fbs:
            continue
        c = conf_of(t)
        if c and c not in INDEPENDENTS:
            out.setdefault(c, []).append(t)
    return out


def backtest(games_all: pd.DataFrame, teams: pd.DataFrame, names: dict) -> dict:
    """End-of-regular-season conference strength against bowls between two conferences, 2016-2025."""
    t25 = _script("25_game_probability.py", "gp_for_27")
    rows = []
    team_ids = [int(t) for t in teams["id"]]
    for s in BACKTEST:
        conf_of = conf_lookup(ROOT / "data", s, teams)
        g = games_all[(games_all["season"] == s) & games_all["home_score"].notna() & games_all["away_score"].notna()]
        reg = g[g["season_type"] == "regular"].to_dict("records")
        solved = ostr.solve(reg, conf_of, team_ids)
        cs = conference_strength(solved, members_of(conf_of, team_ids))
        for r in g[g["season_type"] == "postseason"].itertuples():
            if pd.isna(r.home_team_id) or pd.isna(r.away_team_id) or r.home_score == r.away_score:
                continue
            h, a = int(r.home_team_id), int(r.away_team_id)
            ch, ca = conf_of(h), conf_of(a)
            if not ch or not ca or ch == ca or ch not in cs or ca not in cs:
                continue
            rows.append({"season": s, "conf_gap": cs[ch]["strength"] - cs[ca]["strength"],
                         "team_gap": (solved[h]["off"] + solved[h]["dfn"]) - (solved[a]["off"] + solved[a]["dfn"]),
                         "y": 1.0 if r.home_score > r.away_score else 0.0})
    df = pd.DataFrame(rows)
    out = {"games": int(len(df)), "seasons": [BACKTEST[0], BACKTEST[-1]]}
    if df.empty:
        return out
    # Leave one season out: fit on the others, score the held-out season.
    p_conf, p_team, p_both = (np.zeros(len(df)) for _ in range(3))
    for s in df["season"].unique():
        m = (df["season"] == s).values
        for cols, p in ((["conf_gap"], p_conf), (["team_gap"], p_team), (["team_gap", "conf_gap"], p_both)):
            b = t25.fit_logistic(df.loc[~m, cols].values, df.loc[~m, "y"].values, l2=1.0)
            p[m] = t25.sigmoid(df.loc[m, cols].values @ b)
    y = df["y"].values
    out.update({
        "coin": round(t25.brier(np.full(len(y), 0.5), y), 4),
        "conference_gap_alone": {"brier": round(t25.brier(p_conf, y), 4), "accuracy": round(t25.accuracy(p_conf, y), 4)},
        "team_gap_alone": {"brier": round(t25.brier(p_team, y), 4), "accuracy": round(t25.accuracy(p_team, y), 4)},
        "team_and_conference_gap": {"brier": round(t25.brier(p_both, y), 4), "accuracy": round(t25.accuracy(p_both, y), 4)},
        "stronger_conference_won": round(float(np.mean((df["conf_gap"] > 0) == (df["y"] == 1))), 4),
    })
    return out


HISTORY_FIELDS = ["season", "rank", "strength", "p10", "p90", "rating", "teams", "name"]
# A conference's row in the year-by-year view: a renamed league continues its predecessor's row; the season's own name is kept per cell.
LINEAGE = {"Pac-10": "Pac-12", "Big East": "American Athletic"}


def write_history(app_data: Path = APP_DATA) -> dict:
    """conference_history.json: every season's final order from the conference_strength_{season}.json files on disk.
    {seasons, fields, conferences: {row name: [[season, rank, strength, p10, p90, rating, teams, name that season], ...]}}."""
    seasons, rows = [], {}
    for f in sorted(Path(app_data).glob("conference_strength_*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        seasons.append(doc["season"])
        for r in doc["current"]["conferences"]:
            key = LINEAGE.get(r["conference"], r["conference"])
            rows.setdefault(key, []).append([doc["season"], r["rank"], r["strength"], r.get("p10"), r.get("p90"), r.get("rating"),
                                             r["teams"], r["conference"]])
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seasons": sorted(seasons),
           "fields": HISTORY_FIELDS, "lineage": LINEAGE,
           "conferences": {k: sorted(v) for k, v in rows.items()}}
    (Path(app_data) / "conference_history.json").write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return doc


def main() -> None:
    """Every completed week of the season and today: strength, rating, records; today's interval; the backtest."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--season", type=int, default=2026)
    ap.add_argument("--boot", type=int, default=BOOT)
    args = ap.parse_args()
    season = args.season

    games_all = fill_shutouts(_load("games.json"))
    teams = _load("teams.json")
    team_ids = [int(t) for t in teams["id"]]
    names = dict(zip(teams["id"].astype(int), teams["school"]))
    conf_of = conf_lookup(ROOT / "data", season, teams)
    fbs_ids = fbs_in(season)
    members = members_of(conf_of, team_ids, fbs_ids)
    print(f"  {sum(map(len, members.values()))} FBS members in {len(members)} conferences" + ("" if fbs_ids else " (no classification on file)"))
    power = power_teams(team_ids, conf_of, season, names)

    g = games_all[(games_all["season"] == season) & games_all["home_score"].notna() & games_all["away_score"].notna()]
    live17 = _script("17_live_season.py", "live17_for_27")
    fbs = set(team_ids)
    weeks = live17.complete_weeks(games_all, season, fbs)

    weekly_path = APP_DATA / f"weekly_teams_{season}.json"
    weekly = json.loads(weekly_path.read_text(encoding="utf-8")) if weekly_path.exists() else None
    live_path = APP_DATA / f"live_{season}.json"
    live = json.loads(live_path.read_text(encoding="utf-8")) if live_path.exists() else None

    def head_at(week):
        """{team_id: team rating} after `week` from the weekly replay, or today's from the live file (week None)."""
        if week is None:
            if live:
                return {t["team_id"]: t["overall_rating"] for t in live.get("teams", []) if t.get("overall_rating") is not None}
            tr = APP_DATA / "team_ratings" / f"{season}.json"      # v4.57: a finished season's headline rating
            rows = json.loads(tr.read_text(encoding="utf-8")) if tr.exists() else []
            return {r["team_id"]: r["overall_rating"] for r in rows if r.get("overall_rating") is not None}
        if not weekly:
            return {}
        out = {}
        for tid, doc in weekly["teams"].items():
            r = next((x for x in doc["weeks"] if x["week"] == week), None)
            if r and r.get("head") is not None:
                out[int(tid)] = r["head"]
        return out

    def snapshot(label, sub, week):
        solved = ostr.solve(sub, conf_of, team_ids)
        cs = conference_strength(solved, members)
        rec = records(sub, conf_of, power)
        heads = head_at(week)
        rows = []
        for c, v in cs.items():
            if v["teams"] < 2:          # a lone team listed under a non-FBS league (Idaho, Big Sky) is not a conference
                continue
            hs = [heads[t] for t in members[c] if t in heads]
            r = rec.get(c, {"vs_p4": [0, 0], "vs_g6": [0, 0], "vs_fcs": [0, 0], "post": [0, 0], "cross_games": 0})
            rows.append({"conference": c, "strength": round(v["strength"], 2), "off": round(v["off"], 2), "dfn": round(v["dfn"], 2),
                         "teams": v["teams"], "rating": round(float(np.mean(hs)), 1) if hs else None,
                         "power": c in {conf_of(t) for t in power if conf_of(t)} and all(t in power for t in members[c]),
                         **{k: r[k] for k in ("vs_p4", "vs_g6", "vs_fcs", "post", "cross_games")}})
        rows.sort(key=lambda r: -r["strength"])
        for i, r in enumerate(rows):
            r["rank"] = i + 1
        return {"label": label, "week": week, "games": len(sub), "conferences": rows}

    snaps = []
    for w in weeks:
        sub = g[(g["season_type"] == "regular") & (g["week"] <= w)].to_dict("records")
        snaps.append(snapshot(f"W{w}", sub, w))
        print(f"  week {w}: {len(sub)} games", flush=True)
    cur_games = g.to_dict("records")
    current = snapshot("CURRENT", cur_games, None)
    post_n = int((g["season_type"] == "postseason").sum())
    print(f"  current: {len(cur_games)} games ({post_n} postseason); bootstrap {args.boot} draws ...", flush=True)
    ci = bootstrap(cur_games, conf_of, team_ids, members, draws=args.boot)
    for r in current["conferences"]:
        lo, hi = ci.get(r["conference"], (None, None))
        r["p10"], r["p90"] = (round(lo, 2) if lo is not None else None), (round(hi, 2) if hi is not None else None)
    latest = int(games_all.loc[games_all["home_score"].notna(), "season"].max())
    bt = None
    if season == latest:               # v4.57: once, in the latest season's file; a past season's file does not test itself
        print("  backtest ...", flush=True)
        bt = backtest(games_all, teams, names)

    doc = {"season": season, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "through_week": weeks[-1] if weeks else None, "postseason_games": post_n, "boot": args.boot,
           "power_conferences": sorted({conf_of(t) for t in power if conf_of(t)}),
           "weeks": snaps, "current": current, "backtest": bt,
           "games_fields": ["week", "post", "home", "home_conf", "home_score", "away", "away_conf", "away_score", "neutral"],
           "games": cross_games(cur_games, conf_of, names)}
    out = APP_DATA / f"conference_strength_{season}.json"
    out.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    for r in current["conferences"]:
        print(f"  {r['rank']:>2} {r['conference']:<20} {r['strength']:+6.2f} [{r['p10']:+.1f}, {r['p90']:+.1f}]  rating {r['rating']}  "
              f"P4 {r['vs_p4'][0]}-{r['vs_p4'][1]}  G6 {r['vs_g6'][0]}-{r['vs_g6'][1]}  bowls {r['post'][0]}-{r['post'][1]}")
    print(f"  backtest: {bt}")
    print(f"wrote {out.name} ({out.stat().st_size / 1e3:.0f} KB)")
    hist = write_history()
    print(f"wrote conference_history.json ({len(hist['seasons'])} seasons)")


if __name__ == "__main__":
    main()
