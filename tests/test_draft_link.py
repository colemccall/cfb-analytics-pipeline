"""v4.59: the NFL draft's link to a player (scripts/29_export_extras.py build_draft): the source's athlete id first, then the
player's name on his school's roster in either of the two seasons before the draft, when exactly one player matches and he holds
no pick of his own."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("x29_draft", ROOT / "scripts" / "29_export_extras.py")
x29 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(x29)

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"


def pick(name, year, team_id, athlete_id=None, overall=1):
    return {"name": name, "year": year, "team_id": team_id, "collegeAthleteId": athlete_id, "overall": overall, "round": 1,
            "pick": overall, "nflTeam": "X", "position": "QB"}


def names(rows):
    return x29.roster_names({s: {str(t): [{"player_id": pid, "name": n} for pid, n in people] for t, people in teams.items()}
                             for s, teams in rows.items()})


def test_the_athlete_id_wins_and_the_name_is_only_a_fallback():
    n = names({2024: {7: [(11, "B.J. Raji Jr."), (12, "Someone Else")]}})
    d = x29.build_draft([pick("BJ Raji", 2025, 7)], {}, n)
    assert d["players"] == {"11": [2025, 1, 1, 1, "X", "QB"]} and d["linked"] == 1 and d["linked_by_name"] == 1
    d = x29.build_draft([pick("BJ Raji", 2025, 7, athlete_id=500)], {"500": 99}, n)
    assert set(d["players"]) == {"99"} and d["linked_by_name"] == 0


def test_no_link_when_two_players_match_or_the_match_already_holds_a_pick():
    two = names({2024: {7: [(11, "Chris Smith")]}, 2023: {7: [(12, "Chris Smith")]}})
    assert x29.build_draft([pick("Chris Smith", 2025, 7)], {}, two)["linked"] == 0
    one = names({2024: {7: [(11, "Chris Smith")]}})
    d = x29.build_draft([pick("Chris Smith", 2025, 7, athlete_id=5, overall=3), pick("Chris Smith", 2025, 7, overall=9)], {"5": 11}, one)
    assert d["linked"] == 1 and d["linked_by_name"] == 0, "a player already linked by id must not take a second pick by name"


def test_only_the_two_seasons_before_the_draft_and_his_own_school():
    n = names({2021: {7: [(11, "Ann Lee")]}, 2024: {8: [(12, "Ann Lee")]}})
    assert x29.build_draft([pick("Ann Lee", 2025, 7)], {}, n)["linked"] == 0


def test_the_export_counts_what_it_linked_by_name():
    d = json.loads((APP_DATA / "draft.json").read_text(encoding="utf-8"))
    assert d["linked"] == len(d["players"]) and 0 < d["linked_by_name"] < 0.05 * d["picks"]
