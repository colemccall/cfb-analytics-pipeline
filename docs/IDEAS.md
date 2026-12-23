# Ideas parking lot

Ideas go here instead of being built. Each one gets:
- one paragraph;
- why it is interesting;
- what must be true before it is worth building;
- who raised it.

An idea leaves this file in one of three ways:
- it is built, and its Build Log entry links back here;
- it is rejected, and moves to `ALTERNATIVES.md` with the measurement that killed it;
- it is overtaken, and says by what.

This is one file and the only list. A page on the site would be a second copy; see the last idea.

*Started 2026-11-06 (v4.26). "Raised by" is the owner or Claude (an idea Claude had and did not build).*

---

## The week-over-week change view

A panel on the team and player cards, and a Rankings column, that splits this week's move into "games played" and "model
changed". It uses the frozen snapshots and the replay; the decomposition and a mock are in `SNAPSHOTS.md`.

**Why it is interesting:** it turns "why did this number move?" from a guess into a measurement. It would also let the Build Log
say what each release did to the numbers ("v4.27 moved 131 teams, mean 0.4").

**What must be true first:** two snapshots of a season (week 10 will be the second), and a `model` snapshot frozen at every
mid-week release. It is page code, so the owner says go.

**Raised by:** the owner (the snapshot brief, 2026-11-06).

## Recover 2026 weeks 1 to 8 from the app's git history

Every published `live_2026.json` is in a commit of the app repository. Reading each version back out would give "what the site
showed" for weeks the snapshots missed, without regenerating anything. Each would be marked `recovered` rather than `frozen`, with
the commit it came from.

**Why it is interesting:** the change view could start at week 1 instead of week 10, and the season's history would be on the
page rather than in git.

**What must be true first:**
- the commits that changed `live_2026.json` can be told apart from same-day rebuilds;
- each recovered file's week is the week it claimed, which v4.24 showed was not always so ("week 9" once meant 7 of 314 games);
- the model fingerprint of each commit can be computed from that commit's code.

**Raised by:** Claude.

## Make the accessibility audit a gate

`tools/ui-smoke/a11y.mjs` measures rendered contrast, text size, target size and unnamed controls on every screen, and it is
report-only today.

**Why it is interesting:** the token check (`contrast-check.mjs`) passed while text over the team photos measured 1.7:1. Only a
rendered measurement sees what the pages compose.

**What must be true first:** the failures it reports are fixed or listed as accepted with a reason. Since v4.26.1 they are fixed:
0 text failures on any screen it covers. The gate ships in a release of its own, never with the fixes it would judge (CLAUDE.md §3).

**Raised by:** Claude (v4.26).

## An ideas page on the site, from this file

The site's About section could list these ideas, so "what is being considered" is as visible as "what was done".

**Why it is interesting:** the site is meant to explain itself, and unbuilt ideas are part of that story.

**What must be true first:** one source. Either the page is generated from this file, which needs a tiny Markdown-to-registry
step since the app has no build, or this file is generated from a registry. Two hand-kept copies are the two-histories problem
`CLAUDE.md` §6 already lists.

**Raised by:** the owner (the snapshot brief: "optionally an ideas page"). Not built, for the reason above.

## A machine-checkable schema for the export contract

`exports/v1/schema.json` describes every field for a person. A JSON Schema (draft 2020-12) generated from it would let the sibling
apps validate a file mechanically before they trust it.

**Why it is interesting:** a sibling app built months later can tell, in one call, whether the files it fetched still match v1.

**What must be true first:** a sibling app exists and says it wants it. Until then the Python test (`tests/test_export_contract_v1.py`)
is the check.

**Raised by:** Claude.

## Contract v1.1: what a sim would ask for next

The candidates are:
- per-group sub-ratings (a defensive back's three jobs, the team's position-group scores);
- the schedule and results per game;
- the line unit's five measurements;
- the earned order (`earned_rating`), which the site ranks by since v4.27.

Each is published on the site already, so each would be an additive field (v1.1), not a break.

**Why it is interesting:** a play-calling sim needs unit strengths more than one overall number.

**What must be true first:** the sim's first prototype names the fields it is missing. Fields nobody reads are the
`supplemental-data` lesson (17 datasets harvested, 3 read).

**Raised by:** Claude.

## Find why some players' season totals hold games their per-game rows lack

