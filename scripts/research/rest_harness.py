"""Size a back-to-back term in the margin's team-rating half from a backtest reference, without a replay.

The replay locates each margin as (1 - w) * player_sum + w * (edge + R_home - R_away + absence),
w the rating weight (`margins.blended_location`). A rating term of -size per team on the second
night of a back-to-back moves the published location by exactly -w * size * (home_b2b - away_b2b),
so a reference's game rows can be re-scored for any size in seconds once each game's back-to-back
flags are known. The flags come from the replay's own calendar and `schedule.game_context`, the
function production reads (`backtest._calendar`).

    python3 scripts/research/rest_harness.py --reference datasets/backtest-2026-11-23-minutes-production-path

Prints the slope of the reference's miss (actual - location) on home_b2b - away_b2b (and on each
side separately), the size it implies, and the paired change in margin MAE and winner Brier for a
few sizes. With --complete-calendar the flags also see the regular-season games the player history
has and team-games lacks (27 in 2025-26, none in the other two seasons); the replay itself does not,
so this shows what that gap costs the measurement. The +- is ONE standard error clustered by Eastern
game date. The re-scored winner
probability uses a normal approximation shifted by the location change (the replay's discrete
distribution excludes ties); the player rows are not re-scored (`scoreline.reconcile` moves them
with the margin, so the replay must still be run).
"""
import argparse
import gzip
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
sys.path.insert(0, str(HERE))
from stats_lite import ols  # noqa: E402
from nba_forecast.backtest import _calendar  # noqa: E402
from nba_forecast.margins import PARAMETERS  # noqa: E402
from nba_forecast.schedule import game_context, EASTERN  # noqa: E402
from nba_forecast.validation import parse_time  # noqa: E402

W = PARAMETERS['rating_weight']
TEAM_GAMES = ('espn-season-2023-24/team-games.json.gz', 'espn-season-2024-25/team-games.json.gz',
              'model-upgrade-2026-10-23/team-games.json.gz')
HISTORY = ('espn-season-2023-24/history.json.gz', 'espn-season-2024-25/history.json.gz',
           'regular-season-expanded-2026-10-22/history.json.gz')


def _history_only(path, records):
    """Regular-season games the player history has and team-games lacks, in the calendar's shape, by season."""
    known = {r['game_id'] for r in records}
    found = {}
    for r in json.load(gzip.open(path)):
        if r['game_id'] not in known and r.get('season_type') == 'Regular Season':
            found.setdefault(r['game_id'], dict(season=r.get('season'), time=r['game_time'], teams=set()))['teams'].add(r['team_id'])
    out = defaultdict(list)
    for gid, g in found.items():
        if len(g['teams']) == 2:
            # Which of the two was at home is not in the history; a back-to-back flag does not need it.
            first, second = sorted(g['teams'])
            out[g['season']].append(dict(game_id=gid, start_time=g['time'], status='final', home_team_id=first,
                                         away_team_id=second, venue=dict(timezone=None)))
    return out


def flags(datasets, complete=False):
    """game_id -> (home_b2b, away_b2b, Eastern date, season) from each season's own calendar.

    ``complete`` adds the games only the player history has; they get no flags of their own.
    Returns the flags and how many games were added.
    """
    out, added = {}, 0
    for name, history in zip(TEAM_GAMES, HISTORY):
        records = json.load(gzip.open(datasets / name))
        extra = _history_only(datasets / history, records) if complete else {}
        by_season = defaultdict(list)
        for r in records:
            by_season[r.get('season')].append(r)
        for season, rs in by_season.items():
            calendar = _calendar(rs)
            fillers = {g['game_id'] for g in extra.get(season, [])}
            calendar['games'] += extra.get(season, [])
            added += len(fillers)
            # game_context scans the whole calendar per call; index each team's prior games once instead.
            games = sorted(calendar['games'], key=lambda g: parse_time(g['start_time']))
            last_day = {}
            for g in games:
                day = parse_time(g['start_time']).astimezone(EASTERN).date()
                ctx = {t: (last_day.get(t) is not None and (day - last_day[t]).days == 1) for t in (g['home_team_id'], g['away_team_id'])}
                if g['game_id'] not in fillers:
                    out[g['game_id']] = (ctx[g['home_team_id']], ctx[g['away_team_id']], day.isoformat(), season)
                for t in (g['home_team_id'], g['away_team_id']):
                    last_day[t] = day
            # Spot-check the shortcut against the production function on a few games.
            for g in [g for g in games if g['game_id'] not in fillers][200:205]:
                ref = game_context(calendar, g['game_id'])
                assert (ref[g['home_team_id']]['back_to_back'], ref[g['away_team_id']]['back_to_back']) == out[g['game_id']][:2]
    return out, added


