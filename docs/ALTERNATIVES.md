# Alternatives — what we could compute instead

*Written 2026-08-12. **Revised the same day, after building everything marked recommended.***

A companion to `FORMULAS.md`, which describes what we compute today. Each option carries what it
needs, what it costs, and — the part that matters — **how we would know whether it worked**.

An option with no test attached is an opinion. Every entry below names the measurement that
would settle it, because this project's standing rule is that distribution shape is a hard gate
and a model that cannot show its backtest does not ship.

**Status key:** 🚀 shipped · ✅ recommended, not yet built · 🔬 worth an experiment ·
⛔ rejected, with reason · 🚧 blocked on data

---

## What happened when the recommendations were built

Every ✅ in the first draft of this document has now been implemented. Most worked. Two did not
survive contact with their own tests, and those are the interesting rows.

| Option | Predicted | Measured | Outcome |
|---|---|---|---|
| **B4 havoc share** | "elegant — measures share of the unit's disruption" | replacing each unit's havoc with one shared constant scored **better** (+0.0019) than the real denominator (+0.0011) | **Rejected on its own evidence.** The credit was re-weighting stats the composite already counted. Computed and published; scored at zero. |
| **A1 line-unit rating** | should beat the old OL average | +0.179 vs linemen drafted; mean rating 65.2 → 70.8 → 77.1 by picks. The withdrawn rating scored **−0.274** vs EA. | **Shipped** — but pooled bounds drifted 25 points across the archive on the first run, fixed with era buckets |
| **D5 model NFL departure** | fixes §4d survivorship | 22.1% of top-decile players depart against 0.7% in the bottom half; **MAE unchanged** (8.19 → 8.22) | **Shipped** for honesty, not accuracy |
| B3b opportunity denominator | the substantive defensive fix | +0.0085 mean Spearman vs EA; shuffled placebo **−0.0025** | **Shipped** — passes the placebo test |
| B1 solo/assist split | free, universal | aggregate-neutral by construction (0.988) | **Shipped** 2013+ |
| B2 fumble credit | "forced fumbles and recoveries" | `fumblesFUM` turned out to be fumbles **committed** | **Shipped, corrected** — recoveries only |
| B7 shrink small-sample ratios | fixes `instinct = 1.0` | 5,848 player-seasons had a ratio ≥ 1.0 against a ceiling of 0.3 | **Shipped** — the feature had been a constant for most of the pool |
| E1 residualize recruiting ROI | separates development from recruiting | correlation with class recruiting **+0.254 → −0.028** | **Shipped** — worked exactly as intended |
| E2 coaching event study | the decisive test for finding 13 | coach carry-over r = **+0.343** across 101 coaches | **Shipped** |
| E4 shrinkage + intervals | every ranked finding | applied to 2,310 team-seasons and 2,700 classes | **Shipped** |
| E5 gems base rate | trivial | — | **Shipped** |
| E6 draft validation | first real backtest | calibration monotone: 90+ → 66.4% drafted, under 70 → 1.8% | **Shipped** |
| C4 group CB/S/DB in the UI | costs nothing | 1,397 players had been invisible to every filter | **Shipped** — it was a live bug |

The havoc-share result is the one worth remembering: an idea that is obviously right, whose
mechanism is clearly stated, and which measurably does nothing. It ships as a published number
with zero weight rather than being deleted, because the measurement is real even though the
credit was not.

---

## A. Offensive line

The problem, from `FORMULAS.md` §2: 55% of the formula read keys that do not exist, so the live
rating was `0.25 + 0.30·recruiting + 0.10·experience + 0.05·award`, recruiting was 67% of the
only signal that varied, and agreement with EA was **−0.274**.

**The constraint that rules out most ideas:** there is no per-lineman blocking data anywhere in
the API — no pancakes, no sacks allowed, no pressures allowed. Verified by a full key scan; see
`API_INVENTORY.md`. Any option that needs individual blocking production is not merely
expensive, it is impossible.

| # | Option | Needs | Test | Status |
|---|---|---|---|---|
| A1 | **Withdraw the player rating; publish a line-*unit* rating** from `lineYards`, `stuffRate`, `powerSuccess`, `secondLevelYards`, sack rate allowed | `/stats/season/advanced` — **confirmed back to 2008**, all 2,295 FBS team-seasons | Validated against draft outcomes, which is stronger than the team-rushing check originally proposed: **+0.179** Spearman with linemen drafted off that season, and mean rating 65.2 / 70.8 / 77.1 for zero / one / two picks. | 🚀 v4.3 |
| A2 | Allocate the unit rating to individuals by snaps or starts | snap data (2013+) | — | ⛔ Invents per-player variance that does not exist. It would look like a player rating and be a team rating with noise on top. |
| A3 | **EA blocking composite for 2026**, labelled, alongside — never replacing — the withdrawn number | `ea_ratings.json`; 1,278 of 1,534 linemen matched (83%) | `passBlock` vs `runBlock` correlate 0.53, so they carry independent information. Judge against 2026 outcomes when the season is played. | 🔬 One season only; not backfillable; cannot be backtested by construction. EA's OL overall is already exported as a cross-check column. |
| A4 | Keep one OL overall, fix the inputs by joining team stats properly | `team_season_stats.json` (on disk) | — | ⛔ It would still be unit quality × recruiting wearing a player's name. |
| A5 | **Draft outcome as a validation target** | `/draft/picks` — 4,858 picks 2008–2026, 4,010 joining to our players (83.7%) | `scripts/validate_vs_draft.py`. Calibration is monotone across every band. | 🚀 v4.3 |

**The consequence, handled.** `avg_top()` in script 10 returned a hard-coded 50.0 for an empty
position, and OL is 40% of run offence — withdrawing OL ratings without renormalising would have
turned 40% of every team's run offence into a constant. `avg_top()` now returns `None` and the
weights renormalise, and the rule is universal rather than an OL special case: a team with no
rated kicker no longer gets a fabricated 50 for special teams either.

**A bug this shipped with for exactly one run.** Bounds pooled across all eighteen seasons made
the median line rating climb from 52 in 2008 to 77 in 2023. That is not improvement — median
line yards jump 2.885 → 3.095 between 2020 and 2021 and stuff rate drops 0.199 → 0.165 in the
same step. A 7% jump and a 17% drop between two consecutive seasons is a provider changing a
definition, not 130 teams simultaneously learning to block. Bounds are now bucketed into three
eras (2008–13, 2014–20, 2021+), each calibrated on its own p10/p90. Within an era they remain
fixed absolute constants, so the guarantee in `AUDIT_FINDINGS.md` §9 still holds.

The era breaks here are **not** the same as script 07's `ERA_ANCHORS` (2013, 2018), and should
not be forced to agree: EDGE's buckets track when defensive stats became available, these track
when the advanced-stats endpoint changed how it computes line play.

---

## B. Defense

The problem, from `FORMULAS.md` §3: tackles correlated **0.70–0.82** with the rating at every
position, and a tackle count is mostly snaps × opponent run rate × time on the field. A defence
that gets off the field denies its own players the statistic we reward them for.