Of defenders with 10 or more season tackles, the per-game rows hold under half of them for 26 in 2024 (1.0%) and 5 in 2025 (0.2%).
A week-N snapshot reads only the per-game rows, so these players rate lower there (Joshua Eaton: 24 tackles in the totals, one
game of 3 on file).

**Why it is interesting:** if the gap is a matching failure, the same players are under-rated in every weekly view.

**What must be true first:** a cause. It could be name matching, a transfer mid-season, or games missing from the API's per-game
endpoint. Each points to a different fix.

**Raised by:** Claude (v4.25.1).

## Treat a missing recruiting grade as unknown on the low-game rule

A player with no recruiting grade on file is read as zero stars, 33 points below the position average, so he starts near 40 however he played. v4.27 took two-game players of a
season in progress off that rule; one game, and two in a finished season, are still on it. Of the players on the rule who earned a rating the next season, those with no grade were rated
35.5 and earned 66.7, against 54.4 and 63.9 for recruited players (gap 21.71, shuffled 0.41). Correcting the level cuts their miss from 31.18 to 6.22, level with the dumb baseline
(`scripts/validate_low_game_weights.py`).

**Why it is interesting:** it is the standing rule "missing means unknown, never zero", broken on one path; v4.24 listed it and deferred it.

**What must be true first:** a measurement of every path that reads stars for a missing grade, and the projection gates, since it changes finished seasons. Its own release.

**Raised by:** Claude (v4.27, from Max Cutforth).

## Two games in a finished season

A two-game player of a season in progress is rated on his own play since v4.27; the same player keeps the low-game rule once the season ends, so his rating can fall when the season is
finished if he plays no more. The owner's rule was stated for the season being played. Whether it reaches finished seasons is a separate question: it needs the same test on them and the
projection gates.

**Why it is interesting:** one rule for every season, and no step at the end of the year.

**What must be true first:** the owner's say, and a full recompute.

**Raised by:** Claude (v4.27).

## A defensive back's coverage credit should not fall for a game he sat out

A defensive back's coverage credit counts in every game he played, and it scales with his rank in his team's secondary by
cumulative tackles: the top five get all of it, 6th gets 60%, 7th 30%, 8th nothing (`build_coverage_participation`, script 06).
Teammates can pass him while he sits, and the credit for games already played goes with it. Brycen Scott (Louisville) kept his 17
tackles in week 10, went from 6th to 8th, and fell 7.5 points without playing. The same week, 32 of 979 defensive backs who did not
play moved 2 or more points: a few on this rank cliff, the rest with their team's pass defense. No other position group did.

**Why it is interesting:** it is the owner's own objection ("why are we punishing him for games he did not play in"), in the one
place the v4.24 fix did not reach, and a per-game or per-appearance measure of being in the rotation might remove the cliff.

**What must be true first:** a measurement. Does a replacement hold up on the part-season test (`validate_part_time_rating.py`) and
against a shuffled placebo? `COVERAGE_CREDIT` is an input, so `ARCHETYPE_SCALE` must be re-measured with any change (CLAUDE.md §3).
It changes finished seasons too, so it is its own release with the projection gates.

**Raised by:** Claude (v4.26.2, from the week-10 moves).

## The earned order: a conference term, or a wider margin cap

The earned solve shrinks every team toward average (ridge 2) and has no conference term, so a schedule in a conference that dominates
other conferences is under-credited and one in a conference that loses to them is over-credited. In 2026 through week 11 the SEC went
28-2 against other FBS conferences and the Pac-12 9-16. A conference term (ridge 8) moves Boise State from 8th to 15th and Texas Tech
from 12th to 10th, and lifts the SEC (LSU 26th to 18th, Florida 22nd to 16th, Ole Miss 25th to 17th); winners after week 10,
2016-2025, 71.01% against 70.70%. A margin cap of 14 has the best backtest (71.64%) and moves LSU to 17th (12th with the term).

**Why it is interesting:** it is the principled form of the owner's "quality of wins" objection, and the backtest does not object.

**What must be true first:** the owner's call, because it trades two of the owner's own views (Boise State lower, the SEC punished)
against each other and breaks the v4.27 condition that LSU stay outside the top 15 if combined with cap 14. Measured in
`scripts/validate_earned_variants.py`; the METHODS `earned-ranking` entry lists the variants as experiments.

**Raised by:** the owner (2026-11-19: Boise State above Texas Tech, Wake Forest and Indiana).

