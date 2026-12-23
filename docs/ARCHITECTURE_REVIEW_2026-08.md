# Architecture review — the foundation, measured

*2026-08-13. Review and planning. Everything below was measured against the data on disk
during this review; the scripts that produced each number are named beside it.*

> **Corrected the same week, by v4.5.** Two figures in §1 were computed on the production
> composite and then used to draw conclusions about the *published* rating, which is a
> different quantity — the tiers and the recruiting blend shrink it, most at the positions
> the conclusions were about. Both tables below are kept as published and the corrected
> numbers sit beside them. The direction survived; the size of the gap did not.
>
> §6's Phase 0 is now shipped, and §4's defect list is four items shorter. Status is marked
> inline.

The brief was: the foundation is not solid enough to build playoff prediction and roster
analysis on top of, so fix the rating and therefore the projection, and start using the
seventeen supplemental datasets that have been harvested and left unread.

The review agrees with the premise and disagrees with the diagnosis. The foundation's
problem is not that the formulas are wrong. It is that **nobody had measured how much of a
rating is signal**, so every argument about improving it — including the roadmap's — has
been conducted without the one number that decides which improvements are even possible.

That number now exists. `scripts/validate_reliability.py`, new in this pass.

---

## 1. The finding that reorders everything

Build each player's season composite twice — odd weeks and even weeks — and correlate the
halves. Spearman-Brown corrects that to what a full season's self-agreement would be. The
square root of it is the **noise ceiling**: the highest correlation this measurement could
have with *any* perfectly measured truth, including EA, the NFL draft, and the player's
own next season.

| position | n | split-half | reliability | noise ceiling |
|---|---:|---:|---:|---:|
| QB | 1,697 | 0.779 | **0.876** | 0.936 |
| RB | 4,056 | 0.790 | **0.883** | 0.940 |
| WR | 5,883 | 0.725 | **0.840** | 0.917 |
| LB | 6,410 | 0.648 | 0.786 | 0.887 |
| TE | 1,594 | 0.600 | 0.750 | 0.866 |
| S | 2,590 | 0.520 | 0.684 | 0.827 |
| EDGE | 1,981 | 0.479 | 0.648 | 0.805 |
| DL | 6,187 | 0.457 | 0.627 | 0.792 |
| DB | 4,755 | 0.438 | 0.609 | 0.780 |
| CB | 2,073 | 0.420 | **0.591** | 0.769 |

*2016–2025, ≥3 games in each half, 37,226 player-seasons.*

A corner's first half-season and his second half-season agree at 0.42. Not with EA, not
with the draft — **with himself**. Whatever we compute from that, the ceiling on its
agreement with the truth is 0.77.

**Corrected in v4.5.** That table is the reliability of the production *composite*. Carried
through script 07's full mapping — anchors, games confidence, the playing-time tier and the
recruiting blend — the *published* rating is steadier, and steadier by most exactly where
production is least measurable:

| position | composite | published OVR | gap |
|---|---:|---:|---:|
| S | 0.684 | **0.810** | +0.126 |
| DB | 0.609 | **0.723** | +0.115 |
| CB | 0.591 | **0.700** | +0.108 |
| TE | 0.750 | 0.827 | +0.077 |
| DL | 0.627 | 0.700 | +0.073 |
| WR | 0.840 | 0.908 | +0.068 |
| LB | 0.786 | 0.853 | +0.067 |
| EDGE | 0.648 | 0.709 | +0.061 |
| RB | 0.883 | 0.931 | +0.048 |
| QB | 0.876 | 0.919 | +0.044 |

The gap is the shrinkage, and it is worth stating plainly what it is and is not:
**repeatability, not truth.** Blending a production number toward a recruiting grade that does
not vary between halves makes it repeat better without making it more right. A rating that is
100% recruiting has reliability 1.0 and says nothing about the season it describes.

Now put the shipped rating's year-over-year persistence beside that ceiling:

| position | pairs | persistence | ceiling | share of ceiling reached |
|---|---:|---:|---:|---:|
| DB | 6,343 | 0.538 | 0.609 | **0.88** |
| CB | 2,892 | 0.491 | 0.591 | **0.83** |
| EDGE | 2,012 | 0.516 | 0.648 | 0.80 |
| DL | 6,649 | 0.473 | 0.627 | 0.75 |
| TE | 3,893 | 0.548 | 0.750 | 0.73 |
| LB | 7,671 | 0.550 | 0.786 | 0.70 |
| S | 3,411 | 0.473 | 0.684 | 0.69 |
| RB | 6,995 | 0.587 | 0.883 | 0.66 |
| WR | 10,814 | 0.551 | 0.840 | 0.66 |
| QB | 3,519 | 0.555 | 0.876 | **0.63** |

