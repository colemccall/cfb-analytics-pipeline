"""The 2026 preseason scorecard: how the preseason projection did against the season as played.

Every 2026 player who had a preseason projection and now has a rating to date is scored. The projection is set against three
things:

  * the rating to date (live_rating), the number the site shows for 2026 now;
  * naive carry-forward, the player's 2025 rating, as the dumb baseline (root CLAUDE.md §1.3);
  * a placebo: the same projections shuffled among players of the same position group and projection source. If the projection
    knows something about the player, the shuffle must score worse.

It reads the app's own export (players_{season}.json), not the pipeline's intermediate tables, because the claim is about the
numbers the site published (§1.6: measure the quantity you publish).

What it cannot say:

  * The season is not over. The rating to date is a part-season rating, scaled by the in-season curve, and it includes bowls played
    so far. It is the target the site shows, not a final one.
  * Only players with a rating to date are scored. A projected player who never played, or played too little to be rated, leaves
    no target, so the sample leans toward players who got on the field.

Output: cfb-analytics-app/data/projection_scorecard.json

Usage:
    python scripts/23_projection_scorecard.py [--season 2026]
"""

from __future__ import annotations

import argparse
import datetime
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.json_utils import write_json

APP_DATA = Path(__file__).parent.parent.parent / "cfb-analytics-app" / "data"
OUTPUT_PATH = APP_DATA / "projection_scorecard.json"
PLACEBO_DRAWS = 200
SEED = 20261222


def _mean(xs: list[float]) -> float | None:
    """Mean of a list, None when empty."""
    return sum(xs) / len(xs) if xs else None


def _r(v: float | None, n: int = 2) -> float | None:
    """Rounds, keeping None as None."""
    return None if v is None else round(v, n)


def scored_rows(players: list[dict]) -> list[dict]:
    """The players the scorecard can score: a preseason projection and a rating to date."""
    out = []
    for p in players:
        proj, live = p.get("overall_rating"), p.get("live_rating")
        if proj is None or live is None or p.get("live_status") != "rated" or p.get("provenance") != "projected":
            continue
        out.append({
            "player_id": p.get("id"), "name": p.get("name"), "team": p.get("team"), "team_id": p.get("team_id"),
            "group": p.get("position_group"), "source": p.get("projection_source") or "unknown",
            "proj": proj, "live": live, "prev": p.get("rating_prev"),
            "low": p.get("projection_low"), "high": p.get("projection_high"), "games": p.get("live_games") or 0,
        })
    return out


def summarize(rows: list[dict]) -> dict:
    """Error, bias, the carry-forward baseline (on the rows that have a 2025 rating) and interval coverage for one slice."""
    with_prev = [r for r in rows if r["prev"] is not None]
    with_band = [r for r in rows if r["low"] is not None and r["high"] is not None]
    proj_mae = _mean([abs(r["proj"] - r["live"]) for r in rows])
    proj_prev = _mean([abs(r["proj"] - r["live"]) for r in with_prev])
    naive = _mean([abs(r["prev"] - r["live"]) for r in with_prev])
    return {
        "n": len(rows),
        "proj_mae": _r(proj_mae),
        "bias": _r(_mean([r["proj"] - r["live"] for r in rows])),
        "n_prev": len(with_prev),
        "proj_mae_prev": _r(proj_prev),
        "naive_mae": _r(naive),
        "beats_naive": None if proj_prev is None or naive is None else proj_prev < naive,
        "coverage80": _r(100 * _mean([1.0 if r["low"] <= r["live"] <= r["high"] else 0.0 for r in with_band]), 1) if with_band else None,
    }


def placebo(rows: list[dict], draws: int = PLACEBO_DRAWS, seed: int = SEED) -> dict:
    """Shuffles projections among players of the same position group and source, and scores the shuffle. The shuffle keeps
    each slice's distribution of projections and breaks which player gets which (root CLAUDE.md §1.2: break the selection)."""
    rng = random.Random(seed)
    cells: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        cells[(r["group"], r["source"])].append(r)
    maes = []
    for _ in range(draws):
        err = 0.0
        for cell in cells.values():
            projs = [r["proj"] for r in cell]
            rng.shuffle(projs)
            err += sum(abs(p - r["live"]) for p, r in zip(projs, cell))
        maes.append(err / len(rows))
    maes.sort()
    return {"draws": draws, "mae_mean": _r(_mean(maes)), "mae_p05": _r(maes[int(0.05 * draws)]), "mae_p95": _r(maes[int(0.95 * draws) - 1])}


def build(players: list[dict], season: int) -> dict:
    """The whole scorecard: overall, by position group, by projection source, by games played, the placebo, and the 25 largest
    misses each way, named."""
    rows = scored_rows(players)
    by = lambda key: [{key: k, **summarize([r for r in rows if r[key] == k])} for k in sorted({r[key] for r in rows if r[key]})]
    games = [{"games": label, **summarize([r for r in rows if lo <= r["games"] <= hi])} for label, lo, hi in [("1-5", 1, 5), ("6-9", 6, 9), ("10+", 10, 99)]]
    miss = sorted(rows, key=lambda r: r["live"] - r["proj"])
    trim = lambda r: {k: r[k] for k in ("player_id", "name", "team", "team_id", "group", "source", "proj", "live", "prev", "low", "high", "games")}
    through = max((p.get("live_through_week") or 0 for p in players), default=0)
    return {
        "season": season,
        "generated": datetime.date.today().isoformat(),
        "through_week": through,
        "overall": summarize(rows),
        "placebo": placebo(rows),
        "by_group": by("group"),
        "by_source": by("source"),
        "by_games": games,
        "under": [trim(r) for r in miss[-25:][::-1]],      # earned far more than projected
        "over": [trim(r) for r in miss[:25]],             # earned far less than projected
    }


def main() -> None:
    """Reads players_{season}.json from the app and writes the scorecard beside it."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, default=2026)
    args = ap.parse_args()
    path = APP_DATA / f"players_{args.season}.json"
    players = json.loads(path.read_text(encoding="utf-8"))
    out = build(players, args.season)
    write_json(OUTPUT_PATH, out)
    o, pl = out["overall"], out["placebo"]
    print(f"scored {o['n']} players; projection MAE {o['proj_mae']} (bias {o['bias']:+}); on {o['n_prev']} with a {args.season - 1} rating "
          f"{o['proj_mae_prev']} vs carry-forward {o['naive_mae']}; placebo {pl['mae_mean']} [{pl['mae_p05']}, {pl['mae_p95']}]; 80% band covers {o['coverage80']}%")
    for g in out["by_group"]:
        print(f"  {g['group']:5s} n={g['n']:5d} proj {g['proj_mae_prev']} vs naive {g['naive_mae']}  beats={g['beats_naive']}  cov {g['coverage80']}%")


if __name__ == "__main__":
    main()