def clustered(values, labels):
    groups = defaultdict(list)
    for v, l in zip(values, labels):
        groups[l].append(v)
    n, m, G = len(values), fmean(values), len(groups)
    se = math.sqrt(G / (G - 1) * sum((sum(v) - m * len(v)) ** 2 for v in groups.values())) / n
    return m, se


def phi(x):
    return .5 * (1 + math.erf(x / math.sqrt(2)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reference', required=True)
    ap.add_argument('--datasets', default=str(HERE.parent.parent / 'datasets'))
    ap.add_argument('--sizes', default='0.5,1.0,1.5,2.0')
    ap.add_argument('--complete-calendar', action='store_true',
                    help="also count the games only the player history has as a team's game the night before")
    a = ap.parse_args()
    ref = json.load(gzip.open(Path(a.reference) / 'rows.json.gz'))
    f, added = flags(Path(a.datasets), a.complete_calendar)
    if a.complete_calendar:
        replayed, _ = flags(Path(a.datasets))
        scored = [g[0] for g in ref['games'] if g[0] in f and g[3] is not None]
        by_season = defaultdict(lambda: [0, 0, 0])
        for gid in scored:
            count = by_season[f[gid][3]]
            count[0] += sum(f[gid][:2])
            count[1] += sum(x != y for x, y in zip(f[gid][:2], replayed[gid][:2]))
            count[2] += (f[gid][0] - f[gid][1]) != (replayed[gid][0] - replayed[gid][1])
        print(f'calendar completed from the player history: {added} games added')
        for season, (team_b2b, wrong, games) in sorted(by_season.items()):
            print(f'  {season}: {team_b2b} team back-to-backs in the scored games; the replay calendar reads {wrong} of them as rested, '
                  f'changing home minus away in {games} games')
    rows = []
    for gid, home, away, loc, actual, sd, p in ref['games']:
        if gid not in f or loc is None:
            continue
        hb, ab, day, season = f[gid]
        rows.append(dict(gid=gid, hb=float(hb), ab=float(ab), d=float(hb) - float(ab), loc=loc, actual=actual, sd=sd, p=p, day=day, season=season))
    print(f'reference {a.reference}: {len(rows)} games, rating weight {W}; home b2b {sum(r["hb"] for r in rows):.0f}, away b2b {sum(r["ab"] for r in rows):.0f}')
    days = [r['day'] for r in rows]
    for label, design in [('d = home_b2b - away_b2b', lambda r: [1., r['d']]), ('home_b2b, away_b2b', lambda r: [1., r['hb'], r['ab']])]:
        fit = ols([design(r) for r in rows], [r['actual'] - r['loc'] for r in rows], days)
        beta, se = fit[0], fit[1]
        print(f'  miss (actual - location) on {label}: ' + ', '.join(f'{b:+.3f} ± {s:.3f}' for b, s in zip(beta[1:], se[1:])))
        if len(beta) == 2:
            print(f'  implied size per team in the rating: {-beta[1] / W:+.2f} ± {se[1] / W:.2f} (slope / -w)')
    for season in sorted({r['season'] for r in rows}):
        rs = [r for r in rows if r['season'] == season]
        if len(rs) < 100:
            continue
        fit = ols([[1., r['d']] for r in rs], [r['actual'] - r['loc'] for r in rs], [r['day'] for r in rs])
        print(f'  {season}: slope {fit[0][1]:+.3f} ± {fit[1][1]:.3f} (n={len(rs)})')
    print('  size  margin MAE change      winner Brier change    (one SE by date; negative = better)')
    for size in [float(s) for s in a.sizes.split(',')]:
        mae, brier = [], []
        for r in rows:
            shift = -W * size * r['d']
            new = r['loc'] + shift
            mae.append(abs(new - r['actual']) - abs(r['loc'] - r['actual']))
            y = 1. if r['actual'] > 0 else 0.
            # Shift the saved probability by the normal approximation's change.
            p_new = min(1., max(0., r['p'] + phi(new / r['sd']) - phi(r['loc'] / r['sd'])))
            brier.append((p_new - y) ** 2 - (r['p'] - y) ** 2)
        (m1, s1), (m2, s2) = clustered(mae, days), clustered(brier, days)
        print(f'  {size:4.2f}  {m1:+.4f} ± {s1:.4f}      {m2:+.5f} ± {s2:.5f}')


if __name__ == '__main__':
    main()
