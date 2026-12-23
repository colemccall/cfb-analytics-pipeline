"""Game win probability: the chance the home team wins, from what was known before kickoff, backtested against the market.

The model (v1)
    Before each week of a season, the opponent-strength solve (utils/opponent_strength.solve, the same points-above-average
    solve the results reading and the game grades use) is re-run on that season's games played BEFORE the week. Last
    season's final solve is the prior. A game's features are the two strength gaps (home minus away, in points) and a home
    flag; early in the season the current gap is trusted less, through an interaction with the share of the season played:

        logit P(home wins) = b_home·home + b_prior·gap_prior + b_cur·gap_cur + b_prior_t·gap_prior·t + b_cur_t·gap_cur·t
        t = min(weeks played before this game, 10) / 10

    Five coefficients, fitted on 2014-2020 and scored on 2021-2025 without refitting. No game's own result, or any later
    game, enters its probability.

Benchmarks, on the same games
    home team always   P = the training home-win rate at a non-neutral site, 0.5 at a neutral one (the dumb baseline)
    market             the closing spread (consensus, else the median across providers) through a one-parameter logistic
                       fitted on 2014-2020 (pregame information we do not have: injuries, weather, line movement)
    CFBD pregame WP    pregame_wp.json, the data provider's own published probability, used as given

Gate (docs/PLAN_2026-12_NEXT_FEATURES.md item 1, ARCHITECTURE_REVIEW §6 item 10): beats home-team-always on Brier out of
sample; calibration within ±5 points in every bin with 50 or more games; the market comparison published whatever it shows.
Placebo: the gaps shuffled among games of the same season and week must fall to the home-team baseline.

Outputs (app data/): game_probability_backtest.json (metrics, calibration bins, coefficients) and
game_probability_{season}.json (each scheduled game of the season with both teams known, with its probability).

    python scripts/25_game_probability.py [--season 2026]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from utils import opponent_strength as ostr  # noqa: E402
from utils.game_grades import conf_lookup  # noqa: E402
from utils.store import fill_shutouts  # noqa: E402

APP_DATA = ROOT.parent / "cfb-analytics-app" / "data"
TRAIN = range(2014, 2021)
TEST = range(2021, 2026)
TRUST_WEEKS = 10            # the current-season gap reaches full weight after this many weeks
FEATURES = ["home", "gap_prior", "gap_cur", "gap_prior_t", "gap_cur_t"]
CAL_BINS = 10
CAL_MIN_GAMES = 50
CAL_TOLERANCE = 0.05
SEED = 20261222


# ── metrics ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def brier(p, y) -> float:
    """Mean squared error of probabilities against 0/1 outcomes."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def log_loss(p, y, eps: float = 1e-6) -> float:
    """Mean negative log-likelihood of 0/1 outcomes; probabilities clipped away from 0 and 1."""
    p, y = np.clip(np.asarray(p, float), eps, 1 - eps), np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def accuracy(p, y) -> float:
    """Share of games where the side given more than 50% won (a 50% call counts as half)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean(np.where(p == 0.5, 0.5, (p > 0.5) == (y == 1))))


def calibration(p, y, bins: int = CAL_BINS) -> list[dict]:
    """Equal-width probability bins: games, mean prediction and observed home-win rate in each."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    out = []
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        m = (p >= lo) & ((p < hi) if i < bins - 1 else (p <= hi))
        n = int(m.sum())
        out.append({"lo": lo, "hi": hi, "n": n, "pred": round(float(p[m].mean()), 4) if n else None,
                    "obs": round(float(y[m].mean()), 4) if n else None})
    return out


def worst_bin_gap(cal: list[dict], min_games: int = CAL_MIN_GAMES) -> float | None:
    """The largest |observed - predicted| across bins with at least min_games games."""
    gaps = [abs(b["obs"] - b["pred"]) for b in cal if b["n"] >= min_games]
    return max(gaps) if gaps else None


def sigmoid(z):
    """Logistic function."""
    return 1.0 / (1.0 + np.exp(-np.asarray(z, float)))


