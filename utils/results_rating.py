"""The power rating that ranks teams: our own team rating, a measured conference level, and results.

The team rating (script 10) says how good a team's players and stats are. It never looks at a scoreboard,
so ranked alone it put LSU first with two losses and Kansas State eighth at 3-3. A ranking has to answer
"how good are they" and "what have they done", so power has three parts, each a number of points per
game above an average FBS team, and they add:

  rating part      BETA * (team rating - mean team rating). What the team's players and stats say it should do.
  conference part  how much better or worse the team's CONFERENCE has played than its ratings say, from its
                   out-of-conference results. It is switched OFF (LAM_CONF): scored, it changes the result by
                   0.1 point of accuracy and 0.06 points of margin error, and a conference has too few
                   out-of-conference games early in a season to measure it steadily. The part stays in the
                   output, always 0, so turning it on is a constant, not a rewrite.
  results part     how much better or worse the team has played than its rating and conference predict. Each
                   game is worth its margin (capped at +-CAP) plus BONUS for a win or minus BONUS for a loss, and
                   is read against what the two teams' ratings and conferences expected. A win over a team the
                   ratings call weak, or a loss to one they call strong, moves the result part by what that
                   surprise was, not by the final score alone. Shrunk toward 0 for a team with few games (LAM).

So the schedule enters only through our own ratings and what the conferences have really done. A loss counts
(minus BONUS and the margin against the expectation), and an unbeaten team is not ranked above a team that has
played better. The constants are derived once by scripts/validate_rankings.py on 2016-2025 (leave-one-season-out,
cut after week 8, scored on every later FBS game).

Only regular-season games between two FBS teams are used.

The EARNED order (v4.27) is a second number from the same solve, not a change to power: every game is worth its margin capped at
+-EARNED_CAP plus EARNED_BONUS for a win or minus it for a loss, against the opponents played, with no rating part, in every season.
Power answers "how good are they". Earned answers "what have they done": a loss costs more and a blowout buys less. Power predicts
later games better (72.0% against 69.3% after week 10, 2016-2025), which is why it is not replaced; scripts/validate_earned_ranking.py
has the sweep the two constants came from, and says plainly that they were chosen to give the order the owner asked for.
"""

from collections import Counter, defaultdict

import numpy as np

CAP = 28.0            # margin cap, points
BONUS = 8.0           # points added to a win's value and taken from a loss's
LAM = 2.0             # ridge on a team's results part: about two games of prior
LAM_CONF = 1e9        # a conference level is OFF: measured, it adds nothing the ratings and results do not (see validate_rankings.py)
BETA = 0.98           # points per game per rating point (the slope of margin on rating gap, fitted)
EARNED_CAP = 7.0      # the earned order: a margin counts up to one touchdown
EARNED_BONUS = 12.0   # the earned order: what a win adds and a loss takes away
EARNED_LAM_TIER = 75.0       # the earned order: ridge on the one gap between power-conference teams and the rest (measured from the games)
EARNED_BIG_GAME = 1.5        # the earned order: a conference championship, bowl or playoff game counts as this many games

POWER_CONFERENCES = {"SEC", "Big Ten", "Big 12", "ACC"}
NOTRE_DAME = "Notre Dame"


def power_teams(team_ids, conf_of, season, names) -> set:
    """The power-conference teams of a season: SEC, Big Ten, Big 12, ACC and Notre Dame; the Pac-12 (Pac-10) through 2023; the Big East
    through 2012, its last season with an automatic bid to a major bowl. `names` is {team_id: school}."""
    big = set(POWER_CONFERENCES) | ({"Pac-12", "Pac-10"} if season <= 2023 else set()) | ({"Big East"} if season <= 2012 else set())
    return {int(t) for t in team_ids if conf_of(t) in big or names.get(int(t)) == NOTRE_DAME}


# The first season each league that added a championship game held one; the Big 12 also stopped for 2011-2016. Others held one throughout
# 2008-2026, except the two that never did.
TITLE_GAME_FROM = {"Mountain West": 2013, "American Athletic": 2015, "Sun Belt": 2018, "Pac-12": 2011, "Big Ten": 2011}
NO_TITLE_GAME = {"Western Athletic", "Big East", "Pac-10", "FBS Independents"}
# 2020's schedule was rewritten weekly and several leagues played other games on title weekend, so its nine are named.
TITLES_2020 = [{"Alabama", "Florida"}, {"Clemson", "Notre Dame"}, {"Ohio State", "Northwestern"}, {"Oklahoma", "Iowa State"}, {"USC", "Oregon"},
               {"Cincinnati", "Tulsa"}, {"UAB", "Marshall"}, {"Ball State", "Buffalo"}, {"San José State", "Boise State"}]


def holds_title_game(conference, season) -> bool:
    """Whether a conference played a championship game in a season (2008 on)."""
    if not conference or conference in NO_TITLE_GAME or (conference == "Big 12" and 2011 <= season <= 2016):
        return False
    return season >= TITLE_GAME_FROM.get(conference, 0)


