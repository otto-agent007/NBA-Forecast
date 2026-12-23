# Schedule-driven operations

## Daily and final checkpoints

The automatic tick captures the latest official injury PDF at **9:00 AM
America/Los_Angeles** each day, including days with no scheduled games. It
archives the index/PDF bytes and provenance, records one daily capture under
`injuries/daily/`, and retries failures on subsequent ticks. Restarting after
9 AM captures the report then, with the actual retrieval time; it never
backdates a missed capture. `injuries/status.json` exposes waiting, captured
or retrying state to the dashboard.

Each scheduled game gets preliminary forecasts before its final window,
starting at 9 AM Pacific on its game date and rebuilt whenever what that
game's forecast is built from changes (`operations._evidence_key`): its own
lines in the official report edition it applies (the two teams' statuses and
reported statuses, their coverage of the game, the completeness flags and the
issues the no-injury supplement consults, and whether the edition is applied
at all), ESPN's injury list for the game, the two teams' roster members and
statuses, the league-wide preparation inputs (the merged history with captured
finals and their enrichment, contemporary environment finals, the saved lines
of already-tipped games the team ratings price, collected shot files and
archived NBA box-score pages), the game's schedule entry and rest/travel
context and the T−30 checkpoints of the two teams' earlier games, plus the
model, parser, validator and priors. A game with a sourced review (`reviews/`)
also keys on which of its entries the applied edition supersedes (an entry
older than the edition's status for that player is skipped, so a newer edition
repeating a line can still change the forecast); a game with a roster review
(`roster-reviews/`) keys on the quarantine it imposes now: whether the review is
in force (observed within six hours, not expired) and whether ESPN's and the
official NBA rosters, read through the preflight's fifteen-minute reference
cache while it is in force, still show the reviewed difference. The report is one league-wide
PDF, and before 2026-11-10 its digest keyed every game, so each fifteen-minute
edition re-forecast the whole slate: of 907 consecutive re-forecasts of a game
on 2026-11-06 to 11-09, 823 came out identical to two decimals. A new edition
that leaves a game's lines alone makes no run for it; its check is still
archived under `injuries/games/GAME_ID/records/` once per edition and phase.
A forecast kept that way is not rebuilt for inputs the key leaves out: the
clock in the team ratings' time decay (at most 0.002 margin points on those
days), roster fields other than membership and status (a renamed player), and
the preflight's live ESPN cross-checks (rosters without a roster review, the
scoreboard), which add notes or block a forecast but do not change one that
was made. Each edition is parsed once per tick for the keys. An unusable check
still keys on a fifteen-minute slot (five near tipoff), so it is retried rather
than never; so does a game whose key cannot be computed (an unreadable input
is reported as an `evidence_key` error for that game and the tick goes on), and
an unreadable review fails that game's forecast instead of running without it.
The T−30 final checkpoint always produces a run.
Earlier upcoming jobs are recorded as waiting, without treating unpublished
next-day reports as forecast failures. An early-morning game's final window
still opens at T−30, even before 9 AM. At tipoff minus 30 minutes, the next automatic
tick captures that game's official checkpoint and saves a final-stage run;
five-minute refreshes can retain subsequent late updates as independent runs.
The dashboard lets you inspect the latest preliminary and final forecasts
separately. Unknown availability and unsupported production remain blank.
Saving either stage now also requires the cross-check below to pass.
The live dashboard reloads saved evidence every 30 seconds without overlapping
requests, preserving the selected game, filters and any explicitly selected
forecast stage. Its default view switches to the final when that run arrives.
Static snapshot previews remain fixed until manually refreshed. The server
keeps each payload until a file it was built from changes, so an unchanged
poll is answered from memory (a 304 when the ETag matches, gzip when the
browser accepts it). The page asks for `/api/dashboard?view=day`, which
carries the forecasts, injury captures, preflight audits and availability
updates for the day the page opens on; it fetches any other day from
`/api/forecasts?date=YYYY-MM-DD` and each night's review from
`/api/daily-reviews/YYYY-MM-DD`. Plain `/api/dashboard` still carries every
day and every review, so a page built before this (a tab left open across a
deploy) keeps working. `generated_at` is when the content last changed. The
page's built files are served from `dashboard/dist`: run
`npm run build --prefix dashboard` after a change to `dashboard/src`, before
the deploy restarts the dashboard.

Each selected forecast shows away and home team point totals and their combined
game total. Model `regular-season-baseline-0.4.2` saves these aggregates with the
forecast; older dashboard runs derive them from their original saved player
predictions without changing ledger rows. Totals sum unrounded supported means,
then round for display. They cover regulation and remain conditional on player
participation and the projected rotation. They do not include overtime.

Unresolved availability/roles or fewer than five projected players mark the
team's total partial; the game total inherits that status. Regulation minutes
the projected rotation leaves unallocated (outs, doubtful players, a thin bench)
are still played by someone: totals schema 4 scores them at the replacement
rate, 0.38 points per minute (the 2025-26 minutes-weighted rate of players
averaging under 20 minutes), as a separate disclosed `residual_points` term,
when at least eight players are projected; with fewer the deficit stays a
disclosed partial, unless every other roster player is out on an explicit
injury-report status (schema 6, `short_bench`): then the bench is short, not
unknown. Everyone available is expected to play, the shortfall is shared
equally among them up to 48 minutes each (the eight replayed seven-player
team-games averaged 42.6, 40.0, 39.0, 35.7, 33.9, 27.5 and 21.3 minutes by
rank), the possession budget may raise their rates, and whatever is left is
replacement production. Hawks at Pacers on 2026-11-02 is the case: the 6 PM report put ten
of seventeen Pacers out, the seven left were projected for 115 minutes, the
total showed 60.9 and the margin went unavailable for the last ninety minutes
before tip; six Pacers played 34 to 45 minutes and scored 104. A withheld roster player outside the projected starting five
whose only reasons are missing evidence (`cold_start`,
`no_scoring_opportunity_evidence`) and whose sourced status is available is
covered by that residual and does not make the total partial. Schema 5 covers
such a player when they carry a reported tag (probable through doubtful) too:
the tag only lowers the chance they take any of those minutes. Under schema 4,
two questionable Indiana and Brooklyn rookies withheld the 2026-10-25 margin. Player
projections are never raised for the residual. Earlier schemas (1–4) keep their
saved semantics. Projected minutes, residual minutes and review counts accompany
each team. A team with no supported projections and a game missing either team
estimate stay blank. Player searches, filters and sorting never change totals,
and individual uncertainty bounds are not summed into an unsupported game
interval.

Coverage schema 2 separates these roster observations from rotation completeness.
The dashboard derives current coverage annotations from each run's original
player rows and exposes `saved_totals` separately. Original schema 1 aggregates
and ledger hashes remain unchanged and still validate under their original rules.

Every captured check is retained under `injuries/games/GAME_ID/records/`,
including checks for which roster or parsing failures prevent forecasting.
`final.json` preserves the first fresh T−30 checkpoint for the scheduled start;
`latest.json` tracks later checks. Rescheduling creates a new checkpoint while
the original records remain archived. A one-minute persistent timer targets
T−30 within its polling resolution; source latency and host outages can delay
it. NBA can publish further updates after our final checkpoint.