**That table divides by the wrong ceiling, and v4.5 re-ran it.** Persistence is measured on
the published OVR, so the bound on it is the published OVR's reliability, not the composite's.
Against the right ceiling:

| position | persistence | OVR ceiling | share reached | as published above |
|---|---:|---:|---:|---:|
| EDGE | 0.516 | 0.709 | **73%** | 80% |
| DB | 0.515 | 0.723 | **71%** | 88% |
| CB | 0.491 | 0.700 | **70%** | 83% |
| DL | 0.473 | 0.700 | 68% | 75% |
| TE | 0.548 | 0.827 | 66% | 73% |
| LB | 0.550 | 0.853 | 64% | 70% |
| RB | 0.587 | 0.931 | 63% | 66% |
| WR | 0.551 | 0.908 | 61% | 66% |
| QB | 0.555 | 0.919 | **60%** | 63% |
| S | 0.473 | 0.810 | **58%** | 69% |

The conclusion holds in direction and weakens in size: the spread is 58–73%, not 58–88%, and
safety joins the offensive positions at the bottom rather than sitting mid-table. "Defence is
somewhat nearer its ceiling" is supportable; "defence is nearly done" is not.

Read the last column as *how much of the achievable year-over-year signal we already
extract.* It inverts the roadmap — by less than first published, and still decisively:

- **Corners, edge rushers and the generic DB group are at 70–73% of their ceiling.** Their
  projections are not bad because the model is weak. They are bad because a corner's season
  is barely measurable, and the things that would measure it — targets allowed, coverage
  snaps, missed tackles — do not exist in any source (`API_INVENTORY.md`, verified by key
  scan). **No feature will fix this. Only a new measurement would, and there is not one to
  buy.**
- **Quarterbacks, receivers and safeties are at 58–61%.** QB production is measured cleanly
  (0.919 on the published number) and predicted poorly (0.555). That gap is real change the
  model is not capturing — and it is the largest modelling headroom in the system.

So the queue is upside down. The defensive rating, which the roadmap makes the headline,
is nearer done than the positions the roadmap treats as solved — and offensive projection is
where the remaining accuracy lives.

**One hypothesis for the spread, tested and rejected** (v4.5). A corner records 3.6 countable
events a game against a running back's 8.4, so some of this could be observation count rather
than a property of the position. Pooling every position and bucketing by events per game, the
curve is **U-shaped**: the least-observed decile (1.4 events) is the *most* repeatable at
0.878, because a player with almost no events reliably produces almost nothing. Across
positions the correlation between reliability and event count is only **+0.44**, and tight
end has the fewest events of any position (2.0/game) with the fourth-highest reliability.
Observation count does not explain the spread. It is a property of what each position's
statistics actually measure, which is the harder and more useful answer.

---

## 2. Four things that were going to be built, tested first

Each of these was on the roadmap or implied by it. Each was measured this week. Three
failed, one is small and real. Every experiment is reproducible from the tables on disk.

### 2a. Per-game defensive denominator — **rejected**

The v4.3 opportunity index is one clipped number per team-season. `team_advanced_games.json`
(110 MB, harvested, never read) carries `defense_plays` for **35,422 team-games, complete
2008–2025**, and 78% of the variance in plays faced is *within* a team-season, invisible to
a season-level index. Obviously worth doing.

It is not. Scored the way v4.3 scored the season index — within-position Spearman against
EA, 2024 and 2025, with the denominator applied per game inside the sum the EDGE score
already builds:

| variant | mean Spearman | Δ vs no denominator |
|---|---:|---:|
| A — no denominator | 0.5339 | — |
| B — season index (**shipped**) | 0.5448 | **+0.0109** |
| C — per-game index (proposed) | 0.5417 | +0.0078 |
| P — placebo, plays shuffled across teams | 0.5355 | +0.0016 |

The finer-grained version is *worse* than the coarser one it would replace. Plays faced
varies game to game mostly through tempo and game script, which is noise about the player;
the season average is the part that carries information. Same shape as the havoc-share
result in v4.3 — and the same conclusion: keep B, publish C's failure.

### 2b. Fitted defensive weights — **rejected, and the reason matters**

