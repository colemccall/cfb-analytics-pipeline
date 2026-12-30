"""The earned order (v4.27): a second number beside power, with wins and losses counted first. Power itself must not move."""

import json
from pathlib import Path

import pytest

from utils import results_rating as rr
from utils.results_rating import BONUS, CAP, EARNED_BONUS, EARNED_CAP, earned_ratings, game_value, power_components
from utils.store import read_app_team_ratings  # v4.44: the app files are split per screen

APP_DATA = Path(__file__).parent.parent.parent / "cfb-analytics-app" / "data"


def _g(h, a, hs, as_):
    return {"home_team_id": h, "away_team_id": a, "home_score": hs, "away_score": as_, "neutral_site": True, "week": 1}


def _none(_t):
    return None


class TestConstants:
    def test_power_keeps_its_own_constants(self):
        assert (CAP, BONUS) == (28.0, 8.0)

    def test_a_game_is_worth_its_capped_margin_plus_the_result(self):
        assert game_value(30, EARNED_CAP, EARNED_BONUS) == pytest.approx(EARNED_CAP + EARNED_BONUS)
        assert game_value(-3, EARNED_CAP, EARNED_BONUS) == pytest.approx(-3 - EARNED_BONUS)


class TestOrder:
    # Team 1 wins two close games and loses none; team 2 wins a blowout and loses a close one. Same opponents.
    GAMES = [_g(1, 3, 21, 20), _g(1, 4, 21, 20), _g(2, 3, 56, 0), _g(4, 2, 21, 20)]

    def test_the_team_with_fewer_losses_ranks_first_here_and_power_disagrees(self):
        e = earned_ratings(self.GAMES, [1, 2, 3, 4], _none)
        assert e[1] > e[2]
        p, _ = power_components(self.GAMES, {t: 0.0 for t in (1, 2, 3, 4)}, _none, cap=CAP, bonus=20.0)
        q, _ = power_components(self.GAMES, {t: 0.0 for t in (1, 2, 3, 4)}, _none, cap=56.0, bonus=0.0)
        assert q[2]["power"] > q[1]["power"]      # by margin alone the blowout team is ahead
        assert p[1]["games"] == 2

    def test_beating_a_team_that_has_won_is_worth_more(self):
        games = [_g(5, 6, 10, 0), _g(6, 8, 10, 0), _g(7, 9, 10, 0), _g(9, 10, 0, 10)]
        e = earned_ratings(games, [5, 6, 7, 8, 9, 10], _none)
        assert e[5] > e[7]                        # 5 beat a team that won; 7 beat a team that lost

    def test_a_team_with_no_game_has_no_number_rather_than_a_zero(self):
        e = earned_ratings([_g(1, 2, 10, 0)], [1, 2, 3], _none)
        assert 3 not in e and set(e) == {1, 2}


class TestPublished:
    def test_every_team_with_power_in_the_live_file_has_an_earned_number(self):
        f = APP_DATA / "live_2026.json"
        if not f.exists():
            pytest.skip("no live file")
        rows = [t for t in json.loads(f.read_text(encoding="utf-8"))["teams"] if t.get("results_games")]
        assert rows and all(t.get("earned_rating") is not None for t in rows)

    def test_a_played_season_exports_it_and_a_projected_row_does_not_invent_one(self):
        rows = read_app_team_ratings(APP_DATA)          # v4.44: team_ratings/{season}.json
        assert any(r.get("earned_rating") is not None for r in rows if r["season"] == 2025)
        assert all(r.get("earned_rating") is None for r in rows if r["season"] == 2026)

    def test_each_game_carries_what_it_was_worth(self):
        games = json.loads((APP_DATA / "power_games_2025.json").read_text(encoding="utf-8"))
        g = next(iter(games.values()))[0]
        m = g["margin"]
        assert g["earned_value"] == pytest.approx(game_value(m, EARNED_CAP, EARNED_BONUS), abs=0.05)


class TestBigGamesAndPowerGap:
    """v4.29: title, bowl and playoff games count as EARNED_BIG_GAME games; one measured gap separates power-conference teams from the rest."""
    CONF = staticmethod(lambda t: {1: "SEC", 2: "SEC", 3: "Sun Belt", 4: "Sun Belt"}[t])
    NAMES = {1: "A", 2: "B", 3: "C", 4: "D"}

    def test_who_is_a_power_team_depends_on_the_season(self):
        conf = {1: "Pac-12", 2: "Big East", 3: "FBS Independents", 4: "ACC"}.get
        names = {3: "Notre Dame"}
        assert rr.power_teams([1, 2, 3, 4], conf, 2012, names) == {1, 2, 3, 4}
        assert rr.power_teams([1, 2, 3, 4], conf, 2023, names) == {1, 3, 4}
        assert rr.power_teams([1, 2, 3, 4], conf, 2026, names) == {3, 4}

    def test_the_gap_comes_from_the_games_and_can_go_either_way(self):
        won = [dict(_g(1, 3, 30, 0), season_type="regular"), dict(_g(2, 4, 30, 0), season_type="regular")]
        lost = [dict(_g(1, 3, 0, 30), season_type="regular"), dict(_g(2, 4, 0, 30), season_type="regular")]
        for games, sign in ((won, 1), (lost, -1)):
            parts, info = rr.earned_parts(games, [1, 2, 3, 4], self.CONF, 2026, self.NAMES)
            assert sign * info["tier_gap"] > 0
            assert parts[1]["tier_part"] - parts[3]["tier_part"] == pytest.approx(info["tier_gap"])
            assert sum(p["power"] for p in parts.values()) == pytest.approx(0, abs=1e-6)      # an average team is still 0

    def test_a_bowl_moves_a_team_more_than_a_regular_game_and_the_seed_number_ignores_it(self):
        base = [dict(_g(1, 2, 20, 10), season_type="regular"), dict(_g(3, 4, 20, 10), season_type="regular")]
        bowl = [*base, dict(_g(1, 3, 10, 20), season_type="postseason")]
        heavy = rr.earned_ratings(bowl, [1, 2, 3, 4], self.CONF, 2026, self.NAMES)
        light = rr.earned_ratings(bowl, [1, 2, 3, 4], self.CONF, 2026, self.NAMES, big_game=1.0)
        assert heavy[1] < light[1]
        fields = rr.season_earned(bowl, [1, 2, 3, 4], self.CONF, 2026, self.NAMES)
        before = rr.season_earned(base, [1, 2, 3, 4], self.CONF, 2026, self.NAMES)
        assert fields[1]["earned_pre"] == before[1]["earned_pre"] == before[1]["earned_rating"] != fields[1]["earned_rating"]

    def test_a_title_game_is_the_extra_game_after_the_schedule(self):
        def g(i, week, date, h, a):
            return dict(id=i, week=week, game_date=date, home_team_id=h, away_team_id=a, season_type="regular", home_score=None, away_score=None)
        conf = lambda t: "SEC"   # noqa: E731
        sched = [g(1, 1, "2026-09-05", 1, 2), g(2, 1, "2026-09-05", 3, 4), g(3, 13, "2026-11-28", 1, 3), g(4, 13, "2026-11-28", 2, 4)]
        assert rr.title_games(sched, conf, self.NAMES, 2026) == set()
        assert rr.title_games([*sched, g(5, 14, "2026-12-05", 1, 4)], conf, self.NAMES, 2026) == {5}
        assert not rr.holds_title_game("Big 12", 2014) and rr.holds_title_game("Big 12", 2026) and not rr.holds_title_game(None, 2026)