### B1–B2, B7. The free wins

| # | Option | Needs | Result | Status |
|---|---|---|---|---|
| B1 | **Split solo from assisted**: `SOLO·1.25 + (TOT − SOLO)·0.65` | `defensiveSOLO` — on disk, **2013+ only** | Calibrated to be aggregate-neutral: solo tackles are 56.4% of the total, so 0.564×1.25 + 0.436×0.65 = 0.988. The average defender's credit does not move; only the mix does. Zero rows carry the field before 2013, so the classic era degrades to plain totals — the code asks the data rather than hardcoding a year. | 🚀 v4.3 |
| B2 | **Credit fumble RECOVERIES** | `fumblesREC` — 8,495 nonzero defensive game rows | **Correction to the original recommendation.** `fumblesFUM` is not a forced fumble: on a defensive row it is a fumble the player COMMITTED. Only 974 rows carry one, 84% in games where he also had a return, an interception or a recovery, and 455 also carry `fumblesLOST`. Crediting it would have paid a corner for coughing up an interception return. Forced fumbles are not published per player anywhere. | 🚀 v4.3, corrected |
| B7 | **Shrink small-sample ratios** toward the position mean | nothing | `(events + 12·prior) / (tackles + 12)`. Before: CB instinct p90 **2.000**, p99 5.000, max 11.0 — against a normalisation ceiling of 0.3, meaning 5,848 player-seasons clipped to a perfect 1.0 and the feature was a constant for most of the pool. After: p90 0.315, p99 0.546. Bounds re-derived. | 🚀 v4.3 |

### B3–B4. Giving tackles a denominator

| # | Denominator | Result | Status |
|---|---|---|---|
| B3b | **Defensive plays faced**, as a clipped index `clip(median_pg / this_defence_pg, 0.85, 1.20)` | **+0.0085** mean within-position Spearman vs EA across the six defensive groups. The same values **shuffled across teams score −0.0025** — below doing nothing at all. That is the signature of real information, and it is the same test the coverage credit passed in v4.2. | 🚀 v4.3 |
| B4 | **Havoc share** — the player's disruption ÷ his unit's havoc | **Failed.** Real denominator +0.0011; replacing every unit's havoc with one shared constant **+0.0019**. A denominator that performs worse than a constant is not a denominator — the credit was re-weighting tackles for loss, passes defensed and fumble recoveries, all of which the composite already counts. Computed, stored and displayed; `HAVOC_CREDIT = {}`. | ⛔ Published, not scored |

Deliberately gentle and clipped rather than a straight rate: dividing outright would make
snaps-faced the dominant term, and plays faced is not purely a defensive virtue — a fast-tempo
offence puts its own defence back on the field.

### B5, B6, B8. The rest

| # | Option | Needs | Status |
|---|---|---|---|
| B5 | **Leverage weighting** — weight sacks, INTs and PBUs by down, distance, field position, score | `/plays/stats` (per-play context confirmed); ~2,450-call harvest | 🔬 Real, but earn the harvest first |
| B6 | **Per-snap rates** where snap share exists | `snap_pct` — on disk, zero before 2013, ~2,500 players/yr after | 🔬 **The next phase.** Strictly better where present; needs an explicit "unknown" branch, never a zero |
| B8 | **Benchmark against `/wepa/players/*` and `/ppa/players/season`** | now harvested — 9,044 wepa rows | ✅ Not an input, an independent check. Both are **offence-only**, so they cannot validate defence |

### What is impossible, and should stop being wished for

- **Missed tackles** — not published anywhere.
- **Per-play tackle attribution** — `/plays/stats` defines a `Tackle` type but returns zero
  records of it across 2014, 2019 and 2024 samples.
- **QB hurry attribution per play** — same, zero records.
- **Targets allowed by a corner** — `Target` is attributed to the *receiver*, and only on
  incompletions. There is no defender-side coverage data.

The corner rating is therefore bounded no matter what we do. Coverage denial is a team proxy
standing in for an individual measurement, and it will stay one.

---

## C. The secondary's generic `DB` problem

48% of secondary players (1,397 of 2,889) come back from the API labelled only `DB`.

| # | Option | Needs | Status |
|---|---|---|---|
| C1 | **Resolve `DB` → CB/S using EA's position** for matched players | `ea_ratings.json` | 🔬 2026 only, but exact where it applies |
| C2 | Height/weight prior for the remainder | on disk | 🔬 Safeties are heavier; a simple classifier trained on players we *do* have labelled |
| C3 | Infer from behaviour — high INT+PBU and low tackles ⇒ corner | on disk | ⛔ **Circular.** It would assign the archetype using the same statistics the archetype then judges. |
| C4 | **Group CB/S/DB behind one filter, keep three badges** | UI only | 🚀 v4.3. `CONFIG.POSITIONS` omitted DB entirely, so 1,397 players were invisible to every position filter — a live bug, not a grouping preference. One `matchesPosition()` helper now serves every call site. |

---

## D. The projection engine

Two distinct problems that pull in opposite directions (see `HOW_PROJECTIONS_WORK.md`):

- **P1, individual:** the raw acceleration feature produces artifact-driven penalties for
  interrupted careers — Mickey's raw acceleration is +120 against −13 healthy.
- **P2, systemic:** spread is compressed to 70–77% of reality, so decline is under-called at
  every level.

| # | Option | Addresses | Test | Status |
|---|---|---|---|---|
| D1 | Feed the **gap** `pct_accel − pct_accel_healthy` explicitly rather than both raw and healthy | P1 | Does Mickey's projection move toward his cohort baseline without the aggregate MAE worsening? | 🔬 |
| D2 | Suppress raw-path shape features entirely when `n_interrupted > 0` | P1 | Same, plus check the 658 interrupted careers as a group | 🔬 Blunter than D1 |
| D3 | Replace direction-blind `pct_sd` with a **monotonicity** measure | P1 | A steady climber and an oscillator with the same SD must score differently | 🔬 |
| D4 | **Career-context features** — own-program strength per season, transfer flag, destination-minus-origin strength | the user's explicit request | Does MAE improve for the ~4,300 players with a transfer in their history? | 🔬 Now buildable: `/ratings/*` harvested, `transfers.json` on disk |
| D5 | **Model NFL departure explicitly** | P2, and §4d survivorship | **Measured:** 22.1% of top-production-decile players depart against 0.7% in the bottom half; 3.8% overall. **MAE unchanged** — 8.19 → 8.22 offence, 8.45 → 8.44 defence, both inside the noise. Shipped anyway: a disclosed limitation with a number beside it is a different thing from one without, and the model can now see how selected its own training population is. | 🚀 v4.3 |
| D6 | Raise `VARIANCE_LAMBDA` toward 1.0 | P2 | Spread would match reality and decline rates would calibrate; MAE would get worse and interval coverage would need re-deriving | 🔬 A genuine trade, not a fix |
| D7 | Separate the point estimate from the distribution | P2 | Both can be right at once | 🔬 More machinery; stops the trade-off being one dial |

