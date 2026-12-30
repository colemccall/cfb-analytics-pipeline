"""The 2027 offseason export (script 28): linking portal names to one roster, the class rank, the snapshot rule, and the file."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"

_spec = importlib.util.spec_from_file_location("off28", ROOT / "scripts" / "28_offseason_2027.py")
o28 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(o28)


def p(pid, name, **kw):
    return {"player_id": pid, "name": name, **kw}


class TestNames:
    def test_folds_accents_punctuation_and_suffixes(self):
        assert o28.norm_name("José O'Neal Jr.") == "jose oneal"
        assert o28.norm_name("A.J. Holloway III") == "a j holloway"

    def test_a_one_word_name_keeps_its_only_word(self):
        assert o28.norm_name("II") == "ii"


class TestLinking:
    ROSTER = [p(1, "Brad Vislisel"), p(2, "Marcus Hall"), p(3, "Nick Brown"), p(4, "Nick Brown")]

    def test_exact_name(self):
        row, how = o28.link_entry("Marcus Hall", self.ROSTER)
        assert (row["player_id"], how) == (2, "exact")

    def test_close_name_inside_the_roster(self):
        row, how = o28.link_entry("Bradley Vislisel", self.ROSTER)
        assert (row["player_id"], how) == (1, "close")

    def test_two_players_with_the_name_are_not_guessed(self):
        assert o28.link_entry("Nick Brown", self.ROSTER) == (None, "ambiguous")

    def test_one_player_held_twice_links_the_row_with_the_games(self):
        roster = [p(88495, "Zion Jones", position_group="DB", stars=3), p(1131972, "Zion Jones", position_group="DB", live_games=10)]
        row, how = o28.link_entry("Zion Jones", roster)
        assert (row["player_id"], how) == (1131972, "duplicate")
        assert o28.also_ids(row, "Zion Jones", roster) == [88495]

    def test_one_player_held_twice_without_games_links_the_one_with_a_history(self):
        roster = [p(103643, "Bull Mitchell", position_group="WR", stars=3), p(1129529, "Bull Mitchell", position_group="WR")]
        assert o28.link_entry("Bull Mitchell", roster)[0]["player_id"] == 103643

    def test_two_players_at_different_positions_are_not_merged(self):
        roster = [p(1, "Chris Smith", position_group="QB", live_games=9), p(2, "Chris Smith", position_group="DL")]
        assert o28.link_entry("Chris Smith", roster) == (None, "ambiguous")

    def test_a_name_not_on_the_roster_stays_unlinked(self):
        assert o28.link_entry("Somebody Else", self.ROSTER) == (None, "none")

    def test_no_roster_no_link(self):
        assert o28.link_entry("Marcus Hall", []) == (None, "none")


class TestRating:
    def test_only_an_earned_rating_counts(self):
        assert o28.rating_2026({"live_status": "rated", "live_rating": 81.26}) == (81.3, "to_date")

    def test_a_projection_is_never_shown_as_his_2026_number(self):
        assert o28.rating_2026({"live_status": "no_games", "live_rating": None, "overall_rating": 77.0}) == (None, None)


class TestClass:
    def test_rank_is_the_average_of_the_best_fifteen_and_short_classes_are_unranked(self):
        team_id_of = {"A": 1, "B": 2, "C": 3}
        recs = [{"committedTo": "A", "rating": 0.90, "stars": 4, "ranking": i} for i in range(15)]
        recs += [{"committedTo": "B", "rating": 0.95, "stars": 5, "ranking": 100 + i} for i in range(15)]
        recs += [{"committedTo": "C", "rating": 0.99, "stars": 5, "ranking": 200 + i} for i in range(14)]
        recs += [{"committedTo": None, "rating": 0.80, "stars": 3, "ranking": 300}]
        k = o28.build_class(recs, team_id_of)
        rank = {t["team_id"]: t["class_rank"] for t in k["teams"]}
        assert rank == {2: 1, 1: 2, 3: None}
        assert k["committed"] == 44 and k["committed_fbs"] == 44


class TestSnapshot:
    def test_a_frozen_day_is_never_rewritten(self, tmp_path):
        assert o28.freeze_snapshot([{"a": 1}], "2026-12-29", tmp_path) is True
        assert o28.freeze_snapshot([{"a": 2}], "2026-12-29", tmp_path) is False
        assert json.loads((tmp_path / "2026-12-29.json").read_text()) == [{"a": 1}]


class TestReturnRates:
    def test_share_of_a_class_year_on_any_roster_next_season(self):
        rs = {2023: {"1": [p(1, "a", class_year=5), p(2, "b", class_year=5)]}, 2024: {"9": [p(1, "a", class_year=5)]}}
        assert o28.return_rates(rs)["5"] == {"players": 2, "returned": 0.5}


@pytest.fixture(scope="module")
def export():
    path = APP_DATA / "offseason_2027.json"
    if not path.exists():
        pytest.skip("offseason_2027.json not exported")
    text = path.read_text(encoding="utf-8")
    assert "NaN" not in text
    return json.loads(text)


class TestExport:
    def test_links_most_fbs_entries(self, export):
        pt = export["portal"]
        assert pt["from_fbs"] > 0 and pt["linked"] / pt["from_fbs"] >= 0.9

    def test_a_rating_always_belongs_to_a_linked_player(self, export):
        assert all(x["player_id"] is not None for x in export["pool"] if x["rating_2026"] is not None)

    def test_every_fbs_team_has_a_row(self, export):
        teams = json.loads((APP_DATA / "teams.json").read_text(encoding="utf-8"))
        assert set(export["teams"]) == {str(t["id"]) for t in teams}

    def test_team_counts_add_up_to_the_pool(self, export):
        assert sum(t["out"] for t in export["teams"].values()) == export["portal"]["from_fbs"]

    def test_careers_are_the_slim_season_rows(self, export):
        """v4.50: a portal row's earlier seasons are exactly his rows in the slim season files, 2020 to the season before 2026."""
        linked = [x for x in export["pool"] if x["player_id"] is not None]
        assert all("career" in x for x in linked) and not any("career" in x for x in export["pool"] if x["player_id"] is None)
        want = {}
        for path in sorted(APP_DATA.glob("players_slim_[0-9]*.json")):
            season = int(path.stem.rsplit("_", 1)[1])
            if not o28.CAREER_FIRST_SEASON <= season < o28.ROSTER_SEASON:
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
            at = {f: i for i, f in enumerate(doc["fields"])}
            for row in doc["rows"]:
                want.setdefault(row[at["id"]], []).append([None if row[at[f]] == "~" else row[at[f]] for f in o28.CAREER_FIELDS])
        for x in linked:
            assert x["career"] == sorted(want.get(x["player_id"], []), key=lambda r: r[0]), x["name"]
        assert all(r[0] >= o28.CAREER_FIRST_SEASON for x in linked for r in x["career"])


