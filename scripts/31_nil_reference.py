"""Pay reference ranges for football, by position group and level, from the College Sports Commission's public reports.

Reads the newest data/raw/nil/csc_football_{date}.json (the two CSC report tables, read in a browser on that date: the pages
draw them with JavaScript and publish no file) and writes cfb-analytics-app/data/nil_reference.json.

What this is: a reference. CSC publishes percentiles over anonymised cohorts — every A4 quarterback, every non-A4 FBS
defensive back — for institutional revenue-share payments (CAPS) and for cleared third-party NIL deals (NIL Go). No athlete,
school or deal is identified, so nothing here can be checked against a player, and nothing here is a player's price. The
Board shows the range for the position at the level a player is most likely to land, labelled as the cohort it is.

What this is not: an estimate of what a player is seeking. That would need per-player outcomes to test against, and none
exist in any source we hold. NIL never enters a rating (root CLAUDE.md, standing decision).

Position mapping, ours -> CSC: QB Quarterback, RB Running Back, WR Wide Receiver, TE Tight End, OL Offensive Lineman,
DL and EDGE Defensive Lineman, LB Linebacker, CB S DB Defensive Back, K Kicker, P Punter. CSC's position is what the school
reported; an EDGE some schools list as a linebacker is in CSC's linebacker cohort, which we cannot see.

Usage:
    python scripts/31_nil_reference.py
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.store import APP_DATA_DIR, RAW_DIR

OURS = {"QB": "Quarterback", "RB": "Running Back", "WR": "Wide Receiver", "TE": "Tight End", "OL": "Offensive Lineman",
        "DL": "Defensive Lineman", "EDGE": "Defensive Lineman", "LB": "Linebacker", "CB": "Defensive Back",
        "S": "Defensive Back", "DB": "Defensive Back", "K": "Kicker", "P": "Punter"}
LEVEL = {"A4": "A4", "Non-A4 (FBS)": "G5", "Non-A4 (FCS)": "FCS", "FBS: A4": "A4", "FBS: Non-A4": "G5", "FCS: Non-A4": "FCS"}
PCTS = ["p90", "p75", "p50", "p25", "p10"]


def money(cell: str):
    """'$1,253,000' -> 1253000; '-' (CSC withholds a percentile for a small cohort) -> None."""
    cell = cell.strip()
    return None if cell in ("-", "") else int(cell.replace("$", "").replace(",", ""))


def count(label: str):
    """'(n=1,463)' -> 1463; '(n=<10)' -> None."""
    m = re.search(r"n=([<\d,]+)", label)
    return None if not m or m.group(1).startswith("<") else int(m.group(1).replace(",", ""))


def parse_revenue_share(table: str) -> dict:
    """{level: {"with_zero": {...}, "without_zero": {...}}} from a CAPS table. A level's second row has no level cell."""
    out, level = {}, None
    for line in table.split("\n")[1:]:
        cells = line.split("\t")
        if not cells[0].startswith(("With", "Without")):
            level, cells = LEVEL[cells[0]], cells[1:]
        kind = "without_zero" if cells[0].startswith("Without") else "with_zero"
        out.setdefault(level, {})[kind] = {"n": count(cells[0]), **dict(zip(PCTS, map(money, cells[1:6])))}
    return out


def parse_nil_go(table: str) -> dict:
    """{level: {...}} from a NIL Go table (one row per level; every athlete in it has at least one cleared deal)."""
    out = {}
    for line in table.split("\n")[1:]:
        cells = line.split("\t")
        name, n = cells[0].split(" (")[0], count(cells[0])
        out[LEVEL[name]] = {"n": n, **dict(zip(PCTS, map(money, cells[1:6])))}
    return out


def main():
    """Parse the newest snapshot; write the app file; print the A4 / G5 medians as a check."""
    snaps = sorted((RAW_DIR / "nil").glob("csc_football_*.json"))
    if not snaps:
        sys.exit("no data/raw/nil/csc_football_*.json snapshot")
    raw = json.loads(snaps[-1].read_text(encoding="utf-8"))
    rev = {pos: parse_revenue_share(t) for pos, t in raw["revenue_share"]["tables"].items()}
    nil = {pos: parse_nil_go(t) for pos, t in raw["nil_go"]["tables"].items()}
    doc = {
        "_meta": {
            "source": "College Sports Commission, School Revenue Share Compensation Report and NIL Go Payments Compensation Report",
            "urls": [raw["revenue_share"]["url"], raw["nil_go"]["url"]],
            "retrieved": raw["retrieved"],
            "windows": {"revenue_share": raw["revenue_share"]["window"], "nil_go": raw["nil_go"]["window"]},
            "levels": {"A4": "ACC, Big Ten, Big 12, SEC (CSC's 'A4')", "G5": "other FBS", "FCS": "FCS"},
            "position_map": OURS,
            "note": "Anonymised cohort percentiles. Not a player's price and not an estimate of one. "
                    "with_zero counts every rostered player; without_zero only those paid.",
        },
        "revenue_share": rev,
        "nil_go": nil,
    }
    path = APP_DATA_DIR / "nil_reference.json"
    path.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {path} ({path.stat().st_size:,} bytes) from {snaps[-1].name}")
    for pos in ("Quarterback", "Defensive Lineman", "Defensive Back"):
        a, g = rev[pos]["A4"]["without_zero"], rev[pos]["G5"]["without_zero"]
        print(f"  {pos:18} revenue share, paid players: A4 median ${a['p50']:,} (n={a['n']}), G5 ${g['p50']:,} (n={g['n']})")


if __name__ == "__main__":
    main()
