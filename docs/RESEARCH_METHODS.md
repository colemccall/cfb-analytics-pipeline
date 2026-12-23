# Research methods — how each finding is actually computed

*Written 2026-08-12. One section per finding, same five headings, so they can be compared.
Options for changing any of them are in `ALTERNATIVES.md` §E.*

Read this next to `FORMULAS.md`, because every finding here is built on ratings computed there
and inherits their limits. A finding cannot be more trustworthy than its inputs.

---

## The problem all four share

**Every finding is presented as a ranking, and none carries uncertainty.**

That is a real defect, not a stylistic one. Script 13's residual has a standard deviation of
**9.82 SP+ points** across **2,310 team-seasons**. Rank 2,310 noisy things and the top of the
list is selected substantially *for noise* — the team at #1 is disproportionately likely to be
there because it got lucky, not because it is best. This is the multiple-comparisons trap, and
a platform whose whole pitch is "we show our work" should not walk into it.

The fix is one shared helper — empirical-Bayes shrinkage toward the group mean, plus a
displayed interval — applied to all four. It is listed as E4 and it is the change I would make
before any other on this page.

---

## 1. Who beats the roster they recruited

**Script:** `13_team_performance_evaluator.py` → `team_performance.json` (2,310 rows)

### Question

Which programs consistently do more with the talent they sign than the talent alone predicts?

### Inputs

- `sp_overall` — SP+ rating per team-season, from the API
- A three-year rolling recruiting **talent composite** per team
- `is_p5` — conference tier flag
- 32 team-seasons with missing talent are imputed with the conference/season median

### Exact formula

```text
SP+  ≈  β₁ · talent_normalised  +  β₂ · is_p5  +  c        (least squares, np.linalg.lstsq)

performance_residual   = actual SP+ − predicted SP+
performance_percentile = percentile of that residual among all team-seasons
```

Fitted across all team-seasons at once. **R² = 0.474** — recruiting talent plus conference tier
explains about 47% of team performance. Residual SD = **9.82**.

### What it can support

That a program's performance was **higher or lower than a two-variable model of its recruiting
predicts**. That is a real, measurable quantity, and the residual is **not noise**: measured
year-over-year persistence is **r = 0.607**, decaying to **0.280** at three years. Something
durable is being captured.

### Known confounds

**Persistence does not identify coaching**, which is the claim the page currently implies.
Everything stable about a program that is missing from a two-variable model lands in that
residual:

- scheme, strength and conditioning, walk-on and JUCO pipelines, portal usage;
- **systematic error in the talent proxy itself.** If the 247 composite understates what a
  particular program's roster is worth, that understatement is persistent *by construction* and
  is indistinguishable from coaching. Boise State is exactly the case where this matters.

Also: SP+ is a performance measure for the same season, so the residual absorbs luck, injuries,
schedule quirks and measurement error alongside anything real. And the model has no
returning-production term, so "beat your talent" and "beat your talent *this year, with an
experienced roster*" are not separated.

**The decisive test is a coaching-change event study** — does the residual step when the head
coach changes, and does it travel with the coach? This was blocked by a 22-row seed table.
It is **no longer blocked**: `/coaches` is confirmed to cover 2010–2024 with tenure and
per-season SP+ splits, matching our school names at 100%.

---

## 2. What recruiting classes actually became

**Script:** `14_recruiting_roi.py` → `recruiting_roi.json` (2,700 rows)

### Question

Which programs turn recruits into contributors — separating programs that *recruit* well from
programs that *develop* well?

### Inputs

- Recruiting classes by team and year
- `peak_ovr` per player — the maximum OVR he ever reached across all rated seasons

### Exact formula

```text
contributor          = peak_ovr ≥ 75
hit_rate_pct         = contributors / recruits who were ever rated
hit_rate_class_pct   = contributors / ALL recruits in the class
bc_hit_rate_pct      = same, blue-chips only, suppressed below n = 3
```

### What it can support

What share of a class became rated contributors. As a descriptive fact about outcomes, it is
sound.

### Known confounds

**It cannot answer the question on the page.** Measured: correlation between a class's average
recruiting composite and its hit rate is **+0.266** (among rated recruits) and **+0.328** (over
all recruits).