**Decided 2026-11-20: left as it is, and monitored.** The owner: the margin cap "rewards teams that win big and lose close, which is
very different than some teams like kentucky or texas, who win close and lose big", so it is not explored further for now. Rerun
`scripts/validate_earned_variants.py` after later weeks to watch whether Boise State's place and the SEC's hold.

**Reopened 2026-12-06 by the owner:** results between conferences, postseason included, should count for more; Boise State belongs at
20-25 as played, 15-20 with either the San Diego State win or stronger finishes by Memphis and Western Michigan, 10-15 with both; and the
order should sit near the committee's. Measured through week 14 in `scripts/validate_earned_conference.py` (the settings are searched for
those targets, so meeting them is not evidence):

| Variant | Boise: played / SDSU / opponents / both | Later games (1,918) | Postseason (374) | Places off the committee 2024 / 25 / 26 |
|---|---|---|---|---|
| shipped | 15 / 11 / 12 / 9 | 70.70% | 56.68% | 3.1 / 3.4 / 2.6 |
| conference term, ridge 25 | 22 / 14 / 19 / 12 | 70.86% | 57.49% | 3.6 / 3.1 / 3.4 |
| conference term, ridge 8 | 24 / 20 / 24 / 17 | 71.01% | 58.82% | 4.5 / 2.8 / 4.1 |
| one power/non-power gap, ridge 100 | 21 / 13 / 17 / 12 | 70.80% | 57.49% | 3.6 / 3.0 / 2.0 |
| placebo: labels dealt at random (conference 8) | - | 70.78% | 56.07% | - |

The conference term lifts the SEC (Texas 10-3 to 3rd, LSU 7-5 to 24th at ridge 25); the single gap does not. With bowls counted as games
(ridge 8) the Big Ten passes the SEC in 2024 and 2025; on the regular season alone the SEC leads every year. **Decided the same day: the single gap, shipped in v4.29** (Build Log `v4.29-earned-power-gap-postseason`).

## Explain each team's two numbers: what lifts them, what holds them down

A page under a team's schedule that explains the earned number (which results lift it, which hold it down, and how it is graded
against the schedule) and the team rating (which position groups and which players carry the roster reading, where the stats half
is strong or weak). Rankings rows would stay light, showing the earned number and the team rating, and open this explanation on a click.

**Why it is interesting:** the site states two numbers per team and explains neither on the team's own page. The pieces exist:
`earned_ratings` has the per-game margins and win bonus, power's explanation panel on Rankings already splits two parts, and the
roster reading is built from position groups (`roster_groups` in the live file).

**What must be true first:** an export of each team's per-game contribution to its earned number (script 17 has it in memory;
nothing writes it). It is page code, so the design is agreed before it is written (CLAUDE.md §2).

**Raised by:** the owner (2026-11-17).

## Home: the biggest mismatches and the best matchups between the two numbers

Headlines that set the earned number against the roster reading: high roster with a low earned number (underachieving), low roster
with a high one (overachieving), and upcoming games where the two teams sit at the same level (high against high, middle against
middle).

**Why it is interesting:** it turns the gap between "who has the players" and "who has the results" into the story of the week, and
every headline links to the explanation page above.

**What must be true first:** a definition of "mismatch" that survives the noise. A rank gap of 20+ places on 138 teams, measured
week to week, so a headline does not appear and vanish on one game. Home's storylines (`menuStorylines.js`) already build headlines
from the data.

**Raised by:** the owner (2026-11-17).

## Fetch the postseason in the weekly refresh

`01b_refresh_in_season.py` asks for regular-season games only. Since v4.29 bowls and the playoff count in the earned order, so 2026's need
fetching before the first bowl, and the live labels ("through week 14") need a word for them.

**Raised by:** Claude (2026-12-06), from the owner's rule that the postseason counts.

**Built in v4.33** (Build Log `v4.33-postseason-refresh`): games only, with a `--through` date. The live labels still say "week 15";
`live_2026.json` now carries `postseason_completed` and `postseason_through` for whoever words them.

## FCS, Division II and Division III: a results-only view

About 2,800 games a season have no FBS team. They are already on disk (2025: D3-D3 1,215, D2-D2 876, FCS-FCS 691), but
`save_games` drops their ids and classification; the API cache keeps both, and `team_records.json` carries CFBD `teamId`,
classification and conference for about 540 non-FBS teams. No rosters, player stats or advanced stats exist below FBS, so only results
can be used. CFBD has no NAIA classification at all: NAIA schools appear only as opponents of NCAA teams, so NAIA cannot be covered.

