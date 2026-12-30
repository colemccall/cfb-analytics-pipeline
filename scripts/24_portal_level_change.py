"""What a portal move does to a player's rating: G5 to power and back, and the second year at the new school.

A transfer's rating the season before the move (at the old school) is set against his rating the season after (at the new one).
That raw change mixes the move with ordinary year-over-year development, so each transfer is compared with matched players who
stayed: same season, same level (power or not) at the start, same position group, same rating band (5 points) the year before.
The transfer's residual is his change minus the stayers' mean change. A move type's effect is the mean residual of its transfers.

Placebo (root CLAUDE.md §1.2): the destination level is shuffled among transfers who started at the same level in the same year,
200 times. If the level of the new school matters, the gap between G5-to-power and G5-to-G5 must shrink under the shuffle.

Levels follow utils/results_rating.power_teams: SEC, Big Ten, Big 12, ACC and Notre Dame, plus the Pac-12 through 2023 and the Big
East through 2012. Conference per season comes from the app's team_history.json, which applies the realignment overrides.

What it cannot see: a transfer who never earns a rating again (did not play, or played too little) has no "after", so the sample is
players who got on the field. The count of those who left no rating is published beside each move type, because that is where the
survivorship sits.

Output: cfb-analytics-app/data/transfer_level_change.json, and (v4.46) cfb-analytics-app/data/portal_outcomes.json: every scored
transfer one by one (who beat the stayers like him and who fell short), plus every transfer who left no rating at the new school,
so the misses are listed beside the hits. The per-player residual is the same number the summaries average; nothing new is fitted.

Usage:
    python scripts/24_portal_level_change.py
"""

from __future__ import annotations

import datetime
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.json_utils import write_json
from utils.results_rating import power_teams
from utils.shrinkage import population_stats, shrink_mean
from utils.store import read_ratings, read_raw

APP_DATA = Path(__file__).parent.parent.parent / "cfb-analytics-app" / "data"
OUTPUT_PATH = APP_DATA / "transfer_level_change.json"
LAST_PLAYED = 2025
BAND = 5.0
PLACEBO_DRAWS = 200
SEED = 20261222
MIN_PROGRAM_MOVES = 12
MOVES = ["G5→P4", "P4→P4", "P4→G5", "G5→G5"]


def _mean(xs):
    """Mean of a list, None when empty."""
    return sum(xs) / len(xs) if xs else None


def _r(v, n=2):
    """Rounds, keeping None as None."""
    return None if v is None else round(v, n)


def load_inputs():
    """Earned ratings by (player, season) with team and position, the FBS level of every (team, season), team names, and the
    transfers."""
    ratings = read_ratings("edge")
    ratings = ratings[(ratings["season"] <= LAST_PLAYED) & ratings["overall_rating"].notna() & (ratings["provenance"] != "projected")]
    ps = read_raw("player_seasons")[["id", "player_id", "season", "team_id", "position_group"]]
    m = ratings.merge(ps, left_on="player_season_id", right_on="id", suffixes=("", "_ps"))
    m = m[m["season"] == m["season_ps"]] if "season_ps" in m.columns else m
    rated = {}
    for r in m.itertuples(index=False):
        rated[(int(r.player_id), int(r.season))] = (int(r.team_id), r.position_group, float(r.overall_rating))
    teams = read_raw("teams")
    names = dict(zip(teams["id"].astype(int), teams["school"]))
    history = json.loads((APP_DATA / "team_history.json").read_text(encoding="utf-8"))
    conf = {(int(t), int(row["season"])): row.get("conference") for t, rows in history.items() for row in rows}
    level = {}
    for season in range(2008, LAST_PLAYED + 2):
        ids = [t for (t, s) in conf if s == season]
        big = power_teams(ids, lambda t, s=season: conf.get((int(t), s)), season, names)
        for t in ids:
            level[(t, season)] = "P4" if t in big else "G5"
    transfers = read_raw("transfers")
    return rated, level, names, transfers