| D8 | **Scale the interval width per position by `sqrt(1 − reliability)`** | P2, and the fact that one band per family claims equal precision for unequal measurements | Per-position coverage against the 80% target | ⛔ **Rejected, v4.5.** It fixed the two positions it was designed for and broke four others: CB 72.8% → 80.1% and DB 76.1% → 80.8%, but S 75.5% → 68.8%, LB 84.0% → 72.6%, TE 83.1% → 93.5%, QB 77.1% → 73.7%. Mean \|coverage − 80\| across positions went **3.2 → 5.9 points**. Reliability bounds what a rating can *know*; it does not describe how a projection of it *errs*, and those are different quantities however closely related they sound. |
| D9 | **Residual quantiles per (position, rating bucket)** instead of per family | the same problem, asked of the data directly | Same gate | 🚀 **v4.5.** Defence mean \|coverage − 80\| **4.2 → 2.3 points**; CB 72.8% → 80.4%, LB 84.0% → 79.0%, DL 84.6% → 82.7%. Offence unchanged at 1.7, which is the right outcome — it was already calibrated. Falls back to the family band when a cell holds fewer than 60 rows. |
| D10 | **Reliability-weighted blend of a season with the player's own career**, on the COMPOSITE rather than the shipped OVR | P1, and the v4.4 result that contradicted its own theory | Does the sign of the reliability/benefit correlation flip? | ✅ **Revived, v4.5 — recommended, not yet in the engine.** v4.4 measured the correlation at **−0.67** and called it inconclusive, but it was run on the OVR, which the playing-time tiers have already shrunk toward a recruiting prior — blending a number toward a prior it partly contains is not the experiment. On the unshrunk composite the sign flips to **+0.385** and the blend helps at every position, most where reliability is lowest: CB −0.0264 MAE, DB −0.0263, S −0.0228, against RB −0.0055 and QB −0.0058. |

**A trap worth recording.** The departure feature returned exactly 0.0% on its first run, for
every cohort cell. The cause: it was built from the same `train_mask` every other cohort
statistic uses, and that mask requires a next season — which a player who left for the NFL does
not have. It was measuring departure among the players who did not depart. Cohort statistics and
departure statistics need different denominators, and the resemblance between them is the trap.

**Sequencing note:** do not fix P1 and P2 with one lever. Anything that makes Mickey look better
by making the engine more optimistic makes the larger problem worse.

---

## E. Research findings

Detail in `RESEARCH_METHODS.md`; the options in brief.

| # | Option | Addresses | Result | Status |
|---|---|---|---|---|
| E1 | **Residualize the recruiting-ROI metric** — expected peak OVR per *recruit* from his own composite, then aggregate the residual | Hit rate correlated **+0.27** with class recruiting strength, so it measured recruiting, not development | Correlation with class recruiting falls from **+0.254 to −0.028**. Expected peak OVR = 54.60 × composite + 21.32 (n=37,462, R²=0.063); hit rate banded, 27.9% below 0.80 rising to 61.9% above 0.97. | 🚀 v4.3 |
| E2 | **Coaching-change event study** on script 13's residual | Residual persists (r = 0.607 at t+1) but persistence does not identify coaching | 303 changes with ≥2 rated seasons each side. Median step **−1.89**; only 40.6% improved. Step SD 9.15 against a residual SD of 9.82. **Coach carry-over r = +0.343** across 101 coaches with two stints. | 🚀 v4.3 |
| E3 | Add returning production and prior-year SP+ as covariates to script 13 | Separates "beat your talent" from "beat your talent this year" | `/player/returning` now harvested, 1,691 rows 2014+ | 🔬 |
| E4 | **Empirical-Bayes shrinkage + intervals** on every ranked finding | Residual SD 9.9 across 2,310 team-seasons means the leaderboard top is substantially noise | `utils/shrinkage.py`: `shrink_mean` for continuous, `shrink_rate` for proportions, both with 80% intervals matched to the projection bands. | 🚀 v4.3 |
| E5 | Give hidden gems a denominator | Selection on outcome with no base rate | Base rates for 1–2★, 3★ and 4–5★ now lead the finding | 🚀 v4.3 |
| E6 | **Validate ratings against NFL draft outcomes** | We had never had an independent, historical check | Drafted mean peak OVR 82.8 vs 62.8 undrafted. Calibration monotone across all six bands. Within-position agreement with draft order: offence 0.42–0.49, defence 0.13–0.25. | 🚀 v4.3 |

**The defence/offence gap in E6 is worth staring at.** Our offensive ratings order draft picks at
0.42–0.49; our defensive ratings manage 0.13–0.25. That is consistent with everything else known
about the defensive ratings and is the clearest single argument for the next phase.

---

## F. Data we still do not have

| What | Status |
|---|---|
| Coaching tenure | 🚀 **Harvested** — `/coaches`, 2,584 coach-seasons 2008–2026, with per-season W/L, SRS and SP+ splits |
| NFL draft outcomes | 🚀 **Harvested** — `/draft/picks`, 4,858 picks, 83.7% joining to our players |
| Returning production | 🚀 **Harvested** — `/player/returning`, 2014+ |
| Line unit metrics | 🚀 **Harvested** — `/stats/season/advanced`, 2008+ (the survey said 2010; the harvest found 2008) |
| Betting lines, pregame WP, CFP field | 🚀 **Harvested** — the playoff model's benchmarks and ground truth are on disk before the model exists |
| Per-player play counts | 🚀 **Harvested** — `/stats/player/success`, offence only, 2014+ |
| Opponent-adjusted EPA | 🚀 **Harvested** — `/wepa/players/*`, offence only, sparse |
| NIL | 🚧 No endpoint exists. Decide the target quantity first — program-level spend is coarser than player valuations but sufficient for the roster-construction questions, and far more attainable. Survey public sources and check terms before proposing one. |
| Per-lineman blocking | ⛔ Does not exist |
| Missed tackles, coverage snaps, targets allowed | ⛔ Does not exist |
| Coordinator-level coaching changes | ⛔ `/coaches` is head coaches only. The retired seed CSV had OC/DC rows; the API does not. |

**Standing rule, unchanged:** NIL never enters an earned rating. Research and, if validated,
projections only — labelled through `projection_source`.

---

## v4.9 — three ratings and the recruiting class rank

| Option | Status | Why |
|---|---|---|
| One blended 2026 number (projection updated by games played) | ❌ Rejected unbuilt | Hides the disagreement the owner asked to see; no backtest of a blend over half a season exists |
| To-date file holding only players with 3+ games | ❌ Rejected | A blank cannot say "no games" vs "2 games" vs "unrated by design"; `live_status` can |
| Class rank by total composite points | ❌ Rejected | Rewards class size over quality |
| Class rank by average stars | ❌ Rejected | Five coarse buckets; the composite separates a high four-star from a low one |
| Landing the class year through scripts 07/15/16 | ❌ Not run | Can move ratings; its own measured pass. Script 12 derives it without touching a rating |

