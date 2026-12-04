# Advanced player statistics sources

Research for [issue #11](https://github.com/cdeide/diamond-metrics-api/issues/11), checked December 3, 2026. The scope is MLB regular-season player totals for the existing batting and pitching views.

## Decision

Keep the MLB Stats API for rosters, identities, games, and basic statistics. Its `sabermetrics` stat type also supplies batting and pitching WAR, wRC+, wOBA, and FIP. Baseball-Reference’s two published daily WAR files supply the remaining OPS+ and ERA+ fields and carry MLB player IDs. This combination has no subscription fee and fits a small personal evaluation. The spike verified sample values and file structure. League-wide coverage, update latency, and permission to publish the combined feed remain open.

MLB’s response links to a notice permitting individual, noncommercial, non-bulk use. It requires prior written authorization for other uses. Sports Reference publishes its files for download and separately restricts uses such as building a competing data store or a tool from scraped site data. Confirm that the intended recurring import, storage, API delivery, and mobile display are covered before adopting these feeds across the roster. [MLB data notice](https://gdx.mlb.com/components/copyright.txt) · [Sports Reference data policy](https://www.sports-reference.com/data_use.html) · [Publisher’s WAR download description](https://faq.sports-reference.com/portal/en/kb/articles/baseball-glossary)

## What the sources actually returned

- **Aaron Judge, 2024 batting, MLB ID 592450.** MLB returned `war=11.21467`, `wRcPlus=218.656`, and `woba=0.475734`. Baseball-Reference’s batting file returned `OPS_plus=224.6560274930` for the same ID and season. Its own WAR was 10.90. Use one named WAR source consistently across profiles and search. MLB’s response calls its value `war` and does not identify it as FanGraphs WAR. [MLB batting response](https://statsapi.mlb.com/api/v1/people/592450/stats?stats=sabermetrics,seasonAdvanced&group=hitting&season=2024&gameType=R) · [Baseball-Reference batting file](https://www.baseball-reference.com/data/war_daily_bat.txt)
- **Zack Wheeler, 2024 pitching, MLB ID 554430.** MLB returned `war=5.47499` and `fip=3.12648`, alongside separately named `ra9War` and `eraMinus`. Baseball-Reference’s pitching file returned `ERA_plus=163.2403508771930` and its own WAR of 6.49. Use `ERA_plus` for the app’s ERA+ field. ERA− is a different index with the opposite direction of improvement. [MLB pitching response](https://statsapi.mlb.com/api/v1/people/554430/stats?stats=sabermetrics,seasonAdvanced&group=pitching&season=2024&gameType=R) · [Baseball-Reference pitching file](https://www.baseball-reference.com/data/war_daily_pitch.txt) · [MLB ERA+ definition](https://www.mlb.com/glossary/advanced-stats/earned-run-average-plus)
- **Jazz Chisholm Jr., 2024 trade, MLB ID 665862.** MLB’s hitting `sabermetrics` block contained Miami and New York splits plus a teamless, two-team season total (110.50 wRC+). The Baseball-Reference download contained only the two stint rows (101.50 and 130.85 OPS+). For traded players, require a verified whole-season value or a validated calculation using the source’s underlying inputs. Otherwise leave the adjusted stat null. Taking the latest team, adding rates, or averaging rounded values silently produces a different result. [MLB trade example](https://statsapi.mlb.com/api/v1/people/665862/stats?stats=sabermetrics&group=hitting&season=2024&gameType=R) · [Baseball-Reference batting file](https://www.baseball-reference.com/data/war_daily_bat.txt)
- **Active-season spot check.** MLB returned a 2026 batting sabermetrics row for Judge. The Baseball-Reference files also had populated 2026 adjusted values for Judge and Wheeler. These reads establish that the sources include the configured season. They do not measure refresh delay or completeness for every player. [MLB 2026 response](https://statsapi.mlb.com/api/v1/people/592450/stats?stats=sabermetrics&group=hitting&season=2026&gameType=R) · [Batting file](https://www.baseball-reference.com/data/war_daily_bat.txt) · [Pitching file](https://www.baseball-reference.com/data/war_daily_pitch.txt)

## Other sources worth considering

- **Baseball Savant** offers downloadable leaderboards for expected stats and contact quality, including xwOBA, barrel rate, and hard-hit rate. It would add genuinely new player information if the product expands in that direction. The custom leaderboard defaults to a playing-time threshold, so account for low-opportunity players. MLB’s digital-property terms restrict automated collection. [Statcast leaderboards](https://baseballsavant.mlb.com/leaderboard/custom) · [MLB terms](https://www.mlb.com/official-information/terms-of-use)
- **FanGraphs** is a reference for wRC+ and its own WAR methodology. One-click exports are a member benefit, and FanGraphs explicitly says it does not support scraping or API exports. A Python wrapper inherits those upstream access limitations. [WAR methodology](https://library.fangraphs.com/misc/war/) · [Export policy](https://blogs.fangraphs.com/contact/)
- **Retrosheet** offers a zero-fee path with explicit permission to publish derived work with the required attribution. Its downloadable batting, pitching, and game files provide inputs to calculate metrics for released seasons. Its CSV index listed coverage through 2025 when checked. Building park and league adjustments, testing traded-player aggregation, and reproducing a named WAR model would be separate work. Start here if permission to publish and a zero budget matter more than current-season coverage. Retrosheet IDs can be linked to MLB IDs through the Chadwick register, which has its own attribution requirement. [Downloads](https://www.retrosheet.org/downloads/csvdownloads.html) · [Use notice](https://www.retrosheet.org/notice.txt) · [ID crosswalk](https://github.com/chadwickbureau/register)
- **BALLDONTLIE** is a possible paid app feed. Its MLB free tier includes teams, players, and games. Player season stats require GOAT at $39.99/month for MLB. The documented response includes batting WAR. Its terms expressly allow apps and restrict substitute sports-data feeds. Verify exact OPS+/ERA+ coverage, WAR definition, ID mapping, and the intended API use before subscribing. [MLB tiers and response examples](https://mlb.balldontlie.io/#account-tiers) · [Use terms](https://www.balldontlie.io/terms.html)
- **SportsDataIO** documents wOBA and FIP. Its free trial scrambles selected statistics, including FIP, making it suitable for integration testing. A paid evaluation would need real samples, exact field coverage, and display rights. [MLB data dictionary](https://sportsdata.io/developers/data-dictionary/mlb) · [Trial data policy](https://sportsdata.io/help/scrambled-data)

## Defensive statistics

Sports Info Solutions publishes Defensive Runs Saved (DRS) and its components,
including outfield arm runs, double plays, and catcher strike-zone runs, on
The Fielding Bible. SIS offers client data feeds. A free API license covering
automated imports and display in Diamond Metrics has not been verified.
[Player DRS leaderboard](https://www.fieldingbible.com/drs-leaderboard/players?position=1) ·
[SIS baseball data products](https://sportsinfosolutions.com/baseball/)

Baseball Savant publishes Statcast Outs Above Average (OAA) and Fielding Run
Value (FRV). FRV combines measurable defensive contributions on a run scale,
with published coverage from 2018. Keep distinct names and sources for FRV, DRS,
and MLB's position-specific Ultimate Zone Rating (UZR).
[MLB fielding run value definition](https://www.mlb.com/glossary/statcast/fielding-run-value) ·
[Statcast fielding leaderboard](https://baseballsavant.mlb.com/leaderboard/fielding-run-value)

## Implementation status

The [supplemental import runbook](baseball-reference-import.md) records the implemented, disabled OPS+/ERA+ feed and the completed-season checks for WAA, bWAR and defensive components. The sequence below describes the initial MLB integration.

1. The MLB adapter now imports the 16 verified hitting metrics, 13 pitching metrics, and position-specific UZR. Existing mobile WAR, wRC+, wOBA, and FIP fields consume the enriched batting and pitching responses. UZR is available through the fielding endpoint. [Current adapter](../app/ingestion/mlb.py) · [Ingestion rules](mlb-data-integration.md)
2. In a second increment, use the two Baseball-Reference files for OPS+ and ERA+ once the intended use is covered. Match `mlb_ID` and `year_ID` to an existing MLB mapping, then its local UUID. Check `team_ID` and `stint_ID` before selecting a rate. Round the final verified indices to the API’s integer precision, including MLB’s decimal wRC+. Keep the source and refresh time of the supplemental fields distinguishable from the base snapshot. A failed supplemental refresh must not produce fresh-looking values. [Batting contract](../app/schemas/batting_stats.py) · [Pitching contract](../app/schemas/pitching_stats.py)
3. Verify single-team, traded, two-way, and low-playing-time players plus a missing row, real zero, and season rollover. Confirm values and source labels on the player profile and in search. These fields already exist in the API and mobile stat definitions, so a replacement provider or a new endpoint is unnecessary for the first increment.
