"""Does the next-season projection (Engine D, scripts/15) work for players who change schools?

docs/PLAN_2027_PORTAL_MARKET.md §2c: a 2027 projection goes on the Board only if it passes both projection gates and a separate
transfer-only check against carry-forward. This measures that check on the last projection the site published (trajectory.json:
from one season, predicting the next) against the predicted season's ratings, split by players who moved and players who stayed.

    python scripts/validate_projection_movers.py                 # actuals from live_players_{season}.json (a season in progress)
    python scripts/validate_projection_movers.py --final         # actuals from players_slim_{season}.json (a finished season)
    python scripts/validate_projection_movers.py --store         # actuals from the finished ratings store, before export

A season in progress gives a provisional answer: its ratings are to date, and only players with MIN_GAMES or more are judged, so
the sample leans to players who earned the field. Re-run with --final once the season-close chain has rated the season.
"""
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

APP_DATA = Path(__file__).parent.parent.parent / "cfb-analytics-app" / "data"
MIN_GAMES = 6


def actuals(season: int, final) -> dict:
    """{player_id: (team_id, rating, games)} for the predicted season.

    final False: the live ratings to date. "store": the finished ratings in data/computed/ratings.json (engine edge), before
    they are exported, with team and games from the live file (the same games). True: the exported players_slim file.
    """
    if final == "store":
        from utils.store import read_ratings, read_raw
        live = json.loads((APP_DATA / f"live_players_{season}.json").read_text(encoding="utf-8"))
        side = {x["player_id"]: (x["team_id"], x.get("games_played") or 0) for x in live["players"]}
        ps = read_raw("player_seasons")
        ps = dict(zip(ps.loc[ps["season"] == season, "id"], ps.loc[ps["season"] == season, "player_id"]))
        r = read_ratings("edge")
        r = r[(r["season"] == season) & r["overall_rating"].notna()]
        out = {}
        for psid, ovr in zip(r["player_season_id"], r["overall_rating"]):
            pid = ps.get(psid)
            if pid in side:
                out[pid] = (side[pid][0], float(ovr), side[pid][1])
        return out
    if not final:
        doc = json.loads((APP_DATA / f"live_players_{season}.json").read_text(encoding="utf-8"))
        return {x["player_id"]: (x["team_id"], x["overall_rating"], x.get("games_played") or 0) for x in doc["players"]}
    doc = json.loads((APP_DATA / f"players_slim_{season}.json").read_text(encoding="utf-8"))
    at = {f: i for i, f in enumerate(doc["fields"])}
    out = {}
    for r in doc["rows"]:
        g = lambda f: None if r[at[f]] == "~" else r[at[f]]  # noqa: E731
        if g("provenance") != "projected":
            out[g("id")] = (g("team_id"), g("overall_rating"), g("games_played") or 0)
    return out


def measure(final: bool = False) -> dict:
    """Model and carry-forward MAE, 80% interval coverage and bias, for all, movers and stayers, and by family."""
    doc = json.loads((APP_DATA / "trajectory.json").read_text(encoding="utf-8"))
    season = doc["_meta"]["predicts_season"]
    act = actuals(season, final)
    cells = defaultdict(list)
    for x in doc["predictions"]:
        a = act.get(x["player_id"])
        if not a or a[1] is None or a[2] < MIN_GAMES or x.get("predicted_ovr") is None or x.get("current_ovr") is None:
            continue
        y, move = a[1], ("moved" if a[0] != x["team_id"] else "stayed")
        row = (abs(x["predicted_ovr"] - y), abs(x["current_ovr"] - y),
               x.get("proj_low") is not None and x["proj_low"] <= y <= x["proj_high"], x["predicted_ovr"] - y)
        for key in ("all", move, f"{x['family']} {move}"):
            cells[key].append(row)
    return {"predicts_season": season, "actuals": {"store": "final (store)", True: "final"}.get(final, "to date"), "min_games": MIN_GAMES,
            "cells": {k: {"n": len(v), "model_mae": round(st.mean(r[0] for r in v), 2), "naive_mae": round(st.mean(r[1] for r in v), 2),
                          "coverage_80": round(100 * st.mean(r[2] for r in v), 1), "bias": round(st.mean(r[3] for r in v), 2)}
                      for k, v in sorted(cells.items())}}


def main():
    """Prints the table; exit 1 when the movers' model MAE is not below carry-forward."""
    out = measure("store" if "--store" in sys.argv else "--final" in sys.argv)
    print(json.dumps(out, indent=1))
    moved = out["cells"].get("moved")
    if not moved or moved["model_mae"] >= moved["naive_mae"]:
        print("movers: the projection does not beat carry-forward")
        sys.exit(1)


if __name__ == "__main__":
    main()
