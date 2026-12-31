# Every rating formula, as it is actually computed

*Rating version **v4.5**, 2026-08-13.*

What changed in v4.5:

| | change |
|---|---|
| **Tiers** | **DB was missing from `PLAYTIME_TIERS` entirely**, so all 23,353 DB player-seasons classified as starters and were rated on the full formula with no recruiting anchor. Fixed; 7,138 DB ratings moved and agreement with EA rose 0.6132 → **0.6497** (§4) |
| **Tiers** | a defender's zero tackles read as one, because the tier lookup used the floored `volume_score`. The bench tier was unreachable at CB, DL and EDGE (§4) |
| **Every row** | carries `rating_basis` — `production` / `blended` / `recruiting` / `withheld` (§4) |
| **No-EDGE fallback** | percentile-of-the-pool scaling replaced by fixed `STAT_FALLBACK_ANCHORS` (§1) |
| **Opponent multiplier** | documented asymmetrically, as the code has always computed it (§0) |

*Rating version v4.3, 2026-08-12.*

"As actually computed", not as intended — the distinction earns its place here. The offensive
line rating in the previous version of this document was described correctly and computed
correctly from inputs that did not exist, and nothing in the code, the tests or the site said
so for a year.

What changed in v4.3, in one place:

| | change |
|---|---|
| **OL** | player rating **withdrawn**; a line-**unit** rating replaces it (§2) |
| **Defence** | solo/assist split, fumble recoveries, an opportunity denominator, small-sample shrinkage (§3) |
| **Defence** | havoc share built, measured, and **not scored** — it failed its own ablation (§3) |
| **Secondary** | `ARCHETYPE_SCALE` re-measured: ball hawk 12.9 -> 13.4 |
| **K/P** | distribution gate re-derived; it had been warning on every run since v4.2 (§5) |
| **Team** | `avg_top()` returns `None` instead of a fabricated 50, and renormalises (§6) |

Companion documents: `ALTERNATIVES.md` (what we could compute instead, with the test that would
settle each), `HOW_PROJECTIONS_WORK.md`, `RESEARCH_METHODS.md`, `API_INVENTORY.md` (generated).

## 0. The shape shared by every position

Two stages, always:

```text
stage 1 (script 06)   per game:  stat_composite × opponent_multiplier
                      season:    Σ(per-game) / √(games_played)   = edge_score

stage 2 (script 07)   rating:    edge_score → OVR through fixed position anchors
```

- **`opponent_multiplier`** — the opponent's SP+ on the relevant side of the ball, as a z-score
  clipped to ±2, applied **asymmetrically**:

  ```text
  z ≥ 0 (hard opponent):  1 + z × 0.35     up to 1.70
  z < 0 (weak opponent):  1 + z × 0.12     down to 0.76
  ```

  Beating a top defence is rewarded roughly three times as hard as beating a weak one is
  punished. **Corrected 2026-08-13:** this document, `RATING_AND_PROJECTION_MODEL.md` and the
  site's methods page all described a symmetric `[0.55, 1.45]`. The code
  (`06_compute_edge_scores.py:228-256`) has always done the above; only the description was
  wrong, and it was wrong in the document whose stated premise is "as actually computed".
- **`√(games_played)`** — rewards sustained production without destroying a player who missed
  time. Not a mean (which would flatter a one-game wonder) and not a sum (which would make
  availability the whole rating).
- **Anchors are absolute, not a curve.** If nobody reaches the top anchor in a season, nobody
  gets a 99. This is what makes 2012 and 2025 comparable, and it is the single decision in the
  system most worth protecting.

**Three positions never reach stage 1 at all** — OL, K and P have no `edge_score` rows,
because there is no per-play production to build one from. They go through a separate
composite → `COMPOSITE_OVR_ANCHORS` path described in §2 and §5.

**A player at an EDGE position with no EDGE score** — injured, pre-2016, or below the
`stats_measured` threshold — falls back to a stat-only composite mapped through
`STAT_FALLBACK_ANCHORS`, capped at 78 because elite production cannot be confirmed without
the opponent adjustment.

Those anchors are **fixed constants as of v4.5**. Until then the fallback mapped through
`np.percentile(pool, [0, 10, 50, 75, 90, 99, 100])` — pool-relative scaling, the exact
mechanism `AUDIT_FINDINGS.md` §9 forbids, surviving on one path after being removed from
every other. The bottom of the no-EDGE pool became 30 and the top 78 in every season
regardless of how good either actually was. The x-coordinates are now that same pooled
2008–2026 distribution frozen at those seven percentiles, so today's output is unchanged to
within interpolation error (3,468 rows moved by ≤0.02 OVR, none by more) and a future crop
that is genuinely worse maps lower instead of being re-stretched to fill the band.

---

## 1. Offensive skill: QB, RB, WR, TE

### Stage 1 — the per-game composite (script 06)

```text
QB   passYds×1.0 + passTD×25 + rushYds×0.7 + rushTD×20 − INT×20
RB   rushYds×1.0 + rushTD×20 + recYds×0.7 + recTD×15
WR   recYds×1.0 + recTD×20 + rushYds×0.7
TE   as WR
```

### Stage 2 — supplementary features and the blend (script 07)

```text
QB   comp_pct, yards_per_att, td_int_ratio, volume_score
RB   yards_per_carry, yards_total, rec_versatility, volume_score
WR   yards_per_rec, yards_total, td_score = TD×8 + yds×0.01, rec_volume
```

Each is normalised to `[0,1]` against **fixed absolute bounds** (`FEATURE_BOUNDS`), then blended:

| Position | edge_score | supplementary | recruiting |
|---|---:|---|---:|
| QB | 0.45 | comp_pct .15, yards_per_att .20, td_int .17 | 0.03 |
| RB | 0.42 | yards_per_carry .20, yards_total .18, versatility .17 | 0.03 |
| WR/TE | 0.38 | td_score .22, yards_per_rec .20, yards_total .12, volume .05 | 0.03 |

### Stage 3 — anchors

`EDGE_OVR_ANCHORS`, piecewise linear, per position and era bucket. QB, for example:

```text
edge_score   0 → 30    445 → 65    1100 → 85    1676.9 → 96    2385 → 99
```

Anchor x-values are the edge_score posted by the Nth-best player at that position in a typical
season. **The scales are not comparable between positions** — a QB accumulates ~1,600 where a
corner accumulates ~20 — which is why boards show percentile-within-position, never raw EDGE.

---

## 2. Offensive line — the player rating is withdrawn

**Status: no lineman carries an earned rating from v4.3.** What follows is first the record of
why, because the failure is instructive, and then what replaced it.

### The rating that was removed

```text
composite_OL = 0.30·N(team_rush_ypa)  + 0.25·N(team_sack_rate_inv)
             + 0.30·N(recruit_composite) + 0.10·N(experience) + 0.05·N(award_tier)
```

`team_rush_ypa` and `team_sack_rate` were read with `_stat_float(stats, ...)` from the player's
own `season_aggregate` payload. **Those keys are never written there.** Verified: 0 of 280 OL
payloads in 2025 contain `team_rush_ypa`. So:

- `N(team_rush_ypa)` = `clip((0 − 3)/3)` = **0** — contributed nothing, ever.
- `team_sack_rate_inv` = `1.0 − min(0.0, 1.0)` = `1.0`, so `N(1.0)` = **1.0** — a flat **0.25 for
  every lineman in the country**.

The live formula was therefore
`0.25 + 0.30·N(recruiting) + 0.10·N(experience) + 0.05·N(award_tier)`, and:

- Recruiting was **67% of the only signal that varied** — OL correlated r = **0.877** with the
  recruiting composite where every other position is under 9%.
- Maximum attainable composite was `0.65`, which the anchor table mapped to exactly **88**. The
  documented "88 cap" was not policy. It was arithmetic.
- **59 of 293** rated linemen in 2025 (20%) landed on exactly **80.0**.
- Within-position agreement with EA CFB 27 was **−0.274**. Negative.
- `experience` was 22% of the live signal and came from `player_seasons.year`, which is **not a
  class year** — constant across a career for 84% of players with three or more seasons. A
  lineman's experience term did not increase as he aged.
