"""One-time migration (v4.44, hub plan phase 4): split the app's whole-league files into the pieces a screen fetches.

Converts, in cfb-analytics-app/data:
  rosters_{season}.json   -> rosters/{season}/{team_id}.json   (then removes the whole file)
  team_ratings.json       -> team_ratings/{season}.json        (then removes the whole file)
  live_{season}.json      -> live_{season}.json without "players" + live_players_{season}.json

through the same writers scripts 12, 17 and refresh_earned now use (utils/store.py), so the result is what a fresh export
would write. Each piece set is read back and compared with the whole file before the whole file is removed; any mismatch
stops the run with the whole file still in place. Safe to re-run: a file already split is left alone.

Usage: python scripts/split_app_exports.py [--check]   (--check: report sizes, write nothing)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils.json_utils import write_json  # noqa: E402
from utils.store import (APP_DATA_DIR, read_app_live, read_app_rosters, read_app_team_ratings,  # noqa: E402
                         write_app_live, write_app_team_ratings)


def _mb(paths) -> float:
    return sum(p.stat().st_size for p in paths) / 1e6


def main():
    """Split each whole file that is still present, verify the pieces against it, then remove it (see the module docstring)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    data = APP_DATA_DIR
    before = _mb([p for p in data.rglob("*") if p.is_file()])

    for path in sorted(data.glob("rosters_*.json")):
        season = int(path.stem.split("_")[1])
        whole = json.loads(path.read_text(encoding="utf-8"))
        print(f"rosters {season}: {len(whole)} teams, {path.stat().st_size / 1e6:.2f} MB")
        if args.check:
            continue
        # The pieces are written first and the whole file removed only once they read back equal (write_app_rosters, the
        # writer script 12 uses, removes it at once).
        folder = data / "rosters" / str(season)
        folder.mkdir(parents=True, exist_ok=True)
        for k, v in whole.items():
            write_json(folder / f"{k}.json", v, silent=True)
        back = read_app_rosters(season, data)
        if back != whole:
            sys.exit(f"rosters {season}: the pieces differ from the whole file; {path.name} kept")
        path.unlink()

    tr = data / "team_ratings.json"
    if tr.exists():
        whole = json.loads(tr.read_text(encoding="utf-8"))
        print(f"team_ratings: {len(whole)} rows, {tr.stat().st_size / 1e6:.2f} MB")
        if not args.check:
            seasons = sorted({int(r["season"]) for r in whole})
            ordered = [r for s in seasons for r in whole if int(r["season"]) == s]
            write_app_team_ratings(whole, data)
            if read_app_team_ratings(data) != ordered:
                write_json(tr, whole, silent=True)          # put the whole file back
                sys.exit("team_ratings: the pieces differ from the whole file; team_ratings.json restored")

    for path in sorted(data.glob("live_2*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if "players" not in doc:
            continue
        print(f"{path.name}: {len(doc['players']):,} players, {path.stat().st_size / 1e6:.2f} MB")
        if not args.check:
            write_app_live(doc, data)
            if read_app_live(doc["season"], data, players=True) != doc:
                sys.exit(f"{path.name}: the split differs from the whole file")

    after = _mb([p for p in data.rglob("*") if p.is_file()])
    print(f"data/: {before:.1f} MB before, {after:.1f} MB after" + (" (check only)" if args.check else ""))


if __name__ == "__main__":
    main()