def band(v: float) -> int:
    """The 5-point rating band a prior rating falls in."""
    return int(v // BAND)


def stayer_table(rated: dict, level: dict, moved: set) -> dict:
    """Mean year-over-year change of players who stayed at one school, by (season, level, position group, prior band)."""
    cells = defaultdict(list)
    for (pid, season), (team, group, ovr) in rated.items():
        nxt = rated.get((pid, season + 1))
        if not nxt or nxt[0] != team or (pid, season + 1) in moved or (team, season) not in level:
            continue
        cells[(season + 1, level[(team, season)], group, band(ovr))].append(nxt[2] - ovr)
    return {k: (_mean(v), len(v)) for k, v in cells.items()}


def build() -> dict:
    """Every transfer with a rating on both sides, its residual against matched stayers, the summaries, the placebo, year two,
    and the destination programs."""
    rated, level, names, transfers = load_inputs()
    moved = {(int(t.player_id), int(t.transfer_year)) for t in transfers.itertuples(index=False) if t.player_id == t.player_id}
    stay = stayer_table(rated, level, moved)
    rows, no_after, lost = [], defaultdict(int), []
    seen = set()
    for t in transfers.itertuples(index=False):
        if t.player_id != t.player_id or t.from_team_id != t.from_team_id or t.to_team_id != t.to_team_id:
            continue
        pid, year, a, b = int(t.player_id), int(t.transfer_year), int(t.from_team_id), int(t.to_team_id)
        if year > LAST_PLAYED or (pid, year) in seen:
            continue
        before = rated.get((pid, year - 1))
        if not before or before[0] != a or (a, year - 1) not in level or (b, year) not in level:
            continue
        move = f"{level[(a, year - 1)]}→{level[(b, year)]}"
        after = rated.get((pid, year))
        if not after or after[0] != b:
            no_after[move] += 1
            lost.append({"player_id": pid, "year": year, "from": a, "to": b, "move": move, "group": before[1], "before": before[2]})
            continue
        seen.add((pid, year))
        exp = stay.get((year, level[(a, year - 1)], before[1], band(before[2])))
        if not exp or exp[1] < 5:
            continue
        y2 = rated.get((pid, year + 1))
        y2_exp = stay.get((year + 1, level[(b, year)], after[1], band(after[2])))
        rows.append({"player_id": pid, "year": year, "from": a, "to": b, "move": move, "origin": level[(a, year - 1)], "group": before[1],
                     "before": before[2], "after": after[2], "change": after[2] - before[2], "residual": (after[2] - before[2]) - exp[0],
                     "y2_change": (y2[2] - after[2]) if y2 and y2[0] == b else None,
                     "y2_residual": ((y2[2] - after[2]) - y2_exp[0]) if y2 and y2[0] == b and y2_exp and y2_exp[1] >= 5 else None})

    def summary(sel):
        y2 = [r["y2_residual"] for r in sel if r["y2_residual"] is not None]
        res = sorted(r["residual"] for r in sel)
        return {"n": len(sel), "before": _r(_mean([r["before"] for r in sel])), "after": _r(_mean([r["after"] for r in sel])),
                "change": _r(_mean([r["change"] for r in sel])), "residual": _r(_mean(res)),
                "n_y2": len(y2), "y2_residual": _r(_mean(y2))}

    by_move = [{"move": mv, **summary([r for r in rows if r["move"] == mv]), "no_after": no_after.get(mv, 0)} for mv in MOVES]
    gap = lambda rs: (_mean([r["residual"] for r in rs if r["move"] == "G5→P4"]) or 0) - (_mean([r["residual"] for r in rs if r["move"] == "G5→G5"]) or 0)
    observed_gap = gap(rows)
    rng = random.Random(SEED)
    cells = defaultdict(list)
    for r in rows:
        cells[(r["year"], r["origin"])].append(r)
    gaps = []
    for _ in range(PLACEBO_DRAWS):
        shuffled = []
        for cell in cells.values():
            dests = [r["move"].split("→")[1] for r in cell]
            rng.shuffle(dests)
            shuffled += [{**r, "move": f"{r['origin']}→{d}"} for r, d in zip(cell, dests)]
        gaps.append(gap(shuffled))
    gaps.sort()
    g5p4 = [r for r in rows if r["move"] == "G5→P4"]
    by_group = [{"group": g, **summary([r for r in g5p4 if r["group"] == g])} for g in sorted({r["group"] for r in g5p4})]
    by_year = [{"year": y, **summary([r for r in rows if r["year"] == y and r["move"] == "G5→P4"])} for y in sorted({r["year"] for r in rows})]
    # A program is scored against moves like its own: each transfer's residual minus the mean residual of his move type, so a school
    # that mostly takes players dropping a level is not credited for the level.
    move_mean = {m["move"]: m["residual"] or 0.0 for m in by_move}
    prog = defaultdict(list)
    for r in rows:
        prog[r["to"]].append(r["residual"] - move_mean[r["move"]])
    mu, sd = population_stats([v for vs in prog.values() for v in vs])
    pm, psd = population_stats([_mean(vs) for vs in prog.values() if len(vs) >= MIN_PROGRAM_MOVES])
    programs = []
    for team, vs in prog.items():
        if len(vs) < MIN_PROGRAM_MOVES:
            continue
        s = shrink_mean(_mean(vs), len(vs), pm, psd, sd)
        programs.append({"team_id": team, "team": names.get(team, str(team)), "n": len(vs), "raw": _r(_mean(vs)), "shrunk": _r(s["value"]), "low": _r(s["low"]), "high": _r(s["high"])})
    programs.sort(key=lambda p: -p["shrunk"])
    return {
        "generated": datetime.date.today().isoformat(),
        "seasons": [min(r["year"] for r in rows), max(r["year"] for r in rows)] if rows else None,
        "n": len(rows),
        "by_move": by_move,
        "gap_g5p4_vs_g5g5": _r(observed_gap),
        "placebo": {"draws": PLACEBO_DRAWS, "gap_mean": _r(_mean(gaps)), "gap_p05": _r(gaps[int(0.05 * PLACEBO_DRAWS)]), "gap_p95": _r(gaps[int(0.95 * PLACEBO_DRAWS) - 1])},
        "g5p4_by_group": by_group,
        "g5p4_by_year": by_year,
        "programs": programs,
        "min_program_moves": MIN_PROGRAM_MOVES,
        "_rows": rows,
        "_lost": lost,
        "_stay": stay,
        "_level": level,
    }


def outcomes(out: dict) -> dict:
    """portal_outcomes.json: by portal year, every scored transfer [player_id, name, group, from, to, move, before, after, expected,
    residual, y2_residual] and every one with no rating at the new school [player_id, name, group, from, to, move, before]. `expected`
    is his prior rating plus the mean change of matched stayers, so residual = after - expected."""
    names = {int(r.id): r.name for r in read_raw("players")[["id", "name"]].itertuples(index=False)}
    by_year: dict = defaultdict(lambda: {"scored": [], "lost": []})
    for r in out["_rows"]:
        by_year[r["year"]]["scored"].append([r["player_id"], names.get(r["player_id"]), r["group"], r["from"], r["to"], r["move"], _r(r["before"], 1),
                                             _r(r["after"], 1), _r(r["after"] - r["residual"], 1), _r(r["residual"], 1), _r(r["y2_residual"], 1)])
    for r in out["_lost"]:
        by_year[r["year"]]["lost"].append([r["player_id"], names.get(r["player_id"]), r["group"], r["from"], r["to"], r["move"], _r(r["before"], 1)])
    for cell in by_year.values():
        cell["scored"].sort(key=lambda x: -x[9])
        cell["lost"].sort(key=lambda x: -x[6])
    rows = out["_rows"]
    # The checks the page quotes (root CLAUDE.md §1.3 and §1.2): does "expected" beat carrying the old rating forward, and does a big
    # result carry into the next season at the new school, against the same pairing shuffled 500 times.
    pairs = [(r["residual"], r["y2_residual"]) for r in rows if r["y2_residual"] is not None]
    rng = random.Random(7)
    ys = [b for _, b in pairs]
    shuffled = []
    for _ in range(500):
        rng.shuffle(ys)
        shuffled.append(_corr([a for a, _ in pairs], ys))
    shuffled.sort()
    big = lambda sel: {"n": len(sel), "next": _r(_mean([r["y2_residual"] for r in sel]))}
    checks = {
        "mae_expected": _r(_mean([abs(r["residual"]) for r in rows])), "mae_carry_forward": _r(_mean([abs(r["change"]) for r in rows])),
        "y2_pairs": len(pairs), "y2_corr": _r(_corr([a for a, _ in pairs], [b for _, b in pairs]), 3),
        "y2_corr_placebo": [_r(shuffled[25], 3), _r(shuffled[474], 3)],
        "beat_12": big([r for r in rows if r["residual"] >= 12 and r["y2_residual"] is not None]),
        "short_12": big([r for r in rows if r["residual"] <= -12 and r["y2_residual"] is not None]),
    }
    return {"generated": out["generated"], "band": BAND, "years": {str(y): by_year[y] for y in sorted(by_year)},
            "residual_sd": _r(population_stats([r["residual"] for r in rows])[1]), "checks": checks}


def _corr(a: list, b: list) -> float | None:
    """Pearson correlation, or None with fewer than three pairs or no spread."""
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    sa = sum((x - ma) ** 2 for x in a) ** 0.5
    sb = sum((y - mb) ** 2 for y in b) ** 0.5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else None


def main() -> None:
    """Builds the export and prints the numbers the finding quotes."""
    out = build()
    oc = outcomes(out)
    for k in ("_rows", "_lost", "_stay", "_level"):
        out.pop(k)
    write_json(OUTPUT_PATH, out)
    write_json(APP_DATA / "portal_outcomes.json", oc)
    print(f"checks: {oc['checks']}")
    print(f"portal_outcomes.json: " + ", ".join(f"{y} {len(c['scored'])} scored + {len(c['lost'])} with no rating after" for y, c in oc["years"].items()))
    print(f"{out['n']} transfers scored, {out['seasons']}")
    for m in out["by_move"]:
        print(f"  {m['move']}: n={m['n']} before {m['before']} after {m['after']} change {m['change']} residual {m['residual']} | year 2 n={m['n_y2']} residual {m['y2_residual']} | no rating after {m['no_after']}")
    p = out["placebo"]
    print(f"gap G5→P4 minus G5→G5: {out['gap_g5p4_vs_g5g5']}; placebo {p['gap_mean']} [{p['gap_p05']}, {p['gap_p95']}]")
    print(f"programs with >= {MIN_PROGRAM_MOVES} moves: {len(out['programs'])}")


if __name__ == "__main__":
    main()
