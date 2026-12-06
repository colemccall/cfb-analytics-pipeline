"""The stats half of the team rating is adjusted for the schedule the team faced (v4.18).

A box score is what a team did against the opponents it happened to play. Until v4.18 the stats half read
it raw, so a Group-of-6 team beating weak opponents looked as strong as a Power-4 team of the same
strength; with the roster half compressed in-season it supplied about 70% of the spread instead of its
nominal 40%. These tests pin the mechanics: the schedule is measured from our own opponent strengths, a
missing opponent id is the pooled FCS team, an average schedule moves nothing, and the published halves
add up to the headline.
"""

import importlib.util
from pathlib import Path

import pytest

from utils import opponent_strength as ostr

_spec = importlib.util.spec_from_file_location(
    "_s10s", Path(__file__).parent.parent / "scripts" / "10_compute_team_ratings.py")
_s10 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_s10)

SP_MEANS = (0.0, 5.0, 5.0)
STATS = {"yards_pg": 430.0, "yards_allowed_pg": 340.0, "third_down_pct": 42.0, "third_down_def_pct": 38.0,
         "sacks_pg": 2.5, "tfl_pg": 6.0, "turnover_margin": 0.0}
ROSTER = {pg: [80.0, 78.0, 76.0] for pg in ("QB", "RB", "WR", "TE", "OL", "EDGE", "DL", "LB", "CB", "S", "K", "P")}


def _g(h, a, hs, as_, **kw):
    return {"home_team_id": h, "away_team_id": a, "home_score": hs, "away_score": as_, "neutral_site": False,
            "season_type": "regular", **kw}


def _league():
    """Two conferences of four. Each team plays a round robin in its own conference and one cross game
    (the stronger conference A wins it 38-21); teams 1 and 5 also beat an FCS team (missing id) 52-7."""
    games = []
    for conf_teams in ((1, 2, 3, 4), (5, 6, 7, 8)):
        for i, h in enumerate(conf_teams):
            for a in conf_teams[i + 1:]:
                games.append(_g(h, a, 30, 27))
    games += [_g(1, 5, 38, 21), _g(2, 6, 38, 21), _g(3, 7, 38, 21), _g(4, 8, 38, 21)]
    games += [_g(1, float("nan"), 52, 7), _g(5, float("nan"), 52, 7)]
    conf = {**{t: "A" for t in (1, 2, 3, 4)}, **{t: "B" for t in (5, 6, 7, 8)}}
    return games, (lambda t: conf.get(int(t)) if t != ostr.FCS else None), list(conf)


class TestScheduleFaced:
    def test_a_stronger_conference_means_a_tougher_schedule(self):
        games, conf_of, ids = _league()
        s = ostr.schedule_faced(games, conf_of, ids)
        assert s[2][0] > s[6][0] and s[2][1] > s[6][1], "conference A faced the stronger defenses and offenses"

    def test_centred_so_an_average_schedule_moves_nothing(self):
        games, conf_of, ids = _league()
        s = ostr.schedule_faced(games, conf_of, ids)
        assert sum(v[0] for v in s.values()) / len(s) == pytest.approx(0.0, abs=1e-9)
        assert sum(v[1] for v in s.values()) / len(s) == pytest.approx(0.0, abs=1e-9)

    def test_a_missing_opponent_id_is_the_pooled_fcs_team_not_a_skipped_game(self):
        games, conf_of, ids = _league()
        with_fcs = ostr.schedule_faced(games, conf_of, ids)
        without = ostr.schedule_faced([g for g in games if g["away_team_id"] == g["away_team_id"]], conf_of, ids)
        # teams 1 and 2 are interchangeable except that team 1 also played an FCS team
        assert abs(without[1][0] - without[2][0]) < 0.5 and abs(without[1][1] - without[2][1]) < 0.5
        assert with_fcs[2][0] - with_fcs[1][0] > 1.0, "the FCS game made team 1's schedule easier against defenses"
        assert with_fcs[2][1] - with_fcs[1][1] > 1.0, "and against offenses"

    def test_a_team_with_no_scored_game_has_no_schedule(self):
        games, conf_of, ids = _league()
        s = ostr.schedule_faced(games, conf_of, ids + [99])
        assert 99 not in s

    def test_unscored_games_do_not_count(self):
        games, conf_of, ids = _league()
        games.append(_g(1, 5, None, None))
        assert ostr.schedule_faced(games, conf_of, ids) == ostr.schedule_faced(games[:-1], conf_of, ids)