def title_games(games, conf_of, names, season) -> set:
    """Ids of the conference championship games among one season's regular-season `games` (scheduled or played).

    The harvest has no label for them before 2022, so they are read from the schedule: in the last week a conference plays inside
    itself (from November 28 on; Army-Navy aside), a game whose two teams have between them played more games than two typical teams
    of the conference. When several games share that week, both teams must be above the typical count.
    """
    if season == 2020:
        last = {}
        for g in sorted((g for g in games if g.get("season_type") == "regular"), key=lambda g: str(g.get("game_date"))):
            pair = {names.get(g.get("home_team_id")), names.get(g.get("away_team_id"))}
            if pair in TITLES_2020:
                last[frozenset(pair)] = g.get("id")
        return set(last.values())
    count, inside = Counter(), defaultdict(list)
    for g in games:
        h, a = g.get("home_team_id"), g.get("away_team_id")
        h = int(h) if h is not None and h == h else None
        a = int(a) if a is not None and a == a else None
        if g.get("season_type") != "regular":
            continue
        for t in (h, a):
            if t is not None:
                count[t] += 1
        if h is None or a is None or {names.get(h), names.get(a)} == {"Army", "Navy"}:
            continue
        c = conf_of(h)
        if c == conf_of(a) and holds_title_game(c, season):
            inside[c].append((g.get("week") or 0, str(g.get("game_date"))[5:10], h, a, g.get("id")))
    out = set()
    for c, rows in inside.items():
        last = max(r[0] for r in rows)
        typical = float(np.median([count[t] for t in {t for r in rows for t in r[2:4]}]))
        final = [r for r in rows if r[0] == last and (r[1] >= "11-28" or r[1] < "02-01")]
        for _, _, h, a, gid in final:
            if (count[h] + count[a] > 2 * typical) if len(final) == 1 else (count[h] > typical and count[a] > typical):
                out.add(gid)
    return out


def _clean(games, team_ids):
    """Games as (home, away, margin, neutral, week, id, season type) for finished games between two teams in `team_ids`."""
    ids_ok = set(int(t) for t in team_ids)
    out = []
    for g in games:
        h, a = g.get("home_team_id"), g.get("away_team_id")
        hs, as_ = g.get("home_score"), g.get("away_score")
        if h is None or a is None or hs is None or as_ is None:
            continue
        try:
            if hs != hs or as_ != as_ or h != h or a != a:      # NaN
                continue
            h, a = int(h), int(a)
        except (TypeError, ValueError):
            continue
        if h in ids_ok and a in ids_ok:
            wk = g.get("week")
            out.append((h, a, float(hs) - float(as_), bool(g.get("neutral_site") == True),  # noqa: E712
                        int(wk) if wk is not None and wk == wk else None, g.get("id"), g.get("season_type")))
    return out


def game_value(margin: float, cap: float = CAP, bonus: float = BONUS) -> float:
    """What a game is worth to the home team: the margin capped at +-cap, plus bonus for a win, minus it for a loss."""
    sign = 1.0 if margin > 0 else -1.0 if margin < 0 else 0.0
    return max(-cap, min(cap, margin)) + bonus * sign


