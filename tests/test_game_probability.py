"""Script 25, game win probability: metrics, the 'before kickoff' rule, the placebo, the benchmarks and the exports."""

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent
APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"


def _load(name: str, alias: str):
    spec = importlib.util.spec_from_file_location(alias, ROOT / "scripts" / name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gp = _load("25_game_probability.py", "game_prob_25")


class TestMetrics:
    def test_brier_and_log_loss_of_a_perfect_and_a_coin_flip_forecast(self):
        y = [1, 0, 1, 0]
        assert gp.brier([1, 0, 1, 0], y) == 0.0
        assert gp.brier([0.5] * 4, y) == 0.25
        assert math.isclose(gp.log_loss([0.5] * 4, y), math.log(2))

    def test_accuracy_counts_a_fifty_fifty_call_as_half(self):
        assert gp.accuracy([0.9, 0.2, 0.5], [1, 0, 1]) == pytest.approx((1 + 1 + 0.5) / 3)

    def test_calibration_bins_cover_every_game_once(self):
        p = np.linspace(0, 1, 101)
        y = (p > 0.5).astype(float)
        cal = gp.calibration(p, y)
        assert sum(b["n"] for b in cal) == 101 and len(cal) == gp.CAL_BINS

    def test_worst_bin_ignores_bins_with_too_few_games(self):
        cal = [{"n": 10, "pred": 0.1, "obs": 0.9}, {"n": 60, "pred": 0.5, "obs": 0.52}]
        assert gp.worst_bin_gap(cal) == pytest.approx(0.02)

    def test_the_logistic_fit_recovers_a_known_slope(self):
        rng = np.random.default_rng(1)
        x = rng.normal(0, 10, 20000)
        y = (rng.random(20000) < gp.sigmoid(0.1 * x)).astype(float)
        assert gp.fit_logistic(x[:, None], y)[0] == pytest.approx(0.1, abs=0.01)


def _games(scores):
    """A toy season: four teams in one conference, one game per week; scores = {week: (home, away, hs, as)}."""
    rows = []
    for i, (wk, (h, a, hs, as_)) in enumerate(sorted(scores.items())):
        rows.append({"id": 100 + i, "cfb_api_id": 9000 + i, "season": 2020, "week": wk, "season_type": "regular",
                     "home_team_id": h, "away_team_id": a, "home_score": hs, "away_score": as_, "neutral_site": False,
                     "game_date": f"2020-09-{wk:02d}", "home_team_name": str(h), "away_team_name": str(a)})
    return pd.DataFrame(rows)


CONF = lambda season: (lambda t: None if t == -1 else "Toy")   # noqa: E731
TEAMS = [1, 2, 3, 4]


class TestBeforeKickoff:
    def test_a_later_result_does_not_change_an_earlier_game(self):
        base = {1: (1, 2, 35, 7), 2: (3, 4, 21, 14), 3: (1, 3, 28, 10), 4: (2, 4, 17, 13)}
        flipped = dict(base)
        flipped[4] = (2, 4, 0, 63)                                    # week 4's result changes completely
        a = gp.pregame_features(_games(base), [2020], TEAMS, CONF).set_index("week")
        b = gp.pregame_features(_games(flipped), [2020], TEAMS, CONF).set_index("week")
        for w in (1, 2, 3, 4):                                        # week 4's own features come from weeks 1-3 only
            assert a.loc[w, "gap_cur"] == pytest.approx(b.loc[w, "gap_cur"])

    def test_week_one_has_no_current_season_evidence(self):
        f = gp.pregame_features(_games({1: (1, 2, 35, 7), 2: (3, 4, 21, 14)}), [2020], TEAMS, CONF)
        w1 = f[f["week"] == 1].iloc[0]
        assert w1["gap_cur"] == 0.0 and w1["t"] == 0.0

    def test_an_earlier_win_shows_up_in_the_next_weeks_gap(self):
        f = gp.pregame_features(_games({1: (1, 2, 42, 0), 2: (1, 3, 20, 20), 3: (2, 3, 10, 7)}), [2020], TEAMS, CONF)
        w3 = f[f["week"] == 3].iloc[0]                                 # 2 lost 42-0 to 1; 3 tied 1: 2 should trail 3
        assert w3["gap_cur"] < 0

    def test_the_postseason_comes_after_every_regular_week(self):
        g = pd.DataFrame({"season": [2020, 2020, 2020], "week": [1, 14, 1], "season_type": ["regular", "regular", "postseason"]})
        assert list(gp.week_index(g)) == [1, 14, 15]


class TestPlacebo:
    def test_the_shuffle_keeps_each_weeks_gaps_and_moves_them_between_games(self):
        df = pd.DataFrame({"season": [2020] * 6, "widx": [1, 1, 1, 2, 2, 2], "t": [0.1] * 6, "home": [1.0] * 6,
                           "gap_prior": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "gap_cur": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]})
        s = gp.placebo_shuffle(df, seed=3)
        for w in (1, 2):
            assert sorted(s.loc[s.widx == w, "gap_prior"]) == sorted(df.loc[df.widx == w, "gap_prior"])
        assert not (s["gap_prior"] == df["gap_prior"]).all()
        assert (s["gap_cur_t"] == s["gap_cur"] * s["t"]).all()


class TestMarket:
    def test_consensus_wins_over_the_median_and_the_median_fills_the_rest(self):
        lines = pd.DataFrame({"game_cfb_id": [1, 1, 1, 2, 2], "provider": ["consensus", "a", "b", "a", "b"],
                              "spread": [-7.0, -3.0, -4.0, 2.0, 4.0]})
        s = gp.market_spreads(lines)
        assert s[1] == -7.0 and s[2] == 3.0


BACKTEST = APP_DATA / "game_probability_backtest.json"


@pytest.mark.skipif(not BACKTEST.exists(), reason="run scripts/25_game_probability.py first")
class TestExports:
    def test_the_backtest_is_out_of_sample_and_records_its_gate(self):
        d = json.loads(BACKTEST.read_text(encoding="utf-8"))
        assert d["train"][1] < d["test"][0]
        assert set(d["gate"]) >= {"beats_home_on_brier", "calibration_within_5_points", "placebo_refit_falls_to_home"}
        names = {b["method"] for b in d["games_with_every_benchmark"]}
        assert {"market (closing spread)", "CFBD pregame WP", "home team always"} <= names

    def test_the_model_beats_the_dumb_baseline_and_the_refit_placebo_does_not(self):
        d = json.loads(BACKTEST.read_text(encoding="utf-8"))
        by = {b["method"]: b["brier"] for b in d["all_test_games"]}
        assert by["model"] < by["home team always"] - 0.03
        assert abs(by["placebo, refit on shuffled gaps"] - by["home team always"]) <= 0.005

    def test_season_file_has_valid_probabilities_and_no_nan(self):
        f = APP_DATA / "game_probability_2026.json"
        text = f.read_text(encoding="utf-8")
        assert "NaN" not in text
        games = json.loads(text)["games"]
        assert games and all(0.0 < g["p_home"] < 1.0 for g in games)
        assert all(g["home_won"] is None for g in games if not g["played"])