`DEF_STAT_WEIGHTS` (sacks 7.0, hurries 2.5, tackles 0.3 …) is hand-set and has never been
fitted to anything. The draft is 18 years deep and was decided without seeing our numbers,
so: fit a logistic model on the identical inputs, train ≤2018, score 2019–2025 on whether
the player was drafted out of that season or the next two.

| position | AUC fitted | AUC shipped OVR | AUC raw edge_score |
|---|---:|---:|---:|
| EDGE | 0.816 | 0.850 | 0.851 |
| DL | 0.787 | 0.794 | 0.806 |
| LB | 0.825 | 0.839 | 0.844 |
| CB | 0.745 | 0.821 | 0.833 |
| S | 0.776 | 0.850 | 0.853 |
| DB | 0.763 | 0.818 | 0.826 |
| **mean** | **0.785** | **0.829** | **0.836** |

The hand-set weights beat the fit at every position. **The weights are not the problem; the
inputs are** — which is the same answer §1 gives, arrived at independently.

Two corrections this forces on the current story:

- The roadmap's headline argument — "our defensive ratings order draft picks at 0.13–0.25
  against 0.42–0.49 for offence" — is measuring rank agreement *among players who were
  already drafted*, the hardest and most selected slice. On the plain question *does this
  rating separate the drafted from the undrafted*, defence scores **AUC 0.83**. Both numbers
  are true and they support opposite conclusions. Publish both.
- `games` is the strongest single fitted feature at almost every position. Availability is
  not a confound to be scrubbed out of a production rating — it is most of what the draft
  itself rewards.

### 2c. Usage (snap share) — **the coverage is the opposite of what the roadmap says**

The roadmap makes snap share the next phase, on the grounds that it "matters most for
defence". Measured over **rated** player-seasons rather than over all stat rows:

| group | rated player-seasons carrying a nonzero `snap_pct` |
|---|---|
| QB | 94–99% every season 2013+ |
| RB / WR | 88–96% |
| TE | 81–93% |
| **all defence** | **15 rows out of 43,008 since 2016 — 0.03%** |
| K / P | 0% |

Snap share and PPA are offence-only. The dataset the roadmap earmarked for the defensive
fix does not reach defence at all, and its coverage of offence is far *better* than the
29.8% the roadmap records (that figure counts every stat row, most of which belong to
players nobody rates).

So the usage question is entirely an offensive question, and there it is answerable:

| features (same 11,342 pairs, train ≤2020, test 2021–24) | MAE | Spearman |
|---|---:|---:|
| this season's OVR alone | 8.851 | 0.512 |
| + snap share | 8.853 | 0.518 |
| + per-snap efficiency | 8.813 | 0.521 |
| + both | **8.800** | **0.524** |

Snap share alone buys nothing. **Per-snap efficiency** buys 0.04 MAE and +0.013 Spearman —
real, replicated at QB (−0.19 MAE) and WR (−0.14), absent at RB, negative at TE. That is a
worthwhile sub-rating and an honest one. It is not a foundation fix, and the roadmap's
framing of it as the headline should be retired.

### 2d. Reliability-weighted career blending — **inconclusive, do not ship yet**

If one defensive season is 0.59 reliable, blending it with the player's own prior seasons
should help most exactly where reliability is lowest. It does the opposite: the correlation
between a position's reliability and the blend's benefit is **−0.67**. Blending helps QB
(−0.23 MAE), RB (−0.14), WR (−0.12), DL (−0.35); it hurts DB (+0.10), S (+0.10).

The likely reason is that a noisy position's career prior is itself built from noisy
seasons, and that the OVR has already been shrunk once by the playing-time tiers. The idea
is not dead — it needs the blend fitted per position rather than assumed equal to
reliability — but it is not a result yet.

---

## 3. What works, and should not be touched

Stated because a review that only lists problems gets the priorities wrong.

- **The absolute-anchor design.** Fixed `EDGE_OVR_ANCHORS` and `COMPOSITE_OVR_ANCHORS`,
  era-bucketed, never rank-matched to a pool. This is the decision that makes 2012 and 2025
  comparable and it is worth more than any accuracy tweak proposed below.
- **The withdrawal of the OL player rating.** Refusing to publish a number is the strongest
  thing this project has done. The line-unit replacement validates at +0.179 against
  linemen drafted where its predecessor scored −0.274 against EA.