**Why it is interesting:** `utils/results_rating.earned_ratings` and `utils/opponent_strength.solve` have no FBS assumption; given ids,
the earned order runs on any pool.

**What must be true first:** a walk-forward backtest per division (rate weeks 1..k, predict week k+1, 2021-2025) that beats a naive
baseline (home team; better win share), with a placebo that shuffles margins, and a check of how connected each division's schedule
is (D2 and D3 meet 3 to 5 times a season). A division that fails ships as standings only. Then `divisions_{season}.json` and a
`#/divisions` screen. It is a separate number with its own `METHODS` entry, not a headline rating.

**Raised by:** the owner (2026-11-16); parked for later on 2026-11-17.

## Points left on the field: a game's missed opportunities, unit by unit

After Boise State 18, Texas 44 (CFP first round, 2026-12-19) the owner asked whether a game's missed chances can be counted: a dropped
70-yard touchdown on the second snap, two field goals and an extra point missed, two Texas drives kept alive by Boise penalties on
would-be stops, two sacks where Manning was wrapped up and escaped. Each unit making three plays differently, the owner's read, wins
by 20. The question is how many points each unit left, against what an average unit leaves, and whether that is skill or luck.

**Measured on that one game (2026-12-22, `/plays` year 2026, postseason week 1, team Boise State: 187 plays, one request, not
stored):**

| Moment the owner named | In the play-by-play? | What it says |
|---|---|---|
| Missed field goals | yes | Two: 50 yards (Q1, 0-0) and 34 yards (Q2, 0-14), `Field Goal Missed`, distance in the text |
| Missed extra point | yes | After Boen Phelps' 53-yard fumble return (Q3), "PAT failed" in the text; no play row of its own |
| Penalties that undid a stop | yes, from the text | Q3 6:02, Texas 3rd and 10: incompletion, Roughing the Passer on Boise. Q3 2:03, Texas 2nd and 4: sack for -7 wiped out by Boise holding. Both drives ended in Texas touchdowns (34-12, 41-12). The text shows one on 3rd down and one on 2nd, not two 3rd-down sacks |
| Dropped touchdown | **no** | The second snap reads "pass incomplete short right to #0 D.Riley thrown to BSU45". None of the game's 34 incompletions says "drop" |
| Missed sacks / tackles | **no** | Not in any CFBD endpoint; missed tackles are already parked for this reason (CLAUDE.md §6) |

So three of the five kinds can be counted from data CFBD has, and two (drops, broken tackles) cannot be counted at all.
`ppa` (CFBD's expected-points change) is empty on every penalty and field-goal row, so the value of a miss needs our own
expected-points table by down, distance and field position, fitted from the same play-by-play.

**Why it is interesting:** it answers the question a fan asks after a loss: how much was execution and how much was the other team.
It also splits a result by unit (offense, defense, special teams), which nothing on the site does today.

**What must be true first (CLAUDE.md §1):**
1. Harvest `/plays` by week (about 16 requests a season; size unmeasured) and check that the three countable kinds parse across a
   season: misses per game against official kicking stats, and penalty-undid-a-stop rows against a hand count of a few games.
2. Fit expected points from that data and check it against CFBD's `ppa` on the rows where both exist.
3. **Skill or luck:** split-half (odd and even games) correlation of points left per team. If it is near zero, it is luck, and it
   ships as a game recap ("Boise left N points against an average of M"), never as a rating input.
4. Placebo: shuffle which team each missed kick and penalty belongs to within a week; a real signal should lose its relationship to
   the next game's result, a noise one should not change.
5. Baseline: does points left predict the next game better than the margin alone? If not, it does not enter any rating.

**Raised by:** the owner (2026-12-22). Measured on one game, not built.

---

## Left this file

- **What if: flip a result and watch the ranking move.** Built in v4.30 (Build Log `v4.30-what-if`); saving and links in v4.30.1.
- **A QB game score where accuracy and turnover-heavy games count.** Built in v4.28 (Build Log `v4.28-qb-accuracy-turnovers`) on the
  owner's go: 5 per completion over the season's rate, 30 per interception beyond passing touchdowns, floored at 0. Same-game R2 0.3651
  to 0.3707, later-game 0.3983 to 0.3990; QB draft agreement 0.4493 to 0.4429.
- **Interceptions barely move a quarterback's game grade.** Rejected in v4.27.4 and moved to `ALTERNATIVES.md`: on the game grade's own
  test (same-game points, 15,785 games) -45 per interception describes the day worse (0.3600 against 0.3657), and the interception's
  fitted price is -27.6 yards against -19 shipped. What lifts a turnover-heavy game is passing volume, which the blend already weighs
  at its best value on both the same-game and the later-game test.
- **A harvest-time check for games stored in the wrong week.** Built in v4.27.3 (Build Log `v4.27.3-housekeeping`):
  `validate_week_ingest.py` flags any game dated more than 14 days from its week's median date (FAIL if FBS-involved, WARN
  otherwise), and `--audit` lists stored ones. Over 39,040 dated regular-season games, only the four December 2025 games exceed 10
  days (105 days off; the next largest is 9, week 0). Those four come from CFBD itself as regular-season week 1, and no FBS rating reads them.
