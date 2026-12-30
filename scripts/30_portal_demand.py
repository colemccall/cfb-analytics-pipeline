"""30 — Portal demand: where a portal entrant lands (a Power school, a Group of Five school, or no FBS school), predicted from
his production and his recruiting, and tested against where every 2021-2026 entrant actually went.

docs/PLAN_2027_PORTAL_MARKET.md §2a. "What a player is seeking" has no ground truth; where he landed does. The model is a
multinomial logistic regression on a handful of named inputs, trained on the 2021-2024 cycles and scored on 2025 and 2026, which
it never saw. It must beat the strongest of three baselines on both test cycles (log loss), and its pedigree and production inputs
are each shuffled across players to show which of them does the work. Only then is the model refit on 2021-2026 and used to read
the 2027 entrants.

    python scripts/30_portal_demand.py            # test, then write data/portal_demand_2027.json when the gate holds
    python scripts/30_portal_demand.py --report   # test only, write nothing

Inputs, every one known before the player commits: origin level, his last-season rating, whether that rating is built from his
own games, games played, his best earlier rating, stars and composite, years since his recruiting class, position group. A missing
input is unknown, never zero: each has its own missing flag.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.store import read_raw  # noqa: E402
from utils.results_rating import power_teams  # noqa: E402

APP_DATA = Path(__file__).parent.parent.parent / "cfb-analytics-app" / "data"
OUT_PATH = APP_DATA / "portal_demand_2027.json"
TRAIN = (2021, 2024)
TEST = (2025, 2026)
CYCLE = 2027
CLASSES = ["P4", "G5", "none"]                  # where he landed: a Power school, a Group of Five school, no FBS school
GROUPS = ["QB", "RB", "WR", "TE", "OL", "DL", "EDGE", "LB", "CB", "S", "DB", "K", "P", "ATH"]
PLACEBO_DRAWS = 20
SEED = 20261230
C_REG = 1.0
WITHDREW: Counter = Counter()      # by cycle: no FBS destination recorded and back on his own roster the next season (left out)
RELABELLED: Counter = Counter()    # by cycle: no FBS destination recorded and on another FBS roster the next season (that level)


def load_slim() -> dict:
    """{(player_id, season): row dict} from the app's slim season files: team_id, group, class year, stars, games, rating, basis."""
    out = {}
    for path in sorted(APP_DATA.glob("players_slim_[0-9]*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        at = {f: i for i, f in enumerate(doc["fields"])}
        for row in doc["rows"]:
            g = lambda f: None if row[at[f]] == "~" else row[at[f]]  # noqa: E731
            out[(g("id"), g("season"))] = {"team_id": g("team_id"), "group": g("position_group"), "class_year": g("class_year"),
                                           "stars": g("stars"), "games": g("games_played"), "rating": g("overall_rating"),
                                           "basis": g("rating_basis"), "name": g("name")}
    return out


def load_levels() -> dict:
    """{(team_id, season): "P4" | "G5"} for every FBS team-season, from team_history and the shared power-conference rule."""
    teams = read_raw("teams")
    names = dict(zip(teams["id"].astype(int), teams["school"]))
    history = json.loads((APP_DATA / "team_history.json").read_text(encoding="utf-8"))
    conf = {(int(t), int(row["season"])): row.get("conference") for t, rows in history.items() for row in rows}
    level = {}
    for season in sorted({s for _, s in conf}):
        ids = [t for (t, s) in conf if s == season]
        big = power_teams(ids, lambda t, s=season: conf.get((int(t), s)), season, names)
        for t in ids:
            level[(t, season)] = "P4" if t in big else "G5"
    for t in names:                                  # the cycle being read: its teams sit where they sat in the season before
        if (t, CYCLE - 1) in level:
            level[(t, CYCLE)] = level[(t, CYCLE - 1)]
    return level


def load_recruiting() -> dict:
    """{player_id: (stars, composite, recruit_year)}, his highest-composite recruiting row (a re-recruited junior-college player
    has two)."""
    r = read_raw("recruiting")
    out = {}
    for x in r.itertuples(index=False):
        if x.player_id != x.player_id:
            continue
        pid = int(x.player_id)
        comp = x.composite_score if x.composite_score == x.composite_score else None
        prev = out.get(pid)
        if prev is None or (comp or 0) > (prev[1] or 0):
            out[pid] = (x.stars if x.stars == x.stars else None, comp, int(x.recruit_year))
    return out


def features(pid: int, year: int, origin: str, slim: dict, recruits: dict) -> dict | None:
    """The named inputs for a player entering the portal in `year` (he played `year - 1` at a school of level `origin`), or None
    when he has no roster row the season before."""
    last = slim.get((pid, year - 1))
    if last is None:
        return None
    earlier = [slim[(pid, s)]["rating"] for s in range(year - 7, year - 1) if (pid, s) in slim and slim[(pid, s)]["rating"] is not None]
    stars, comp, ry = recruits.get(pid, (None, None, None))
    stars = stars if stars is not None else last["stars"]
    return {"origin_p4": origin == "P4", "rating": last["rating"], "production": last["basis"] == "production",
            "games": last["games"], "peak": max(earlier) if earlier else None, "stars": stars, "composite": comp,
            "years_in": (year - ry) if ry else None, "group": last["group"], "class_year": last["class_year"]}


def vector(f: dict, shuffle: dict | None = None) -> list:
    """The design row: each numeric input with a missing flag (missing is 0 with the flag set, never a fabricated value), position
    one-hots, and the two origin interactions."""
    f = {**f, **(shuffle or {})}
    def num(v, scale, centre=0.0):
        return [0.0, 1.0] if v is None else [(float(v) - centre) / scale, 0.0]
    p4 = 1.0 if f["origin_p4"] else 0.0
    rating = num(f["rating"], 10, 70)
    stars = num(f["stars"], 1, 3)
    row = [p4, *rating, 1.0 if f["production"] else 0.0, *num(f["games"], 5, 6), *num(f["peak"], 10, 70), *stars,
           *num(f["composite"], 0.05, 0.85), *num(f["years_in"], 1, 2), *num(f["class_year"], 1, 2),
           p4 * rating[0], p4 * stars[0]]
    row += [1.0 if f["group"] == g else 0.0 for g in GROUPS]
    return row


FEATURE_NAMES = ["origin P4", "rating", "rating missing", "rated on own games", "games", "games missing", "earlier peak",
                 "earlier peak missing", "stars", "stars missing", "composite", "composite missing", "years since class",
                 "years since class missing", "class year", "class year missing", "rating × origin P4", "stars × origin P4"] + \
                [f"pos {g}" for g in GROUPS]
PEDIGREE = ("stars", "composite", "years_in")
PRODUCTION = ("rating", "production", "games", "peak")


def build_history(slim: dict, level: dict, recruits: dict) -> list[dict]:
    """Every 2021-2026 portal entry from an FBS school with a roster row the season before, his inputs and where he landed."""
    t = read_raw("transfers")
    rows, seen = [], set()
    for x in t.itertuples(index=False):
        if x.player_id != x.player_id or x.from_team_id != x.from_team_id:
            continue
        pid, year, a = int(x.player_id), int(x.transfer_year), int(x.from_team_id)
        if not (TRAIN[0] <= year <= TEST[1]) or (pid, year) in seen or (a, year - 1) not in level:
            continue
        f = features(pid, year, level[(a, year - 1)], slim, recruits)
        if f is None or slim[(pid, year - 1)]["team_id"] != a:
            continue
        seen.add((pid, year))
        b = int(x.to_team_id) if x.to_team_id == x.to_team_id else None
        landed = level.get((b, year), "none") if b is not None else "none"
        if landed == "none":
            # The portal record has no FBS destination; his next season's roster settles it. Back on his own roster: he withdrew and
            # never tested the market, so he is left out. On another FBS roster: he landed there and the record missed it.
            nxt = slim.get((pid, year))
            if nxt is not None and nxt["team_id"] == a:
                WITHDREW[year] += 1
                continue
            if nxt is not None and (nxt["team_id"], year) in level:
                b, landed = nxt["team_id"], level[(nxt["team_id"], year)]
                RELABELLED[year] += 1
        rows.append({"pid": pid, "year": year, "from": a, "to": b, "origin": level[(a, year - 1)], "landed": landed, "f": f})
    return rows


def fit(rows, shuffle_block=None, rng=None):
    """Fits the multinomial model on rows; `shuffle_block` names inputs moved together across players (the placebo)."""
    X = design(rows, shuffle_block, rng)
    y = [CLASSES.index(r["landed"]) for r in rows]
    scaler = StandardScaler().fit(X)
    model = LogisticRegression(C=C_REG, max_iter=2000).fit(scaler.transform(X), y)
    return scaler, model


def design(rows, shuffle_block=None, rng=None):
    """The design matrix; with a block named, each row takes that block of inputs from a randomly chosen other row (whole blocks,
    missing flags included, so which players have a value is shuffled too, not only the values)."""
    if not shuffle_block:
        return np.array([vector(r["f"]) for r in rows])
    order = rng.permutation(len(rows))
    return np.array([vector(r["f"], {k: rows[j]["f"][k] for k in shuffle_block}) for r, j in zip(rows, order)])


def shares(rows) -> np.ndarray:
    """The share of rows landing at each level, in CLASSES order."""
    return np.array([np.mean([r["landed"] == k for r in rows]) for k in CLASSES])


def prior_shift(P, train_rows, prior_rows):
    """Re-weights probabilities from the training cycles' landing shares to those of the latest finished cycle (a label-shift
    correction): each cycle more entrants land somewhere (no FBS school: 38% in 2021, 31% over 2021-2024, 17% in 2026), and a model fitted on
    the earlier cycles carries their share forward. The latest cycle is known before the next one opens."""
    w = shares(prior_rows) / shares(train_rows)
    Q = P * w
    return Q / Q.sum(axis=1, keepdims=True)


def predict(scaler, model, rows, shuffle_block=None, rng=None):
    """Class probabilities, columns in CLASSES order."""
    return model.predict_proba(scaler.transform(design(rows, shuffle_block, rng)))


def scores(P, rows) -> dict:
    """Log loss, multiclass Brier and accuracy of probabilities P against where the rows landed."""
    y = np.array([CLASSES.index(r["landed"]) for r in rows])
    onehot = np.eye(len(CLASSES))[y]
    P = np.clip(P, 1e-6, 1)
    return {"n": len(rows), "log_loss": round(float(-np.mean(np.log(P[np.arange(len(y)), y]))), 4),
            "brier": round(float(np.mean(np.sum((P - onehot) ** 2, axis=1))), 4),
            "accuracy": round(float(np.mean(P.argmax(1) == y)), 4)}


def baseline_origin(train, rows):
    """Baseline 1, "same level as he left": the training share landing at each level, by origin level."""
    share = {}
    for o in ("P4", "G5"):
        c = Counter(r["landed"] for r in train if r["origin"] == o)
        n = sum(c.values())
        share[o] = [c[k] / n for k in CLASSES]
    return np.array([share[r["origin"]] for r in rows])


def baseline_rating(train, rows, with_origin):
    """Baselines 2 and 3: his rating alone (with its missing flag), then rating and origin level."""
    def X(rs):
        return np.array([[*(([0.0, 1.0]) if r["f"]["rating"] is None else [(r["f"]["rating"] - 70) / 10, 0.0]),
                          *([1.0 if r["origin"] == "P4" else 0.0] if with_origin else [])] for r in rs])
    m = LogisticRegression(max_iter=2000).fit(X(train), [CLASSES.index(r["landed"]) for r in train])
    return m.predict_proba(X(rows))


def calibration(P, rows, k=0) -> list:
    """Predicted against actual share landing at CLASSES[k], in five bins of equal count."""
    p = P[:, k]
    y = np.array([r["landed"] == CLASSES[k] for r in rows], dtype=float)
    order = np.argsort(p)
    out = []
    for chunk in np.array_split(order, 5):
        out.append({"predicted": round(float(p[chunk].mean()), 3), "actual": round(float(y[chunk].mean()), 3), "n": int(len(chunk))})
    return out


def evaluate(history):
    """The out-of-sample test: the model and three baselines on each test cycle, the two placebos, calibration of P(Power)."""
    train = [r for r in history if TRAIN[0] <= r["year"] <= TRAIN[1]]
    report = {"train": {"cycles": list(TRAIN), "n": len(train), "landed": dict(Counter(r["landed"] for r in train))}, "test": {}}
    scaler, model = fit(train)
    last = [r for r in history if r["year"] == TRAIN[1]]
    rng = np.random.default_rng(SEED)
    for year in range(TEST[0], TEST[1] + 1):
        test = [r for r in history if r["year"] == year]
        raw = predict(scaler, model, test)
        P = prior_shift(raw, train, last)
        entry = {"landed": dict(Counter(r["landed"] for r in test)), "model": scores(P, test), "model_unshifted": scores(raw, test),
                 "bias_predicted_minus_actual": dict(zip(CLASSES, np.round(P.mean(0) - shares(test), 3).tolist())),
                 "same_level": scores(baseline_origin(train, test), test),
                 "rating_alone": scores(baseline_rating(train, test, False), test),
                 "rating_and_origin": scores(baseline_rating(train, test, True), test),
                 "calibration_p4": calibration(P, test)}
        for name, block in (("shuffled_pedigree", PEDIGREE), ("shuffled_production", PRODUCTION)):
            draws = []
            for _ in range(PLACEBO_DRAWS):
                s2, m2 = fit(train, block, rng)
                draws.append(scores(prior_shift(predict(s2, m2, test, block, rng), train, last), test)["log_loss"])
            entry[name] = {"log_loss_mean": round(float(np.mean(draws)), 4), "log_loss_min": round(float(np.min(draws)), 4),
                           "draws": PLACEBO_DRAWS}
        report["test"][str(year)] = entry
    best_base = {y: min(e[k]["log_loss"] for k in ("same_level", "rating_alone", "rating_and_origin")) for y, e in report["test"].items()}
    report["gate"] = {"beats_every_baseline_both_cycles": all(e["model"]["log_loss"] < best_base[y] for y, e in report["test"].items()),
                      "best_baseline_log_loss": best_base}
    return report


def rehearsal(history):
    """The refit as it is used, one cycle earlier: train on 2021-2025, read 2026. Its bias by level is what the 2027 reading carries."""
    train = [r for r in history if r["year"] < TEST[1]]
    test = [r for r in history if r["year"] == TEST[1]]
    s, m = fit(train)
    P = prior_shift(predict(s, m, test), train, [r for r in history if r["year"] == TEST[1] - 1])
    bias = {k: round(float(P[:, i].mean() - np.mean([r["landed"] == k for r in test])), 3) for i, k in enumerate(CLASSES)}
    return {"train": [TRAIN[0], TEST[1] - 1], "test": TEST[1], **scores(P, test), "bias_predicted_minus_actual": bias,
            "calibration_p4": calibration(P, test)}, P, test


def misses(P, rows, names, k=10) -> dict:
    """The largest misses of the rehearsal, published beside the hits: high P(Power) who landed at no FBS school, low P(Power) who
    landed at a Power school."""
    def row(i):
        r = rows[i]
        return [r["pid"], names.get(r["pid"]), r["f"]["group"], r["from"], r["to"], round(float(P[i, 0]), 3), r["landed"]]
    p4 = P[:, 0]
    high_none = [i for i in np.argsort(-p4) if rows[i]["landed"] == "none"][:k]
    low_p4 = [i for i in np.argsort(p4) if rows[i]["landed"] == "P4"][:k]
    hits = [i for i in np.argsort(-p4) if rows[i]["landed"] == "P4"][:k]
    return {"fields": ["player_id", "name", "group", "from", "to", "p_power", "landed"],
            "high_power_landed_nowhere": [row(i) for i in high_none], "low_power_landed_power": [row(i) for i in low_p4],
            "highest_power_landed_power": [row(i) for i in hits]}


READ_FINISHED = {"n": 0}          # v4.54: how many readings used the finished 2026 rating (set by read_pool)


def finished_ratings(season: int = CYCLE - 1) -> dict:
    """{player_id: (rating, basis)} for `season` from the ratings store (engine edge) when that season has been rated as finished,
    else {}. v4.54: the history's inputs are finished-season ratings (the slim files), so a 2027 entrant is read on the same scale;
    his live rating to date runs 3.48 higher on average (1,164 entrants rated both ways)."""
    from utils.store import read_ratings
    r = read_ratings("edge")
    r = r[(r["season"] == season) & r["overall_rating"].notna()]
    if r.empty:
        return {}
    ps = read_raw("player_seasons")
    ps = ps[ps["season"] == season]
    pid = dict(zip(ps["id"], ps["player_id"]))
    return {pid[a]: (float(b), c) for a, b, c in zip(r["player_season_id"], r["overall_rating"], r["rating_basis"]) if a in pid}


def pool_features(x: dict, recruits: dict, final: dict | None = None) -> dict:
    """The same inputs for a 2027 entrant, from the portal file: his 2026 rating and games, his earlier seasons, stars and recruiting
    class. The rating is his finished 2026 and its basis when `final` holds him (v4.54), else his live rating to date, built from his
    own games at 3 or more (the rule the history's rating basis follows)."""
    earlier = [c[1] for c in (x.get("career") or []) if c[1] is not None]
    stars, comp, ry = recruits.get(x["player_id"], (None, None, None))
    games = x.get("games_2026")
    if final and x["player_id"] in final:
        rating, basis = final[x["player_id"]]
        return {"origin_p4": None, "rating": rating, "production": basis == "production",
                "games": games, "peak": max(earlier) if earlier else None, "stars": stars if stars is not None else x.get("stars"),
                "composite": comp, "years_in": (CYCLE - ry) if ry else None, "group": x.get("position_group"), "class_year": x.get("class_year")}
    return {"origin_p4": None, "rating": x.get("rating_2026"), "production": x.get("rating_2026") is not None and (games or 0) >= 3,
            "games": games, "peak": max(earlier) if earlier else None, "stars": stars if stars is not None else x.get("stars"),
            "composite": comp, "years_in": (CYCLE - ry) if ry else None, "group": x.get("position_group"), "class_year": x.get("class_year")}


def driver(scaler, model, f: dict) -> str:
    """What moves his P(Power) more: setting his production inputs to unknown, or his pedigree inputs. "unproven" when he has
    neither a rating nor games."""
    if f["rating"] is None and not f["games"]:
        return "unproven"
    base = predict(scaler, model, [{"f": f}])[0, 0]
    no_prod = predict(scaler, model, [{"f": {**f, "rating": None, "production": False, "games": None, "peak": None}}])[0, 0]
    no_ped = predict(scaler, model, [{"f": {**f, "stars": None, "composite": None, "years_in": None}}])[0, 0]
    return "production" if abs(base - no_prod) >= abs(base - no_ped) else "pedigree"


def read_pool(history, level, recruits):
    """Refits on every cycle 2021-2026 and reads each 2027 entrant from an FBS school who is linked to a 2026 roster:
    {player_id: [P(Power), P(Group of Five), P(no FBS school), driver]}."""
    scaler, model = fit(history)
    latest = [r for r in history if r["year"] == TEST[1]]
    doc = json.loads((APP_DATA / f"offseason_{CYCLE}.json").read_text(encoding="utf-8"))
    final = finished_ratings()
    out, skipped = {}, Counter()
    for x in doc["pool"]:
        if not x.get("player_id"):
            skipped["not linked"] += 1
            continue
        origin = level.get((x.get("from_team_id"), CYCLE - 1))
        if origin is None:
            skipped["not from an FBS school"] += 1
            continue
        f = {**pool_features(x, recruits, final), "origin_p4": origin == "P4"}
        P = prior_shift(predict(scaler, model, [{"f": f}]), history, latest)[0]
        out[str(x["player_id"])] = [round(float(v), 3) for v in P] + [driver(scaler, model, f)]
    coef = model.coef_ / 1.0                      # standardized inputs: one unit is one standard deviation
    READ_FINISHED["n"] = sum(1 for k in out if int(k) in final)
    return out, dict(skipped), {CLASSES[k]: dict(sorted(zip(FEATURE_NAMES, np.round(coef[k], 3).tolist()), key=lambda kv: -abs(kv[1]))[:8])
                                for k in range(len(CLASSES))}


def main():
    """Tests the model out of sample; when the gate holds and --report is not given, refits on 2021-2026 and reads the 2027 pool."""
    slim, level, recruits = load_slim(), load_levels(), load_recruiting()
    history = build_history(slim, level, recruits)
    report = evaluate(history)
    rehearse, P, rows = rehearsal(history)
    report["rehearsal"] = rehearse
    names = {pid: r["name"] for (pid, _), r in slim.items()}
    report["misses"] = misses(P, rows, names)
    report["label_fixes"] = {"withdrew_left_out": dict(sorted(WITHDREW.items())), "relabelled_from_roster": dict(sorted(RELABELLED.items()))}
    print(json.dumps({k: v for k, v in report.items() if k != "misses"}, indent=1))
    if "--report" in sys.argv or not report["gate"]["beats_every_baseline_both_cycles"]:
        print("gate:", report["gate"])
        return
    readings, skipped, coefs = read_pool(history, level, recruits)
    meta = {"cycle": CYCLE, "classes": CLASSES, "fields": ["p_power", "p_group_of_five", "p_no_fbs", "driver"],
            "trained_on": [TRAIN[0], TEST[1]], "n_trained": len(history), "skipped": skipped, "drivers": dict(Counter(v[3] for v in readings.values())),
            "top_coefficients": coefs, "validation": report,
            "inputs_2027": {"finished_2026": READ_FINISHED["n"], "live_2026": len(readings) - READ_FINISHED["n"]}}
    OUT_PATH.write_text(json.dumps({"meta": meta, "players": readings}, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT_PATH.name} ({OUT_PATH.stat().st_size / 1024:.1f} KB): {len(readings)} readings, skipped {skipped}, drivers {meta['drivers']}")


if __name__ == "__main__":
    main()