- Only ~9% of rostered linemen were rated at all (280 of 2,952), because a lineman receives a
  stats payload only if he happens to record a defensive stat. The rated ones were close to a
  random sample, not the best ones.

**There is no per-lineman blocking data in the API** — no pancakes, no sacks allowed, no
pressures allowed. Verified by a full key scan; see `API_INVENTORY.md`.

### What ships instead: the line as a unit

`utils/line_unit.py`, computed in script 10, attached to the team-season.

```text
composite = 0.30·N(line_yards)              + 0.25·N(sack_rate_allowed, inverted)
          + 0.20·N(stuff_rate,   inverted)  + 0.15·N(power_success)
          + 0.10·N(second_level_yards)

rating    = interp(composite, [(0,30) (0.15,42) (0.30,52) (0.45,62)
                               (0.55,70) (0.70,80) (0.85,89) (1.00,95)])
```

Sources: the four run metrics from `/stats/season/advanced` (2008–2025, all 2,295 FBS
team-seasons); sack rate from `/stats/season` `sacksOpponent / (passAttempts + sacksOpponent)`,
which is dropbacks rather than attempts — a sack is a pass play that ended in a sack, and putting
it only in the numerator understates the rate for exactly the lines that allow the most.

**Missing inputs renormalise the remaining weights. They never contribute a zero.** That is the
specific failure that killed the old rating, and `tests/test_line_unit.py` asserts it.

**Bounds are per era**, and that is a fix rather than a flourish:

| bucket | seasons | why |
|---|---|---|
| classic | 2008–2013 | |
| transition | 2014–2020 | `power_success` steps 0.664 → 0.717 and `second_level_yards` 1.038 → 1.112 at 2014 |
| modern | 2021–  | `line_yards` steps 2.885 → 3.095 and `stuff_rate` 0.199 → 0.165 at 2021 |

Pooled bounds produced a median line rating of 52 in 2008 rising to 77 in 2023. A 7% jump in
line yards and a 17% drop in stuff rate between two consecutive seasons is the provider changing
a definition, not 130 teams simultaneously learning to block. Within an era the bounds are still
fixed absolute constants, so the `AUDIT_FINDINGS.md` §9 guarantee holds. After bucketing, season
medians run 61–73 with no trend.

Note these era breaks are **not** script 07's `ERA_ANCHORS` (2013, 2018). Different phenomena:
those track when defensive stats became available, these track a change in how the
advanced-stats endpoint computes line play.

### What it is validated against

The only external check possible: `scripts/validate_vs_draft.py`.

- Spearman(line rating, linemen drafted off that season) = **+0.179**
- Mean line rating by picks: **65.2** with none, **70.8** with one, **77.1** with two

Weak, and real, and pointing the right way — against a withdrawn rating that scored −0.274.

### Consequences elsewhere

- `avg_top()` in script 10 returned a hard-coded **50.0** for a position with nobody rated. OL is
  40% of run offence, so withdrawing the ratings without changing this would have made 40% of
  every team's run offence a constant. It now returns `None` and the weights renormalise —
  universally, so a team with no rated kicker no longer gets a fabricated 50 either.
- Script 07 emits OL rows with `overall_rating = None`, `rating_status = "not_rated"` and a
  reason. A missing row would make a lineman vanish from his own roster; a withheld one keeps him
  there and says why.
- Script 15 never trained on or predicted OL, and still does not.
- An unplayed season gets **no** line rating. These are measurements of games that have not
  happened.

---

## 3. Defense: EDGE, DL, LB, CB, S, DB

### The inputs

`defensiveTOT`, `defensiveSOLO`, `defensiveSACKS`, `defensiveTFL`, `defensiveQB HUR`,
`defensivePD`, `interceptionsINT`, `fumblesREC`. Plus two team-level signals from
`/stats/season/advanced`: defensive plays faced, and unit havoc.

`defensiveSOLO` and `fumblesREC` were unused until v4.3. One key remains deliberately unused:
**`fumblesFUM` is not a forced fumble.** On a defensive row it is a fumble the player COMMITTED
— 974 rows carry one, 84% of them in a game where he also had a return, an interception or a
recovery, and 455 also carry `fumblesLOST`. Crediting it would pay a corner for coughing up an
interception return. Forced fumbles are not published per player anywhere in the API.

### The tackle credit (v4.3)

```text
2013+   :  SOLO x 1.25 + (TOT - SOLO) x 0.65   x position_weight
pre-2013:  TOT                                 x position_weight
```

A solo tackle is a play the defender made; an assist is a play he was near. Calibrated to be
aggregate-neutral — solo tackles are 56.4% of all recorded tackles, so
`0.564 x 1.25 + 0.436 x 0.65 = 0.988` and the average defender's credit does not move, only the
mix. `defensiveSOLO` does not exist before 2013 (zero rows), so the split degrades to plain
totals there; the code asks the data rather than hardcoding a year, so a season that stops
publishing the field cannot silently be read as all-assists.

Within 2013+ a zero **is** meaningful: 8,359 of 8,590 games have some players with solos and
some without, and the SOLO=0 rows average 1.65 tackles against 3.88 for the rest.

### The opportunity index (v4.3)

```text
index = clip(median_defensive_plays_per_game / this_defence_plays_per_game, 0.85, 1.20)
composite x index
```

The direct answer to "a tackle count is mostly opportunity". Above 1.0 means the unit faced
fewer plays than typical, so each counting stat represents more per snap. Deliberately gentle
and clipped: dividing outright would make snaps-faced the dominant term, and plays faced is not
purely a defensive virtue — a fast-tempo offence puts its own defence back on the field. Source
is `/stats/season/advanced` `defense.plays`, confirmed 2008+.

It earns its place on the placebo test: **+0.0085** mean within-position Spearman against EA
across the six defensive groups, while the same values **shuffled across teams score -0.0025**,
below doing nothing at all.

### Havoc share — computed, published, and NOT scored

`HAVOC_CREDIT = {}`. The player's havoc events (TFL + PBU + fumble recoveries; sacks are a
subset of TFL and are not added twice) over his unit's season havoc, from
`defense.havoc.frontSeven` / `.db`.

It failed its own ablation. Replacing every unit's havoc with **one shared constant** scored
+0.0019 against the real denominator's +0.0011 — a denominator that performs worse than a
constant is not a denominator. The credit was re-weighting tackles for loss and passes defensed,
which the composite already counts. The share is stored on `player_edge` and exported for
display, because "this player accounted for 18% of his unit's disruption" is a real fact about
him; it is simply not part of his number.

### Front seven

```text
EDGE  pass_rush  = sacks×5.0 + hurries×1.5 + TFL×2.0
      disruption = shrunk_rate(sacks + TFL, TOT, prior 0.288)
      run_stop   = TFL×2.5 + (TOT − sacks)×0.3
DL    pass_rush  = sacks×5.0 + hurries×1.5 + TFL×1.0
      run_stop   = TFL×2.5 + (TOT − sacks)×0.4
      disruption = shrunk_rate(sacks + TFL, TOT, prior 0.228)
LB    tackling   = TOT×0.5 + TFL×2.0
      coverage   = INT×3.0 + PBU×1.5
      instinct   = shrunk_rate(INT + PBU + TFL, TOT, prior 0.122)

shrunk_rate(events, tackles, prior) = (events + 12 × prior) / (tackles + 12)
```

### Small-sample shrinkage (v4.3)

Every defensive "rate" divides an event count by tackles, and a rate over one tackle is not a
rate. `instinct = (INT + PBU) / max(TOT, 1)` gave a player with one tackle and one breakup a
perfect **1.0**, and 30% of rated defenders have five or fewer tackles — so this was not an edge
case. **5,848 player-seasons posted a ratio of 1.0 or better against a normalisation ceiling of
0.3**, meaning nine corners in ten clipped to maximum and the feature was a constant rather than
a measurement.