class TestProjections:
    """v4.54: each linked portal row carries its projection for the cycle, and only for the cycle."""

    def _traj(self, tmp_path, season):
        doc = {"_meta": {"predicts_season": season}, "predictions": [
            {"player_id": 7, "predicted_ovr": 81.24, "proj_low": 72.0, "proj_high": 90.1, "current_ovr": 78.0,
             "trajectory_label": "steady", "confidence": "high"},
            {"player_id": 8, "predicted_ovr": None}]}
        (tmp_path / "trajectory.json").write_text(json.dumps(doc), encoding="utf-8")

    def test_a_trajectory_for_the_cycle_gives_five_fields_per_player(self, tmp_path):
        self._traj(tmp_path, o28.CYCLE)
        out = o28.projections(o28.CYCLE, tmp_path)
        assert out == {7: [81.2, 72.0, 90.1, 78.0, "steady", "high"]}

    def test_a_trajectory_for_another_season_gives_none(self, tmp_path):
        self._traj(tmp_path, o28.CYCLE - 1)
        assert o28.projections(o28.CYCLE, tmp_path) == {}

    def test_the_shipped_file_carries_projections_that_match_trajectory(self):
        traj = json.loads((APP_DATA / "trajectory.json").read_text(encoding="utf-8"))
        if traj["_meta"]["predicts_season"] != o28.CYCLE:
            pytest.skip("trajectory.json does not predict the cycle yet")
        by = {x["player_id"]: x for x in traj["predictions"]}
        doc = json.loads((APP_DATA / f"offseason_{o28.CYCLE}.json").read_text(encoding="utf-8"))
        rows = [x for x in doc["pool"] if "proj" in x]
        assert len(rows) == doc["portal"]["projected"] > 0
        for x in rows:
            assert x["player_id"] in by and abs(x["proj"][0] - by[x["player_id"]]["predicted_ovr"]) < 0.06



def test_team_projections_are_one_file_per_team_holding_only_its_projected_players(tmp_path):
    """v4.56: projections_{CYCLE}/{team_id}.json for the 2027 depth chart; nothing is written when there is no projection."""
    rosters = {13: [{"player_id": 1}, {"player_id": 2}], 14: [{"player_id": 3}]}
    proj = {1: [80.0, 72.0, 88.0, 78.0, "steady", "high"], 3: [70.0, 60.0, 80.0, 69.0, None, "low"]}
    assert o28.write_team_projections(rosters, proj, tmp_path) == 2
    got = json.loads((tmp_path / f"projections_{o28.CYCLE}" / "13.json").read_text(encoding="utf-8"))
    assert got == {"1": [80.0, 72.0, 88.0, 78.0, "steady", "high"]}
    assert o28.write_team_projections(rosters, {}, tmp_path / "none") == 0 and not (tmp_path / "none").exists()