- **Choose badge text by contrast, not by a luminance cut.** Built in v4.26.1 on the owner's go-ahead (Build Log
  `v4.26.1-badge-text-by-contrast`): black or white, whichever has the higher contrast with the fill, so every badge clears AA.

## Kicker and punter single-game grades (measured 2026-12-22, not built)

The owner asked what K/P game grades would look like. Measured on 2016-2025 game rows (player-seasons with 6+ games), using the
production K/P composite (script 07 WEIGHTS, bounds, COMPOSITE_OVR_ANCHORS) applied to one game:

| | one game vs rest of his season (Spearman) | shuffled | season rating reliability (split-half, Spearman-Brown) |
|---|---:|---:|---:|
| K | 0.111 | 0.003 | **0.275** (CB, the lowest rated position, is 0.591) |
| P | 0.373 | -0.001 | 0.717 (between S 0.684 and LB 0.786) |

- Kickers: 22% of games have no FG attempt, 35% have one, so a game's FG% is 0 or 100. A median season is 17 FGA.
- By feature, K reliability: fg_pct 0.154 (50% of the weight), xp_pct 0.192, FGA/game 0.380, fg_long 0.526. The shipped season
  K rating is mostly the noise of FG% on 17 kicks, with no distance adjustment: a 52-yard miss counts the same as a 25-yard one.
- Punters: inside-20 rate 0.810, punts/game 0.752, gross average 0.693. Reliable, but punts per game and inside-20 rate depend
  on the offense and field position, so reliability here may partly be the team. Not tested.

Implication: a K game grade would be noise (0.11). A P game grade would carry some signal. The larger finding is the season K
rating itself: the fix would be FG make probability by distance (expected points over an average kicker), which needs each
kick's distance from play-by-play. Nothing fetches that for the archive today.