Mixing in a prior worth 12 tackles at the position's pooled rate fixes it. Before to after:

| feature | p90 | p99 | max |
|---|---|---|---|
| CB instinct | 2.000 -> 0.315 | 5.000 -> 0.546 | 11.0 -> 1.01 |
| S instinct | 1.000 -> 0.220 | 4.000 -> 0.398 | |
| LB instinct | 1.000 -> 0.192 | 2.000 -> 0.343 | |
| EDGE disruption | 0.500 -> 0.402 | 1.000 -> 0.569 | |
| DL disruption | 0.444 -> 0.330 | 1.000 -> 0.491 | |

`FEATURE_BOUNDS` were re-derived to match: `disruption_rate` (0.10, 0.55),
`instinct_score` (0.04, 0.45). Leaving the old ones would have kept the feature saturated.

Blend: EDGE `0.50 edge + 0.25 pass_rush + 0.12 disruption + 0.08 run_stop + 0.05 recruiting`;
DL `0.40 / 0.25 / 0.10 / 0.18 / 0.07`; LB `0.40 edge + 0.25 tackling + 0.15 coverage +
0.10 pass_rush + 0.10 recruiting`.

### Secondary — the overall *is* the three archetypes

Since v4.2 a defensive back's score is not a stat composite but three sub-scores on one 0–10
axis, weighted by position:

```text
ball_hawk   = INT×12.0 + PBU×3.5 + defTD×8.0 + fumble_recoveries×6.0
run_support = tackle_credit(0.6) + TFL×4.0 + sacks×6.0 + hurries×1.5
coverage    = playing-time share × team pass-denial credit    (no box-score input at all)

scaled_k = clip(Σ(per-game k) / √games / ARCHETYPE_SCALE[k] × 10, 0, 20)
ARCHETYPE_SCALE = {ball_hawk: 13.4, coverage: 8.5, run_support: 14.8}

score = Σ weight[pos][k] × scaled_k
        CB 0.40 coverage / 0.40 ball_hawk / 0.20 run_support
        S  0.20 / 0.30 / 0.50            DB 0.33 / 0.33 / 0.33
```

`ARCHETYPE_SCALE` values are each archetype's 90th percentile, frozen like the anchors. They
**must be re-measured whenever an input changes** — stale constants once left coverage topping
out at 7.1 while run support reached 20.

Re-measured for v4.3 after fumble recoveries entered ball hawk and the tackle changes entered
run support, over 2,026 rated defensive backs in 2025: **ball hawk 12.9 -> 13.4**, coverage 8.5
unchanged, **run support 14.8 unchanged** — which is independent confirmation that the tackle
changes really were aggregate-neutral. Coverage sits below the other two by construction: a
defensive back on a porous pass defence earns no credit at all and the zeros drag its p90 down.

### Coverage denial (CB/S/DB only)

A corner's best games leave no trace, because quarterbacks stop throwing at him. The credit is
**additive**, not multiplicative — `def_context_modifier` already knew which defences were
good, but 1.1 × a suppressed number is still suppressed.

```text
per game, per offence:   shortfall = YPA_in_this_game − YPA_that_offence_averages_elsewhere
season, per defence:     Σ(shortfall × attempts) / Σ(attempts)      ← attempt-weighted
credit band:             percentile of the season shortfalls, clipped to [0, 1]
```

Measured against the offence actually faced, so a soft schedule no longer reads as good
coverage. Credit only, never penalty.

### What the defensive rating therefore measures

Tackles correlated **0.70–0.82** with the final OVR at every position before v4.3, and at safety
they were the strongest single input. A tackle count is mostly snaps played × how often the
opponent runs at you × how long your defence is on the field — so a defence that gets off the
field denies its own players the statistic we reward them for.

v4.3 attacks that from three directions (the solo split, the opportunity index, shrinkage). The
effect on within-position agreement with EA CFB 27 in 2025:

| position | v4.2 | v4.3 |
|---|---|---|
| EDGE | 0.5699 | **0.5822** |
| DL | 0.4766 | **0.4849** |
| LB | 0.6380 | **0.6400** |
| CB | 0.5654 | **0.5711** |
| S | 0.7219 | 0.7202 |
| DB | 0.5901 | **0.6132** |

Real, small, and in the same direction at five of six positions. It does not make the central
weakness go away: a tackle is still mostly opportunity, and the things that would settle it —
missed tackles, per-play tackle attribution, coverage snaps, targets allowed — do not exist in
any source. Independent confirmation of the remaining gap: our defensive ratings order NFL draft
picks at Spearman 0.13–0.25, against 0.42–0.49 for offence. Options are in `ALTERNATIVES.md`
§B; per-snap rates are the next phase.

### Era

`ERA_ANCHORS`: modern 2018+, transition 2013–2017, classic 2008–2012. Classic-era defensive
thresholds are 75% of modern, compensating for hurries and pass breakups not existing before
2015. Pre-2016 DL and EDGE ratings should be read as recruiting-caliber estimates.

---

## 4. Playing-time tiers, and what a rating is built from

Before any of the above, a player is bucketed by stat volume, and the tier decides how much
of the formula survives:

```text
starter   100% formula
role      75% formula + 25% recruiting anchor
reserve   40% formula + 60% recruiting anchor
bench     recruiting anchor only  =  position_avg + STARS_OVR_DELTA[stars]
```

Thresholds are per position — LB starter ≥ 20 tackles, CB ≥ 10, DB ≥ 15.

### `rating_basis` — the tier, published (v4.5)

Every rating row now carries what its number is **built from**, derived from the tier rather
than newly computed:

| basis | meaning | rows |
|---|---|---:|
| `production` | the formula ran on real production | 70,718 |
| `blended` | formula and recruiting mixed | 4,456 |
| `recruiting` | the number **is** `position_avg + stars_delta`, a six-valued step function | 29,427 |
| `withheld` | OL — `rating_status: "not_rated"` | 47,958 |

**v4.49, the counts today.** The table is v4.5's. v4.20's low-game rule blends one or two games with the
recruiting prior and labels the row `blended`, where before it was tiered bench and labelled `recruiting`.
Over 2008-2025 the export holds 70,719 production, 23,479 blended (22.4% of 104,601 rated), 10,403
recruiting (9.9%) and 45,056 withheld. Since 2016 a recruiting-based row is one with no game (97.7-100%);
`test_recruiting_basis_rows_exist_and_are_not_rare` checks that and the non-production share (24.4-33.2%)
in place of a 5% floor on `recruiting` alone, which 2025 fell under (4.7%) with nothing broken.

§7 has always said two thirds of a roster has no production to measure. Nothing on the site
said which two thirds, so a backup's 54 and a starter's 54 were published as the same kind of
object. This is the same category error as the withdrawn OL rating, differing only in degree,
and the fix is the same shape: the number stays, its nature stops being hidden.

### Two defects fixed in v4.5

**DB was not in `PLAYTIME_TIERS` at all.** The lookup returned `None`, which the code read as
"no thresholds, treat as starter" — so every one of **23,353 DB player-seasons** was rated on
the full production formula with no recruiting anchor, however little he played. In 2025 the
tier split was 919 starters and nothing else, against CB's 245 / 70 / 123. DB thresholds now
sit between CB's and S's, because DB is the API's own generic label for both and its tackle
distribution sits between them (2025 p50 14 against CB 13 and S 14).

Measured consequence: **7,138 DB ratings moved, mean −5.19**, and within-position agreement
with EA CFB 27 rose from **0.6132 to 0.6497** — the largest single-position gain in any recent
pass, from a missing table entry rather than from tuning. `test_every_rated_position_has_tiers`
is what stops the next position group inheriting it.

**A zero tackle read as one.** Defensive features divide by tackles, so `volume_score` is
`max(TOT, 1)`; the tier lookup read that floored value and the reserve threshold at CB, DL and
EDGE is exactly 1. The bench tier was therefore unreachable at those positions — 0 bench rows
at all three in 2025. Tiers now read an unfloored `tier_volume`.

