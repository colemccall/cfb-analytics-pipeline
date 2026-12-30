# Season close: from a live season to a finished one, and the next season's projection

Written 2026-12-30 (v4.52) for the 2026 season, ahead of the 2027 projection the portal Board waits on
(`docs/PLAN_2027_PORTAL_MARKET.md` §2c). Nothing here has been run yet for 2026; it is the order to run it in, and the checks
that decide whether each output ships.

## Where things stand

- 2026's ratings on the site are **live** ratings (script 17 → `live_players_2026.json`), to date, bowls included through the
  last weekly refresh. The ratings store (`ratings.json`, engine `edge`) has **no rated 2026 rows**: 2,902 unrated placeholders.
- 2026's season files (`players_slim_2026.json`, `players_2026.json`) hold the **preseason projection** (provenance
  `projected`), not the earned season.
- The projection on the site (`trajectory.json`) predicts 2026 from 2025.

## When

After the national championship game, and after the last weekly postseason refresh has ingested it. Not before: a
projection from a season missing its last games is a different input from the one every backtest used.

## The order

Use `.venv/Scripts/python.exe` throughout (system pandas 2.1.4 breaks 06). `CFB_REFRESH_YEARS=2026` where a script downloads.

1. **Last weekly refresh** (the postseason routine): 01b `--season 2026 --weeks 15 --stage` → `validate_week_ingest.py` →
   01b `--merge` → 09 supplemental → 17 `--offline` → 12 `--season 2026 --cards` → 21 → 22 freeze.
2. **Rate the finished season** with the full chain, in the root CLAUDE.md order:
   `06 → 07 → 10 → 11 → 15 → 16 → 10 (projected) → 13 → 14 → 12`, with 15 as `--predict-season 2026` (predicts 2027) and 16 and
   the projected 10/12 for 2027.
3. **Check the finished 2026 against the live 2026 it replaces** before publishing it: per-position correlation and mean
   difference between `live_players_2026.json` and the new 2026 edge ratings, for players with 6+ games. A large shift is a
   finding to explain on the site, not something to tune away.
4. **Both projection gates** (script 15 enforces the first and exits 1 if it fails): each family beats its own carry-forward,
   and 80% intervals cover close to 80%.
5. **The transfer-only check**: `python scripts/validate_projection_movers.py --final` on the 2026 projection against the
   finished 2026. It must show movers' model MAE below carry-forward. (Then repeat it for the 2027 projection a season later.)
6. **Re-read the portal**: `28_offseason_2027.py` then `30_portal_demand.py`. Script 30's inputs for a 2027 entrant are his live
   2026 rating and games; once 2026 is rated, decide in a written case whether they move to the finished ratings (the history
   it trains on uses finished ratings, so they should, with the test re-run).
7. **App config** (one commit, with a Build Log entry): 2026 leaves `PROJECTED_SEASONS` and `LIVE_SEASONS`; 2027 enters
   `PROJECTED_SEASONS`; `CURRENT_SEASON` stays 2026 until the 2027 season starts. Every screen that branches on these lists
   needs checking; the smoke suite covers most.
8. **Board**: show the 2027 projection beside each entrant only if steps 4 and 5 passed, with the interval and the movers'
   numbers on the Methods page.

## What the provisional check already says (2026-12-30)

`validate_projection_movers.py` (live 2026 ratings to date, players with 6+ games), the 2026 projection made from 2025:

| Group | n | Model MAE | Carry-forward MAE | 80% coverage | Bias (predicted − actual) |
|---|---|---|---|---|---|
| All | 2,743 | 6.61 | 9.37 | 89.8% | −2.52 |
| Moved | 844 | 6.76 | 8.93 | 87.6% | −2.12 |
| Stayed | 1,899 | 6.55 | 9.56 | 90.7% | −2.70 |
| Offence, moved | 301 | 7.49 | 9.06 | 81.1% | −3.68 |
| Defence, moved | 543 | 6.36 | 8.85 | 91.2% | −1.25 |

The projection beats carry-forward for movers as well as stayers. Two cautions: the intervals over-cover against ratings to date
(88–91%, not 80%), and the projection runs 2 to 4 points low. Both may be the comparison rather than the model: ratings to date
are not final ratings, and judging only players with 6+ games keeps the ones who earned the field. Step 5 settles it.
