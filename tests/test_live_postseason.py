"""How a season in progress reads its postseason, under utils.opponent_strength.LIVE_COUNTS_POSTSEASON.

On (the owner's rule from 2026-12-22, v4.34): bowls and playoff games count in the player and team ratings, as in a finished season.
Off (the v4.33.1 rule, kept tested so the switch stays honest): a live run reads the regular season and the postseason counts in the
earned order only.

Until 2026-12-22 the live run (script 17 → 06 and 10 with --in-progress) let bowl scores reach the player opponent solve, the
team schedule adjustment and the results reading, and read the stats half from /stats/season, which counts bowls. These pin the
regular-season-only reads; the live file itself is checked against the week replay in test_weekly_progression.py.
"""

import importlib.util
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent


def _load_script(name: str, alias: str):
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _games(with_bowl: bool) -> pd.DataFrame:
    rows = [
        {"id": 1, "season": 2026, "week": 14, "season_type": "regular", "home_team_id": 1, "away_team_id": 2, "home_score": 30.0, "away_score": 20.0},
        {"id": 2, "season": 2026, "week": 15, "season_type": "regular", "home_team_id": 3, "away_team_id": 4, "home_score": 24.0, "away_score": 21.0},
        {"id": 3, "season": 2026, "week": 16, "season_type": "regular", "home_team_id": 1, "away_team_id": 3, "home_score": None, "away_score": None},
    ]
    if with_bowl:
        rows.append({"id": 4, "season": 2026, "week": 1, "season_type": "postseason", "home_team_id": 2, "away_team_id": 4, "home_score": 45.0, "away_score": 3.0})
    return pd.DataFrame(rows)


def _raw(games):
    def read_raw(table):
        if table == "games":
            return games
        return pd.DataFrame(columns=["season", "team_id", "conference"])
    return read_raw


class TestTeamRatings:
    def test_no_scored_bowl_means_the_stats_half_reads_stats_season(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_a")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(False)))
        assert t10.regular_weeks_if_postseason_scored(2026) is None

    def test_a_scored_bowl_cuts_the_stats_half_at_the_last_scored_regular_week(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_b")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(True)))
        assert t10.regular_weeks_if_postseason_scored(2026) == 15     # week 16 is scheduled, not scored

    def test_a_live_run_solves_strengths_from_the_regular_season_only_when_the_switch_is_off(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_c")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(True)))
        monkeypatch.setattr(t10, "_IN_PROGRESS", True)
        monkeypatch.setattr(t10, "LIVE_COUNTS_POSTSEASON", False)
        _, games, _ = t10._season_solve_inputs(2026, [(1, "A", "X"), (2, "B", "X"), (3, "C", "Y"), (4, "D", "Y")])
        assert sorted(g["id"] for g in games) == [1, 2]

    def test_a_live_run_solves_strengths_with_its_bowls_when_the_switch_is_on(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_c2")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(True)))
        monkeypatch.setattr(t10, "_IN_PROGRESS", True)
        monkeypatch.setattr(t10, "LIVE_COUNTS_POSTSEASON", True)
        _, games, _ = t10._season_solve_inputs(2026, [(1, "A", "X"), (2, "B", "X"), (3, "C", "Y"), (4, "D", "Y")])
        assert sorted(g["id"] for g in games) == [1, 2, 4]

    def test_the_stats_half_adds_the_scored_postseason_weeks(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_e")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(True)))
        assert t10.scored_postseason_weeks(2026) == [1]
        from utils import box_scores
        asked = []
        box_scores.fetch_season_rows(None, 2026, 2, lambda k, path, params: asked.append((params["week"], params["seasonType"])) or [], [1])
        assert asked == [(1, "regular"), (2, "regular"), (1, "postseason")]

    def test_the_switch_is_on(self):
        import utils.opponent_strength as ostr
        assert ostr.LIVE_COUNTS_POSTSEASON is True                     # owner, 2026-12-22; turning it off is a decision, not a refactor

    def test_a_finished_season_still_solves_from_its_postseason(self, monkeypatch):
        t10 = _load_script("10_compute_team_ratings.py", "t10_live_d")
        monkeypatch.setattr(t10, "read_raw", _raw(_games(True)))
        _, games, _ = t10._season_solve_inputs(2026, [(1, "A", "X"), (2, "B", "X"), (3, "C", "Y"), (4, "D", "Y")])
        assert sorted(g["id"] for g in games) == [1, 2, 4]


class TestPlayerOpponentSolve:
    def test_the_player_opponent_solve_follows_the_switch(self, monkeypatch):
        t06 = _load_script("06_compute_edge_scores.py", "t06_live")
        seen = {}

        def solve(games, conf, ids):
            seen["ids"] = sorted(g["id"] for g in games)
            return {t: {"off": float(t), "dfn": float(t)} for t in (1, 2, 3, 4)}

        monkeypatch.setattr(t06, "read_raw", lambda table: _games(True) if table == "games" else pd.DataFrame(
            {"season": [2026] * 4, "team_id": [1, 2, 3, 4], "conference": ["X", "X", "Y", "Y"]}))
        import utils.opponent_strength as ostr
        monkeypatch.setattr(ostr, "solve", solve)
        monkeypatch.setattr(t06, "_IN_PROGRESS", True)
        monkeypatch.setattr(ostr, "LIVE_COUNTS_POSTSEASON", False)
        t06.build_opponent_map(2026)
        assert seen["ids"] == [1, 2]
        monkeypatch.setattr(ostr, "LIVE_COUNTS_POSTSEASON", True)
        t06.build_opponent_map(2026)
        assert seen["ids"] == [1, 2, 4]                                # the switch on: the live run counts its bowls
        monkeypatch.setattr(t06, "_IN_PROGRESS", False)
        t06.build_opponent_map(2026)
        assert seen["ids"] == [1, 2, 4]                                # a finished season keeps its bowls