| Class strength | n | hit rate (rated) | hit rate (all) |
|---|---:|---:|---:|
| Weak third | 757 | 28.8% | 16.7% |
| Middle | 780 | 29.5% | 17.8% |
| Strong third | 757 | **39.0%** | **25.6%** |

Better classes have higher hit rates, so the metric **tracks recruiting**. It is closer to a
restatement of the star ratings than a separation from them. (I had expected the opposite
confound — that weak programs would look good because their recruits play sooner. The data says
no, and the honest thing is to report that the hypothesis was wrong.)

Three more:

- **`peak_ovr` reads the future.** For recent classes it is censored — a 2024 recruit has not
  had time to peak. The `maturing` flag exists for this; the UI must respect it.
- **`hit_rate_class_pct` mixes two stories**: "developed poorly" and "transferred out" are both
  counted as failures to become a contributor.
- It inherits every limit of OVR itself, including that OL is barely rated at all and that two
  thirds of players have no meaningful production.

**The fix** (E1) is script 13's own trick one level down: compute each *recruit's* expected peak
OVR from his own composite, then aggregate the **residual** per class. A program that turns
3-stars into 80s scores well; a program that turns 5-stars into 80s does not. Every input for
this already exists.

---

## 3. Who beats their cohort next season

**Script:** `15_predict_trajectories.py` → `trajectory.json` (5,883 predictions)

### Question

Which players will exceed what similar players historically did next?

### Inputs and formula

The projection engine — see `HOW_PROJECTIONS_WORK.md` for the full walkthrough. The finding
surfaces `vs_cohort` = projected OVR − cohort baseline.

### What it can support

`vs_cohort` is the right framing and should be kept. Comparing to what comparable players
actually did is a falsifiable claim, and it is what stops "breakout" collapsing into "was bad
last year" — the defect that made the v3.1 labels useless (raw delta correlated **−0.87** with
current rating).

### Known confounds

Everything in `HOW_PROJECTIONS_WORK.md`, and two that bite hardest here:

- **Interrupted careers can be penalised by an artifact.** Jaden Mickey's raw acceleration is
  **+120** where his healthy-path acceleration is **−13**, and the model leaned on the raw one.
  This finding is where such a call is most visible.
- **Spread is compressed** to 70–76% of reality, so extreme calls in both directions are
  under-made.

The breakout gate added in v3.3 (a call now needs top-2 depth, ≥25% of the work ahead departing,
or ≥300 yards of his own) demoted 67 calls and is working as intended — it stopped the list
filling with fourth-stringers lifted by regression to the mean.

---

## 4. The recruits nobody wanted (hidden gems)

**Computed client-side** in `js/findings.js`, not by a pipeline script.

### Question

Which lightly-recruited players became real contributors?

### Exact formula

```javascript
rows.filter(p => p.stars >= 1 && p.stars <= 2 && p.overall_rating >= 70)
```

### What it can support

Almost nothing as constructed. It is **selection on the outcome with no denominator** — we show
the 2★ players who succeeded and never show how many 2★ players there were. The reader cannot
tell whether the list is remarkable or arithmetic.

### Known confounds

- No base rate. If 5% of 2★ recruits reach 70 and 35% of 5★ recruits do, the list is expected,
  not surprising — and we do not say which.
- `stars >= 1` silently excludes unrated recruits, who are the most extreme version of the very
  story the finding is about.
- Single season only (`PLAYED_SEASON`), so a player who peaked in 2021 is invisible.

**The fix** is the same as §2: express it against expectation, and show the base rate beside the
list. The claim "this is the list the whole platform exists to produce" deserves a denominator.

---

## 5. A finding we can now build, and could not before

**Validate our ratings against NFL draft outcomes.**

`/draft/picks` is confirmed available 2010–2024, ~255 picks a year, and its `collegeAthleteId`
matches our player ids at **94.5%**. That gives us, for the first time, an **independent,
historical, backtestable** check on whether our ratings identify the players the NFL wants.

It is worth stating why this is different from the EA comparison: EA is one season and is a
scouting *opinion*. The draft is fifteen seasons of decisions made with real money. It can
answer questions EA cannot — including whether our OL ordering carries any signal at all, which
is the one position where we currently have no external check whatsoever.

It also feeds the projection: cohort curves are built only from players who *stayed*, which is
why the top of the rating scale is optimistic. With draft data, departure can be modelled
instead of silently dropped (`ALTERNATIVES.md` D5).