## v4.11 - team ratings

| Option | Status | Why |
|---|---|---|
| Keep SP+ at half the headline | Rejected | Fits and predicts better (0.884/0.545 vs 0.880/0.518) but is an outside number; the owner's rule is each season's rating from its own players and stats. The cost is published |
| Any smaller SP+ weight | Rejected unbuilt | Still an outside number in the headline |
| Re-weighting the QB interception penalty to fit one player | Not done | One player is a reason to look at data, not at a weight; calibration needs a backtest |

## v4.13 - power

| Option | Status | Why |
|---|---|---|
| Rank by the team rating alone | Rejected | Ignores results: LSU first with two losses, Kansas State eighth at 3-3 |
| Results from zero (no rating prior) | Rejected | 70.4% / 13.37 vs 70.7% / 13.12; credits a weak conference's wins as if its opponents were average |
| Measured conference level | Rejected, kept off | 0.1 point of gain; +9.7 for every SEC team on 8 weeks of data |
| SP+, SOS, SOR | Rejected by choice | Outside numbers; the owner suspects they inflate the SEC and Big Ten |
| Win-loss record first | Rejected unbuilt | A margin cap of 7 (near win/loss) scored 69.1% vs 70.0% |
| Explain Liberty by opponent-blind team stats | Ruled out | The team-stat rating sits 12-13 points under the roster rating for every group alike |

## v4.14 - cards, postseason, photos, and how strength should be scored

| Option | Status | Why |
|---|---|---|
| Hub as the front door, League tab the default | Rejected | Opens on one tab of a team-centred screen; no Dynasty group for anyone who does not follow a team |
| Read a card from every season's players file (the old way) | Replaced | Opening one card downloaded 82-93 MB over 15-16 requests (the classic modal 19 files, about 200 MB). A per-player shard is about 0.2 MB. Cost: 194 MB added to data/ |
| Trim the card shards (drop not_rated_reason, class_year_basis, projection_confidence) | Not done | About 10% of 194 MB for fields the card uses; not worth a second format |
| Betting lines as a SCORER for ratings | Rejected by the owner | The goal is to separate teams, not to match the market; a rating fitted to a line is the line. Lines are never an input either |
| Ship a per-game log on the card | Not done | 744,359 game-level stat rows; no compact shard was built or sized. Deferred, not rejected |
| Count the postseason in power now | Not done | Bowls are listed beside power and left out of the sum until the strength model measures how a postseason game should weigh (opt-outs, motivation) |
| Photos copied into the repo | Rejected | Linked from ESPN's image host instead; the owner chose "try ESPN, measure first" |
| Photos for every season's players | Not possible | ESPN lists the current roster, so a player who has left has none |
| Count the postseason as evidence for next season's strength | Measured, no gain | Season s power predicting s+1: winner 66.3% / MAE 14.06 without bowls and playoff, 65.8% / 14.03 with (2016-2024, 4,971 games). The postseason is 5.2% of FBS-vs-FBS games and 16.7% of cross-conference ones |
| Predict bowl games from regular-season results | Measured, worse than the rating | 485 games: rating alone 66.0% / 12.82, power 59.8% / 13.11 |
| A results-leaning power (cap 7, bonus 16) | Measured, not adopted | 69.3% / 13.51 against 70.7% / 13.12; across 60 settings 67.6-70.7%. Puts Kentucky 6th over LSU 11th in 2026 through week 8. The owner's call: what the ranking is for |

## v4.16 - slot team rating and in-season pace

