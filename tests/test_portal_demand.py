"""Portal demand (scripts/30_portal_demand.py): the design rows keep missing as unknown, the label-shift correction is a re-weighting
and nothing else, and the shipped file is what the gate allowed: readings only for linked 2027 entrants, each a distribution, from a
model that beat every baseline out of sample."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
OUT = APP_DATA / "portal_demand_2027.json"

spec = importlib.util.spec_from_file_location("portal_demand", ROOT / "scripts" / "30_portal_demand.py")
demand = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demand)

BLANK = {"origin_p4": False, "rating": None, "production": False, "games": None, "peak": None, "stars": None, "composite": None,
         "years_in": None, "group": "QB", "class_year": None}


def test_a_missing_input_is_a_flag_not_a_value():
    row = demand.vector(BLANK)
    names = demand.FEATURE_NAMES
    assert len(row) == len(names)
    for name in ("rating", "games", "earlier peak", "stars", "composite", "years since class", "class year"):
        assert row[names.index(name)] == 0.0, name
        assert row[names.index(f"{name} missing")] == 1.0, name


def test_a_known_input_clears_its_flag():
    row = demand.vector({**BLANK, "rating": 80, "stars": 4})
    names = demand.FEATURE_NAMES
    assert row[names.index("rating")] == pytest.approx(1.0)
    assert row[names.index("rating missing")] == 0.0
    assert row[names.index("stars")] == pytest.approx(1.0)


def test_prior_shift_is_identity_when_shares_match_and_keeps_rows_distributions():
    rows = [{"landed": k} for k in ("P4", "P4", "G5", "none")]
    P = np.array([[0.5, 0.3, 0.2], [0.2, 0.2, 0.6]])
    assert np.allclose(demand.prior_shift(P, rows, rows), P)
    later = [{"landed": k} for k in ("P4", "P4", "P4", "G5", "none")]   # a later cycle: more Power, fewer landing nowhere
    Q = demand.prior_shift(P, rows, later)
    assert np.allclose(Q.sum(axis=1), 1)
    assert (Q[:, 0] > P[:, 0]).all() and (Q[:, 2] < P[:, 2]).all()


@pytest.mark.skipif(not OUT.exists(), reason="portal_demand_2027.json not written (the gate failed or script 30 was not run)")
class TestShippedReadings:
    doc = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}

    def test_the_gate_held(self):
        v = self.doc["meta"]["validation"]
        assert v["gate"]["beats_every_baseline_both_cycles"] is True
        for year, e in v["test"].items():
            for base in ("same_level", "rating_alone", "rating_and_origin"):
                assert e["model"]["log_loss"] < e[base]["log_loss"], (year, base)

    def test_shuffled_production_hurts_and_shuffled_pedigree_hurts(self):
        for year, e in self.doc["meta"]["validation"]["test"].items():
            assert e["shuffled_production"]["log_loss_min"] > e["model"]["log_loss"], year
            assert e["shuffled_pedigree"]["log_loss_min"] > e["model"]["log_loss"], year

    def test_each_reading_is_a_distribution_with_a_driver(self):
        for pid, r in self.doc["players"].items():
            assert len(r) == 4
            assert sum(r[:3]) == pytest.approx(1, abs=0.003), pid
            assert all(0 <= p <= 1 for p in r[:3])
            assert r[3] in ("production", "pedigree", "unproven")

    def test_readings_are_only_for_linked_entrants_of_the_cycle(self):
        pool = json.loads((APP_DATA / "offseason_2027.json").read_text(encoding="utf-8"))["pool"]
        linked = {str(x["player_id"]) for x in pool if x.get("player_id")}
        assert set(self.doc["players"]) <= linked
        assert len(self.doc["players"]) >= 0.95 * len(linked)


def test_a_finished_rating_replaces_the_live_one_and_sets_the_basis():
    """v4.55: a 2027 entrant is read on his finished 2026 rating and its basis when the store has it, else on the live reading."""
    x = {"player_id": 5, "rating_2026": 81.0, "games_2026": 2, "career": [[2025, 70.0, "X", 12, "production"]], "stars": 3,
         "position_group": "WR", "class_year": 3}
    live = demand.pool_features(x, {})
    fin = demand.pool_features(x, {}, {5: (77.5, "production")})
    assert live["rating"] == 81.0 and live["production"] is False          # 2 games: the live reading is not built from his play
    assert fin["rating"] == 77.5 and fin["production"] is True
    assert demand.pool_features(x, {}, {6: (60.0, "blended")}) == live          # someone else's finished rating changes nothing
