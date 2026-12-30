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


def test_independents_are_solved_but_never_a_conference():
    """v4.57 (owner: "Independents aren't a conference"): members_of drops them, so they are never ranked or averaged."""
    conf = {1: "SEC", 2: "SEC", 3: "FBS Independents", 4: "FBS Independents"}
    m = c27.members_of(conf.get, [1, 2, 3, 4])
    assert m == {"SEC": [1, 2]}


def test_members_are_only_that_seasons_fbs_teams():
    """v4.57: a team that moved up later does not carry its FCS league into the years before it."""
    conf = {1: "SEC", 2: "SEC", 5: "Big South", 6: "Big South"}
    assert c27.members_of(conf.get, [1, 2, 5, 6], fbs={1, 2}) == {"SEC": [1, 2]}
    assert c27.members_of(conf.get, [1, 2, 5, 6], fbs=None)["Big South"] == [5, 6]


def test_history_holds_each_season_and_continues_a_renamed_league(tmp_path):
    """v4.57: conference_history.json from the season files; Pac-10 continues the Pac-12 row with its own name per cell."""
    def season_file(season, rows):
        doc = {"season": season, "current": {"conferences": [
            {"conference": c, "rank": i + 1, "strength": s, "p10": s - 2, "p90": s + 2, "rating": 70.0, "teams": 10} for i, (c, s) in enumerate(rows)]}}
        (tmp_path / f"conference_strength_{season}.json").write_text(json.dumps(doc), encoding="utf-8")
    season_file(2010, [("SEC", 12.0), ("Pac-10", 9.0)])
    season_file(2011, [("Pac-12", 10.0), ("SEC", 8.0)])
    h = c27.write_history(tmp_path)
    assert h["seasons"] == [2010, 2011]
    F = {f: i for i, f in enumerate(h["fields"])}
    pac = h["conferences"]["Pac-12"]
    assert [r[F["season"]] for r in pac] == [2010, 2011] and [r[F["name"]] for r in pac] == ["Pac-10", "Pac-12"]
    assert [r[F["rank"]] for r in h["conferences"]["SEC"]] == [1, 2]
    assert "Pac-10" not in h["conferences"]


def test_every_season_file_on_disk_has_no_independents_and_the_history_matches_it():
    files = sorted(APP_DATA.glob("conference_strength_*.json"))
    if not files:
        pytest.skip("no conference files built")
    h = json.loads((APP_DATA / "conference_history.json").read_text(encoding="utf-8"))
    assert h["seasons"] == sorted(int(f.stem.rsplit("_", 1)[1]) for f in files)
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        assert all(r["conference"] not in c27.INDEPENDENTS for r in doc["current"]["conferences"]), f.name