def fit_logistic(X: np.ndarray, y: np.ndarray, l2: float = 1e-3, iters: int = 50) -> np.ndarray:
    """Logistic regression with no intercept, by Newton's method with a small ridge. Returns the coefficients."""
    X, y = np.asarray(X, float), np.asarray(y, float)
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        p = sigmoid(X @ b)
        g = X.T @ (p - y) + l2 * b
        H = (X * (p * (1 - p))[:, None]).T @ X + l2 * np.eye(X.shape[1])
        step = np.linalg.solve(H, g)
        b -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    return b


# ── data ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _load(name: str) -> pd.DataFrame:
    """A raw table as a DataFrame."""
    return pd.DataFrame(json.loads((ROOT / "data" / "raw" / name).read_text(encoding="utf-8")))


def week_index(games: pd.DataFrame) -> pd.Series:
    """A game's position in its season for the 'before' rule: the regular-season week, and every postseason game after the
    last regular week (postseason weeks restart at 1 in the source)."""
    last = games[games["season_type"] == "regular"].groupby("season")["week"].max()
    post = games["season_type"] == "postseason"
    return pd.Series(np.where(post, games["season"].map(last).fillna(15) + 1, games["week"]), index=games.index)


def strength_table(games: list[dict], conf_of, team_ids) -> dict:
    """{team_id: off + dfn} from one solve; FCS under ostr.FCS."""
    s = ostr.solve(games, conf_of, team_ids)
    return {t: v["off"] + v["dfn"] for t, v in s.items()}


def pregame_features(games: pd.DataFrame, seasons, team_ids, conf_for_season) -> pd.DataFrame:
    """One row per game in `seasons` with both strength gaps taken from games strictly before its week."""
    games = games.copy()
    games["widx"] = week_index(games)
    scored = games["home_score"].notna() & games["away_score"].notna()
    rows = []
    for season in seasons:
        conf_of = conf_for_season(season)
        prev = games[(games["season"] == season - 1) & scored].to_dict("records")
        prior = strength_table(prev, conf_of, team_ids) if prev else {}
        cur_games = games[games["season"] == season]
        for w in sorted(cur_games["widx"].unique()):
            before = cur_games[(cur_games["widx"] < w) & scored.loc[cur_games.index]].to_dict("records")
            cur = strength_table(before, conf_of, team_ids) if before else {}
            weeks_done = int(cur_games.loc[cur_games["widx"] < w, "widx"].nunique())
            t = min(weeks_done, TRUST_WEEKS) / TRUST_WEEKS
            for g in cur_games[cur_games["widx"] == w].to_dict("records"):
                h, a = g["home_team_id"], g["away_team_id"]
                hk = int(h) if pd.notna(h) else ostr.FCS
                ak = int(a) if pd.notna(a) else ostr.FCS
                gp = prior.get(hk, prior.get(ostr.FCS, 0.0)) - prior.get(ak, prior.get(ostr.FCS, 0.0)) if prior else 0.0
                gc = cur.get(hk, cur.get(ostr.FCS, 0.0)) - cur.get(ak, cur.get(ostr.FCS, 0.0)) if cur else 0.0
                home = 0.0 if g.get("neutral_site") is True else 1.0
                y = None
                if pd.notna(g["home_score"]) and pd.notna(g["away_score"]) and g["home_score"] != g["away_score"]:
                    y = 1.0 if g["home_score"] > g["away_score"] else 0.0
                rows.append({"game_id": int(g["id"]), "cfb_id": g.get("cfb_api_id"), "season": season, "week": g["week"],
                             "season_type": g["season_type"], "widx": w, "home_id": hk, "away_id": ak,
                             "home_name": g.get("home_team_name"), "away_name": g.get("away_team_name"),
                             "both_fbs": pd.notna(h) and pd.notna(a), "home": home, "t": t,
                             "gap_prior": gp, "gap_cur": gc, "gap_prior_t": gp * t, "gap_cur_t": gc * t,
                             "game_date": g.get("game_date"), "y": y})
    return pd.DataFrame(rows)


