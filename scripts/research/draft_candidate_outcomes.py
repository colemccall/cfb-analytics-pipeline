"""What happened the next season to draft-eligible players rated above 85 (v4.58: the 2027 depth chart's candidate flag).

For each season S from FIRST through 2025, every rated player on an app roster (rosters/{S}/{team}.json, the finished season's
overall_rating) in his first to fourth year is grouped by draft eligibility (third year or later) and by rating above 85, and
classified by the next season: drafted in S+1 (draft.json players, linked picks only), on the same school's S+1 roster (stayed),
on another school's (transferred), or on none (gone: unlinked picks, quitting, FCS moves and the rest).

    python scripts/research/draft_candidate_outcomes.py [FIRST=2021]

2026-12-30, FIRST=2021: eligible 85+ n=1,178: drafted 28.3%, transferred 12.6%, stayed 46.7%, gone 12.5%;
eligible <=85 n=14,332: drafted 1.7%, transferred 18.2%, stayed 59.1%, gone 21.0%. FIRST=2016: eligible 85+ n=2,633, stayed 48.3%.
"""
import collections
import glob
import json
import os
import sys
from pathlib import Path

APP_DATA = Path(__file__).resolve().parents[2].parent / "cfb-analytics-app" / "data"


def roster(season: int) -> dict:
    """{player_id: (team_id, row)} for every app roster of the season."""
    out = {}
    for f in glob.glob(str(APP_DATA / "rosters" / str(season) / "*.json")):
        tid = int(os.path.basename(f)[:-5])
        for p in json.loads(Path(f).read_text(encoding="utf-8")):
            out[p["player_id"]] = (tid, p)
    return out


def main(first: int = 2021) -> dict:
    """Print and return {group: Counter(outcome)}."""
    draft = json.loads((APP_DATA / "draft.json").read_text(encoding="utf-8"))["players"]
    res = collections.defaultdict(collections.Counter)
    for s in range(first, 2026):
        a, b = roster(s), roster(s + 1)
        if not a or not b:
            continue
        for pid, (tid, p) in a.items():
            r, cy = p.get("overall_rating"), p.get("class_year")
            if r is None or cy is None or cy >= 5:
                continue
            grp = ("eligible" if cy >= 3 else "not eligible") + (" 85+" if r > 85 else " <=85")
            dr = draft.get(str(pid))
            k = "drafted" if dr and dr[0] == s + 1 else ("stayed" if b[pid][0] == tid else "transferred") if pid in b else "gone"
            res[grp][k] += 1
            res[grp]["n"] += 1
    for g, c in sorted(res.items()):
        n = c["n"]
        print(g.ljust(18), n, {k: f"{c[k] / n:.1%}" for k in ("drafted", "transferred", "stayed", "gone")})
    return res


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2021)