**Owner's direction (2026-12-22), an idea only, not scheduled:** if built, the kicker rating is decided by distance (each kick
against an average kicker's make rate from that distance) together with the type of miss: blocked, short, wide left or right.
Play-by-play text carries these, e.g. "50 Yd Field Goal MISSED". The punter rating must read the situation: field position at
the snap (a pooch from the opponent's 40 is not a 35-yard failure), score and time, and the return allowed. Before building:
measure whether the distance-based kicker number is more consistent half to half than 0.275, and run the team placebo on the
punter's situational number.

### Explored with the data on disk (2026-12-22): distance-based kicker, situation-based punter

**Data.** The API cache (`.cache/`) holds 1.23M play-by-play rows from earlier pulls: 2021 (887 games) and 2022-2025 (1,459-1,658
games), with 20,455 FG attempts and 63,303 punts. `data/raw/plays.json` is empty. `player_wepa.json` holds CFBD's kicker PAAR
(distance-adjusted points above replacement) for 2016-2025, 1,734 kicker-seasons. Scripts: `scripts/research/kp_*.py`.

**Miss types.** Play text records blocked (561) or missed (4,847, with 51 returned). Direction is not recorded: 6 of the misses
say "short" and 5 say "right". So "type of miss" can only mean blocked or not. Blocks run 1.8% at 17-29 yards and 4.3% at 50+.
Leaving them out of the kicker's number changes nothing measurable (0.245 against 0.246).

**Kicker: points over expected.** Make rate by distance, fitted leave-season-out (89.3% at 17-29 yards, 77.2% at 30-39, 62.9% at
40-49, 47.8% at 50+). Each kick scores 3 x (made - expected). Kicker-seasons with 10+ attempts (1,003; median 17):

| measure | split-half reliability |
|---|---:|
| raw FG% | 0.125 |
| points over expected per attempt | 0.245 |
| PLACEBO: expected make rate shuffled across kicks | 0.145 |
| current composite (FG% .5, long .25, volume .1; no XP) on the same kicks | 0.221 |
| POE .7 + longest make .3 | 0.368 |
| POE .5 + longest make .25 + average attempt distance .25 | 0.483 |

Who owns each piece, measured as carry-over to the next season on the same team:

| | same kicker | new kicker | kicker changed teams (65) |
|---|---:|---:|---:|
| average attempt distance | 0.258 | 0.179 | 0.170 |
| longest make | 0.367 | 0.171 | 0.261 |
| points over expected | 0.200 | 0.090 | 0.359 |

Average attempt distance is mostly the team (where its drives stall, how its coach decides), so the 0.483 combination borrows
team context and should not be used. Points over expected belongs to the kicker. Longest make is about half kicker. Year over year
for the same kicker: FG% 0.180, points over expected 0.230. The home-built total matches CFBD PAAR at r = 0.957 (639 matched), so
PAAR, already on disk back to 2016, could stand in without fetching play-by-play. Even so, a kicker's best number is about as
consistent as 0.25-0.37 against CB's 0.591: about 17 kicks a season is too few for anything better.

**Punter: the situation.** Expected result from the punt spot (yard line, leave-season-out). From the opponent's 30-50 the gross
average is 36.2 and the receiving team starts at its own 14.4; from the punting team's own 1-20 it is 43.4 and the 46.7.
Punter-seasons with 20+ punts (1,199):

| measure | split-half | placebo (shuffled within the yard line) | same punter next season | new punter, same team | punter changed teams (86) |
|---|---:|---:|---:|---:|---:|
| gross average, raw | 0.768 | | 0.557 | 0.297 | 0.366 |
| gross over expected from the spot | 0.774 | -0.008 | 0.544 | 0.291 | 0.393 |
| field position over expected (where the opponent starts) | 0.806 | -0.037 | 0.463 | **0.390** | 0.276 |

Where the opponent starts is the most consistent, but most of that consistency stays with the team when the punter changes
(0.390 against 0.463): coverage, returners and scheme. Gross over expected from the spot is the punter's leg (0.544 same
punter, 0.291 new). The situation adjustment makes the number fair (a pooch from the opponent's 40 is no longer a 36-yard
failure) without changing its consistency much.

**Where it leaves the idea.** Kicker: points over expected per attempt plus some weight on longest make, from PAAR or play-by-play.
That is twice as consistent as today's FG%-led formula and still the least consistent rating on the site. Punter: gross over
expected from the spot. Not measured: PATs (they sit inside touchdown play text), weather and altitude, and 2016-2020 punts, which
have no play-by-play on disk. Before any of this ships: the placebo above for the final formula, a re-anchor of the K and P
`COMPOSITE_OVR_ANCHORS` (frozen constants, so this needs a written case), and an ALTERNATIVES entry for the rejected
average-distance and field-position versions.

## The 2026–27 offseason: projected 2027 rosters and a transfer portal workbench

As portal entries arrive, build 2027 rosters from returning players (projected forward), signees (from recruiting rank) and a
pool of transfers, then let a reader open any player in the pool and see his projection, what he might cost, and what adding him
would do to a team's projected rating.

**Why it is interesting:** most of the engine exists. Script 16 already projects a season from returners (`engine_d`), recruits
(`recruiting`) and carry-forward, and the v4.35 scorecard shows it beats carry-forward at every position. The v4.35 portal study
measured the one adjustment a transfer projection needs first: a G5-to-power move costs 4.38 points in year one.

**What must be true first:** a transfer term in the projection that passes its placebo; a daily portal refresh during the window;
a roster-assembly backtest on 2026 as known in February 2026; and an impact number that beats "zero impact" on the 2021–2025 portal
classes. Cost needs an NIL decision (no open source exists). The workbench is page code, so its design is agreed first. Full plan:
`docs/PLAN_2027_OFFSEASON.md` at the portfolio root.

**Raised by:** the owner (2026-12-22).