**Held constant on purpose:** pre-2016 defenders keep the floored behaviour. Tackles are not
published before 2016, so their zero is unknown rather than real, and un-flooring it would
move them from `reserve` to `bench` — which discards the CLASSIC interceptions-and-recruiting
rating entirely. That interaction is a real defect (the tier blend already discards or dilutes
CLASSIC for every pre-2016 defender, worth a mean +9.0 to +16.5 across 3,900 ratings if
fixed), and it is a rating change with no external check available for that era. It belongs to
its own pass, not to a labelling one.

---

## 5. Kickers and punters

```text
K   0.50 fg_pct + 0.25 fg_long + 0.15 xp_pct + 0.10 volume
P   0.55 avg_yards + 0.30 inside_20_pct + 0.15 volume
both -> COMPOSITE_OVR_ANCHORS, ceiling 90
```

Specialists occupy a narrow band by design: their impact range is genuinely smaller than a skill
player's, and the tell that the old calibration was wrong was a punter outranking the receivers
on his own team page. v4.2 pulled them down — 17 kickers and 38 punters at 85+ became 4 and 2,
against EA CFB 27's 5 and 1.

### The gate, re-derived in v4.3

The distribution gate for K and P was inherited from the distribution it was supposed to judge:
mean 55-70, p90 65-79, p99 70-79. After v4.2 deliberately lowered specialists, the gate warned
on **every single run**, which is the same as not having a gate.

It was deliberately not fixed in the same change that shipped the ratings it judges — that is
how goalposts move. v4.3 is that separate change:

| | old | new | 2025 K | 2025 P |
|---|---|---|---|---|
| mean | 55-70 | **46-64** | 51.1 | 59.5 |
| p90 | 65-79 | **70-82** | 74.6 | 78.3 |
| p99 | 70-79 | **78-90** | 85.2 | 85.3 |

Derived from the stated design — a specialist's band is narrower than a skill player's and the
ceiling is ~88-90 — rather than from the shipped output. The old failure still fails: 24% of
punters at 85+ puts p90 near 88, outside the new ceiling of 82.

**Known limitation:** field goal percentage is heavily confounded by attempt distance and by
which kicks a coach chooses to attempt, and we have neither. A kicker on a bad team attempts
longer field goals and rates worse for it.

---

## 6. Team ratings (script 10)

```text
team_rating = 0.50 SP+ + 0.30 our player ratings + 0.20 team stats
              (renormalised across whichever signals exist)

pass_off = 0.45 avg_top(QB,2) + 0.35 avg_top(WR+TE,5) + 0.20 line_unit
run_off  = 0.40 avg_top(RB,3) + 0.40 line_unit + 0.10 QB + 0.10 WR/TE
pass_def = 0.45 avg_top(DB,5) + 0.30 avg_top(LB,4) + 0.25 avg_top(DL+EDGE,4)
run_def  = 0.40 avg_top(DL+EDGE,4) + 0.35 avg_top(LB,4) + 0.25 avg_top(DB,5)
special  = avg_top(K+P, 2)
```

### The trap that v4.3 removed

`avg_top()` returned a hard-coded **50.0** for a position with nobody rated. That is not a
default, it is a trap: an empty position silently became an average one. With the OL player
rating withdrawn it would have made 40% of every team's run offence an identical constant — the
rating would have stopped varying with the thing it claimed to measure, and nothing would have
errored.

`avg_top()` now returns `None` and `blend()` renormalises across whatever is present. The rule is
universal rather than an OL special case: a team with no rated kicker no longer gets a fabricated
50 for special teams either. It is the same rule the headline blend already applied when a whole
signal was missing, finally applied one level down.

The OL term is **not** simply deleted. It is the line-unit rating from §2, which is a more
honest input than the average of five recruiting ranks ever was. An unplayed season has no line
rating, so for 2026 the term renormalises out.

---

## 7. What every rating shares, and cannot escape

- It measures **counted, opponent-adjusted box-score production per game**. Not talent, not
  ability, not value.
- It cannot see **snaps** for two thirds of players, **blocking** for anyone, **coverage**
  except through a team proxy, or **missed tackles** at all.
- Two thirds of any roster has no meaningful production, so for them the number is mostly a
  recruiting grade in a production-shaped costume — which is exactly the OL problem in §2,
  differing only in degree.

---

## v4.9 — three ratings (mirrors METHODS `three-ratings`) and class rank (`recruiting-class-rank`)

```
rating_prev  = ratings[engine=edge, season=2025, player_id]       null + rating_prev_status when absent
rating_proj  = the existing 2026 projection                        unchanged
live_rating  = script 17 chain on 2026 games, pace-rescaled        null unless live_status == "rated"
live_status  in { rated, too_few_games, no_games, not_rated }
rating_prev_status in { rated, not_rated, unrated, no_season }

top_avg      = mean(composite of a team's best 15 matched commits)  null if fewer than 15
class_rank   = descending rank of top_avg among teams that have one
```

Roster reconciliation, 2026: 5,468 + 2,115 + 6,108 + 3,191 = 16,882. The three numbers are never
averaged or combined; the live number is provisional (about 7% high in the one back-test).

---

## v4.11 - team ratings (mirrors METHODS `team-ratings`)

```
overall = 0.60 roster + 0.40 team stats           renormalised when one is absent
offense = 0.60 roster_to_ovr(0.50 pass_off + 0.50 run_off) + 0.40 team-stat offense
defense = 0.60 roster_to_ovr(0.55 pass_def + 0.45 run_def) + 0.40 team-stat defense
```

SP+ is no longer an input (it was 0.50 of the headline and all of offense and defense); it stays
published as sp_overall / sp_offense / sp_defense. Measured on 2016-2025: same-season fit to scoring
margin 0.884 to 0.880, next-season 0.545 to 0.518 (carry-forward 0.529), offense 0.847 to 0.806, defense
0.857 to 0.827; shuffled-roster placebo 0.659. Conferences are per season from the harvested records.

---

## v4.13 - power (mirrors METHODS `power-rating`)

```
rating part  = 0.98 * (team rating - mean team rating)
value(game)  = clip(margin, +-28) + 8 if won, - 8 if lost
expected     = (rating part - opponent's rating part) +- home edge
results part = ridge-shrunk (lambda 2) average of value - expected over the team's games
power        = rating part + results part           (points per game vs an average FBS team)
```

No SP+, strength of schedule or strength of record. Backtest 2016-2025 (n 2,781 later games, week-8 cut,
leave-one-season-out): winner 70.7% vs 62.5% for the rating alone and 56.8% home-always; margin error 13.12 vs 14.80;
shuffled-results placebo 57.7%. A conference level is measured and switched off (0.1 point of gain).
Reproduce: `python scripts/validate_rankings.py`.

## v4.14 additions (no formula changed)

- **Postseason in the exports.** `schedules_{season}.json` already carried bowl and playoff games; each row now also has
  `venue`. `power_games_{season}.json` lists a team's postseason games after its regular-season ones with `post: true`;
  they are **not** in the results part (`results_games` counts the regular-season rows only; guarded by
  `tests/test_export_contract.py::TestPostseason`). How a postseason game should weigh is for the strength model to measure.
- **Team stats already include the postseason.** CFBD `/stats/season` aggregates both: in 2025, 74 of 74 teams that played a
  postseason game have `games` equal to all their games, none equal to their regular-season games only.
- **Standings stay regular season.** `computeStandings` keeps `w`/`l` regular-season and adds `pw`/`pl` for the postseason;
  Team History's record counts every game.
- **Cards.** `cards/NNNN.json` (script 12 `export_player_cards`): `NNNN = player_id % 1024`; the grid's rows unchanged,
  `logo_url` dropped, oldest season first. `CONFIG.CARD_SHARDS` must equal the script's `CARD_SHARDS`.
- **Headshots.** `scripts/19_harvest_headshots.py` matches by school and normalised name; see the Build Log entry for the rate.

## v4.16 - team roster slot score and the pace rule