| Option | Status | Why |
|---|---|---|
| Hand-picked slot weights | Rejected | 0.710 vs 0.735 for the top-22 mean (roster alone, Spearman with margin) |
| Slot weights fitted with no prior | Shrunk 25% toward a football prior | WR and TE get zero weight; the shrink costs 0.003 |
| Depth and rotation terms | Kept small | +0.001 in the fit |
| OL as a slot | Not done, on request | The line unit stays inside the position-weighted half |
| Pace: shrink toward last season's EDGE | Rejected | Equal to a placebo; position mean is as good (3.10 vs 2.97 at week 8) |
| Pace: per-position constants | Rejected | 2.97 vs 2.99; share of games played explains the bias |
| Pace: sqrt(r) alone (before) | Replaced | Ran 6% high (14% for players under half his team's games) |

## v4.17 - own opponent strength

| Option | Status | Why |
|---|---|---|
| SP+ as the opponent factor | Replaced | Equal in prediction (0.441 vs 0.440); outside number; FCS opponents at 1.00 |
| Harsher weak-opponent penalty (k_lo 0.25-0.35) | Rejected | Gap 4.4-5.5 vs 3.7 points but next-season fit 0.424-0.401 vs 0.440 |
| Cross-conference weight above 1 | Rejected | 70.0% at 1.0, 68.8% at 2.5 |
| Postseason weight | Set to 1.0 | Next-season 66.3% (0) to 66.6% (2) |
| Leave shutouts as gaps | Fixed | 725 FBS games had no result for the shut-out team |

## v4.18 - schedule-adjusted stats half

| Option | Status | Why |
|---|---|---|
| Raw box-score stats half (before) | Replaced | Schedule coefficient -0.51 / -0.52 (t = -32 / -29); Power-4 minus Group-of-6 3.63 vs 7.09 points |
| Stats half := our own points strength | Rejected | Best accuracy (63.5% / 14.89, gap 6.46) but results enter the rating and power adds them again |
| Adjusted stats half at weight 0.5 or 0.6 | Rejected | 62.8% / 14.98 and 63.3% / 14.97, gaps 7.87 and 8.65: inside noise; the 60/40 weights are not tuned to the outcome used to judge them |
| Schedules dealt to the wrong teams (placebo) | Control | 62.5% / 15.22, gap 3.70: worse than the real adjustment |
| Separate coefficients for offense (1.56) and defense (1.68) | Not done | One value, 1.57, 3% below the pooled 1.62; the difference is inside the leave-one-season-out range |
| Shrink the in-season stats half like the roster half | Not done | Cannot be backtested at week 8: no per-game yards on file |
| Cross-conference weight 1.0 instead of 1.5 | Not done | Scored 70.0% vs 69.6%, inside noise; changing it is a player-rating recompute |
| Shrink part-season readings toward the league mean by games played (0.78 at 7 games) | Shipped | Early mean predicts the rest of the season with slope 0.47-0.50; finished seasons untouched; costs 1.2 points of Power-4 over Group-of-6 gap in 2026 (7.13 to 5.98) |
| Shrink every season by games, finished ones included | Rejected | Moved the 2020 season's 110 ratings by up to 4.8 points; finished seasons keep their validated ratings |
| Drop the weighted roster half or its line unit | Rejected | Finals fit 0.806 / 0.801 against 0.817 with both; placebo 0.782 |

## v4.19 - players with one or two games

| Option | Status | Why |
|---|---|---|
| Recruiting grade alone (before) | Replaced | A good stretch counted for nothing; stretch predicts next season with slope 0.14-0.20 against a placebo's 0.011 |
| The full-season formula alone on one or two games | Rejected | R_edge averages 39.6 against a prior of 48.2; sqrt(games) already shrinks it |
| Publish the next-season prediction as the rating | Rejected | Survivors average 64; a typical bench player would get a starter's number |
| Four weights by games and events instead of one (0.167) | Shipped, no better | Cross-validated error 8.443 against 8.444; kept because the owner asked for game and snap adjustment and the cells are monotone |
| Ceiling at 72 | Shipped | Top 5% by estimate later rate 67.6 on average (90th percentile 80.8); rarely binds |
| Label the rating provisional | Rejected | The owner asked that it not be; the card states the game count |

## v4.20 - live adjustment, FCS, QB score, roster layout, headline

| Option | Status | Why |
|---|---|---|
| Leave the live opponent map empty (multiplier 1.0 for every game) | Replaced | It was a defect: a hard schedule got no credit and an FCS game full credit; Minchey 80.2 -> 84.8 once fixed |
| FCS at the pooled FCS team's strength (about 0.76) or at 1.0 | Replaced by a flat 0.85 | Paired production against FCS is 1.13x FBS (equalising 0.88; 0.95 after FBS adjustment); 0.85 is the owner's setting and harsher than the data |
| Pace step with a pull toward the position mean (v4.16) | Replaced | The owner asked for a scale, not a shrink; MAE 4.866 -> 4.789, but a 7-game player rated 85+ is 1.60 high on average (0.59 before) |
| Per-position and per-cut-week pace constants | Rejected | MAE 4.827 / 4.786 / 4.775 against 4.789 for the share of games alone |
| Delete the games damp in script 07 | Rejected | For 19,364 finished-season 3-7-game player-seasons it helps below 55 and over-penalises 70+ (MAE 9.74 against 7.12 at 70-80); it reads the share of team games in a season in progress instead |
| A uniform games ramp toward the league mean for the team stats | Rejected | Lowers every rating, reorders nothing |
| A preseason or last-season prior as the shrink target | Rejected | Would make live ratings depend on preseason numbers, which the owner is testing |
| QB score: volume only | Replaced | Held-out R2 0.3766; the half-and-half blend 0.3970 (placebo 0.3608) |
| QB score: add points scored while he played | Rejected | Best predictor (0.4687) but it is his offense, not him |
| QB score: heavier interception weight | Rejected | 0.3985 at x2, no better |
| QB game grade: -45 per interception (ANY/A), v4.27.4 | Rejected | Same-game R2 0.3600 against 0.3657 shipped (picks shuffled: 0.3444); the interception priced from the same game's points is -27.6 yards, not -45 |
| QB score: accuracy + 30 per interception beyond TDs, v4.28 | Shipped | Same-game 0.3651 -> 0.3707, later-game 0.3983 -> 0.3990; draft agreement 0.4493 -> 0.4429 (the cost) |
| QB game grade: -30 per interception (x1.5), v4.27.4 | Rejected | 0.3659 against 0.3657 same game, 0.3994 against 0.3983 later games: noise. The setting to take if the weight is reopened |
| QB game grade: more efficiency (blend 0.75 or 1) | Rejected | Same game 0.3659 / 0.3322 against 0.3657; later games 0.3943 / 0.3804 against 0.3983 |
| Earned order: conference term (ridge 8), v4.27.4 | Owner's call | Winners 71.01% against 70.70%; Boise State 8th to 15th, SEC teams back up (LSU 26th to 18th). SEC 28-2 and Pac-12 9-16 against other conferences. `scripts/validate_earned_variants.py` |
| Earned order: margin cap 14, v4.27.4 | Owner's call | Best backtest, 71.64%; LSU to 17th (12th with the conference term), against the v4.27 condition |
| Earned order: FCS games counted, ridge 1 or 4, bonus 8 or 16, v4.27.4 | Rejected | 70.54% to 70.96%; Boise State stays 7th to 9th |
| Roster: layout and weights through v4.19 | Replaced | 0.876 / 0.646 (same / next season) against 0.834 / 0.624 for the explainable half-and-half; the new layout fitted alone is 0.881 / 0.657 |
| Roster weights: football prior alone, equal per starter alone | Rejected | 0.745 and 0.742 same season |
| Roster: keep the position-weighted half at 40% | Rejected | The line unit is now a group of its own and was counted twice: 0.815 against 0.834 |
| Headline: 0.60 roster + 0.40 stats | Replaced | Used no result; next-season Spearman 0.670 against 0.716 |
| Headline: results alone | Rejected | Best (0.731) but drops the roster and the box score and duplicates power |
| Headline weights typed by hand | Replaced by a stated rule | Every reading at least 0.2, results the most, within 0.02 of the best blend |

## v4.21 - headline weights, QB tilt, rankings views

| Option | Status | Why |
|---|---|---|
| Headline 0.30 / 0.20 / 0.50 with every reading at least 0.2 | Replaced | The owner set results 2/3, roster 1/6, stats 1/6; next-season Spearman 0.716 -> 0.724; roster and stats add 0.000 beyond points so far and last season at weeks 6, 8, 10 |
| Headline = results alone | Rejected | Best (0.731) but drops the roster and the box score and duplicates power |
| A stats half rebuilt from per-game box scores, each game opponent-adjusted | Rejected | R2 0.435 against 0.500 at the week-8 cut; Kansas State 15th, Nebraska 3rd, LSU 1st on it |
| Results reading with the conference level off, or from power's machinery | Not adopted | Predicts later games equally well (winner 68.8 / 69.0 / 69.2%); would put Boise State 14th-26th and Kentucky 20th-39th; the owner asked for no large changes |
| QB rushing yard at its held-out value (0.68 of a passing yard) | Rejected | Noisy (0.32-1.35 by season); the owner's small tilt (1.05 / 0.6 / 18) costs no accuracy (R2 0.3983 against 0.3970) |
| Showing the earned part-season row as the 2026 Preseason list | Replaced | The export read whichever of the earned and projected rows sorted last; a projected season exports its projection only |

## v4.22 - live power, weekly progression

| Option | Status | Why |
|---|---|---|
| Live power with last season's rating as the prior (the validated version) | Not used for a season in progress | 71.5% / 13.24 against 71.2% / 13.44 for games alone; breaks the rule that no last-season or preseason number enters a live rating |
| Slice the final ratings by week | Rejected | Final numbers contain the later games, so a week's number is not what was known then |
| Rebuild the weekly line unit from per-game advanced rates | Rejected | 2025: correlates 0.98 / 0.98 / 0.98 / 0.78 with the season values, not equal; no 2026 per-game advanced file on disk |
| Player game grades for everyone who played | Rejected | A walk-on with one counted play gets a grade; only players holding a rating that week have one |
| Re-grade every game with the latest opponent strengths | Experiment | Fixed and reproducible, but no longer what the model said that week |
| Repair the zero scores in the 2026 raw file | Reverted | Ratings did not change (the store already restores the zeros on read); the only effect was the live file's records, fixed in the reader |

## v4.23 - ranking methods, units, game logs

| Option | Status | Why |
|---|---|---|
| Rating + games as the default for a season being played | Rejected | The roster and stats come from the games the results part reads, so it counts them twice; not backtested with the play rating as its prior |
| A schedule screen with the rating and grade on each game | Not built | The team page's weekly table already lists game, grade and rating after it; a second place is two copies to keep in step |
| Dropping all-zero defensive lines from the game log | Rejected | A tackle count of 0 is a measured value; dropping it would make zeros into gaps |

## v4.24 - part-time rating, fractional sacks, week-N snapshots

Mirrors the `live-season` and `weekly-progression` METHODS entries and the v4.24 CHANGES entry. Measured by `scripts/validate_part_time_rating.py` on 2021-2025, four cuts a season, leave-one-season-out, scored on the player's level in the games after the cut.

| Option | Status | Why |
|---|---|---|
| Availability term in a part-season rating (v4.20: x sqrt of his share of his team's games) | Rejected | 10.79 mean error at 50-75% of team games against 10.58 for a placebo that deals shares to other players; bias -4.9. It measures how often he plays |
| Level alone, no sample-size adjustment | Rejected | 10.03 at 50-75%, bias -1.21; the curve is 8.80 |
| Level shrunk toward the position mean by reliability R(n) | Rejected | 9.09 at 50-75%, biased high at small samples (+3.94, +6.19 at 50% or fewer) |
| Curve by position family and games played (`PART_SEASON_CURVE`) | Shipped | 8.80 at 50-75%; bias 0.00 in every family; full-time players 7.00 to 6.57. Cost: players rated 85+ play 3.6 lower afterwards |
| Curve applied to finished seasons | Not done | One definition for every season would be its own release (full recompute plus projection gates) |
| Integer sacks and tackles for loss | Replaced | 10.5% of sack values and 3.0% of TFL values are fractions; 2025 mean move EDGE +1.43, DL +1.36, LB +0.71, S +0.40, DB +0.27, CB +0.13; offence 0 rows. Frozen defensive anchors not re-derived |
| Re-rank teams to remove head-to-head inversions | Listed only | `H2H_INVERSIONS_2025_2026.md`: 107 of 500 games (2026 power), 130 of 762 (2025 power); the owner decides |
| Weekly snapshots that keep full-season stat totals | Replaced | At week 1, 595 players held a production rating with no game through it; now 10 (kickers and punters). Placebo: 0 of 6,553 earned ratings move when everything after week 3 is scrambled |
| Re-derive the EDGE/DL/LB anchors after the decimal sack fix (rank-preserving, `scripts/reassess_defensive_anchors.py`) | Proposed, not applied | Holds 85+ per season at EDGE 36 / DL 40 / LB 46 instead of 42 / 53 / 58. Scores are not more repeatable (DL 0.458 to 0.478, others within 0.004), so the evidence does not choose between the counts. CB/S/DB moved 0.8-2.4%, left alone. Needs a full recompute and its own release |
| Keep the volume gate and the tier in front of the part-season curve | Replaced | In 2026 35% of players with 3+ games and an EDGE score were below the gate (11.5 points under their curve rating). On a 2025 replay the change moves 19.5% of part-time player-cuts: error against the later level 15.84 to 10.01, bias -11.08 to +1.64; placebo 10.19 against 8.98 for no change. Cost: bias +13.2 for players who then play under a 60 level |
| Skip only the playing-time tier on part-season ratings | Rejected | Moved 0.0% of players (8.98 either way): a starter-tier player is 100% formula. The gate in front of it was the cause |

## v4.25.1 - the spec, the marker test, the replays

Mirrors the `system-spec` and `weekly-progression` METHODS entries and the v4.25.1 CHANGES entry. The replay checks are
`scripts/validate_snapshot_invariance.py` check (c), which scrambles a finished season's postseason scores and asks whether any week-N team
reading moves.

| Option | Status | Why |
|---|---|---|
| Blank later games by week number only (v4.22 to v4.25) | Replaced | Postseason games are numbered weeks 1 to 5 again, so their scores stayed in every snapshot of a finished season and script 10 solved the results reading from them. Scrambling the 2025 postseason moved the headline of 136 of 136 teams at week 5 (largest 6.10) and 135 at week 15 (4.22), results 135 and 136 (9.16, 6.31). After the fix: 0 of 136 at both weeks |
| Count every regular-season game in `season_in_progress` | Replaced | Four 2025 lower-division games stored as week 1 and dated in December made every 2025 snapshot look like a played season. Counting FBS games only (minimum 5) changes no production verdict 2008-2026, gives 2024's replay the verdict it had at every week, and makes 2025's match it |
| Count FBS games only but keep the minimum at 20 | Rejected | A conference-championship week has 10 to 12 FBS games left, so it would read as a played season: 2024's week 14 would change and a live season would switch to the finished-season method a week early |
| Let the schedule decide for the live season too (v4.25.1 to v4.28.2) | Replaced in v4.28.3 | After championship week only Army-Navy is left, so the live list's power would have gained a rating part between weeks 13 and 14 while the page said games alone. Scripts 17 and 17b now pass `--in-progress` to script 10 |
| Lower IN_PROGRESS_MIN_FBS from 5 to 1 | Rejected (v4.28.3) | It would change week 15 of the 2024 and 2025 replays, the marker test's snapshot, and 2026 would still switch after Army-Navy |
| Special-case 2025 (or the four games) instead of a rule | Rejected | One rule for every season; the next mislabelled game would need another special case |
| Relabel the four 2025 games in `games.json` | Not done | An edit to a gitignored raw file that the next harvest would undo; listed in the spec's outstanding issues |
| Score the marker test with the published season ratings | Rejected | They include the postseason and the line unit; the test needs what was known when the field was picked |
| Snapshot after week 14 for the marker test | Rejected | Week 15 holds the conference championships the committee saw before it picked; week 16 (Army–Navy) comes after the pick and is excluded |
| Bracket accuracy as the headline marker | Rejected | 11 games a season; picks over 22 games and selection over 24 teams are reported with intervals and a placebo instead |
| Make the marker test a gate now | Blocked | The owner's decision (question 3 in the spec); a gate is never added in the release it first judges |
| Type the spec's constants table by hand | Rejected | A hand-typed table drifts: the Methods entry `opponent-strength` gave the cross-conference weight as 1.0 until v4.18 while the code had 1.5. The table is generated and a test fails on a difference |

## v4.27 - the earned order, two-game players

| Option | Status | Why |
|---|---|---|
| A second number, earned (cap 7, bonus 12, no rating part), the default order everywhere a rank is shown | Shipped | The owner: a two-loss team that lost head to head should not be top 5, nor a three-loss team top 15. 2026 through week 10: Alabama 1 to 6, LSU 7 to 19, Liberty 13 to 25, New Mexico 15 to 17. Cost if it replaced power: 72.0% to 69.3% of later winners after week 10, miss 13.21 to 13.76, which is why it does not |
| Change power's own constants | Rejected | The accuracy above, and 46 teams move 10 or more places. A separate number costs power nothing |
| Win bonus 14, cap 28 | Rejected | 71.5%; Alabama 3rd, LSU 9th: does not meet the owner's conditions |
| Cap 14, bonus 14 | Rejected | 70.0%; Alabama 4th, LSU 15th: does not meet them |
| Wins and losses only, opponents kept | Rejected | 68.6%; Alabama 6th, LSU 20th. Meets them but discards margin altogether for 0.7 fewer points of winners |
| Fewest losses first, power within | Rejected | 69.7%; Alabama 12th, LSU 33rd, 8-1 Liberty and New Mexico above Alabama |
| Cap blowouts in the results reading at 21 or 28 | Rejected | Mean miss 13.07 to 13.21 and 13.13 after week 10; LSU stays 2nd on the headline |
| Conference level off in the results reading | Not adopted | LSU 4th, Alabama 5th on the headline at no measured cost (72.2% against 71.8%, miss 13.09 against 13.07); declined in v4.21 as too large; SEC teams beat their number by 1.55 in bowls (s.e. 1.82) and are 28-2 outside the league in 2026 |
| A head-to-head tie-break | Not built | 62 pairs after week 10: the head-to-head winner did 2.34 worse afterwards than the team ranked above it (s.e. 1.76, placebo p 0.21). No predictive case; it may still be wanted as a presentation rule |
| More weight on the loss column in power | Rejected | At equal power a team with an extra loss did 1.54 to 1.83 points better afterwards: power already counts a loss for more than it predicts |
| Two games in a season in progress rated through the three-game line | Shipped | The owner's rule. Against how he went on to play (2024-2025, 3,115 player-cuts): 9.86 against 17.49 for the low-game rule; placebo 11.27; position mean 10.92. Cost: a player who never plays again publishes about 14 points higher, unscorable; rated 80+ then plays 4.8 lower |
| A line fitted for two games | Rejected | 9.91, equal accuracy; better bias (-0.25 against +0.99), but a slope of 0.17 to 0.45, so performance counts for less, and six more constants. Max Cutforth about 75.6 instead of 83.0 |
| His own level, believed entirely | Rejected | 12.95, bias -4.78; misses by 7 more below a level of 60 and runs 7.9 hot at 75 and up |
| Keep the low-game rule and treat a missing recruiting grade as unknown | Not built for two games | 1,197 players with no grade were rated 35.5 and earned 66.7 the next year (recruited 54.4 to 63.9; gap 21.71, shuffled 0.41). Correcting the level cuts their miss from 31.18 to 6.22. It still stands for one game and finished seasons |

## v4.29 - the earned order's power gap and big games

| Option | Status | Why |
|---|---|---|
| One power/non-power gap, ridge 75, with title games at 1.5 | Shipped | Boise State 21 / 14 / 17 / 13 on the owner's four scenarios; 2.2 places off the committee in 2026 |
| A level for every conference, ridge 25 | Rejected | Texas 10-3 to 3rd, LSU 7-5 to 24th; 3.4 places off the committee in 2026 |
| The gap at ridge 100 | Replaced before shipping | 19th for Boise State once title games weigh 1.5 |
| Big games at 2 or 3 | Rejected | The champion is first in 12 of 12 at any weight from 1; postseason picks fall to 55.88% and 54.55% |
| Seed the playoff picture on the final order | Rejected | The field would be picked with its own bracket's results |

## v4.33.1 - bowls in a live run (mirrors CHANGES `v4.33.1-live-regular-season`)

| Option | Status | Why |
|---|---|---|
| Live run reads regular-season games everywhere but the earned order | shipped | Replay vs live, week 15: stats 2.92 -> 0.05, results 1.66 -> 0.05, players 1.2 -> 0.0. Earned and power unchanged (0.00). |
| Keep bowls in live opponent strength (v4.33 as shipped) | rejected | Breaks 01b's rule (earned order only) and the replay identity; moved 8,068 player ratings on no player's own games. |
| Drop the line unit from a live run in bowl season | rejected | Roster half would jump up to 6.7 (Old Dominion) at the first bowl, a larger error than the leak. |
| Request /stats/season with seasonType=regular | rejected | Changes the cache key every finished season reads; those need full totals. |

## v4.34 - bowls in player and team ratings during the postseason (mirrors CHANGES `v4.34-bowls-in-ratings`)

| Option | Status | Why |
|---|---|---|
| Live run counts bowl box scores and scores everywhere (switch on) | shipped | Owner's decision, 2026-12-22. Bowl-team players with a bowl game moved 0.67 on average; teams -1.32 to +1.34; teams with no bowl 0.17 (opponent strengths). |
| Live run reads regular season only (v4.33.1, switch off) | superseded | Built and measured the same day (replay identity 0.05); never pushed. Kept behind the switch. |
| Wait for the title game and rate 2026 once as a finished season | rejected by the owner | Ratings would ignore the bowls for three weeks. |
| Add postseason season totals (/stats/player/season postseason) | not done | Script 06 reads game rows; postseason totals would also mark 2026 finished for 17b. |

## v4.36 - game win probability: options and what decided them

| Option | Status | Measurement |
|---|---|---|
| Strength gaps solved before each week, last season as prior, five-coefficient logistic | Built (research) | Brier 0.1863 vs home-always 0.2425, market 0.1769, 2021-2025 out of sample |
| Logistic on the end-of-season power gap | Rejected | Leaks the game's own result into its probability; not scored |
| Playoff / bracket odds by Monte Carlo on these probabilities | Blocked | Postseason Brier 0.248 vs a coin flip's 0.249 (214 games); the market's 0.220 shows signal exists that public results lack |
| The market spread as an input | Rejected | Would copy the benchmark |
| Postseason features from data on disk: portal entrants (70+) before the bowl, coaching change, players drafted rounds 1-3 next spring | Rejected for now | Leave-one-season-out, 214 bowls 2021-2025: recalibrated model 0.2401; + portal 0.2379; + coach 0.2381; + draft proxy 0.2459; all three 0.2434; placebo 0.2516; market 0.2203. `scripts/research/post_features.py` |
| Postseason availability (script 26: regulars absent from the bowl tagged drafted or portal-before) plus a late coaching change | Promising, upper bound, not shippable | 349 bowls 2016-2025 without 2022, leave-one-season-out: 0.2444 to 0.2341 (2021+: 0.2407 to 0.2211; market 0.2230). Gain 0.0103, 95% bootstrap -0.0009 to 0.0218. Absence comes from the bowl's own box score, so it is not available before kickoff. `scripts/research/post_availability.py` |
| The same, also counting portal entries 1-60 days after the bowl (how 2025-26 sit-outs appear) | Promising, more hindsight | 0.2329 (2021+: 0.2197 against the market's 0.2230); gain 0.0116, 95% bootstrap 0.0003 to 0.0230 |

### v4.37 - strength of conference

| Option | Verdict | Measurement |
|---|---|---|
| Bowl record as the score of a conference | Rejected (shown as a column) | Stronger conference by the regular season won 50.6% of 393 bowls 2016-2025; conference gap Brier 0.2508 against a coin's 0.250 |
| Mean team rating as the score | Rejected (shown beside) | Reads rosters and stats, not only games against outsiders; same order as strength in 2026 |
| Win percentage against outsiders | Rejected | Ignores opponent and margin; records are shown split by opponent tier instead |
| Mean of members' solved strength (shipped) | Shipped | Membership shuffled: spread 3.9 (max 6.7) against the real 11.0 points a game |

## v4.38 - the 2027 offseason file (mirrors METHODS `offseason-2027`)

| Option | Status | Measurement |
|---|---|---|
| Infer departures from class year (seniors and fifth-years leave) | Rejected | Rosters 2023-26: 42.8% of fifth-years and 63.9% of fourth-years were on an FBS roster the next season |
| Link a portal name against every 2026 roster | Rejected | Common names repeat across rosters; a wrong link carries another player's rating |
| Link against the origin school's 2026 roster only, exact then difflib 0.86, ambiguous not guessed (shipped) | Shipped | 1,818 of 1,873 FBS entrants linked (97.1%); 7 of 7 close links and 941 of 941 FCS origins correct by hand |
| Link a name held twice on one roster when both rows share a position group: the row with the 2026 games, then the one with a history (v4.46) | Shipped | 6 of 7 ambiguous entries linked, read by hand; the games sat on the newer id in 3 of 5, so "prefer the returning id" was rejected |

## v4.46 - extras, the map and Portal Results (mirrors METHODS `team-game-extras`, `portal-results`)

| Option | Status | Measurement |
|---|---|---|
| Hometown dots on a drawn US map | Rejected | Hometowns are city and state names without coordinates; the state tile map shows what the data supports |
| Shade a state's mean over every rated player | Rejected | North Dakota's 5 rated players topped the 2025 map at 72; 20 rated is the floor |
| A page per data source (Lines, Weather, Draft) | Rejected | Each answers a question asked on an existing screen; a page each would add back hand-offs v4.45 removed |
| Judge a portal mover against carry-forward | Rejected | MAE 10.55 against 9.63 for the stayer-matched expectation |
| Player files slim as one object per row | Rejected | 2026: 8.9 MB; by column (field names once) 3.0 MB, rebuilt into objects in the loader |



## v4.52 - portal demand (mirrors METHODS `portal-demand`)

| Option | Basis | Status | Why |
|---|---|---|---|
| Train only on the last two or three cycles | rehearsals 2025 and 2026 | rejected | 0.002 to 0.010 lower log loss, but chosen by looking at the test cycles themselves; all cycles kept |
| No label shift | the same tests | rejected | log loss 0.899 / 0.927 against 0.891 / 0.911, and a larger bias; the gate passes either way, so the shift does not move it |
| Take a missing destination as "none" as recorded | 9,870 entrants | rejected | 508 withdrawals and 271 unrecorded FBS landings were mislabelled; fixing them took log loss from 0.943 / 0.979 to 0.899 / 0.927 before the shift |

## v4.54 - pay sources and the finished 2026 (mirrors METHODS `nil-reference` and CHANGES `v4.54-...`)

| Option | Status | Why |
|---|---|---|
| A per-player estimate of what a portal player is seeking | rejected | No per-player payments exist in any source held, so it cannot be tested. Demand (where players like him landed) is the tested stand-in. |
| On3 NIL valuations | rejected | Owner, 2026-12-30: excluded. Its terms page refused an automated read. |
| Knight-Newhouse finances as a school's budget | rejected | Raw download needs a personal registration; terms allow non-commercial use with credit; fiscal 2025 predates revenue sharing ($52.93M across FBS publics). Revisit with fiscal 2026. |
| The revenue-sharing cap as a school's budget | rejected | About $20.5M for 2025-26 is every school's ceiling for all athletics, not football spending; the same number on every board. |
| Switch the site's 2026 player numbers to the finished ratings now | deferred | About 20 call sites in 10 app files branch on the live / projected season lists, and the title game is unplayed. The finished ratings are the 2027 projection's base meanwhile; they run 2.81 below live (r 0.912, 4,416 players with 6+ games). |
| Script 16 for 2027 | rejected | No 2027 roster exists to project. |
| trajectory.json on the Portal | rejected | 2.8 MB for 931 rows; script 28 carries the five fields instead (+33 KB). |

## v4.55 - demand on finished 2026 inputs (mirrors METHODS `portal-demand`)

| Option | Status | Why |
|---|---|---|
| Keep reading 2027 entrants on their live 2026 rating | rejected | The model trains and was tested on finished-season ratings; live runs 3.48 higher for the 1,164 entrants rated both ways. It read closer to where players land only by offsetting the measured low bias with a scale mismatch. Finished inputs: rank correlation 0.966 with live, mean P(Power) 49.7% against 52.4%. |
| A sort by projected gain (2027 minus 2026) | rejected | The two numbers are on different scales until the site's 2026 switches to finished ratings. |


## v4.56 - the 2027 depth chart (mirrors METHODS `depth-chart-2027`)

| Option | Status | Why |
|---|---|---|
| Remove fourth-years too | rejected | 63.9% of fourth-years were on a roster the next season |
| Keep everyone not in the portal | rejected | Leaves every player out of eligibility on the chart; the owner asked for fifth-years removed |
| Place recruits among rated players by a grade-to-rating map | rejected | No measured map ships; recruits follow every rated player |


## v4.57 - conferences across seasons (mirrors METHODS `conference-strength`)

| Option | Status | Why |
|---|---|---|
| Drop Independents from the solve too | rejected | Their games link several conferences (Notre Dame plays the ACC, Big Ten and others) |
| Plot teams at their strength instead of national rank | rejected | The question is about the top 10 and top 30, which are ranks; the rank matches Rankings |
| One coloured line per conference over time | rejected | Ten or eleven hues cannot be told apart; one conference in the accent over grey context |


## v4.58 - draft or transfer candidates (mirrors METHODS `depth-chart-2027`)

| Option | Status | Why |
|---|---|---|
| Label candidates "probable" | rejected | 53.3% of past candidates left: more likely than not, but only just |
| Remove candidates from the chart | rejected | 46.7% were back the next season |


## v4.59 - draft link fallback, 2027 Roster rules (mirrors METHODS `team-game-extras`, `depth-chart-2027`)

| Option | Status | Why |
|---|---|---|
| Name fallback on the pick's own school, two seasons before the draft, unique match, player holds no pick | shipped | Agrees with the athlete-id link on 3,904 of 3,909 picks (99.9%); links 89 more (4,010 -> 4,099) |
| Match a pick's name across every school | rejected | The pick names its school; another school's roster can only add false matches |
| Link the 252 picks drafted in 2008 | blocked | Their last college season (2007) is before the archive |
| Keep the 2027 Roster's "back" as simply "not in the portal" | rejected | It disagreed with the 2027 depth chart on the same team (Boise State 95 vs 81) |