---

## 6. How the 2026 preseason projections did (v4.35, `scripts/23_projection_scorecard.py`)

Mirrors the `preseason-scorecard` entry in `js/findings.js`.

### Question
Were the 2026 preseason projections better than carrying 2025 forward?

### Inputs and formula
The published `players_2026.json`: every player with `provenance == "projected"`, a `live_rating` and `live_status == "rated"`.
Error is mean |projection − rating to date|. Carry-forward is mean |2025 rating − rating to date| on the players who have a 2025
rating, and the projection is scored on those same players beside it. Bias is mean (projection − rating to date). Coverage is the
share of players whose rating to date falls inside `projection_low`–`projection_high`. The placebo shuffles projections among
players of the same position group and projection source, 200 draws (seed 20261222).

### Result, measured 2026-12-22 (results through week 15, 12 bowls)
6,675 players scored. Projection error 8.82, bias −4.02. On 4,867 with a 2025 rating: 8.93 against 11.09 for carry-forward. The
projection beats carry-forward in all 12 position groups. Placebo 10.85 (5th–95th percentile 10.75–10.94). The 80% range covers
74.6%: 87.1% for returning players with a model projection, 71.8% for newcomers projected from recruiting, 43.6% for players carried
forward with no model. Kickers and punters cover 46% and 44%.

### What it can support
That the projection is better than the dumb baseline at every position, and that it carries information about the individual
player (the shuffle is worse by about 2 points).

### Known confounds
The rating to date is a part-season rating on the in-season curve, with some bowls in it. It is not the final 2026 rating. Only
players who were rated are scored, so the sample leans toward players who played. A negative bias can be the projection running low
or the in-season rating running high. The evidence points at the target: returning players rated on production both years
gained +2.64 / +2.71 / +3.16 in the finished 2023 / 2024 / 2025 seasons against +5.32 in 2026 to date (3,576 players), and the bias
grows with games played (−1.30 for 1–5, −5.71 for 6–9, −6.16 for 10+). Flagged by the bowl-season session on 2026-12-22, which
reproduced every headline number independently; re-measured here. The rerun on finished 2026 ratings settles it.

---

## 7. What a portal move does to a rating (v4.35, `scripts/24_portal_level_change.py`)

Mirrors the `transfer-roi` entry in `js/findings.js` (status `upcoming` until v4.35).

### Question
What happens to a player's rating when he moves up a level, in year one and year two? Which programs pick transfers well?

### Inputs and formula
Earned edge ratings for 2008–2025 (projections excluded), joined to `player_seasons` for team and position group, plus
`transfers` (2021–2025). A move counts when the player has a rating the season before (at the origin) and the season of the move
(at the destination). Level comes from `utils/results_rating.power_teams` on the per-season conference in `team_history.json`.
Stayers are players rated in consecutive seasons at the same school, with no transfer. Expected change = the stayers' mean change in
the same (season, origin level, position group, 5-point prior band), from cells of at least 5. Residual = change − expected.
Placebo: the destination level is shuffled among transfers with the same origin level and year, 200 draws, and the gap between
G5→P4 and G5→G5 is recomputed. Programs: each residual minus its move type's mean, shrunk toward the population
(`utils/shrinkage.shrink_mean`), with an 80% range, for programs with at least 12 moves.

### Result, measured 2026-12-22
3,354 transfers scored. G5→P4: 579 players, change −5.42, residual −4.38, year-two residual +1.41 (124), 95 with no rating after.
G5→G5: 577, residual +0.09. P4→P4: 1,380, +0.46. P4→G5: 818, +1.49. The gap between G5→P4 and G5→G5 is −4.47; the placebo gives
0.04 (5th–95th percentile −1.15 to 1.35). Programs: 6 of 117 have 80% ranges above zero and 6 below. About 12 on each side would
be expected from chance alone.

### What it can support
That a move up costs about four and a half rating points in year one, against matched stayers, and that about one and a half comes
back in year two among players who stay.

### Known confounds
Survivorship: a transfer with no rating after the move is not scored (counts published). The ratings are already adjusted for
opponents, so the drop is either an adjustment that does not carry fully across levels or a smaller role on a deeper roster, and
this does not separate them. Program differences are not distinguishable from noise at these sample sizes.
