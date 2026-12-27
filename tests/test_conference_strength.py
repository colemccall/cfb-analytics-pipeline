"""Strength of conference (script 27): the records, the strength average, the game list, and the export."""

import importlib.util
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"

_spec = importlib.util.spec_from_file_location("conf27", ROOT / "scripts" / "27_conference_strength.py")
c27 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c27)

CONF = {1: "A", 2: "A", 3: "B", 4: "B", 5: "C"}


def conf_of(t):
    return CONF.get(t)


def game(h, a, hs, as_, post=False, week=1):
    return {"home_team_id": h, "away_team_id": a, "home_score": hs, "away_score": as_, "week": week,
            "season_type": "postseason" if post else "regular", "neutral_site": post}


class TestRecords:
    def test_counts_only_cross_conference_games_by_opponent_tier(self):
        games = [game(1, 2, 30, 20),              # inside A: not counted
                 game(1, 3, 30, 20),              # A beats B (power)
                 game(5, 2, 10, 7),               # C beats A
                 game(1, None, 50, 0),            # A beats FCS
                 game(4, 5, 21, 24, post=True)]   # bowl: C beats B
        r = c27.records(games, conf_of, power={3, 4})
        assert r["A"]["vs_p4"] == [1, 0] and r["A"]["vs_g6"] == [0, 1] and r["A"]["vs_fcs"] == [1, 0]
        assert r["B"]["vs_g6"] == [0, 2] and r["B"]["post"] == [0, 1]
        assert r["C"]["post"] == [1, 0] and r["C"]["cross_games"] == 2
        assert "vs_p4" in r["A"] and r["A"]["cross_games"] == 2   # the FCS game is not a cross-conference FBS game

    def test_a_tie_and_an_unscored_game_count_in_no_column(self):
        r = c27.records([game(1, 3, 14, 14), game(1, 3, None, None)], conf_of, power=set())
        assert r == {}


class TestStrength:
    def test_strength_is_the_mean_of_members_off_plus_dfn(self):
        solved = {1: {"off": 4.0, "dfn": 2.0}, 2: {"off": -2.0, "dfn": 0.0}, 3: {"off": 1.0, "dfn": 1.0}}
        cs = c27.conference_strength(solved, {"A": [1, 2], "B": [3, 4]})
        assert cs["A"]["strength"] == pytest.approx(2.0) and cs["A"]["teams"] == 2
        assert cs["B"]["strength"] == pytest.approx(2.0) and cs["B"]["teams"] == 1   # a member with no games is left out, not zeroed

    def test_cross_games_keep_only_two_conference_games_regular_first(self):
        names = {1: "One", 3: "Three", 5: "Five"}
        rows = c27.cross_games([game(1, 3, 30, 20, post=True, week=1), game(1, 2, 9, 3), game(5, 1, 7, 6, week=3)], conf_of, names)
        assert [r[1] for r in rows] == [0, 1]
        assert rows[0][:8] == [3, 0, "Five", "C", 7, "One", "A", 6]


class TestExport:
    @pytest.fixture(scope="class")
    def doc(self):
        f = APP_DATA / "conference_strength_2026.json"
        if not f.exists():
            pytest.skip("conference_strength_2026.json not built")
        return json.loads(f.read_text(encoding="utf-8"))

    def test_every_week_and_today_rank_every_conference_once(self, doc):
        for snap in doc["weeks"] + [doc["current"]]:
            ranks = [r["rank"] for r in snap["conferences"]]
            assert ranks == list(range(1, len(ranks) + 1))
            strengths = [r["strength"] for r in snap["conferences"]]
            assert strengths == sorted(strengths, reverse=True)
            assert all(isinstance(v, (int, float)) and math.isfinite(v) for v in strengths)

    def test_today_carries_an_interval_around_its_strength(self, doc):
        for r in doc["current"]["conferences"]:
            assert r["p10"] <= r["strength"] + 1.5 and r["p90"] >= r["strength"] - 1.5, r["conference"]
            assert r["p10"] <= r["p90"]

    def test_week_snapshots_use_regular_season_games_only(self, doc):
        for snap in doc["weeks"]:
            assert all(r["post"] == [0, 0] for r in snap["conferences"])

    def test_the_game_list_matches_the_records(self, doc):
        # Every cross-conference FBS game today appears once in the list; each record counts two sides of one game.
        # A one-team league (Idaho) is left out of the table, so its side of a game is not counted there.
        listed = {r["conference"] for r in doc["current"]["conferences"]}
        cross = sum(r["cross_games"] for r in doc["current"]["conferences"])
        sides = sum((g[3] in listed) + (g[6] in listed) for g in doc["games"] if g[4] != g[7])
        assert cross == sides

    def test_backtest_is_written_with_its_baseline(self, doc):
        bt = doc["backtest"]
        assert bt["games"] > 100 and bt["coin"] == 0.25
        assert {"conference_gap_alone", "team_gap_alone", "team_and_conference_gap"} <= set(bt)
