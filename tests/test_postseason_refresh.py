"""v4.33: the in-season refresh fetches the postseason, and a scored bowl no longer marks a season finished.

01b's postseason games reach games.json; since v4.34 their player and team box scores are fetched too. Script 17b used to call a
season finished as soon as a postseason game was scored, and then dropped the latest week's season totals (which for a season still
being refreshed by 01b are regular-season only). Finished now means: the full harvest has written postseason totals.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _load(name: str, alias: str):
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_r01b = _load("01b_refresh_in_season.py", "refresh01b_v433")
_s17b = _load("17b_weekly_progression.py", "weekly17b_v433")


class TestPlannedCalls:
    def test_the_postseason_games_are_fetched(self):
        calls = {(path, tuple(sorted(p.items()))) for _, path, p in _r01b.planned_calls(2026, [15])}
        assert ("/games", (("seasonType", "postseason"), ("year", 2026))) in calls

    def test_box_scores_are_fetched_for_each_postseason_week_with_a_game(self):
        calls = _r01b.postseason_box_calls(2026, [{"week": 1}, {"week": 1}, {"week": 2}, {"week": None}])
        assert [(n, p["week"], p["seasonType"]) for n, _, p in calls] == [
            ("games_players_post_w1", 1, "postseason"), ("games_teams_post_w1", 1, "postseason"),
            ("games_players_post_w2", 2, "postseason"), ("games_teams_post_w2", 2, "postseason")]


class TestDateCut:
    def _g(self, start, pts=(21, 14)):
        return {"id": start, "startDate": start, "homePoints": pts[0], "awayPoints": pts[1]}

    def test_a_late_kickoff_on_the_20th_counts_as_the_20th(self):
        assert _r01b.local_date("2026-12-21T03:30:00.000Z") == "2026-12-20"   # 7:30 pm Pacific on the 20th
        assert _r01b.local_date("2026-12-21T16:00:00.000Z") == "2026-12-21"

    def test_scores_after_the_date_go_and_the_schedule_stays(self):
        games = [self._g("2026-12-20T00:30:00.000Z"), self._g("2026-12-21T19:30:00.000Z"), self._g("2026-12-24T19:30:00.000Z", (None, None))]
        out, cut = _r01b.cut_after(games, "2026-12-20")
        assert cut == 1 and len(out) == 3
        assert out[0]["homePoints"] == 21 and out[1]["homePoints"] is None and out[1]["awayPoints"] is None
        assert games[1]["homePoints"] == 21                                    # the staged payload is not altered


class TestFinishedSeason:
    def test_finished_means_postseason_totals_not_a_scored_bowl(self):
        stats = [{"season": 2026, "stat_type": "season_aggregate"}, {"season": 2026, "stat_type": "game_aggregate", "game_id": 9},
                 {"season": 2025, "stat_type": "postseason_aggregate"}]
        assert not _s17b.season_finished(stats, 2026)
        assert _s17b.season_finished(stats, 2025)


_s22 = _load("22_freeze_snapshot.py", "freeze22_v4341")


class TestSnapshotStep:
    """v4.34.1: bowls arrive inside week 15, so new postseason games are a data step, not 'nothing changed'."""

    def _prev(self, post=None):
        return {"id": "2026-wk15-v4.34", "week": 15, "model_fingerprint": "abc",
                "games": {} if post is None else {"postseason_completed": post}}

    def test_new_bowls_in_the_same_week_are_a_data_step(self):
        assert _s22.classify(self._prev(9), 15, "abc", 12) == "data"
        assert _s22.classify(self._prev(), 15, "abc", 12) == "data"          # a manifest from before the count was recorded

    def test_the_same_bowls_and_model_are_refused(self):
        import pytest
        with pytest.raises(_s22.Refused):
            _s22.classify(self._prev(12), 15, "abc", 12)

    def test_no_postseason_keeps_the_week_rule(self):
        import pytest
        assert _s22.classify(self._prev(), 16, "abc", None) == "data"
        assert _s22.classify(self._prev(), 15, "xyz", 0) == "model"
        with pytest.raises(_s22.Refused):
            _s22.classify(self._prev(), 15, "abc", None)


class TestPostseasonGrades:
    """v4.34.2: bowl and playoff games are graded by the replay's formulas, from one shared module."""

    def test_the_replay_and_the_live_run_share_one_formula(self):
        from utils import game_grades as gg
        w = _load("17b_weekly_progression.py", "w17b_v4342")
        assert w.team_game_grade is gg.team_game_grade and w.player_game_grade is gg.player_game_grade

    def test_the_live_run_publishes_bowl_grades(self):
        live = _load("17_live_season.py", "live17_v4342")
        assert callable(live.postseason_grades)
        src = (Path(__file__).parent.parent / "scripts" / "17_live_season.py").read_text(encoding="utf-8")
        assert 'export["postseason_grades"] = postseason_grades(' in src

    def test_no_postseason_means_no_grades(self, tmp_path):
        import json
        live = _load("17_live_season.py", "live17_v4342b")
        (tmp_path / "raw").mkdir()
        (tmp_path / "raw" / "games.json").write_text(json.dumps([{"id": 1, "season": 2026, "season_type": "regular", "week": 1,
            "home_team_id": 1, "away_team_id": 2, "home_score": 21, "away_score": 7}]), encoding="utf-8")
        assert live.postseason_grades(2026, tmp_path, {"teams": [], "players": []}) == {"teams": {}, "players": {}}