- **The placebo discipline.** Shuffled-control tests killed havoc share in v4.3 and killed
  2a and 2b in this pass. Very few hobby projects have this and it is why the negative
  results above are trustworthy.
- **The documentation set.** `FORMULAS.md` / `ALTERNATIVES.md` / `API_INVENTORY.md` are
  better than most production analytics teams maintain, and `methods.html` publishes them.
- **Test suite: 283 passing** (`CLAUDE.md` still says 41 — corrected).
- **The season contract.** `manifest.json` and `js/config.js` agree, enforced by
  `tests/test_export_contract.py`.
- **`avg_top()` returning `None`.** The rule that an absent measurement must never become an
  average one is applied universally, and it is the correct instinct throughout.

---

## 4. Defects found in code and docs

Ordered by how much they can mislead a reader or cost a run.

| # | Where | What | Severity |
|---|---|---|---|
| 1 | `06_compute_edge_scores.py:228-256` vs `FORMULAS.md` §0, `RATING_AND_PROJECTION_MODEL.md`, `js/methods.js:72` | The opponent multiplier is documented as symmetric `[0.55, 1.45]`. The code is **asymmetric: `1 + z·0.35` up to 1.70, `1 + z·0.12` down to 0.76**. Three documents and the public methods page state a formula the code does not implement — on the page whose premise is "as the code actually computes it". **Fixed in this pass.** | high (credibility) |
| 2 ✅ **fixed v4.5** | `07_compute_player_ratings.py` | `STAT_FALLBACK_TARGETS` maps the no-EDGE pool through `np.percentile(...)` — pool-relative scaling, the exact mechanism `AUDIT_FINDINGS.md` §9 forbids. Bounded (caps at 78) and cross-season pooled, so the damage is small, but the guarantee as written is not true of every path. | medium |
| 3 ✅ **fixed v4.5** | `07_compute_player_ratings.py` | `rate_position()` loads and re-rates **every season** of a position to return one season, and `main()` loops seasons on the outside. A `--all-seasons` run therefore rebuilds the full cross-season frame 19×12 times and rewrites the 112 MB `ratings.json` 19 times. The v4.3 fix cached the *raw tables*; the quadratic work is the per-row feature loop above them, which is still there. | medium (run time) |
| 4 ✅ **fixed v4.5** | `07_compute_player_ratings.py` | `classify_playtime_tier` falls back to `volume_score` when the position's canonical stat key is missing. `volume_score` is a different quantity on a different scale, so the tier thresholds (`QB starter ≥ 100 passingATT`) are being applied to a number that does not mean attempts. | medium |
| 5 | `data/computed/ratings.json` | 112 MB holding every engine in one file, rewritten whole on every season of every run. Should be split per engine (and probably per season) — `read_ratings()` already exists as the only correct way to read it, which is a workaround for the shape rather than a fix. | medium |
| 6 | `player_wepa.json` | 1,734 rows with `wepa_kind = "kicking"` and **`wepa` null in every one**. The harvest wrote the envelope of an empty response. | low |
| 7 | `venues.json` | 844 rows with `season = 0` and `team_id = null` — as harvested it cannot join to anything. | low |
| 8 | `cfp_participants.json` | 24 rows, 2024–2025 only. This is the playoff model's *ground truth* and it is two seasons deep. Any backtest claim must be framed around that, not around bracket accuracy. | low, but plan-shaping |
| 10 | `PLAYTIME_TIERS` | **DB had no entry**, so every one of 23,353 DB player-seasons classified as a starter and was rated on the full formula with no recruiting anchor. Found in v4.5 while checking defect 4; fixing it moved 7,138 ratings and raised agreement with EA from 0.6132 to 0.6497. ✅ **fixed v4.5** | was high |
| 11 | script 07 | `EDGE_OVR_ANCHORS` has **no era buckets**, though `FORMULAS.md` describes three, and `get_rating_era()` is dead code with no call sites. Untouched — changing anchors moves every rating at once. | medium |
| 9 | frontend `data/` | `players_2025.json` is 13.7 MB and the grid needs a dozen fields; `trajectory_detail.json` 5.5 MB. Already in the roadmap's debt list; still true. | low |

---

## 5. Two structural conclusions

### 5a. The team rating restates SP+

Our team rating correlates 0.914 with Elo across 2,303 team-seasons; SP+ alone correlates
0.939. On the test that matters for the playoff model — **preseason** prediction of the next
season's games, everything lagged one year, held out on 2021–2025:

| predictor | Brier | log loss | AUC | accuracy |
|---|---:|---:|---:|---:|
| home field only | 0.2435 | 0.680 | 0.512 | 57.8% |
| prior-season SP+ | **0.2136** | 0.615 | 0.706 | 65.1% |
| our prior-season team rating | 0.2154 | 0.619 | 0.700 | 64.6% |
| ours + SP+ | 0.2137 | 0.615 | 0.706 | 65.0% |
| ours + SP+ + returning production | 0.2140 | 0.617 | **0.710** | **66.6%** |
| market closing spread *(knows injuries; a ceiling, not a competitor)* | 0.1816 | 0.537 | 0.795 | 72.0% |

Our rating adds **nothing** to SP+ (coefficient +0.0065 against SP+'s +0.0595; Brier
unchanged at the fourth decimal). That is not a failure — the team rating is 50% SP+ by
construction — but it means the playoff model cannot be sold as *our* team rating driving
it. It is honest to build the playoff model on prior-season SP+ plus our projected roster
strength, and to publish the ablation showing what each contributes.

### 5b. Two thirds of every roster is a recruiting grade in a production costume

`apply_multi_tier_treatment` blends the formula with `fallback_rating(stars, pos_avg)`, and
for the `bench` tier the rating *is* `pos_avg + STARS_OVR_DELTA[stars]` — a six-valued step
function. `FORMULAS.md` §7 says this plainly; the site does not. A backup's 54 and a
starter's 54 are different kinds of object and nothing in the data model distinguishes them.

This is the same category error as the withdrawn OL rating, differing only in degree, and
the fix is the one already proposed in the model doc as "Production and Talent as two
numbers". It is now cheap: every row already knows its tier.

---

## 6. The plan

Ordered so that each phase's gate is a measurement, and so that nothing downstream is built
on a number that has not passed one.

> **Owner's decisions, 2026-12-22.** Approved now, "especially with testing": (a) the 2026 preseason scorecard
> (`docs/PLAN_2026-12_NEXT_FEATURES.md` item 2; built in the v4.35 session as script 23) and (b) the game win-probability
> and playoff-odds model (Phase 3 item 10 below; script 25). **Held:** Phase 2 item 9 (QB and WR projection features) waits
> until the v4.35 features are complete, and then joins the plan. Paused: the kicker and punter rework (`docs/IDEAS.md`).
>
> **What's next, as of 2026-12-22 (after v4.35 and v4.36):**
> 1. **Postseason signal for the game model.** The model has no bowl skill (Brier 0.248, coin 0.249, market 0.220). On-disk
>    proxies gain about 0.002 each (portal entries before the bowl, coaching change). Real opt-out and availability data, which
>    the owner wants harvested "wherever we can" (NIL, opt-outs, injuries), is being surveyed in the v4.35 session. When it
>    lands, re-score in `scripts/research/post_features.py`. Bracket odds stay blocked until postseason Brier clearly beats 0.249.
>    **Update, same day:** script 26's availability file (v4.35 session) closes most of the gap as an upper bound: absences
>    plus a late coaching change take 2021+ bowls from 0.241 to 0.221, level with the market's 0.223. The interval on the gain
>    (-0.001 to 0.022) includes zero, and absence is read from the bowl's own box score. The next step is a PREGAME source: an
>    opt-out list dated before kickoff, or portal and draft declarations with dates, re-scored the same way
>    (`scripts/research/post_availability.py`).
> 2. **Scorecard final pass after the title game (about 2027-01-19)** on finished-season ratings. It settles whether the
>    projections' -4 bias is the projections or the in-season target (2026-to-date returners +4.6 to +5.3, against +2.6 to +3.2 in
>    finished seasons).
> 3. **Game model calibration.** It misses its ±5 gate by 1.0 point in the 10-20% bin. Try a postseason/early-week recalibration
>    fitted out of sample. Do not loosen the gate.
> 4. **QB and WR projection features (Phase 2 item 9).** Held by the owner until the v4.35 features are complete, then sized
>    against the scorecard's per-position misses.
> 5. **Page work, owner's design call first.** Game-screen line "Model x% · Market y%"; regular-season game probabilities.
> 6. **Paused:** distance-based kicker and situational punter ratings (`docs/IDEAS.md`).

### Phase 0 — make the foundation legible (days, no accuracy claims) — ✅ **shipped v4.5**

1. ~~**Ship reliability.**~~ Done, and extended: it now measures the composite *and* the
   published OVR, and is on the pre-ship checklist in `CLAUDE.md` §4.