If a calendar/roster endpoint fails, the tick labels use of the saved calendar
or a roster still within the existing 48-hour freshness bound. Observation
times are preserved. Without a usable roster, it retains injury evidence and
withholds forecasts. Daily injury capture is independent of calendar access.
Source failures and retry status remain visible; enabling a timer alone does
not establish that every scheduled capture succeeded.

The season calendar is downloaded once and checked once a day, on the first
tick after 8 AM Pacific (before the 9 AM forecasts), or on the next tick after a
forecast finds a moved tipoff (`schedule/fetch-state.json`). If NBA's download
fails, ESPN's slate for today and tomorrow verifies near-term games against the
saved calendar, and that checked copy is used for the rest of the day
(`schedule_source: espn_verified_cached_nba`). If both fail, the saved calendar
stays in use (`unverified_cached_nba`, with a warning) and the check retries
after five minutes, doubling up to three hours. A calendar check never withholds
forecasts: each forecast's preflight confirms its own matchup and tipoff against
ESPN's scoreboard. The dashboard marks a game final once its final box score is
captured.

When NBA's main player directory is inaccessible, roster refresh uses all 30
official team roster pages. Each page must match the requested team and season;
player identities must be unique across the complete collection. Raw responses,
hashes and original retrieval times are retained, and the oldest team capture
bounds the assembled roster's observation time. Partial collections fail closed.
Sources are cached for at most 15 minutes. This does not bypass independent ESPN
membership checks or infer player availability.

The persistent runner uses a pinned, content-addressed copy of the Python
package. After a verified code change, create a new release with
`python3 -m nba_forecast.runner_release --directory data/operations/production/runner-releases`,
set the service's `WorkingDirectory` to the printed path, retain absolute data
and history arguments, then reload/restart the user service. Active ticks keep
one package version even while the worktree changes. The dashboard service
continues to use the worktree and requires its usual restart for Python changes.

## Commands

```bash
python -m nba_forecast fetch-schedule --directory data/calendar
python -m nba_forecast tick --directory data/operations/production \
  --history datasets/regular-season-2026-10-21/history.json.gz
python -m nba_forecast benchmarks --db data/operations/production/forecast.sqlite
```

A tick prints one line (status, run counts, missed finals, errors, warnings,
job counts and phase timings) so the every-minute timer does not fill journald;
the full report is saved as `last-tick.json` and appended to `ticks.jsonl`.
`--full-report` prints it instead, and `--output FILE` writes it to a new file.
The report's `player_sync` block is the sync's counts and errors; its per-player
blocks (rotation roles, player summaries, the shot queue) are the sync's own
`players/index.json`. Rows written before 2026-11-06 repeated them, about 400 KB
a tick; `python -m nba_forecast compact-ticks --directory DIR` rewrites those
rows in place under the tick lock (run it between ticks; a tick that finds the
lock held exits and the timer retries a minute later).