class TestStatsHalfAdjustment:
    def test_no_schedule_is_the_raw_box_score(self):
        assert _s10.team_stats_split(STATS) == _s10.team_stats_split(STATS, None)
        assert _s10.team_stats_to_ovr(STATS) == _s10.team_stats_to_ovr(STATS, None)

    def test_each_half_moves_by_the_coefficient_per_point(self):
        off0, def0, adj0 = _s10.team_stats_split(STATS)
        off, dfn, adj = _s10.team_stats_split(STATS, (2.0, -1.0))
        assert off == pytest.approx(off0 + _s10.SCHED_COEF * 2.0)
        assert dfn == pytest.approx(def0 - _s10.SCHED_COEF * 1.0)
        assert adj == adj0, "the turnover adjustment is not a schedule effect"

    def test_the_same_box_score_against_a_tougher_schedule_rates_higher(self):
        hard = _s10.team_stats_to_ovr(STATS, (3.0, 3.0))
        easy = _s10.team_stats_to_ovr(STATS, (-3.0, -3.0))
        assert hard > easy
        assert hard - easy == pytest.approx(_s10.SCHED_COEF * 6.0)

    def test_an_average_schedule_changes_nothing(self):
        assert _s10.team_stats_to_ovr(STATS, (0.0, 0.0)) == pytest.approx(_s10.team_stats_to_ovr(STATS))

    def test_a_missing_half_is_not_invented(self):
        only_def = {"yards_allowed_pg": 340.0}
        off, dfn, _ = _s10.team_stats_split(only_def, (2.0, 2.0))
        assert off is None and dfn is not None

    def test_the_coefficient_is_inside_the_measured_band(self):
        # fitted 1.56 (offense) and 1.68 (defense); leave-one-season-out 1.52-1.71; pooled 1.62
        assert 1.45 <= _s10.SCHED_COEF <= 1.65


class TestPublishedHalves:
    def _splits(self, sched):
        return _s10.compute_team_splits(1, None, dict(ROSTER), dict(STATS), SP_MEANS, None, 75.0, sched)

    def test_the_halves_add_up_to_the_headline(self):
        s = self._splits((1.5, -0.5))
        # no results are passed, so the roster and stats readings carry the headline with their weights renormalised
        wr, ws = _s10.W_ROSTER_BLEND, _s10.W_STATS_BLEND
        want = (wr * s["roster_half"] + ws * s["stats_half"]) / (wr + ws)
        assert s["overall_rating"] == pytest.approx(want, abs=0.02)
        assert s["play_rating"] == pytest.approx(0.6 * s["roster_half"] + 0.4 * s["stats_half"], abs=0.02)

    def test_the_raw_half_is_kept_beside_the_adjusted_one(self):
        s = self._splits((2.0, 2.0))
        assert s["stats_half"] - s["stats_half_raw"] == pytest.approx(_s10.SCHED_COEF * 2.0, abs=0.02)
        assert s["sched_faced"] == [2.0, 2.0]

    def test_without_a_schedule_the_halves_agree_and_none_is_recorded(self):
        s = self._splits(None)
        assert s["stats_half"] == s["stats_half_raw"]
        assert s["sched_faced"] is None

    def test_a_tougher_schedule_raises_offense_and_defense_ratings(self):
        hard, easy = self._splits((3.0, 3.0)), self._splits((-3.0, -3.0))
        assert hard["overall_rating"] > easy["overall_rating"]
        assert hard["offense_rating"] > easy["offense_rating"]
        assert hard["defense_rating"] > easy["defense_rating"]

    def test_the_roster_half_is_untouched_by_the_schedule(self):
        assert self._splits((3.0, 3.0))["roster_half"] == self._splits((-3.0, -3.0))["roster_half"]