2. ~~**Publish `rating_basis` on every rating row.**~~ Done — `production` 70,718 rows,
   `blended` 4,456, `recruiting` 29,427, `withheld` 47,958, chipped in the UI, four tests in
   the contract suite. No OVR moved for it.
3. **Per-position confidence** — done, but **not the way this said**. Feeding the noise
   ceiling into interval width failed its own gate: mean |coverage − 80| across positions went
   3.2 → 5.9 points. Residual quantiles measured per position ship instead, and take defence
   from 4.2 → 2.3 points off target with CB at 80.4%. Reliability bounds what a rating can
   *know*; it does not describe how a projection of it *errs*.
4. ~~**Fix the defects in §4**, items 1–4.~~ Done, plus two found while doing it: DB had no
   tier entry at all (defect 10 — 7,138 ratings moved, EA agreement 0.6132 → 0.6497), and
   `EDGE_OVR_ANCHORS` has no era buckets despite three being documented (defect 11, untouched).

### Phase 1 — the rating, where reliability says there is room

5. **Offensive per-snap efficiency as a published sub-rating**, not folded into OVR.
   Coverage 88–99% of rated offensive players 2013+; worth 0.04 MAE and +0.013 Spearman on
   projections (§2c). Marked absent, never zero, before 2013.
   *Gate: distribution shape unchanged; the sub-rating must beat its own shuffled placebo.*
6. **Production vs Talent as two numbers** for the sub-threshold two thirds (§5b).
   *Gate: it is a labelling change — the gate is that no OVR moves.*
7. **Defence: stop adding machinery.** State the ceiling on the player page, widen the
   intervals, and publish both draft numbers (AUC 0.83 separation, 0.13–0.25 ordering).
   The only defensive idea left with headroom is a properly fitted multi-season blend
   (§2d), and it must clear a per-position fit before it ships.

### Phase 2 — the projection

8. **Separate the point estimate from the interval** (`ALTERNATIVES.md` D7). The compressed
   spread (P2) and the 80% coverage target are in direct tension on one dial, and §1 says
   part of the "missing" spread is measurement noise that *should not* be predicted.
9. **QB and WR first.** They sit at 63–66% of their ceiling — the largest headroom in the
   system. Candidate features: per-snap efficiency (5), transfer context (D4), returning
   production of the offence around him.
   *Gate: MAE on the same held-out split used in §2c, against 8.800.*

### Phase 3 — the playoff model (unblocked, with a caveat)

10. Build it on **prior-season SP+ + projected roster strength + returning production**,
    with our team rating included and ablated honestly (§5a). Benchmarks are on disk:
    38,396 games with closing spreads 2013+, 10,126 pregame win probabilities.
    *Gate: Brier ≤ 0.214 preseason on held-out seasons, calibration curve published, and
    the market's 0.182 shown beside it as the ceiling.*
11. **Say what the backtest can be.** `cfp_participants` is 24 rows over two seasons, so
    "how many playoff teams did we have in our top 12" is an anecdote for now. The
    defensible headline is game-level Brier and calibration over 2021–2025.

### Phase 4 — roster construction (still blocked, but less than it looks)

12. Transfer analysis does not need NIL and is designed already: two-part outcome
    (`P(rated at the new school)` then performance | playing), matched stayers, 18,885
    portal rows at 96.4% linked. NIL remains unsourced; program-level spend stays the
    target if a source is ever found.

---

## 7. What I am not recommending, and why

| Idea | Why not |
|---|---|
| Per-game defensive denominator | Measured worse than the season index it would replace (§2a) |
| Fitting the defensive weights | Measured worse than the hand-set weights, out of sample (§2b) |
| Snap share as the next phase | Does not exist for defence; ~0 for offensive projection (§2c) |
| More defensive feature engineering | DB/CB are at 83–88% of their measurement ceiling (§1) |
| Rebuilding the team rating | It restates SP+, and SP+ is free and better (§5a) |
| EA-derived per-player OL blocking | One season, not backfillable, unbacktestable by construction |
| Deleting `team_advanced_games.json` | Now read: it is what proved §2a. Keep, but slim to the columns used |

---

*Companion documents: `SUPPLEMENTAL_DATA.md` (what each harvested dataset is, whether
anything reads it, and the test each candidate use must pass), `ROADMAP.md` (revised to
match these measurements), `FORMULAS.md`, `ALTERNATIVES.md`.*