def power_components(games, quality, conf_of, cap=CAP, bonus=BONUS, lam=LAM, lam_conf=LAM_CONF, beta=BETA,
                     tier=None, lam_tier=EARNED_LAM_TIER, weight_of=None):
    """Power and its parts for every team that has a rating.

    `quality` is {team_id: team rating}; `conf_of(team_id)` gives its conference (or None). Returns
    (teams, info) where teams[team_id] has power, rating_part, conf_part, results_part, games, wins,
    losses; and info has home_edge and the conference levels. A team with no games has results_part 0.
    The keyword arguments exist so the validation script can score variants; production uses the constants.

    `tier` (a set of team ids) adds one more unknown, the gap between those teams and the rest, shrunk by lam_tier and centred: tier_part is
    above 0 for a team in it and below 0 for the rest, so an average team stays at 0. `weight_of(game id, season type)` is how many games a game counts as. The earned order uses both.
    """
    ids = sorted(int(t) for t in quality)
    qm = float(np.mean([quality[t] for t in ids])) if ids else 0.0
    prior = {t: beta * (float(quality[t]) - qm) for t in ids}
    gs = _clean(games, ids)
    confs = sorted({conf_of(t) for t in ids if conf_of(t)})
    n, nc = len(ids), len(confs)
    ix = {t: i for i, t in enumerate(ids)}
    cx = {c: n + i for i, c in enumerate(confs)}
    teams = {t: dict(rating_part=prior[t], conf_part=0.0, results_part=0.0, games=0, wins=0, losses=0) for t in ids}
    home_edge = 0.0
    tier_gap = 0.0
    conf_level = {}
    if gs:
        nt = 1 if tier else 0
        A = np.zeros((len(gs), n + nc + 1 + nt))
        y = np.zeros(len(gs))
        w = np.ones(len(gs))
        for k, (h, a, m, neutral, _wk, gid, kind) in enumerate(gs):
            if tier:
                A[k, n + nc + 1] = float(h in tier) - float(a in tier)
            if weight_of:
                w[k] = weight_of(gid, kind)
            A[k, ix[h]] += 1.0
            A[k, ix[a]] -= 1.0
            ch, ca = conf_of(h), conf_of(a)
            if ch in cx:
                A[k, cx[ch]] += 1.0
            if ca in cx:
                A[k, cx[ca]] -= 1.0
            A[k, n + nc] = 0.0 if neutral else 1.0
            y[k] = game_value(m, cap, bonus) - (prior[h] - prior[a])
            for t, won in ((h, m > 0), (a, m < 0)):
                teams[t]["games"] += 1
                teams[t]["wins"] += int(won)
                teams[t]["losses"] += int(m != 0 and not won)
        reg = np.zeros(n + nc + 1 + nt)
        reg[:n] = lam
        reg[n:n + nc] = lam_conf
        reg[n + nc] = 1e-6            # the home edge is not shrunk (a hair keeps an all-neutral set solvable)
        if tier:
            reg[n + nc + 1] = lam_tier
        sol = np.linalg.solve(A.T @ (A * w[:, None]) + np.diag(reg), A.T @ (y * w))
        tier_gap = float(sol[n + nc + 1]) if tier else 0.0
        home_edge = float(sol[n + nc])
        conf_level = {c: float(sol[cx[c]]) for c in confs}
        for t in ids:
            teams[t]["results_part"] = float(sol[ix[t]])
            teams[t]["conf_part"] = conf_level.get(conf_of(t), 0.0)
    share = len(tier & set(ids)) / n if tier and n else 0.0         # centred, so 0 stays an average team
    for t in ids:
        p = teams[t]
        p["tier_part"] = tier_gap * ((t in tier) - share) if tier else 0.0
        p["power"] = p["rating_part"] + p["conf_part"] + p["results_part"] + p["tier_part"]
    return teams, {"home_edge": home_edge, "tier_gap": tier_gap, "conference_levels": conf_level, "mean_rating": qm}


def earned_ratings(games, team_ids, conf_of, season=None, names=None, **kw) -> dict:
    """{team_id: earned rating} for every team with at least one FBS game; a team with none has no number, not a zero.

    The solve is power_components with every team's rating part at 0 and the earned constants, so an opponent's own results still
    decide what beating it is worth. Only `games` and the opponents they name go in: nothing about a team's players or last season.
    """
    return {t: p["power"] for t, p in earned_parts(games, team_ids, conf_of, season, names, **kw)[0].items() if p["games"]}


def earned_parts(games, team_ids, conf_of, season=None, names=None, big_game=EARNED_BIG_GAME, lam_tier=EARNED_LAM_TIER):
    """The earned solve itself: (parts by team, info), as power_components returns them, with info["titles"] the championship game ids.

    `games` are one season's, regular and postseason, scheduled games included (title_games reads the schedule). v4.29: with `season` and
    `names` given, one gap between power-conference teams and the rest is measured and added (power_teams), and a conference
    championship, bowl or playoff game counts as `big_game` games. Without them it is the v4.27 solve on the games passed.
    """
    tier = power_teams(team_ids, conf_of, season, names) if season else None
    titles = title_games(games, conf_of, names, season) if season else set()
    weight = (lambda gid, kind: big_game if kind == "postseason" or gid in titles else 1.0) if season else None
    parts, info = power_components(games, {int(t): 0.0 for t in team_ids}, conf_of, cap=EARNED_CAP, bonus=EARNED_BONUS,
                                   tier=tier, lam_tier=lam_tier, weight_of=weight)
    return parts, {**info, "titles": titles}


def season_earned(games, team_ids, conf_of, season, names) -> dict:
    """The published earned fields, {team_id: {EARNED_FIELDS}}, for every team with an FBS game. `games` are the season's, postseason included.

    earned_rating counts every game played. earned_pre leaves out the bowls and the playoff: it is what the playoff picture seeds
    by, because a field cannot be picked with the results of its own bracket. The two are equal until a postseason game is scored.
    earned_tier is the power-conference part inside earned_rating: above an average team for those teams, below for the rest.
    """
    full, _ = earned_parts(games, team_ids, conf_of, season, names)
    pre, _ = earned_parts([g for g in games if g.get("season_type") == "regular"], team_ids, conf_of, season, names)
    return {t: {"earned_rating": round(p["power"], 2), "earned_pre": round(pre[t]["power"], 2) if pre[t]["games"] else None,
                "earned_tier": round(p["tier_part"], 2)} for t, p in full.items() if p["games"]}


EARNED_FIELDS = ("earned_rating", "earned_pre", "earned_tier")


def expected_value(parts_home: dict, parts_away: dict, home_edge: float, neutral: bool) -> float:
    """What a game was expected to be worth to the home team from the two teams' rating and conference parts alone."""
    return (parts_home["rating_part"] + parts_home["conf_part"]) - (parts_away["rating_part"] + parts_away["conf_part"]) \
        + (0.0 if neutral else home_edge)
