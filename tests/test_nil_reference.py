"""The pay reference (script 31): parsing the College Sports Commission tables, and the shipped file's shape."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"

_spec = importlib.util.spec_from_file_location("nil31", ROOT / "scripts" / "31_nil_reference.py")
n31 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(n31)

REV = ("Conference\t$0 Amounts\t90th Percentile\t75th Percentile\t50th Percentile\t25th Percentile\t10th Percentile\n"
       "A4\tWith $0 (n=1,078)\t$500,000\t$277,000\t$110,000\t$28,000\t$0\n"
       "Without $0 (n=910)\t$519,000\t$311,500\t$155,500\t$59,000\t$25,000\n"
       "Non-A4 (FCS)\tWithout $0 (n=14)\t-\t-\t$7,000\t-\t-")
NIL = ("Group\t90th Percentile\t75th Percentile\t50th Percentile\t25th Percentile\t10th Percentile\n"
       "FBS: A4 (n=630)\t$250,010\t$104,247\t$30,000\t$2,313\t$1,500\n"
       "FCS: Non-A4 (n=<10)\t-\t-\t-\t-\t-")


def test_money_and_counts():
    assert n31.money("$1,253,000") == 1253000 and n31.money("-") is None
    assert n31.count("With $0 (n=1,463)") == 1463 and n31.count("FCS: Non-A4 (n=<10)") is None


def test_a_level_row_and_its_second_row_share_the_level():
    out = n31.parse_revenue_share(REV)
    assert out["A4"]["with_zero"]["p50"] == 110000 and out["A4"]["without_zero"]["n"] == 910
    assert out["A4"]["without_zero"]["p25"] == 59000


def test_a_withheld_percentile_is_none_not_zero():
    out = n31.parse_revenue_share(REV)
    assert out["FCS"]["without_zero"] == {"n": 14, "p90": None, "p75": None, "p50": 7000, "p25": None, "p10": None}


def test_nil_go_levels():
    out = n31.parse_nil_go(NIL)
    assert out["A4"]["p90"] == 250010 and out["FCS"]["n"] is None and out["FCS"]["p50"] is None


def test_every_position_we_rate_maps_to_a_shipped_cohort():
    doc = json.loads((APP_DATA / "nil_reference.json").read_text(encoding="utf-8"))
    for ours, theirs in doc["_meta"]["position_map"].items():
        for level in ("A4", "G5"):
            c = doc["revenue_share"][theirs][level]["without_zero"]
            assert c["p50"] is not None and c["p25"] <= c["p50"] <= c["p75"], (ours, level)