def market_spreads(lines: pd.DataFrame) -> pd.Series:
    """{cfb game id: home spread} - consensus where a consensus row exists, else the median across providers."""
    lines = lines.dropna(subset=["spread", "game_cfb_id"]).copy()
    lines["game_cfb_id"] = lines["game_cfb_id"].astype("int64")
    cons = lines[lines["provider"].fillna("").str.lower() == "consensus"].groupby("game_cfb_id")["spread"].first()
    med = lines.groupby("game_cfb_id")["spread"].median()
    return cons.combine_first(med)


def placebo_shuffle(df: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    """The gap features shuffled among games of the same season and week (home flag and t kept): breaks which teams met."""
    rng = np.random.default_rng(seed)
    out = df.copy()
    for _, idx in out.groupby(["season", "widx"]).groups.items():
        idx = np.asarray(list(idx))
        perm = rng.permutation(idx)
        for c in ("gap_prior", "gap_cur"):
            out.loc[idx, c] = df.loc[perm, c].values
    out["gap_prior_t"] = out["gap_prior"] * out["t"]
    out["gap_cur_t"] = out["gap_cur"] * out["t"]
    return out


def score(name: str, p, y) -> dict:
    """The metric block for one method."""
    cal = calibration(p, y)
    return {"method": name, "n": int(len(y)), "brier": round(brier(p, y), 4), "log_loss": round(log_loss(p, y), 4),
            "accuracy": round(accuracy(p, y), 4), "worst_bin_gap": None if worst_bin_gap(cal) is None else round(worst_bin_gap(cal), 4),
            "calibration": cal}


def main() -> None:
    """Build features, fit on 2014-2020, score 2021-2025 against the benchmarks and the placebo, and write the exports."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--season", type=int, default=2026, help="the season whose scheduled games get probabilities")
    args = ap.parse_args()

    games = fill_shutouts(_load("games.json"))
    teams = _load("teams.json")
    team_ids = [int(t) for t in teams["id"]]
    confs = {}

    def conf_for_season(season):
        if season not in confs:
            confs[season] = conf_lookup(ROOT / "data", season, teams)
        return confs[season]

    seasons = sorted(set(TRAIN) | set(TEST) | {args.season})
    print(f"building pregame features for {seasons[0]}-{seasons[-1]} ...", flush=True)
    feats = pregame_features(games, seasons, team_ids, conf_for_season)
    fb = feats[feats["both_fbs"] & feats["y"].notna()].copy()

    tr, te = fb[fb["season"].isin(TRAIN)], fb[fb["season"].isin(TEST)]
    coef = fit_logistic(tr[FEATURES].values, tr["y"].values)
    te = te.assign(p_model=sigmoid(te[FEATURES].values @ coef))

    home_rate = float(tr.loc[tr["home"] == 1, "y"].mean())
    te["p_home"] = np.where(te["home"] == 1, home_rate, 0.5)

    spreads = market_spreads(_load("betting_lines.json"))
    fb["spread"] = fb["cfb_id"].map(lambda c: spreads.get(int(c)) if pd.notna(c) else None).astype(float)
    trm = fb[fb["season"].isin(TRAIN) & fb["spread"].notna()]
    k_mkt = float(fit_logistic((-trm["spread"].values)[:, None], trm["y"].values)[0])
    te["spread"] = fb.loc[te.index, "spread"]
    te["p_market"] = sigmoid(-k_mkt * te["spread"])

    wp = _load("pregame_wp.json").dropna(subset=["gameId"])
    wpm = dict(zip(wp["gameId"].astype("int64"), wp["homeWinProbability"].astype(float)))
    te["p_cfbd"] = te["cfb_id"].map(lambda c: wpm.get(int(c)) if pd.notna(c) else None).astype(float)

    # Two placebos. Refit: the model fitted on training games whose gaps were shuffled within the week, so it never learns
    # which teams met - it must fall to the home-team baseline. Scored: the real coefficients on shuffled test gaps - real
    # signal on the wrong games must score worse than home-team-always.
    coef_pl = fit_logistic(placebo_shuffle(tr)[FEATURES].values, tr["y"].values)
    te["p_placebo_refit"] = sigmoid(te[FEATURES].values @ coef_pl)
    te["p_placebo"] = sigmoid(placebo_shuffle(te)[FEATURES].values @ coef)

    all_test = [score("model", te["p_model"], te["y"]), score("home team always", te["p_home"], te["y"]),
                score("placebo, refit on shuffled gaps", te["p_placebo_refit"], te["y"]),
                score("placebo, real fit on shuffled gaps", te["p_placebo"], te["y"])]
    common = te[te["p_market"].notna() & te["p_cfbd"].notna()]
    on_common = [score(n, common[c], common["y"]) for n, c in (("model", "p_model"), ("home team always", "p_home"),
                                                                ("market (closing spread)", "p_market"), ("CFBD pregame WP", "p_cfbd"))]
    by_season = []
    for s, g in te.groupby("season"):
        by_season.append({"season": int(s), "n": int(len(g)), "model": round(brier(g["p_model"], g["y"]), 4),
                          "home": round(brier(g["p_home"], g["y"]), 4)})
    post = te[te["season_type"] == "postseason"]
    gate = {
        "beats_home_on_brier": all_test[0]["brier"] < all_test[1]["brier"],
        "calibration_within_5_points": (all_test[0]["worst_bin_gap"] or 1) <= CAL_TOLERANCE,
        "placebo_refit_falls_to_home": abs(all_test[2]["brier"] - all_test[1]["brier"]) <= 0.005,
        "placebo_scored_is_worse_than_home": all_test[3]["brier"] > all_test[1]["brier"],
    }
    pc = post[post["p_market"].notna()]
    post_cmp = [score(n, pc[c], pc["y"]) for n, c in (("model", "p_model"), ("home team always", "p_home"),
                                                       ("market (closing spread)", "p_market"))] if len(pc) else []
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "train": [TRAIN[0], TRAIN[-1]],
           "test": [TEST[0], TEST[-1]], "features": FEATURES, "coefficients": [round(float(c), 5) for c in coef],
           "trust_weeks": TRUST_WEEKS, "home_rate_train": round(home_rate, 4), "market_k": round(k_mkt, 5),
           "games": {"train": int(len(tr)), "test": int(len(te)), "test_common": int(len(common)), "test_postseason": int(len(post))},
           "all_test_games": all_test, "games_with_every_benchmark": on_common, "by_season": by_season,
           "postseason": score("model, postseason only", post["p_model"], post["y"]) if len(post) else None,
           "postseason_with_market": post_cmp,
           "gate": gate}
    APP_DATA.mkdir(parents=True, exist_ok=True)
    (APP_DATA / "game_probability_backtest.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")

    cur = feats[(feats["season"] == args.season) & feats["both_fbs"]].copy()
    cur["p_home"] = sigmoid(cur[FEATURES].values @ coef)
    upcoming = cur[cur["y"].isna()]
    out = {"season": args.season, "generated_at": doc["generated_at"], "model": "game-probability v1",
           "games": [{"game_id": int(r.game_id), "season_type": r.season_type, "week": int(r.week), "date": r.game_date,
                      "home_id": int(r.home_id), "away_id": int(r.away_id), "home": r.home_name, "away": r.away_name,
                      "neutral": r.home == 0, "p_home": round(float(r.p_home), 4), "played": r.y is not None and not pd.isna(r.y),
                      "home_won": None if pd.isna(r.y) else bool(r.y)}
                     for r in cur.itertuples()]}
    (APP_DATA / f"game_probability_{args.season}.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    for blk in all_test + on_common:
        print(f"  {blk['method']:<42} n={blk['n']:>5}  Brier {blk['brier']:.4f}  log loss {blk['log_loss']:.4f}  "
              f"acc {blk['accuracy']:.3f}  worst bin {blk['worst_bin_gap']}")
    for blk in post_cmp:
        print(f"  POSTSEASON {blk['method']:<31} n={blk['n']:>5}  Brier {blk['brier']:.4f}  acc {blk['accuracy']:.3f}")
    print(f"  coefficients {dict(zip(FEATURES, doc['coefficients']))}; gate {gate}")
    print(f"  {args.season}: {len(cur)} games, {len(upcoming)} not yet played")


if __name__ == "__main__":
    main()