roster = 0.60 roster_to_ovr(slot) + 0.40 roster_to_ovr(position-weighted composite);
slot = weighted mean over QB, RB, WR, TE, DL(+EDGE), LB, DB(+CB,S), K/P of (0.8 x starters' mean + 0.2 x mean of the next three);
starters 1/2/3/1/4/3/5/2, weights .194/.189/.036/.016/.150/.123/.286/.008 (script 10 SLOT_*).

Part-season EDGE to full-season: base = w x raw x sqrt(r) + (1 - w) x mu_pos, w = g/(g+0.5), mu_pos = last season's mean final EDGE for the position;
EDGE = k x base with k = 0.707 / 0.849 / 0.953 / 0.979 for share of the team's completed games played <=0.5 / <=0.75 / <=0.9 / above (script 06 PACE_*).

## v4.17 - opponent strength

points(i vs j) = mu + off_i + dfn_j + home; off_i = conference level + team deviation (ridge: team 3, conference 0.5); postseason weight 1.0, cross-conference weight 1.5 (the code's value; the grid scored 1.0 best by 0.4 points, inside noise, and it was left alone);
one pooled FCS team for every non-FBS opponent. z = strength / sd per side; multiplier = 1 + 0.35 z (z >= 0) or 1 + 0.12 z (z < 0), z clipped to +-2 (script 06 build_opponent_map,
utils/opponent_strength.py). A game with one score missing is a shutout: the gap is 0 (utils/store.fill_shutouts).

## v4.18 - schedule-adjusted stats half (mirrors METHODS `team-ratings`)

overall = 0.60 roster + 0.40 stats (unchanged). stats = 0.50 offense + 0.50 defense + turnover-margin adjustment, where now
offense += SCHED_COEF x (mean defense of the opponents faced) and defense += SCHED_COEF x (mean offense of the offenses faced),
SCHED_COEF = 1.57 OVR points per point per game, the strengths and the pooled FCS team from utils/opponent_strength.py (schedule_faced),
centred on the season's teams so an average schedule moves nothing; a team with no scored game is not adjusted (script 10 build_schedule_map).
Fitted (scripts/validate_stats_schedule.py, 1,310 team-seasons 2015-2025): offense 1.56, defense 1.68, leaving each season out 1.52-1.71, pooled 1.62.
sub_ratings now carries roster_half, stats_half (as shipped), stats_half_raw and sched_faced [defenses, offenses].

Part-season shrink (season in progress only; script 10 partial_weight, season_in_progress): stats half and line unit = mean + w x (reading - mean), mean = the season's league mean of that reading,
w = [g / (g + 8)] / [12 / (12 + 8)] capped at 1 (0.78 at 7 games, 0.56 at 4, 1.0 from 12); g = the team's games in team_season_stats. A season is in progress when 20 or more regular-season games dated
after the last scored one are unscored. Calibrated on scripts/validate_early_reliability.py: the first 7 games predict the rest of the season with a slope of 0.47 (efficiency and line measures) and 0.50 (points).

## v4.19 - players with one or two games (mirrors METHODS `low-game-players`)

R_edge = edge_to_ovr(edge_all), edge_all = sum of opponent-adjusted game scores / sqrt(games), kept by script 06 where edge_score is withheld (under 3 games).
rating = prior + w x (R_edge - mean R_edge of low-game players at his position and games), clipped to 30..72; prior = position average + step for stars (unchanged); basis blended.
w = 0.115 (1 game, under 4 counted events), 0.175 (1 game, 4+), 0.173 (2 games, under 4), 0.209 (2 games, 4+) (script 07 LOW_GAME_WEIGHT). Fitted by scripts/validate_low_game_weights.py as the slope of the next season's earned rating on R_edge.
The tier blend is skipped for these players. Players with no productive game keep the recruiting-only rating. Since v4.27 two games in a season in progress are rated by `two_game_rating` (below); this rule keeps one game and finished seasons.

## v4.20 - live adjustment, FCS, QB score, roster layout, three-reading headline (mirrors METHODS `team-ratings`, `opponent-strength`, `live-season`, `qb-composite`)

Opponent map: a season with no `team_records` rows (one in progress) takes each team's conference from the teams table; before v4.20 the map was empty and every live game had a multiplier of 1.0.
FCS: a game against a non-FBS opponent counts at a fixed OPP_FCS_MULT = 0.85, every position, both sides of the ball.
QB game score: 0.5 V + 0.5 V / max(attempts, 10) x 28, V the volume score (yards + 0.7 rush yards + 25 TD + 20 rush TD - 20 INT), only when V > 0 (QB_EFFICIENCY_BLEND, QB_ATT_REF, QB_ATT_FLOOR).
Pace scale (season in progress): EDGE_live = EDGE_raw x sqrt(scheduled / completed) x k(share), share = his games / his team's completed games, k = 0.8927 / 0.9541 / 0.9900 / 1.0057 for share <= 0.5 / <= 0.75 / <= 0.9 / above. No pull toward a mean.
Games damp (script 07): confidence = max(0.25, g_eff / 8) toward the position average; g_eff = min(games / team_games, 1) x 12 in a season in progress, games in a finished one; 1.0 from g_eff = 8.

Roster reading = roster_to_ovr(slot score); slot score = sum over groups of weight x (0.85 x mean(starters) + 0.15 x mean(depth)).
Starters / depth: QB 1 / 1, RB 2 / 2, WR 5 / 3, TE 1 / 3, DL (+EDGE) 4 / 3, LB 4 / 3, DB (+CB, S) 6 / 4, K 1, P 1, OL = the line unit. A missing player is skipped; a group nobody is rated in drops out and the weights renormalise.
Weights (half the non-negative-least-squares fit, half one per starter slot): QB .139 RB .091 WR .087 TE .029 OL .101 DL .131 LB .144 DB .252 K .012 P .015, which is 4.2 / 2.7 / 2.6 / 0.9 / 3.0 / 3.9 / 4.3 / 7.6 / 0.4 / 0.5 % of the final score.
Headline = 0.30 roster + 0.20 team stats + 0.50 results; results = SP_OVERALL_ANCHORS(opponent-adjusted points scored + prevented per game against an average FBS team); offense and defense are the same blend over the offensive and defensive halves (results through SP_OFFENSE_ANCHORS / SP_DEFENSE_ANCHORS). Power's rating part = 0.60 roster + 0.40 stats (the "play" rating).

## v4.21 - headline weights, QB tilt, rankings views (mirrors METHODS `team-ratings`, `qb-composite`)

Headline = 1/6 roster + 1/6 team stats + 2/3 results (renormalised when one is absent); the group shares of the roster are 1/6 of the weights in the v4.20 table (QB 2.3%, RB 1.5%, WR 1.5%, TE 0.5%, OL 1.7%, DL 2.2%, LB 2.4%, DB 4.2%, K 0.2%, P 0.3%, stats 16.7%, results 66.7% of the final score). Offense and defense use the same weights. Power's rating part is unchanged (0.60 roster + 0.40 stats).
QB volume score V = 1.05 passing yards + 0.6 rushing yards + 25 passing TD + 18 rushing TD - 20 interceptions (was 1.0, 0.7, 25, 20, -20); the game score is still 0.5 V + 0.5 V / max(attempts, 10) x 28.

**v4.28 (accuracy and turnover-heavy games).** Before the blend, a QB's score is A = V + 5 x (completions - season rate x attempts)
- 30 x max(interceptions - passing TD, 0), floored at 0; the game score is 0.5 A + 0.5 A / max(attempts, 10) x 28. The season rate is
completions over attempts across that season's QB games of 10+ attempts, never one pooled rate (0.593 in 2015 to 0.631 in 2026). Which
games count is unchanged (V > 0). A season of counted games that sums to 0 gets EDGE 1e-6 (MIN_COUNTED_EDGE, v4.28.1), the bottom of the scale, because script 07 reads 0 as no data. Constants QB_ACC_PER_CMP, QB_EXCESS_INT, QB_RATE_MIN_ATT in script 06; evidence in
`scripts/validate_qb_composite.py` and the METHODS `qb-composite` entry.
Live teams carry roster_half, stats_half, results_half, results_points and play_rating; a projected season exports its projection row only.

## v4.22 - live power on games alone, weekly progression (mirrors METHODS `power-rating`, `weekly-progression`)

Power for a season being played: power = results part (the rating part is 0 for every team, because script 10 passes one quality value for all teams while `season_in_progress`). A finished season: power = 0.98 x (rating - mean) + results part, unchanged.
Week-N snapshot: games after week N unscored, script 06 `--in-progress --through-week N`, 07, script 10 `--through-week N` (team stats summed from the box scores of weeks 1..N, `utils/box_scores.py`; no line unit). Team rating = 1/6 roster + 1/6 stats + 2/3 results of that snapshot.
Team game grade = results_to_ovr( clip(margin, -28, 28) - home_edge (home) or + home_edge (away) + opponent off+dfn after week N ). Player game grade = edge_to_ovr( sqrt(12) x the game's adjusted score, position ), only for a player who holds a rating that week.
Games are read through `fill_shutouts` everywhere (the harvest had stored a 0 as missing; `scripts/01` now keeps it).

## v4.23 - ranking methods, units, game logs (mirrors METHODS `power-rating`, `weekly-progression`)

Rankings for a season being played, by method: Games only = power with a flat prior (rating part 0, results part only); Rating + games = `power_blend` = 0.98 x (play_rating - mean) + the results part solved against that prior (script 10, `power_blend`, `rating_part_blend`, `results_blend`; the expectation per game in `power_games` as `expected_blend`); Rating = the headline (1/6 roster, 1/6 stats, 2/3 results). A played season: Power (as shipped) or Rating.
Units by week: `roster_groups` = each position group's starters-plus-depth score on the player scale (QB, RB, WR, TE, DL, LB, DB, K, P; OL only with a line unit, never in the weekly numbers), from `group_scores()`; offense and defense are the rating's two halves.
Game logs: `gamelog_{season}_{team_id}.json` = {players: {player_id: [[game_id, stat blob as stored], ...]}} from the `game_aggregate` rows (script 12 `export_game_logs`).

---

## v4.24 — part-time rating in a season in progress (mirrors METHODS `live-season`)

```
EDGE_level  = EDGE_raw x sqrt(12 / n)                  n = games the player has played (3 or more; 2 since v4.27, read through the 3-game line)
rating      = a + b x edge_to_ovr(EDGE_level)          (a, b) = PART_SEASON_CURVE[position family, n]
              families QB, RB, WR/TE, DL/EDGE, LB, DB; n buckets 3, 4, 5, 6, 7, "8-9" (8 or more uses it)
              b runs from 0.30 (DL/EDGE, 3 games) to 0.91 (RB, 8-9)
nothing reads his team's games played; no games damp in season; n of 1 keeps the low-game rule (n of 2 did until v4.27)
defensive game composite reads defensiveSACKS and defensiveTFL as decimals (0.5 is half)
```

A finished season keeps EDGE = sum of game scores / sqrt(games) and the games damp `max(0.25, games / 8)`.

In a season in progress the curve applies to every player with three or more games and an EDGE score: `has_opp_score` (a count of stat events) and the playing-time tier are skipped for him (`part_time_edge` in script 07; `CFB_EDGE_FOR_PART_TIME=0` turns it off). A finished season is unchanged.

---

## v4.25.1 - what a week-N snapshot holds; the spec's constants table (mirrors METHODS `weekly-progression`, `system-spec`)

```
week-N snapshot of season S (script 17b):
  blank the scores of every game of S with  season_type != "regular"  OR  week > N
      (postseason weeks are numbered 1, 2, ... again, so they are matched on the type, never on the week number)
  finished(S) = S has a scored postseason game
      a finished season's season totals include the postseason, so no week of it reads them: totals are rebuilt from game rows through N
  the week's game shown for a team = its regular-season game of week N

season_in_progress(games, S, fbs) = unscored regular-season games with an FBS team, dated after the last scored one, >= 5
      (fbs = the teams table; games between two lower-division teams are not counted; IN_PROGRESS_MIN_FBS = 5,
       IN_PROGRESS_MIN_ALL = 20 when every game is counted)
      or script 10 was run with --in-progress (v4.28.3): script 17 always passes it, 17b for a season with no scored postseason game
```

The FBS limit exists because four 2025 games between two lower-division teams are stored as regular-season week 1 and dated 2025-12-13. A week-N
snapshot never blanks a week-1 score, so without the limit every 2025 snapshot looked like a played season: the rating part of power was on and the
part-season shrink was off. Counting FBS games only, the minimum drops from 20 to 5: a postponed finale or two is fewer than 5 FBS games, and a
conference-championship week holds 10 to 12 (12 after 2024's week 14, 10 after 2025's; after week 15, 2 and 1). Every finished season from 2008 to
2025 has 0 such games, so no production verdict changes, and 2026 is in progress at every week either way. On the snapshots, 2024 keeps the verdict
it had at every week (in progress through week 14, played after week 15), and 2025 weeks 1 to 14 change from played to in progress, matching it.
Week 15, the marker test's snapshot, reads as played in both seasons under either rule.

The constants table in `RATINGS_SPEC.md` §12 is `scripts/spec_constants.py` `rows()`, read from the live modules. `tests/test_ratings_spec.py`
fails when the spec's copy differs.

## v4.27 - the earned order; two games in a season being played (mirrors METHODS `earned-ranking`, `low-game-players`)

```
value(game)  = clip(margin, +-7) + 12 if won, - 12 if lost        from the team's side; a tie is 0
earned       = utils/results_rating.earned_ratings: power_components with every rating part 0, cap 7 (EARNED_CAP), bonus 12 (EARNED_BONUS), lambda 2,
               every regular-season game between two FBS teams, in every season, finished or not
               a team with no FBS game has no number, not a zero
```

Script 10 writes `earned_rating` beside `power_rating`; 17 carries it to the live file; 17b writes `earned` and `rk_earned` for each replayed week; 12 exports it, `live_earned_rating`,
and each game's `earned_value`; 22 freezes `earned` and `rank_earned`. Power is unchanged. The site's one ranked order (`menuTeamRankValue`) is earned where a number exists and power otherwise.

```
two games, season in progress   level  = edge_to_ovr(edge_all x sqrt(12 / 2))
                                rating = a + b x level        (a, b) = PART_SEASON_CURVE[family, 3 games]        basis production, no tier blend
one game; two in a finished season   the low-game rule, unchanged
```

Scripts: `scripts/validate_earned_ranking.py`, `scripts/validate_two_game_rating.py`, and the no-recruiting-grade section of `scripts/validate_low_game_weights.py`.

## v4.29 - the earned order: power gap, big games, week 8 (mirrors METHODS `earned-ranking`)

```
weight(game)  = EARNED_BIG_GAME 1.5 for a conference championship (title_games), bowl or playoff game, else 1
earned        = ridge solve (team lambda 2) on every FBS game played, plus one unknown for power-conference teams against the rest
                (EARNED_LAM_TIER 75); tier_part = gap x (in power conferences - share of teams in them), so an average team is 0
earned_pre    = the same solve without the postseason; the playoff picture seeds by it
power teams   = SEC, Big Ten, Big 12, ACC, Notre Dame; Pac-12/Pac-10 through 2023; Big East through 2012
rank shown    = from week 8 of a season being played (CONFIG.RANKINGS_FIRST_WEEK)
```
After a change to these constants run `scripts/refresh_earned.py`, then 12 (all seasons), 21 and 22.

## v4.33.1 - a live run reads the regular season only, apart from the earned order (mirrors METHODS `live-season`)

```
--in-progress (script 06)  build_opponent_map: regular-season games only (a finished season keeps its postseason)
--in-progress (script 10)  _season_solve_inputs: regular-season games only -> schedule adjustment and results reading
                           stats half: /stats/season, or once a postseason game is scored, the box scores summed
                           through the last scored regular week (regular_weeks_if_postseason_scored)
earned_rating              still counts the postseason (v4.33); earned_pre and power never did
```
Limit: the line unit reads /stats/season/advanced, which has no regular-only or weekly form, so in bowl season it counts
the bowls of the teams that have played one (24 by 2026-12-20). Effect not measured.

## v4.34 - a live run counts its bowls and playoff games in player and team ratings (mirrors METHODS `live-season`)

Owner, 2026-12-22: bowl games count in the player and team ratings now, and every week after. One switch,
`utils/opponent_strength.LIVE_COUNTS_POSTSEASON = True`, read under `--in-progress`:

```
01b --stage/--merge        also /games/players and /games/teams, postseason, per postseason week with a game;
                           --through cuts later games from those payloads before the cache and stats.json see them
script 06 (EDGE)           bowl box scores are game_aggregate rows like any other: sum(composite x opp_mult) / sqrt(games)
                           build_opponent_map: regular + postseason (the v4.33.1 regular-only filter applies only when off)
script 10                  _season_solve_inputs: regular + postseason -> schedule adjustment and results reading
                           stats half once a bowl is scored: box scores summed through the last regular week
                           PLUS the scored postseason weeks (scored_postseason_weeks)
power                      regular season only (unchanged); earned_rating counts the postseason x1.5, earned_pre does not
weekly replay (17b)        unchanged: every postseason score and game row is dropped, so its weeks stay regular-season
```
Limit: the line unit reads /stats/season/advanced as fetched, which on 2026-12-22 may already hold the three bowls played after the
12/20 cutoff (as /stats/season did). With the switch off, the v4.33.1 rule above applies again.

## v4.34.2 - bowl and playoff game grades (mirrors METHODS `live-season`)

Script 17 grades every scored postseason game with the weekly replay's formulas, moved unchanged to `utils/game_grades.py`:

    team grade   = results_to_ovr( clamp(margin, ±28) ∓ home_edge + opp.off + opp.dfn )
    player grade = edge_to_ovr( sqrt(12) × adj_score, position_group )

The opponent's strength is the live results solve, postseason included. A player is graded only for a postseason game with a
box-score line while he holds a rating. The export carries `postseason_grades: {teams: {team_id: {game_id: grade}}, players: {...}}`.
The rating beside a POST row is the to-date rating, on the latest postseason game only: the replay has no postseason weeks, so
an earlier bowl or playoff game has no rating of its own.

## v4.36 - game win probability (mirrors METHODS `game-probability`; research only)

    strength(team, before week w) = off + dfn, utils/opponent_strength.solve on the season's games with week index < w
                                    (every postseason game sits after the last regular week)
    gap_cur   = strength(home) - strength(away) this season before the week (0 in week 1); gap_prior = last season's final solve
    t         = min(weeks played before the game, 10) / 10
    logit P(home wins) = 0.27978*home + 0.08738*gap_prior + 0.03687*gap_cur - 0.06587*gap_prior*t + 0.06796*gap_cur*t
    market    = sigmoid(-k * closing spread), k fitted on 2014-2020

Fitted on 2014-2020, scored on 2021-2025 (3,972 FBS games): Brier 0.1863 against home-always 0.2425; on the 3,737 games with
every benchmark, model 0.1854, market 0.1769, CFBD pregame WP 0.1768. Placebo refit on shuffled gaps 0.2400 (falls to the
baseline). Calibration's worst bin misses ±5 by 1.0 point. Bowls and playoff (214 games): model 0.248, coin flip 0.249, market
0.220, so no bracket odds are built on it. `scripts/25_game_probability.py`, `tests/test_game_probability.py`.

## v4.37 - strength of conference

Mirrors METHODS `conference-strength`.

```
strength(conference, through week w) = mean over its FBS members of (off + dfn) from utils/opponent_strength.solve
                                       on the season's regular-season games through week w (today: every game, bowls included)
80% range (today only) = 10th-90th percentile over 200 resamples of the games, each re-solved
rating  = mean of the members' team ratings at the same point (weekly_teams / live file)
vs P4   = record against SEC, Big Ten, Big 12, ACC teams and Notre Dame, outside the conference (utils/results_rating.power_teams)
vs G6   = record against every other FBS team outside the conference
bowls   = postseason record against another conference; a tie counts nowhere; a one-team league (Idaho, Big Sky) is left out
```

scripts/27_conference_strength.py -> cfb-analytics-app/data/conference_strength_{season}.json.
Placebo (membership shuffled, re-solved, 20 draws): spread 3.9 (max 6.7) against the real 11.0 points a game.
Backtest, 393 bowls between two conferences 2016-2025: the stronger conference won 50.6%; conference gap alone Brier 0.2508 (coin 0.250).

## v4.38 - the 2027 offseason file

Mirrors METHODS `offseason-2027`.

```
origin      = the portal entry's origin school -> FBS team_id, else "fcs" (not matched)
link        = origin team's 2026 roster only, folded names: one exact -> linked; else difflib cutoff 0.86, one candidate -> "close";
              two or more rows with the name -> (v4.46) same position group (ATH any): the row with most 2026 games, then the only
              one with stars or rating_prev ("duplicate"; other ids in also_ids); else "ambiguous" (not linked); none -> "none"
rating_2026 = live_rating if live_status == "rated" else null   (never a projection)
career      = (v4.50) seasons 2020-2025 with a row for his player_id in players_slim_{season}.json, oldest first:
              [season, overall_rating, team_abbr, games_played, rating_basis]; pre-2020 rows dropped (no 2026 player has one)
class rank  = mean composite of the best 15 committed 2027 recruits; under 15 -> unranked
return_rate(year y) = share of class-year-y players on one roster found on any FBS roster the next season, 2023-24 to 2025-26
```

scripts/28_offseason_2027.py -> cfb-analytics-app/data/offseason_2027.json; raw portal rows frozen daily to data/raw/portal_2027/{date}.json.
2026-12-29: 2,814 entries, 1,873 from FBS schools, 1,818 linked (97.1%), 1,098 rated in 2026, 4 committed; 2,820 class commits to FBS schools, 87 classes ranked.
v4.51: script 28 sets CFB_REFRESH_YEARS to include the cycle on every online run (the API cache has no expiry; the 2026-12-30 run had returned 2026-12-29's rows). 2026-12-30: 2,939 entries, 1,980 from FBS, 1,929 linked. Recruiting › Board counts back / left / in by position per school and flags each player's level move: Power (the earned rating's higher tier, the same 68 teams as SEC, Big Ten, Big 12, ACC and Notre Dame in 2026), Group of Five, FCS (not in the FBS list).
v4.50: 1,119 of 1,824 linked entries have an earlier season (553 one, 333 two, 211 three, 22 four); the Portal's Earlier column shows the last three.
Shown (v4.45) as the 2027 step of the season stepper: Recruiting › Portal, Classes and Prospects, a team's Overview (its outlook) and Roster (Dynasty), and the landing page; the screens list and count the file's rows and compute nothing of their own. The Roster's "back" is the 2026 roster minus the team's portal entries; the 7 entries left unlinked as ambiguous (a name held twice on one roster) are matched there by name, which drops both rows.

## v4.46 - polls, lines, weather, coaches, the draft, WEPA and the home-state map

Mirrors METHODS `team-game-extras`. None of it enters a rating.

```
line (a team's side) = home_spread from the first provider present: consensus, ESPN Bet, DraftKings, Bovada, William Hill (NJ),
                       teamrankings, numberfire; negated for the away team. covered = margin + line > 0; push at 0
coach     = CFBD head coach for (team, season); season_n = seasons at the school through this one; record there through this season
AP final  = last AP poll of the season (postseason if present); best = highest rank that season
returning = CFBD percent of last season's PPA and usage returning, as is
draft     = every pick 2008-2026; a team's History counts picks in year season+1
map       = per home state from the roster files: players, rated mean (shaded only over 20+ rated), 90+, 4-5 star, best 8
```

scripts/29_export_extras.py -> team_extras/{season}.json, team_extras/by_team.json, draft.json, player_extras/{season}.json, maps/{season}.json.
Lines 2013-2025 about 830-944 games a season (2020: 567), 2026: 53; weather none for 2026; 4,099 of 4,858 picks linked to a player (v4.59: 4,010 by athlete id, 89 by a unique name match on the school's roster in the two seasons before the draft; precision 3,904 of 3,909 on id-linked picks).

## v4.46 - Portal Results

Mirrors METHODS `portal-results`.

```
expected = before + mean change of stayers (same season, level, position group, 5-point band of before; 5+ stayers)
result   = after - expected; a mover with no rating at the new school is listed, not judged
```

scripts/24_portal_level_change.py -> data/portal_outcomes.json. 2021-2025: 3,354 judged, 479 with no rating after.
MAE 9.63 against 10.55 for carry-forward. Result vs next season's residual: r = -0.151 (shuffled 500x: -0.058 to 0.051);
beat by 12+ (169): next season -1.08; fell 12+ short (120): +1.80.


## v4.52 - portal demand (mirrors METHODS `portal-demand`)

```
landed  = P4 | G5 | none          (his FBS destination's level the season he arrived; none = no FBS destination)
          none, but back on his own roster the next season -> withdrew, left out (22 to 238 a cycle, 508 in all)
          none, but on another FBS roster the next season  -> that school's level (18 to 87 a cycle, 271 in all)
inputs  = origin P4, rating, rating built from his own games, games, best earlier rating, stars, composite,
          years since his class, class year, rating x origin P4, stars x origin P4, position group
          each numeric input has a missing flag; missing is 0 with the flag set, never a fabricated value
P       = softmax(standardized inputs . W)   multinomial logistic regression, C = 1
P'(k)   = P(k) . share_latest(k) / share_train(k), renormalized   (label shift to the latest finished cycle)
test    : fit 2021-2024, shift to 2024's shares, score 2025 and 2026; gate = lower log loss than every baseline on both
shipped : fit 2021-2026, shift to 2026's shares, read the 2027 entrants
driver  = production if setting his production inputs to unknown moves P(Power) more than setting his pedigree inputs to
          unknown, else pedigree; unproven when he has neither a rating nor games
scripts/30_portal_demand.py -> cfb-analytics-app/data/portal_demand_2027.json  (run after script 28)
```

A 2027 entrant's inputs are his 2026 games from offseason_2027.json and, since v4.55, his 2026 rating and its basis from the
finished ratings store (engine edge), the scale the model trains on; a player the finished run does not rate falls back to his live
rating, with 3 or more games standing in for the basis. Live runs 3.48 higher for the 1,164 entrants rated both ways; moving to
finished lowers mean P(Power) from 52.4% to 49.7% (rank correlation 0.966), on top of the 6.7-point low bias already measured.
Evidence (log loss, out of sample): 2025 model 0.891 vs rating+origin 0.947, rating alone 0.995, same level 1.059; 2026 model 0.911 vs
0.971, 0.994, 1.059. Production shuffled: 1.035 / 1.025. Pedigree shuffled: 0.903 / 0.924. Rehearsal 2021-2025 -> 2026: 0.886,
P(Power) 6.7 points low on average. Limits: low by more each cycle; not a price; landing is not fit; 765 of 1,928 readings are for
unproven entrants; 1,010 unlinked entries get none.

## v4.54 - pay reference (mirrors METHODS `nil-reference`)

Source: the College Sports Commission's School Revenue Share Compensation Report (CAPS, football payments made or scheduled
2026-01-01 to 2026-12-31) and NIL Go Payments Compensation Report (football deals cleared 2026-01-01 to 2026-11-30), read in a
browser on 2026-12-30 (the pages draw their tables with JavaScript and offer no file) and frozen in
`data/raw/nil/csc_football_2026-12-30.json`. Anonymised cohort percentiles; no athlete, school or deal is identified.

```
position  = ours -> CSC: QB Quarterback, RB Running Back, WR Wide Receiver, TE Tight End, OL Offensive Lineman,
            DL and EDGE Defensive Lineman, LB Linebacker, CB S DB Defensive Back, K Kicker, P Punter
level     = A4 if P(Power) >= P(Group of Five) else G5          (portal demand, script 30)
shown     = revenue_share[position][level].without_zero: p25 - p75, and p50     (the Demand tooltip)
scripts/31_nil_reference.py -> cfb-analytics-app/data/nil_reference.json
```

Reality: CSC's A4 is the ACC, Big Ten, Big 12 and SEC; our Power level also counts Notre Dame. NIL Go totals are stored and not
shown (contracted totals over deals of different lengths).

Evidence: paid-player medians, Power against Group of Five: quarterbacks $200,000 (n=263) / $47,000 (n=188); defensive linemen
$155,500 (910) / $28,000 (633); defensive backs $114,000 (1,170) / $24,000 (776).

Limits: a cohort's range, never a player's price or a school's budget; revenue share only on screen; a dated snapshot; CSC's
positions are what schools reported (an EDGE listed as a linebacker is in CSC's linebacker cohort); never in a rating.


## v4.56 - the 2027 depth chart (mirrors METHODS `depth-chart-2027`)

```
back      = 2026 roster - portal entrants (by id, also_ids, else name) - {class_year >= 5}
flagged   = back with class_year == 4                              ("may not be back")
arriving  = portal entries with to_team_id == team  +  the team's 2027 class
order     = 2027 projection if any, else live 2026 rating, best first; then the rest by composite grade, then stars
```

The fifth-year rule is the owner's assumption: 42.8% of fifth-years, 23.1% of sixth-years and 63.9% of fourth-years were on some roster
the next season (2016-2025). Script 28 writes each team's projections to the app's data/projections_2027/{team_id}.json.


## v4.57 - conference strength for every season (mirrors METHODS `conference-strength`)

```
members(season) = teams conf_lookup places, limited to team_records.json classification == "fbs" that season; Independents excluded
history         = each season's "today" row -> conference_history.json; Pac-10 continues Pac-12, Big East continues American Athletic
rating (past)   = mean of members' team_ratings/{season}.json overall_rating
```

Each season is measured against that season's average FBS team, so the year-by-year order is relative to its era. Conference ranked #1
2008-2026: SEC 12, Big 12 4, Pac-12 2, Big Ten 1. 2020's median 80% range is 13.4 points wide against 4.9 in the other seasons.


## v4.58 - draft or transfer candidates on the 2027 depth chart (mirrors METHODS `depth-chart-2027`)

```
candidate = back with class_year 3 or 4 and live 2026 rating > 85   (replaces the fourth-year "may not be back" mark)
```

Of 1,178 such player-seasons 2021-2025 (scripts/research/draft_candidate_outcomes.py): back 46.7%, drafted 28.3%, transferred 12.6%,
gone with no recorded pick 12.5%; below 85: back 59.1%.

### v4.59 - 2027 Roster uses the depth chart's rules

`back = on the 2026 roster AND not in the 2027 portal AND class_year < 5`; players with class_year >= 5 are counted as "past a fifth year,
assumed leaving"; class_year == 4 is marked "may not be back"; class_year >= 3 AND live 2026 rating > 85 is marked "draft or transfer
candidate". Return rates behind the marks are pooled over 2023-2026 rosters (script 28 `RETURN_SEASONS`), not 2016-2025 as a v4.56 label said.
The portal snapshot is dated by the local calendar day (an evening US Eastern run had been dated tomorrow in UTC).

### v4.60 - a mover's "Now" in a season still being played

`transfers_{season}.json`: for a season with a live roster (script 17), `ovr_current = null` and `ovr_live = live_rating` (earned to date,
rescaled to full-season pace), with `live_through_week`. The Portal and a team's Transfers page show `ovr_current ?? ovr_live` under NOW,
the to-date one with the to-date treatment, and CHANGE = that minus `ovr_previous`. An earned frame written early for the season (v4.54
rated 2026 as if finished) is not read until the site switches the season. 2026: 1,894 of 2,818 movers carry a to-date rating (was 0).