class TestPartSeasonShrink:
    def test_a_completed_season_is_untouched(self):
        assert _s10.partial_weight(12) == 1.0 and _s10.partial_weight(14) == 1.0
        assert _s10.partial_weight(None) == 1.0

    def test_the_weight_grows_with_games_and_is_below_one_in_season(self):
        ws = [_s10.partial_weight(g) for g in range(1, 12)]
        assert ws == sorted(ws) and all(0 < w < 1 for w in ws)

    def test_seven_games_keeps_about_three_quarters_relative_to_a_full_season(self):
        assert 0.7 < _s10.partial_weight(7) < 0.85

    def test_shrink_moves_each_half_toward_the_league_mean(self):
        off0, def0, _ = _s10.team_stats_split(STATS)
        off, dfn, _ = _s10.team_stats_split(STATS, None, (0.5, 70.0, 70.0))
        assert off == pytest.approx(70.0 + 0.5 * (off0 - 70.0))
        assert dfn == pytest.approx(70.0 + 0.5 * (def0 - 70.0))

    def test_no_shrink_is_the_unshrunk_reading(self):
        assert _s10.team_stats_split(STATS, (1.0, 1.0), None) == _s10.team_stats_split(STATS, (1.0, 1.0))

    def test_a_shrunk_team_rates_closer_to_the_league_mean_than_an_unshrunk_one(self):
        full = _s10.compute_team_splits(1, None, dict(ROSTER), dict(STATS), SP_MEANS, None, 75.0, None, None)
        part = _s10.compute_team_splits(1, None, dict(ROSTER), dict(STATS), SP_MEANS, None, 75.0, None, (0.5, 70.0, 70.0))
        assert abs(part["stats_half"] - 70.0) < abs(full["stats_half"] - 70.0)
        assert part["partial_weight"] == 0.5 and full["partial_weight"] == 1.0


class TestSeasonInProgress:
    def _games(self, unscored_after, unscored_before=0, season=2026):
        import pandas as pd
        rows = [dict(season=season, season_type="regular", game_date=f"{season}-09-{d:02d}T18:00:00Z", home_score=30, away_score=20) for d in range(1, 11)]
        rows += [dict(season=season, season_type="regular", game_date=f"{season}-11-{1 + i % 25:02d}T18:00:00Z", home_score=None, away_score=None) for i in range(unscored_after)]
        rows += [dict(season=season, season_type="regular", game_date=f"{season}-08-30T18:00:00Z", home_score=None, away_score=None) for _ in range(unscored_before)]
        return pd.DataFrame(rows)

    def test_a_season_with_many_games_still_to_come_is_in_progress(self):
        assert _s10.season_in_progress(self._games(unscored_after=400), 2026)

    def test_a_played_season_with_a_few_cancelled_games_is_not(self):
        assert not _s10.season_in_progress(self._games(unscored_after=0, unscored_before=14), 2024)

    def test_one_or_two_postponed_finales_are_not_a_season_in_progress(self):
        assert not _s10.season_in_progress(self._games(unscored_after=3), 2025)

    def test_no_games_is_not_in_progress(self):
        assert not _s10.season_in_progress(self._games(unscored_after=0).iloc[0:0], 2026)

    def test_late_games_between_two_non_fbs_teams_do_not_make_a_snapshot_look_finished(self):
        # v4.25.1: 2025 holds four lower-division games stored as regular week 1 and dated December. In a week-N replay their scores
        # stay, so the last scored game looked like the season's last and every snapshot was treated as a played season.
        import pandas as pd
        g = self._games(unscored_after=400, season=2025).assign(home_team_id=1, away_team_id=2)
        odd = pd.DataFrame([dict(season=2025, season_type="regular", game_date="2025-12-13T18:00:00Z", home_score=21, away_score=13,
                                 home_team_id=900, away_team_id=901)] * 4)
        both = pd.concat([g, odd], ignore_index=True)
        assert not _s10.season_in_progress(both, 2025)                  # the old reading: fooled by the December games
        assert _s10.season_in_progress(both, 2025, fbs={1, 2})           # FBS games only: still 400 to play
        assert not _s10.season_in_progress(g.assign(home_score=30, away_score=20), 2025, fbs={1, 2})

    def test_counting_fbs_games_a_championship_week_is_still_in_progress_and_army_navy_alone_is_not(self):
        # After week 14 the FBS games left are the conference championships (12 in 2024, 10 in 2025); after week 15, one or two.
        g = self._games(unscored_after=10, season=2025).assign(home_team_id=1, away_team_id=2)
        assert _s10.season_in_progress(g, 2025, fbs={1, 2})
        assert not _s10.season_in_progress(self._games(unscored_after=2, season=2025).assign(home_team_id=1, away_team_id=2), 2025, fbs={1, 2})
        assert _s10.IN_PROGRESS_MIN_FBS < 10 <= _s10.IN_PROGRESS_MIN_ALL

    def test_the_live_run_says_it_is_in_progress_itself(self):
        # v4.28.3: with Army-Navy alone left the schedule says "played", and the live list's power would change method between two weeks.
        for name in ("17_live_season.py", "17b_weekly_progression.py"):
            src = (Path(_s10.__file__).parent / name).read_text(encoding="utf-8")
            block = src[:src.index('_run("10_compute_team_ratings.py"') + 160][-320:]
            assert '"--in-progress"' in block, name
