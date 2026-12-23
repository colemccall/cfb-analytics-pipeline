"""Single-game grades: one game read on the rating scale. Shared by the weekly replay (script 17b, regular-season weeks) and the
live run (script 17, bowl and playoff games since v4.34.2), so a POST row and a week row are graded by the same formula.

    team    margin (capped at +-MARGIN_CAP) less the home edge, plus the opponent's strength (off + dfn from the results solve),
            through the results reading's absolute anchors (script 10 results_to_ovr).
    player  the game's adjusted score as if a whole season looked like it: edge_to_ovr(sqrt(SEASON_GAMES) x score).
"""

import json
import math
from pathlib import Path

import pandas as pd

from utils import opponent_strength as ostr
from utils.seasons import REGULAR_SEASON_GAMES

MARGIN_CAP = 28.0        # the cap power uses on a game's margin (utils/results_rating.CAP)
SEASON_GAMES = REGULAR_SEASON_GAMES   # a single game is graded as one game of this many


def team_game_grade(margin: float, opp_strength: float, home_edge: float, venue: str, results_to_ovr) -> float:
    """One game as a team grade on the headline scale. venue is "home", "away" or "neutral"; home_edge is power's home edge in
    points; opp_strength is the opponent's off + dfn. The home edge is taken off a home team's margin and added to an away team's."""
    m = max(-MARGIN_CAP, min(MARGIN_CAP, float(margin)))
    m += {"home": -home_edge, "away": home_edge}.get(venue, 0.0)
    return float(results_to_ovr(m + opp_strength))


def player_game_grade(adj_score: float, position_group: str, edge_to_ovr) -> float:
    """One game's adjusted score as a rating: the whole season looking like it (sqrt(12) x the score) through the position anchors."""
    return float(edge_to_ovr(math.sqrt(SEASON_GAMES) * float(adj_score), position_group))


def conf_lookup(data_dir: Path, season: int, teams_raw: pd.DataFrame):
    """conf_of(team_id) as script 10 builds it: the season's harvested conference, else the team's current one; FCS has none."""
    cur = dict(zip(teams_raw["id"], teams_raw["conference"]))
    season_conf = {}
    path = data_dir / "raw" / "team_records.json"
    if path.exists():
        rec = pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))
        if not rec.empty:
            for r in rec[rec["season"] == season].dropna(subset=["team_id", "conference"]).itertuples():
                season_conf[int(r.team_id)] = r.conference
    return lambda t: None if t == ostr.FCS else (season_conf.get(int(t)) or cur.get(int(t)))