The tick's `history` phase (the input history, every captured final, and the
optional fields enrichment fills from archived LiveData box scores) is prepared
once per input state, not once a minute (`nba_forecast/tick_memo.py`): its keys
are the finals' and box-score archives' names, sizes and modification times,
the `--history` files' and the package's source digest, recorded in
`cache/history-memo.json` with the merged history stored beside it. A tick whose
inputs are unchanged reads that history back and repeats the enrichment
warnings recorded with it; the player sync uses the tick's merge instead of a
second one. Player pages are rebuilt only when the history, roster or shot
files change, and a page or `players/index.json` is written only when its
content changes, so their `as_of` is when the content last changed
(`cache/player-pages.json` holds each page's digest). That record is keyed on
the code, so a page's `as_of` means its last change or the last deploy,
whichever is later. Before 2026-11-09 an idle
tick spent about 14 s of CPU every minute on this; deleting `cache/` costs one
tick the old work. The memo never stops a tick: an unreadable, malformed or
unwritable record is treated as missing (a `history_memo` warning) and the step
runs as before; the stored merged history is checked against its SHA-256.

Python 3.11+ is required. Install **Poppler (`pdftotext`)** for injury extraction
(e.g. `sudo apt-get install poppler-utils` on Ubuntu). Missing Poppler is explicit:
extraction failures block new forecasts and are retried. Injury captures remain
available even when a forecast is blocked. No paid model/API dependency is installed.

The tick reads the saved NBA season calendar (checked once a day, above),
finds per-game jobs in the next 24 hours, and saves one preliminary or final
run for each due game. The final
window opens at T−30; the report published at or immediately before that anchor
is preserved. The timer runs the tick every five minutes from 08:00 to 01:55
Pacific (`nba_forecast/units.py`, `TICK_SCHEDULE`), so the final run is made at
the first five-minute mark at or after T−30 and, when that attempt fails, retried
every five minutes until tipoff;
network/publication delays mean this is not a guarantee of execution at exactly
T−30:00. Missing final checkpoints
remain errors, never backdated successes: a tipped game without its final run
is recorded once in `missed-finals.json` (game, tipoff, the tick that first saw
it) and keeps the tick `partial` for 48 hours after the tipoff, or until the
derived service has recovered its report edition, ESPN close and Kalshi close
(below); older and recovered misses stay on the record and in the dashboard's
count without marking every later tick.
Later PDF editions are archived as
separate evidence (and, when they change a game's lines inside the final
window, make another final-stage run). To deliberately revise after a later change, provide new
sourced review input before tipoff; the original run remains immutable.

After an outage, `python -m nba_forecast recover-evidence --directory DIR
--games ID... --daily-report DATE...` fetches what the ticks would have
captured, as labeled late captures that never replace a live record: each
game's T-30 report edition (`injuries/games/GAME_ID/final.json`, which later
forecasts read for a player's reported-out games), ESPN's recorded closing line
(`market/game-lines`, preferred to a stale pregame capture and flagged
`close_recovered` in the market report), Kalshi's last pre-tip prices from its
candlesticks (`market/kalshi`, timed by the exchange) and the 9 AM Pacific daily
report. ESPN's injury list and game summaries as they stood at the time cannot
be recovered, so a team the official report left uncovered stays unresolved.
The missed checkpoints themselves stay on the record.

The derived service does the per-game part by itself. Each run, every game in
`missed-finals.json` that is over (final in the calendar, its `finals/` file
saved, or six hours past tipoff) gets its report edition, ESPN close and Kalshi
close fetched, at most two games a run, oldest first. A source that fails is
tried again after 30 minutes, 2 hours and 6 hours, then given up with a warning
in the derived report. Progress is kept in `recovered-evidence.json`, and a
recorded capture requests a rebuild so the market report shows the close. It
writes only files of finished games, which no tick touches after tipoff, so it
holds the derived lock alone and never delays a tick. Daily reports, and a
source that was given up, still need the command.

Already-completed jobs are skipped. Changed tipoff times and changed review
content trigger new keys. SQLite is authoritative if a process crashes after
saving a forecast; lost output files are rebuilt from immutable run inputs.
Linux `flock` prevents overlapping ticks and releases on process death. Backfill
has its separate documented exclusive-file lock; do not confuse the two.

The tick prioritizes forecasts, then downloads uncached current-season finals,
then evaluates matching saved runs. Newly downloaded history enters the next
tick. Missing actual players stay pending; roster changes are not invented DNPs.
Postgame corrections require explicit re-fetch/import (cached finals are not
silently changed). A changed actual tipoff may fail strict ledger time matching;
that error requires review instead of silently rewriting the saved forecast.

Imported history and cached finals are merged by `known_at`: newer evidence
wins, with cache precedence on equal instants. This preserves explicit imported
corrections even when the local final cache contains an older download.
Routine ledger readers stream run metadata; saved history is loaded only when
rebuilding a missing profile or computing a selected run's benchmark. Existing
immutable inputs and hashes retain their original format. New ledgers store
each distinct input history once (`histories`, keyed by `history_sha256`);
the `runs` view still returns every run's complete row, including
`history_json` and its insertion-order `rowid`. A ledger created before this
change keeps working unchanged until it is rebuilt with the ticks stopped:

```bash
python -m nba_forecast dedupe-histories --directory data/operations/production
```

The rebuild holds the tick lock and the ledger write lock, compares every run
and evaluation revision value-for-value before replacing the file, and leaves
the original beside it as `forecast.sqlite.pre-history-dedupe` (a hard link)
for the owner to delete. A conflicting history under one digest aborts it.

An idle tick does little work. Live runs are rescored only when one of their
`finals/` files or their latest evaluation revision changes
(`evaluation-state.json`). The memory outlives a deploy: a run whose finals
changed, or that has none remembered, is still scored at once, and the others
are scored again under the new code newest first, for at most 20 seconds a
tick (`EVALUATION_RECHECK_SECONDS`), until none remain; the tick's
`evaluation_backlog` counts the entries left (`stale`), the ones re-checked
and the revisions that wrote. Until 2026-11-09 a deploy discarded the memory,
and the first tick after it re-scored 3800 runs in 379 s and wrote no
revision. No run is scored after the tick's soft limit (420 s); those wait
for the next tick (`evaluation_backlog.deferred`). Performance, benchmarks, calibration, postgame and
daily reviews are the derived service's job, not the tick's: `python -m
nba_forecast derived` runs from its own one-minute timer (`nba-derived.timer`,
at :30, below the tick's CPU priority) and rebuilds them only when the
evaluations, finals contents, archived box scores or play-by-play, calendar
games, active model, roster presence, Pacific date, code or an explicit request
(`derived-request.json`, written by a tick that recovered run artifacts)
changes, and at least every six hours. New forecast runs alone rebuild them at
most every 30 minutes (`DERIVED_RUNS_REFRESH_SECONDS`): a pregame run changes
no scored figure (the market report covers finished games; accuracy and
calibration move when a run is scored), so only the lists of unscored
forecasts (performance's pending groups, today's daily review, the calibration
collection counts) wait up to half an hour. Before 2026-11-10 every new run
set off a full rebuild, and the service rebuilt 180 times in 58.6 hours on
2026-11-07 to 11-09, back to back from the 9 AM forecasts to the last final. A rebuild takes minutes (on 2026-10-28
the performance report alone took 84 s and the ticks that rebuilt took 5 to 10
minutes, so near-tip Kalshi captures were skipped and the T−30 checkpoints ran
late); beside the tick it costs the checkpoints and captures nothing. A
rebuild reads only the runs saved since the last one: what each report takes
from a run is extracted once, when the run is first seen, into a sidecar
beside the ledger, `forecast.<version>.derived-cache.sqlite` (`derived_cache`;
one file per code version, so a report run from another checkout never writes
into the service's file; files unused for two days are removed). A run's
stored digests are checked against its bytes at extraction. Each rebuild (each
process that opens the sidecar) then re-hashes the `max(32, ceil(live runs /
48))` runs checked longest ago, so at about 48 rebuilds a day every run is
checked again within about a day; fewer rebuilds stretch that cycle. A run
whose bytes or stored digests changed is extracted again and its reports show
the mismatch as they always did. Calibration activations do not trust the
sidecar: the sidecar fit only says when there is something new, and what the
service installs is fitted from the ledger and final bytes read and verified
on that one call (an interval calibration at its own cutoff; a margin window
once, saved as that window's result). Until 2026-12-11 the service installed
the sidecar fit only if a second, direct fit equalled it; the two reads are
minutes apart on a slate, so a final or a run saved between them failed the
comparison (`Ready calibration did not replay ...`: 48 rebuilds on 19 dates
from 11-12 to 12-10, `scripts/research/calibration_error_census.py`).
`prospective_calibration.activation` in the report says what a direct
read led to: `installed`, `installed_not_activated` (a deploy moved the
activation while the ledger was read), `same_as_installed`, `not_ready`, or
`collection_errors` (a run failed its hash on the direct read; reported as an
error and nothing installed, because its players would fall back to an older
run). `same_as_installed` on every rebuild would mean the sidecar reports
evidence the ledger does not hold. A verified official final page is
kept only while the final file and the archived page and provenance files are
unchanged on disk; a failed page check is never kept. The file is disposable:
deleting it, or deploying other code, costs the next rebuild a full extraction
and gives the same reports; one that cannot be read is replaced, and one that
cannot be written is kept in memory for the rest of that rebuild. The tick
carries the last rebuild's summary, errors and warnings into its report
(`derived_reports`, `derived-reports.json`); the service writes
`last-derived.json` and appends `derived.jsonl`, and each tick report lists its
phase `timings`. The ledger runs in SQLite's write-ahead log mode, so the
service's long reads never hold up the tick's writes. Outcome discovery still
runs every tick and keeps the model status's outcome summary current.

A forecast job prepares the league-wide shot, shot-quality and recap evidence
from the immutable archives and preflight replays the same archives to verify
it. Each archived source replays to the same result whatever game is being
forecast, so before 2026-11-02 every game of a slate replayed every source of
the season twice: a forecast cost 30 to 35 s, 23 to 30 of them in that
preparation, and a fifteen-game slate 8 minutes per injury-report edition,
beyond the tick's ten-minute start limit (the NBA publishes an edition every
fifteen minutes on a game day, and until 2026-11-10 each edition re-forecast the
slate). Now
each source is replayed once per tick process and each league-wide history
map built once per history object (`nba_forecast/replay_cache.py`): the first
game of a tick pays the replays (about 20 s), each further game 6 to 8 s, and
the forecasts are byte-identical. The replay key carries the archive digests,
the rows replayed against and each archive file's size and modification time,
so a rewritten archive is replayed and rejected as before. Since 2026-11-09 a
replay is also kept on disk under the data folder (`cache/replay/`, keyed on the
same inputs plus the package's source digest, so a deploy starts a fresh store
and removes the old one), and the first game of the next tick reads it instead
of replaying the season again; an unreadable entry is replayed and rewritten.
The league-wide history maps stay per process (about a second to rebuild from
the history the tick holds). One game whose source no longer replays is left
out of that preparation and reported, rather than failing every forecast
(`full-boxscore.md`, "One bad source costs one game"); before 2026-11-05 one
unparseable page (0022600160, 2026-11-04) withheld a whole slate.

By 2026-12-22 a job cost 26 to 31 s again, the second game of a slate nearly as
much as the first (35 s): this season's rows carry their audit records (58,000
rows, 158 MB as JSON), and every job encoded that history twice, parsed it and
validated it to save its run (7 s), validated it four more times, keyed each
archived source's replay on a digest of its game's rows three times over and
checked the supplied role and shot evidence once per roster player. A job's
cost grew by about 3 s a week, toward the ten-minute start limit on a
fifteen-game slate. Now the tick's eligible history is encoded, read back and
validated for its first run only (`store.save_run`, `shared_history`), a
history object is validated once (`validation.validate_history_once`), a row is
digested once per process (`replay_cache.rows_digest`) and the supplied
evidence is checked once per forecast: the first game of a tick costs 21 s
(11 of them encoding the history for the ledger, once), each further game about
6 s, and the stored runs are byte-identical
(`scripts/research/forecast_job_check.sh`, three jobs of the 2026-12-22 morning
checkpoint, cold and warm).

## Participation

Every projected player has a `participation_probability`: the share of the
team's last ten games (since he joined it) in which he appeared with positive
minutes, leaving out games his official injury report listed him out of (each
earlier game's final-stage checkpoint, `injuries/games/<id>/final.json`, parsed
again against the current roster; a game without one counts as before), shrunk
by three pseudo-games toward the 2025-26 rate for his role
(18% under 10 minutes a game, 70% for 10–20, 79% for 20–28, 82% above), then
scaled by a reported status (probable 1.0, questionable 0.64, doubtful 0.04,
day-to-day 0.5; fitted on the midday reports of 2024-25 and 2025-26). A team's probabilities are scaled into the range the rules
and the data allow: down if they sum past the 13-player active list, up to at
least ten when ten or more players are projected (teams used at least ten
players in three quarters of 2025-26 games; the priors were measured on
everyone a box score lists, and the live roster has already lost its out
players). The window stays inside the current season; before a team's third
game the role prior stands alone. A player listed by a new team without a
positive-minute appearance for it yet (flag `new_team_role_unobserved`) is
projected conditionally on playing from his earlier role, with those listings
lowering his probability, instead of withheld. Questionable players are projected conditionally on
playing instead of withheld; unknown players remain withheld. Minutes and points for a
player are what he gets when he plays; the 240-minute budget, team totals,
game totals and margins weight them by the probability (totals schema 3). The
ledger scores the probability against actual participation (Brier, in
`metrics.participation`), and the dashboard shows "N% to play" under 95%.

Since 2026-10-27 the team totals agree with the margin forecast
(`scoreline.py`). The margin is located from the player model's totals blended
with the team rating; each team's projected players are then scaled so the
two totals differ by that location and the game total is unchanged, each
total moving half the gap. A player's points, their SD and interval and his
expected makes (reallocated over the same attempts) scale together, and
`components.scoreline` keeps his player-model mean, from which the margin is
always located, so a saved forecast reproduces its own margin. On the
three-season replay this cut team points MAE by 0.12 with player points
unchanged (`docs/backtest.md`, reference 2026-10-27). The market report's
`player_sum_margin` is the one the margin forecast saved.

## Market lines

The capture service archives the sportsbook lines ESPN's game summary carries
(spread, total and moneyline per provider, with opening and current values) for
every upcoming game at the forecast cadence (hourly while the game waits for the
morning checkpoint, every 15 minutes within a day, every 5 minutes in the last
30), under `market/game-lines/GAME_ID.jsonl` with source URL, hash and
retrieval time; a record is appended only when a provider's lines change. The
last capture before tipoff is the closing line.

Since 2026-11-10 the captures run on their own timer, not in the tick:
`python -m nba_forecast capture --directory DIR` (`nba-capture.service` and
`.timer`, every minute at :45; `nba_forecast/capture.py`). It reads the saved
calendar and captures for the games the tick treats as upcoming (scheduled and
tipping within 24 hours, including games still waiting for the 9 AM
checkpoint), each provider at its own cadence slot. ESPN runs in one lane,
Kalshi in another (its game lines first, then the player props, below) and
Polymarket in a third (below), until
one deadline 40 seconds after the run starts, so a slow or failing provider
cannot starve the others; a game a lane does not reach is listed as `deferred` and
waits for the next run, where its slot is still open. Every request has a
12-second timeout and each lane checks the deadline before each request (ESPN
also between a game's scoreboard and summary), so a run ends within 52 seconds;
the unit's two-minute start limit ends a run stuck on name resolution, which
the timeouts do not cover. Kalshi's two series run one after
the other because side by side (42 requests in 6.6 seconds) they drew HTTP 429
on 2026-11-10. A run writes `last-capture.json` and, when it did something,
one line of counts to `capture.jsonl`; an idle run (every slot already taken)
takes about 0.2 seconds and 28 MB and writes nothing else; a run that finds the
capture lock held (`busy`) captures nothing and leaves `last-capture.json` to the
last run that did. `market/index.json` is rebuilt once per run, games or not,
and only when a line file changed. Every capture of upcoming games, the
service's and the tick's, holds `capture.lock`; the derived service's evidence
recovery and the `recover-evidence` command append to `market/game-lines/` and
`market/kalshi/` without it, but only for tipped games, whose files no capture
writes after tipoff.

Before that the tick captured after its forecasts, so a long or blocked tick
lost captures: on 2026-11-09 (Pacific, by 23:25) 67 of 1,320 ticks ran past a
minute and 9 past three (the longest 532 s), and no tick started between 16:52
and 17:08 while a deploy held the lock, so the 17:00 tip (0022600207) got its
last ESPN and Kalshi captures 9.7 minutes before tip, against 0.8 to 0.9 minutes
(Kalshi) for the night's other games (`scripts/research/capture_gaps.py`).

The tick still captures the game lines (not the props), as before, when the
service has not finished a run within three minutes
(`capture.HEARTBEAT_SECONDS`, from `last-capture.json`; a failed or busy run
does not count) and the capture lock is free: a host without the unit, or with it
stopped, keeps its lines. It then gives ESPN and Kalshi half of its 120-second
capture budget each, in turn, and reports `market_lines` and `kalshi_lines` as
before (the tick does not capture Polymarket: with the service down, Polymarket
has no captures); when the service is capturing, the tick reports
`market_capture: {by: "nba-capture", last_finished_at, ...}` instead and no
`market_lines` or `kalshi_lines`. Before 2026-11-06 the captures ran first and
unbounded, and two hours of failing name resolution that morning kept them at
135–475 seconds a tick, killed ten ticks at systemd's ten-minute limit and
delayed the 9 AM forecasts by 82 minutes.

The summary's injury lists are forecast evidence: the digest the last capture
saved (`market/capture-state.json`) keys each forecast job, and the tick reads
it at its start. With the capture at :45 a change ESPN makes reaches the next
tick about 15 seconds after the capture saw it, instead of one tick (a minute
or more) after a capture made at the end of the previous tick; the file is
replaced atomically, so the tick never reads a partial one.

`market/report.json` compares each finished game's latest pregame forecast with its closing line: the
model's and the market's absolute error against the final margin and total,
the record of model leans at several edge thresholds, and winner Brier scores.
The model margin is the published one, the margin forecast's location (the
player sum blended with the team rating), with `player_sum_margin` beside it;
before 2026-10-27 the report scored the player sum, which on that week's games
read 12.15 against the published margin's 11.38.
Leans on a small sample are not an edge. ESPN's public odds carry no player
props; Kalshi's do (below).

The all-time margin error mixes every margin method the service has run (v1
to v4 between 2026-10-24 and 11-09) and several parameter sets. Since
2026-11-10 each row names the margin method and calibration family (method,
settlement, parameter digest; `margins.calibration_family`) of the margin
forecast it published (`margin_method`, `margin_family`; a row that published
the player sum because its margin forecast was unavailable is counted under
`player_sum` and in no family, as the prospective calibration leaves such a
run out), and `margin_breakdown` puts
each method's and family's own record beside the all-time one:
`by_margin_method`, `by_margin_family` and `current_margin_family` (the running
code's `margins.CALIBRATION_FAMILY`), each with games, the model's and the
close's margin MAE on the same rows, and their paired difference with one
standard error clustered by Eastern game date. The summary, which every tick
report carries, adds only `current_margin_family`. The family needs the
parameter set the run's margin inputs saved, which the report's run selection
reads with the rest of the run; the dashboard does not show these keys yet.

Since 2026-10-27 each tick also captures Kalshi's game markets as a second
source (`nba_forecast/kalshi_lines.py`, `market/kalshi/GAME_ID.jsonl`, raw
responses under `market/kalshi/raw/`): the home winner market's bid-ask mid as
a win probability, and the spread and total as the strikes where the traded
probabilities cross one half, interpolated. It runs at the same cadence plus
every minute in the last five before tip, because an exchange's last price is
the real close. The dashboard lists Kalshi beside the sportsbook, and
`market/report.json` carries `kalshi_margin`, `kalshi_abs_error` and a Kalshi
winner Brier. Measured on 2026-10-27 over 23 games, ESPN's sportsbook line sat a
median 0.33 points from Kalshi at tip (`scripts/research/line_lag.py`).

### Polymarket

The capture service also records Polymarket's game markets as a third source
(`nba_forecast/polymarket_lines.py`, `market/polymarket/GAME_ID.jsonl`, raw
responses under `market/polymarket/raw/`), at Kalshi's cadence: every 15
minutes within a day of tip, every 5 in the last 30, every minute in the last
five. It is a benchmark only: like every market price, it scores forecasts and
never enters one.

A game is one Polymarket event, `nba-<away>-<home>-<Eastern date>` with the NBA
tricodes in lowercase (`nba-por-nyk-2026-11-21`; on 2026-11-21 all 30 team
codes of Polymarket's NBA team list were the NBA's). The event must name the
schedule's home and away teams or the capture is refused; a game with no event
is `unlisted` until its next slot. Two requests a game, both public and
unauthenticated:

- `GET gamma-api.polymarket.com/events/keyset?slug=...`: the event and its
  markets, of which the capture reads the winner (`moneyline`), `spreads` and
  `totals`: their lines, order-book tokens, volume and liquidity. Gamma answers
  from a five-minute cache (`cache-control: max-age=300`), so its own best bid
  and ask can be that old and are not recorded as prices. (`/events?slug=`
  answers too but is marked deprecated.)
- `POST clob.polymarket.com/books` with those markets' tokens: the live order
  books, uncached. The recorded price of a market is the mid of its book's best
  bid and ask, and only when they are at most `kalshi_lines.MAX_WIDTH` (0.12)
  apart.

Each record carries the home win probability with the winner book's bid, ask,
width, sizes at the best prices, last trade and the book's own timestamp, the
winner market's volume and liquidity (Gamma's), every spread and total line with
its bid, ask and probability (a spread is listed as one team laying the points;
"away by more than 1.5" is read as the home margin below −1.5), the implied
home margin and total where those probabilities cross one half, interpolated as
for Kalshi, and the main line of each ladder, the listed line priced nearest one
half, with its price. Polymarket tags lines `consensus` or `alternate`, but
the tag did not follow the line on 2026-11-21 (Trail Blazers at Knicks moved
from Knicks −5.5 to Trail Blazers −1.5; DraftKings showed Knicks −2.5 on the
way, and Polymarket's −2.5 stayed `alternate`), so the tag is not used. A record is appended when the win
probability, margin or total changed; the last one before tipoff is the close.
Both responses are archived as received, gzip, named by the digest of those
bytes, with a provenance file each (URL, retrieval time, digest; for the books
the digest of the request body, which lists the tokens).

Observed on 2026-11-21 for seven games (`scripts/research/polymarket_sample.py`
prints the three sources side by side): an event is created two weeks before
its game with the winner market; the spreads (33 or 34 lines) and totals (29 to
32) were listed 22 to 30 hours before tip, and a game 23.7 hours out had only
its winner market; the props are added later, and an event on game day lists
440 to 516 markets. One to four hours before tip the winner books were 0.01
wide with $117,000 to $678,000 traded, and the spread and total lines near the
main line 0.01 to 0.02 wide; the day before, a winner book was 0.01 to 0.02
wide on $3,000 to $35,000 traded and the spread books were too wide to price
(no implied margin). A game-day event is 2 MB of JSON, 0.17 to 0.2 MB as
received, and its books 23 KB, so a capture archives about 0.22 MB and a game
day (about 105 slots) up to 23 MB; a record is 10 KB. Seven games took four
seconds.

`market/index.json` lists Polymarket beside the sportsbook and Kalshi, so the
dashboard's market lines show it. `market/report.json` carries, for each
finished game with a Polymarket close, `polymarket_home_win`,
`polymarket_margin`, `polymarket_total`, `polymarket_captured_at` and
`polymarket_abs_error`; the summary adds `margin_abs_error.polymarket` (with
`polymarket_n`), a `polymarket_winner` Brier, and `winner_by_source`: on the
games where the model, DraftKings (its closing moneyline without the vig),
Kalshi and Polymarket all have a home-win probability, each one's Brier score,
`best_market` (the market with the lowest), and `model_minus` each market, a
paired difference with one standard error clustered by Eastern game date. On a
few games the order of the markets is noise. Evidence recovery after an outage
(`recover-evidence`) does not cover Polymarket: a game that tips while the
capture service is down has no Polymarket close.

### Player props (Kalshi)

Since 2026-11-10 the capture service also records Kalshi's player prop markets
(`nba_forecast/kalshi_props.py`): for each game the series `KXNBAPTS` (points),
`KXNBAREB`, `KXNBAAST` and `KXNBA3PT`, each a ladder of binary markets per
player ("Stephen Curry: 25+ points" pays when he scores more than 24.5). They
opened on game day, 16 to 19 hours before tip, on 2026-11-09 and 11-10; before
that a game is `unlisted`. The cadence is every 15 minutes within a day of tip and every 5 in
the last 30: a benchmark needs a close near tip, not a one-minute one. Each
capture appends a record to `market/kalshi-props/GAME_ID.jsonl` when a quote or a
match changed (volume and open interest alone do not): per player and
statistic the ladder of threshold, bid, ask, mid, width, volume, open interest
and status, the mid only for an active market whose spread is at most
`kalshi_lines.MAX_WIDTH` (0.12), and the implied median line, where the mids cross
one half, only when the ladder brackets it. The four responses behind an
appended record are archived gzipped under `market/kalshi-props/raw/`, named by
the digest of their bytes, and the record lists each one's URL, retrieval time,
digest and size. On 2026-11-09 a full game (17 players, 244 rungs) came to 29 KB
of archives and 24 KB of record a capture, at most 5.3 MB a game day and 53 MB
for a 10-game slate if every slot appends (one sampled market's quote moved in
43% of slots and nearly every slot moves some rung;
`scripts/research/props_capture_cost.py`).

Each market is matched to a roster player of its own team (the ticker's team
code must be one of the game's two teams): by the exact name, ignoring case,
punctuation and diacritics; else by the name without a generational suffix
(Jr., III); else by the same surname with one first name a prefix of the other
of at least three letters ("Nic" for "Nicolas"). A rule counts only when it
names one player of that team, and two market names that would match one player
match neither. Unmatched names are listed in the capture report and the record
and are never scored. On 2026-11-09 all 106 player ladders saved (points for four
games; rebounds, assists and threes for one) matched by the exact name
(`scripts/research/props_capture_cost.py` with a `roster.json`).

Settlement decides the comparison. Each market's rules say: "If a player is
inactive, or active but never takes the court, the market settles to a fair
price. Once a player enters the game the market settles based on the player's
points recorded." The price is therefore conditional on the player entering the
game, as the model's points and interval are conditional on playing. The derived
service writes `market/props-report.json` (not shown on the dashboard yet): for
each finished game, the last pre-tip capture against the final pregame forecast
and the box score, for players who entered the game (positive minutes) only.
The model forecasts regulation (its minutes stop at 48) while settlement and
the box score count overtime points, so an overtime game counts against the
model.
Every quoted points rung of a matched, projected player is scored by Brier and
log loss on whether he cleared it, the market mid against the model's
probability (a two-piece normal that puts the published 80% interval at the
10th and 90th percentiles; a normal with `points_sd` beside it), and the implied
median line against the model's points mean by absolute error. Differences are
model minus market with one standard error clustered by Pacific game date;
excluded players and rungs are counted by reason. A median scored on absolute
error is favoured against a mean when scoring is skewed. `taking_the_model_side`
answers the money question at the recorded quote instead of the mid: one
contract on every rung where the model's probability is past the quote by at
least 0, 0.05, 0.10 or 0.15 (yes at the ask, no at one minus the bid), in
dollars a contract after a fee of 0.07 × price × (1 − price). The thresholds
were fixed on 2026-11-21, when the first nine dates read −0.023 ± 0.010 at any
edge and +0.093 ± 0.043 at 0.15 on 106 contracts; that last figure was seen
before the threshold was fixed, so only games from 2026-11-21 on test it. Until a captured game
is final the report says `no_data`. Rebounds, assists and threes are recorded
but not yet scored. A game is scored once: its counts and sums are kept in
`market/kalshi-props/report-cache.json` until its props file, its final box score
or its tipoff changes (a close cannot change after tip, nor can the selected
forecast: runs made at or after tipoff are never selected), and its scored rungs
and medians are written once to `market/kalshi-props/scored/GAME_ID.json`. The
report holds the pooled summary and one line per game; the forecast selection
is read only for games not yet scored. With ten 2 MB games the next rebuild took
0.1 ms a game instead of 31 ms, and the report 0.9 KB a game instead of 53 KB
(`scripts/research/props_report_cost.py`).

These are recorded public prices from Kalshi's read-only API, with no account
or authentication: what the market said, as a benchmark for the forecasts. They
are not a quote, an offer, a recommendation or advice to bet, and nothing here
places an order.

## Preforecast cross-check

Before the automated tick or a `forecast --mode live` call executes the model,
a separate deterministic preflight gate validates the existing input contracts
and compares NBA evidence with ESPN's public scoreboard, team roster and game
injury feeds. It blocks a forecast only when the forecast would be wrong:

- invalid inputs (`input_contract`) or corrupt injury report evidence
  (`injury_provenance_invalid`);
- applied availability contradicting its source (`availability_conflict`);
- ESPN showing the game started, finished or postponed (`matchup_not_scheduled`);
- ESPN listing the matchup at a different tipoff (`tipoff_changed`), which also
  triggers a calendar check so the next slot uses the new time.

Everything else is a visible note (`notes`) on a forecast that still runs:

- The official NBA roster is authoritative. ESPN roster differences are noted
  (`roster_difference`); ESPN often omits two-way players, whom the official
  injury report covers. Players ESPN lists but NBA does not have no forecast.
  Spellings that differ only by a generational suffix ("Bobby Portis Jr." /
  "Bobby Portis") are matches when, without suffixes, both rosters still name
  each player exactly once (`name_suffix_matches`).
- The verified official injury extraction is the availability source for a team
  it completely covers for this matchup and Eastern date. The gate re-extracts
  coverage and statuses from the archived PDF after verifying its hash, official
  URL and publication chronology. Report names written "Udeh, Jr., Ernest" keep
  the suffix with the surname; a spelling that differs only by suffix joins a
  player only when it names exactly one teammate.
- Until the official report covers a team (for example "NOT YET SUBMITTED"),
  ESPN's injury list for that game supplies availability
  (`status_basis: espn_injury_list`, note `official_report_pending`): Out and
  suspended players are out, Day-To-Day and unrecognized statuses are
  questionable (no numeric forecast), and unlisted players are available,
  conditional on participation (flag `availability_official_report_pending`).
  The official report replaces it as soon as it covers the team. A clean missing
  team block can still use the explicit zero-injury fallback described below.
  With neither source, players without a status get no numeric forecast
  (`injury_status_unavailable`).
- An unconfirmed matchup, unavailable or stale ESPN evidence and an unresolved
  starting five (starters only label team totals) are notes.

A blocked job keeps its injury checkpoint and an archived audit under
`preflight/GAME_ID/records/`. A failed job is retried after fifteen minutes
(five within the final window) (`state.json` `failed_jobs`, tick
`deferred_jobs`) instead of every minute. Rosters are reused for three hours
for preliminary forecasts and fifteen minutes at the final checkpoint. New validator versions invalidate completed job keys.
Independent response bytes, retrieval times and SHA256 hashes are preserved
under `references/`; schedule responses are reused for at most five minutes and
rosters for fifteen. Demo and
replay modes remain offline and do not assert this live cross-check passed.
Live CLI forecasts use `--cache-dir` (default `data/raw`) to locate those
hash-named injury PDFs; use the same directory used for `injury-check` and
`apply-injuries`.

Passing verifies input consistency, not official lineup confirmation or model
accuracy. Questionable players remain withheld. The dashboard distinguishes a
saved run's gate result from the latest attempt; older saved runs are immutable
and labeled unverified when they predate the gate.

Player outlooks select one projected five per team, preferring the latest
captured starters and then supported role/minutes evidence. A player who
started his last appearance and was away from every team game since keeps his
place over the player who filled in: a missed game counts as an absence when
the official injury report listed him out of it, or its box score lists him as
not dressed (Inactive, DND, NWT), never for a coach's decision. On the 83 games
with a saved T-30 run (2026-10-23 to 11-02), this projected 94.0% of actual
starters (72.9% exact fives), against 91.9% (66.9%) for latest starts alone.
Starters only label the five and team totals' withheld-bench check; no player
forecast depends on them. Selection happens
before search, status filters or sorting. Sparse evidence leaves unresolved
slots, never invented names. Team buttons expose either roster directly;
observed Season PPG stays visible when projections are withheld, with season,
sample size and observation time in its tooltip. These averages can be newer
than a selected historical forecast and are not that run's model inputs.

## Early-season minutes and roster review

Model `regular-season-baseline-0.3.0` keeps prior-year DNPs in saved history and
participation counts, but estimates a healthy role from prior appearances.
Current-season DNPs still affect role estimates and trigger review. Current-team
observations establish a traded player's minutes role; older teams still inform
shooting and per-minute production. A new-team DNP without a positive-minute
role is withheld unless a sourced adjustment is supplied. Profiles and forecasts
use the same estimator. The existing 240-minute team budget remains, so a raw
role estimate may be scaled in the final team rotation.

Roster disagreements block by default. A short-lived `roster-reviews/GAME_ID.json`
list can name an explicitly researched peripheral disagreement, including game,
tipoff, team, observation/expiry, reviewer/reason, exact NBA-only and ESPN-only
names, and `quarantine_player_ids`. It requires an official roster captured within fifteen minutes, with a verified hash. The official
NBA team roster must have the same complete player ID/name set as the captured roster.
The exception cannot include a projected starter, ignore undeclared differences,
accept stale evidence, or project a disputed player. NBA-only discrepancies must
be quarantined as unknown; ESPN-only candidates receive no numeric forecast.
The original disagreement is preserved as a warning, and both the selected saved
run's warning and the latest attempt remain inspectable. This is a disclosed
source adjudication, not a claim of full independent agreement. A changed review
file triggers a new immutable job; expiry or new source differences blocks it.

## Explicit zero-injury reports

A team can have no player rows in the NBA PDF even when it has no injuries to
report. For a clean absent team block, preflight additionally requests ESPN's
exact game summary and requires an explicit team entry with `injuries: []`.
It validates event ID, regular-season year/type, tipoff and home/away teams,
archives the bounded response and hash, and requires retrieval within five
minutes of cutoff and before tipoff. Missing team/list fields never imply zero.
The official PDF must still verify and cover the basketball date; unsubmitted,
conflicting or unparsed team sections block supplementation. Existing official
or reviewed player statuses are preserved, including reviewed unknown status.

Eligible unknown players receive a conditional Not listed basis. They can get
supported numeric forecasts, with the same participation caveat as omitted
players in a complete official team report. Fresh roster, matchup, final-window
and five-starter checks still apply. The source provides no publication time;
only its actual retrieval time is asserted. The live CLI uses this same gate.

`availability/GAME_ID/records/` archives each captured update and supersession;
`latest.json` exposes the latest matching-game state. Rejected/conflicting team
reports never become positive UI claims. Nonempty or unavailable refreshes
supersede an older zero-injury claim while retaining the archive. A recovery
after tipoff is displayed separately and cannot produce a backdated forecast or
change a historical run's inputs. Daily 9 AM and T-30 official PDF archives remain
unchanged.

## Schedule and context

`data/calendar/latest.json` points to the latest normalized calendar;
`versions/` preserves each observation and `raw/` preserves source bytes and
hashes. Each version records added, removed and changed game IDs. TBD games,
unknown teams, postponements and missing venue zones remain explicit. The
initial capture has 1,206 entries, not a claimed complete 1,230-game assignment.
Refresh to pick up remaining Cup-related and rescheduled games.

UTC controls deadlines. Venue local time uses IANA zones; unfamiliar venues get
null local time, not a guessed home-team zone. Context includes calendar rest,
back-to-backs, three-in-four, road stretches, venue changes and time-zone shifts.
Rest uses Eastern basketball dates consistently; travel describes scheduled
venues, not measured flights, and no arbitrary fatigue penalty is applied.

## Availability and reasoning review

`apply-injuries` can be used independently with `--snapshot`, `--schedule`,
`--injury-check`, `--cache-dir` and a fresh `--output`. It verifies archived PDF
hashes, extracts layout text and matches exact normalized names within the
correct team/game/date. Available and Out are explicit; probable, doubtful and
questionable stay unresolved. Omitted/conflicting/unmatched players become
unknown. Missing team reports and NOT YET SUBMITTED remain review issues.

A tick writes `runs/RUN_ID/profiles.json`, `snapshot.json` and `forecast.json`.
The ledger row and `forecast.json` hold the forecast as `store.stored_forecast`
leaves it: the rows of the game's two teams and every other key exactly as the
model returned them. The model still returns a row for every roster player; the
other teams' players are `no_game` rows with no numbers (487 of 522 rows, 45%
of the stored forecast, on runs of 2026-10-28 and 10-29) and are left out. They stay
on record as counts: `coverage.roster_players` and `coverage.pool_rows` are the
roster players the model considered, `coverage.by_status` counts all of them,
and its `no_game` is the number of rows left out. `stored_forecast` validates
the whole forecast first, so only valid `no_game` rows are left out and a
malformed one rejects the run as it would have before. `store.save_run` accepts a
forecast of every roster player once or of every roster player of the slate's
teams once with those counts, nothing in between. Runs saved before keep every
row; every reader takes both shapes and returns the same for the same run except
the counters of skipped off-slate rows (`performance.json`
`off_slate_rows_ignored`, `collection_exclusions.off_slate` in the calibration
and model status), the run's own evaluation report (`sample_counts.predictions`
and `sample_counts.excluded` count, and `excluded` lists, the stored rows), and
the stored bytes' hash (`forecast_sha256`) with the digests over it (daily-review
`input_signature`, `residual_evidence_sha256`) wherever a report quotes it
(`scripts/research/stored_forecast_equivalence.py`). The snapshot keeps the
league roster (`validate_inputs` requires it for live runs).
Profiles cover every roster player and expose prior/current observations,
recent minutes/FGA, scoring attempt rates, starter evidence when actually
present, and potential vacancies. Prior cached history without starter fields
cannot establish starter/bench labels. No automatic vacancy redistribution is
performed. Numerical projections still require resolved availability.

Place reviewed evidence at `DIRECTORY/reviews/GAME_ID.json` before a tick:

```json
{
  "game_id": "0022600006",
  "availability": [
    {
      "player_id": "NBA_PLAYER_ID",
      "status": "available",
      "status_source_url": "https://SOURCE_URL",
      "status_observed_at": "ACTUAL_KNOWN_TIME_WITH_OFFSET",
      "status_published_at": "SOURCE_PUBLICATION_TIME_WITH_OFFSET"
    }
  ],
  "role_adjustments": []
}
```

This is a template, not usable evidence. Replace each placeholder with a
verified value. Role-adjustment objects follow [the existing input contract](usage.md).
Review timestamps must precede cutoff and remain recent; older publication
cannot supersede newer official status evidence. Fresh downloads do not make an
old publication new. Changed review content produces a new immutable run before
tipoff. Late review files cannot create a retroactive live prediction.

During a tick, an availability override superseded by newer official evidence
is skipped and logged as `superseded_review_availability`. The original review
is preserved in the saved snapshot along with the warning; other valid
overrides and role adjustments still apply. Invalid identities, sources and
future or inconsistent evidence timestamps still reject the review. Direct
`apply_review` callers remain strict unless they explicitly request this policy.

Routine collection, exact matching, calculations and validation are deterministic.
Use the forecast review queue for data verification, and capable reasoning for
coaching, new rotations, injury beneficiaries and matchup interpretation. The
pipeline produces this queue; it does not secretly invoke a paid model.

## Persistent execution

The repository includes user-systemd service/timer templates in `deploy/systemd/`
(the tick, the derived-report service, the market-line capture and their
one-minute timers; the installer `scripts/install_services.py` writes all of
them, and the dashboard's, from `nba_forecast/units.py`). On an always-on Linux
host, replace the absolute paths in the service templates, ensure `/usr/bin/python3` is Python 3.11+,
install Poppler, and run one tick first. Then copy the edited units into
`~/.config/systemd/user/` and run:

```bash
systemctl --user daemon-reload
systemctl --user enable --now nba-forecast.timer nba-derived.timer nba-capture.timer
systemctl --user list-timers nba-forecast.timer nba-derived.timer nba-capture.timer
journalctl --user -u nba-forecast.service -u nba-derived.service -u nba-capture.service
```

User services need an active user manager; configure lingering on the host if
runs must survive logout. These templates are not automatically installed by
fetch-schedule or tick. A temporary chat workspace is not a 24/7 deployment.

The units run a pinned copy of the package under
`data/operations/production/runner-releases/<digest>/`, never the working tree.
After a change is merged, deploy it with one command from the repository root:

```bash
python3 -m nba_forecast.deploy --directory data/operations/production --dry-run
python3 -m nba_forecast.deploy --directory data/operations/production
```

It pins the release, builds the refined model artifact bound to that package
digest from the active model's parent, backs up and repoints the activation
while holding the derived service's and the tick's locks (a running rebuild
finishes first, with the ticks still running, and then the running tick;
`--wait` sets how long to wait for each, 900 s by default),
writes the derived and capture services and their timers for a host that does
not have them yet and enables each new timer, rewrites `WorkingDirectory` in every service unit,
reloads systemd and restarts the dashboard, and writes
`production/deployed.json` with the commit, package digest, release, artifact
and the units written or rewritten. Run it again and it changes nothing. The
next tick re-forecasts every pregame game under the new artifact; the next
derived run refits the prospective interval calibration, which is bound to the
model key. Rolling back to a release whose tick report has no
`evaluation_backlog` also drops the evaluation memory: that release re-scores
every live run in its first tick, as the deploy of 2026-11-09 did (3800 runs,
379 s); on a cold page cache, at the 0.78 s a run a copy took on a saturated
disk, some 4,100 runs would run past the tick's 10-minute timeout.

Rolling back to a release from before 2026-11-10, whose tick captures market
lines without `capture.lock`, deploy leaves `nba-capture.timer` enabled; run
`systemctl --user disable --now nba-capture.timer` with the rollback, or two
processes write the capture files unprotected. A later release re-enables it on
deploy only if the unit files are absent, so enable it again by hand
(`systemctl --user enable --now nba-capture.timer`) when rolling forward.

`last-tick.json`, `last-derived.json` and `last-capture.json`, the append-only
`ticks.jsonl`, `derived.jsonl` and `capture.jsonl`, service exit status and
journald surface failures and missed final windows. Configure your host monitor
to flag nonzero exit status and a stale heartbeat (no finished tick for 10
minutes; no finished derived run for an hour; no finished capture run for three
minutes, after which the tick captures the game lines itself).
SQLite's temporary files (a sort larger than its page cache) go to `tmp/`
in the operations directory, on the ledger's disk: `python -m nba_forecast`
sets `SQLITE_TMPDIR` there for every command that opens a ledger, unless the
variable is already set. SQLite's default, `/var/tmp`, is on the root disk
(`PrivateTmp` is a view of the same disk), where one spilled sort filled the
remaining 7 GB on 2026-11-09. SQLite reads the variable once, when the
library loads, so it cannot be changed from inside a running process.
No email/Slack messages are sent. Back up the entire persistent operations
directory, especially `forecast.sqlite` with its write-ahead log
(`forecast.sqlite-wal` and `-shm`, present while a connection is open; a copy
without them lacks the latest commits), schedule versions and raw evidence.
Do not expire raw files referenced by stored forecasts; plan retention/storage
before leaving minute-by-minute capture running for a season.

## Learning loop

`performance.json` measures error, minutes versus scoring-rate contributions,
coverage, bias and uncertainty intervals. `benchmarks.json` compares the same
selected projected player-games against (1) mean points in the last ten eligible
games and (2) expected minutes times their aggregate historical points/minute.
Only saved pregame history is used; explicit DNPs remain observations. Out-only
zeros are not used to make these paired comparisons look artificially good.
Missing or unresolved projections remain visible in the overall ledger coverage.

Intervals use the measured heuristic half-width (1.70 sd; see
`docs/model-upgrade.md`) until the prospective calibration is ready. That
calibration pools residuals across model versions sharing the interval family,
so it keeps accumulating through code changes. There is no automatic parameter
promotion. Every change to how a forecast is computed is judged on the fixed
season replay first (`python -m nba_forecast backtest`, `docs/backtest.md`,
rule in `AGENTS.md`): paired against the committed reference, a change must not
score worse beyond noise, and a new model feature must score better. Review
errors by minutes, rates, roles and availability, change one explicit
hypothesis, run the backtest, then compare live results on the same population.

## Multi-season scoring priors (model 0.4)

The model can consume `historical-priors.json` containing source-stamped career
season totals for the three completed seasons before the forecast season. The
versioned October23 snapshot is in `datasets/scoring-priors-2026-10-23/`.
Preflight verifies response hashes, exact season totals, identity joins and the
retrieval cutoff. Minutes based on rounded season MPG are labeled estimates;
points, shots and game counts retain the source totals. Traded-player total rows
are used once. Source rosters establish player identity, not future availability.

These priors replace overlapping game-history scoring priors. Season weights are
1/0.65/0.4225, capped at20 effective games per season before current-season decay.
Rates use0.90 recency decay. Current-team role minutes remain separate. In the
team budget, observed starters and supported high-minute rotation roles are
preserved while excess bench estimates are scaled first. If the core alone
exceeds240 minutes, it is scaled too. A shortfall raises supported players' conditional
minutes by a bounded share; the rest is scored only in the team total, at the
replacement rate, never in player projections.

Team possession budget (model 0.4.5). A team uses about the same number of
possessions every night: in 2025-26, FGA + 0.44·FTA + TOV per 240 team minutes
averaged 112.6, with a spread of 2.5 between teams and 6.1 from game to game.
Player rates learned in other roles (last season's first option, a new
signing's old team) do not add up to that on their own; in the first week of
2026-27 the stacked rosters projected 10–14% above any usage they had ever
shown, and the eight team-games projected more than 5% above their actual
usage missed high by ten points. After the minutes budget, each team's
expected usage (probability-weighted) is scaled to its own recency-weighted
level (0.90 per game, shrunk to the league with ten pseudo-games), less the
bench rate (0.38 per minute) for minutes left to replacements, within 0.85 to
1.10; raising needs at least eight projected players, lowering applies to any
team. Manual adjustments are locked and count as fixed usage. The enhanced
path applies the same budget again after pace and vacancy allocation, with
the pace factor on the target. Each projection carries the audit under
`components.team_usage` and the flag `team_usage_scaled` or `team_usage_raised`.
Player details disclose the historical PPG, games and source actually used.
Regenerated preliminaries remain selectable after a final run is saved.
