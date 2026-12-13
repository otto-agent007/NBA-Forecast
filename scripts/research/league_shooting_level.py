"""Does scaling a player's shooting prior to this season's league level predict his shooting better?

A player's shooting percentage in ``model._shooting`` is his earlier-season makes
and attempts (capped), his current-season ones, and a default. The league does
not shoot the same every season, so the earlier makes carry the earlier level.
This script measures, with no replay, what a league-level factor on the prior
makes does to the shooting estimate, on every played player-game of 2023-24 to
2026-27 (2026-27 from production's saved final box scores, read only):

    predicted points from shooting = 2*p2*a2 + 3*p3*a3 + pFT*aFT   (his actual attempts)
    actual                         = his points

so attempts, minutes and everything else in a forecast are held at what happened
and only the percentages are scored. Each game sees rows from earlier Eastern
dates only. The percentages come from ``model._shooting`` of the package beside
this script (the factor is applied by its formula, checked against it).

Variants of the factor, per shot kind, as of each date:

    ratio      league rate this season to date, shrunk to last season's league
               rate with K pseudo-attempts, over last season's league rate
    matched    this season's makes by players who have a prior, over what their
               own prior rates give on their attempts this season; shrunk the same

``K`` is ``DEFAULT_K``; x1/3 and x3 show how much the choice matters, ``none`` is
no shrinkage. The first table is the league's level by season and the
between-season spread those pseudo-attempts come from.

Then, for the unscaled estimate: 2026-27 with the prior live forecasts use
(production's ``historical-priors.json`` where a player has one), and where the
estimate is off by how much evidence it had and by the player's role before the
game (his mean minutes in the games he played earlier this season, at least
five, else last season's).

Limits. Scoring on the attempts a player actually took favours a higher
percentage on his high-attempt nights (he shoots more when he is making them),
so the error changes here are a screen, not a verdict: the seeded replay
(``docs/backtest.md``, "Early-season replay") is the verdict for 2023-24 to
2025-26. The biases are sums and do not have that problem.

The ± printed is ONE standard error, clustered by Eastern game date; for a
change it is the paired difference from the unscaled estimate. Negative error
change = better.

    python3 scripts/research/league_shooting_level.py [--production DIR]
"""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import glob
import gzip
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nba_forecast import model  # noqa: E402
from nba_forecast.historical import season_prior  # noqa: E402

DATA = ROOT / 'datasets'
SEASONS = [  # season, its history, the previous season's history under the same player ids
    ('2023-24', 'espn-season-2023-24/history.json.gz', 'espn-season-2022-23/history.json.gz'),
    ('2024-25', 'espn-season-2024-25/history.json.gz', 'espn-season-2023-24/history.json.gz'),
    ('2025-26', 'regular-season-expanded-2026-10-22/history.json.gz', 'espn-season-2024-25/history-nba-ids.json.gz'),
    ('2026-27', None, 'regular-season-expanded-2026-10-22/history.json.gz'),
]
KINDS = ('two_point', 'three_point', 'free_throw')
VALUE = {'two_point': 2, 'three_point': 3, 'free_throw': 1}
DEFAULT_K = {'two_point': 6000.0, 'three_point': 20000.0, 'free_throw': 6000.0}
K = DEFAULT_K
WINDOWS = [('days 1-25', 0, 24), ('days 26-50', 25, 49), ('days 51-100', 50, 99), ('days 101+', 100, 999)]
EVIDENCE = [0, 25, 100, 200, 400, 10 ** 9]
ROLES = [('under 12 min', 0, 12), ('12-20', 12, 20), ('20-28', 20, 28), ('28+', 28, 99), ('no games', None, None)]
VARIANTS = {'unscaled': None}
for _name in ('ratio', 'matched'):
    for _label, _scale in (('', 1.0), (' K/3', 1 / 3), (' Kx3', 3.0), (' none', 0.0)):
        VARIANTS[_name + _label] = (_name, _scale)
MAIN = ('unscaled', 'ratio', 'matched')


def load(name):
    return json.load(gzip.open(DATA / name))


def eastern(row):
    moment = datetime.fromisoformat(row['game_time'].replace('Z', '+00:00')).astimezone(timezone.utc)
    return (moment - timedelta(hours=5)).date()


def regular(rows, season):
    return [r for r in rows if r['season'] == season and r['season_type'] == 'Regular Season']


def totals(rows):
    out = {kind: [0, 0] for kind in KINDS}
    for r in rows:
        if r['status'] == 'played':
            for kind in KINDS:
                made, attempts = model._attempts(r, kind)
                out[kind][0] += made
                out[kind][1] += attempts
    return out


def mean_se(values, clusters):
    """Mean and its standard error clustered by ``clusters`` (never below the independent error)."""
    n = len(values)
    if n < 2:
        return (values[0] if values else float('nan')), float('nan')
    mean = sum(values) / n
    by = defaultdict(lambda: [0.0, 0])
    for v, c in zip(values, clusters):
        by[c][0] += v
        by[c][1] += 1
    groups = len(by)
    clustered = math.sqrt(sum((s - k * mean) ** 2 for s, k in by.values()) * groups / max(1, groups - 1)) / n
    independent = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1) / n)
    return mean, max(clustered, independent)


def season_rows(season, current_name, previous_name, production):
    previous_file = load(previous_name)
    previous = regular(previous_file, model._previous_season(season))
    if current_name:
        return previous, regular(load(current_name), season)
    seen, current = set(), []
    finals = (json.load(open(p)) for p in sorted(glob.glob(str(production / 'finals' / '*.json'))))
    for source in (previous_file, *finals):
        for r in regular(source, season):
            if (r['game_id'], r['player_id']) not in seen:
                seen.add((r['game_id'], r['player_id']))
                current.append(r)
    return previous, current


def role(minutes):
    if minutes is None:
        return 'no games'
    return next(name for name, low, high in ROLES if low is not None and low <= minutes < high)


def evaluate(season, previous, current, book=None, seeded=True):
    """One record per played player-game, and each variant's factor on the last date.

    ``book``: a priors book whose ``season_prior`` replaces a player's previous-season
    rows, as in a live forecast. ``seeded=False``: no previous season at all (the
    gate), games after the first 30% of dates.
    """
    reference = {kind: made / attempts for kind, (made, attempts) in totals(previous).items()}
    prior_rows = defaultdict(list)
    for r in sorted(previous, key=lambda r: (r['game_time'], r['game_id'])):
        prior_rows[r['player_id']].append(r)
    prior = {pid: {kind: (sum(model._attempts(r, kind)[0] for r in rows), sum(model._attempts(r, kind)[1] for r in rows))
                   for kind in KINDS} for pid, rows in prior_rows.items()}
    snapshot = dict(historical_priors=book, as_of=max(r['game_time'] for r in current), season=season) if book else None
    aggregates = {}
    by_date = defaultdict(list)
    for r in current:
        by_date[eastern(r)].append(r)
    dates = sorted(by_date)
    opening = dates[0]
    first = opening if seeded else dates[int(len(dates) * .3)]
    seen_rows = defaultdict(list)
    league = {kind: [0, 0] for kind in KINDS}                # this season's makes, attempts so far
    matched = {kind: [0.0, 0.0] for kind in KINDS}           # makes, and what the priors give, for players with a prior
    records, factors = [], {}
    for date in dates:
        for label, spec in VARIANTS.items():
            factors[label] = {}
            for kind in KINDS:
                if spec is None:
                    factors[label][kind] = 1.0
                    continue
                which, scale = spec
                pseudo = K[kind] * scale * reference[kind]
                made, base = (league[kind][0], league[kind][1] * reference[kind]) if which == 'ratio' else matched[kind]
                factors[label][kind] = (made + pseudo) / (base + pseudo) if base + pseudo > 0 else 1.0
        for r in sorted(by_date[date], key=lambda r: (r['game_id'], r['player_id'])):
            if date < first or r['status'] != 'played' or r['minutes'] <= 0:
                continue
            pid = r['player_id']
            if snapshot and pid not in aggregates:
                aggregates[pid] = season_prior(snapshot, pid)
            earlier = prior_rows.get(pid, []) if seeded else []
            base = model._shooting(earlier, seen_rows[pid], aggregates.get(pid) if seeded else None)
            minutes = [x['minutes'] for x in seen_rows[pid] if x['status'] == 'played' and x['minutes'] > 0]
            if len(minutes) < 5:
                minutes = [x['minutes'] for x in prior_rows.get(pid, []) if x['status'] == 'played' and x['minutes'] > 0] or minutes
            errors, kinds = {label: -float(r['pts']) for label in VARIANTS}, {}
            for kind in KINDS:
                default, strength, cap = model.EFFICIENCY_DEFAULTS[kind]
                b = base[kind]
                made, attempts = model._attempts(r, kind)
                scale = b['prior_effective_attempts'] / b['prior_attempts'] if b['prior_attempts'] else 1.0
                for label in VARIANTS:
                    pct = ((b['prior_made'] * factors[label][kind] * scale + b['current_weighted_made'] + default * strength)
                           / (b['prior_effective_attempts'] + b['current_weighted_attempts'] + strength))
                    if label == 'unscaled' and abs(pct - b['percentage']) > 1e-12:
                        raise SystemExit('formula differs from model._shooting')
                    errors[label] += VALUE[kind] * pct * attempts
                kinds[kind] = (b['percentage'], made, attempts, b['prior_effective_attempts'] + b['current_weighted_attempts'])
            records.append(dict(date=(season, date), day=(date - opening).days, errors=errors, kinds=kinds,
                                role=role(sum(minutes) / len(minutes) if minutes else None),
                                prior='book' if seeded and aggregates.get(pid) else 'rows' if earlier else 'none'))
        for r in by_date[date]:
            seen_rows[r['player_id']].append(r)
            if r['status'] != 'played':
                continue
            for kind in KINDS:
                made, attempts = model._attempts(r, kind)
                league[kind][0] += made
                league[kind][1] += attempts
                prior_made, prior_attempts = prior.get(r['player_id'], {}).get(kind, (0, 0))
                if prior_attempts:
                    matched[kind][0] += made
                    matched[kind][1] += attempts * prior_made / prior_attempts
    return records, reference, {label: dict(values) for label, values in factors.items()}


def report(title, records, labels=tuple(VARIANTS)):
    if not records:
        return
    dates = [r['date'] for r in records]
    base = [r['errors']['unscaled'] for r in records]
    bias, bias_se = mean_se(base, dates)
    mae = sum(abs(v) for v in base) / len(base)
    print(f'\n{title}: {len(records)} player-games on {len(set(dates))} dates | unscaled bias {bias:+.4f} ± {bias_se:.4f} | MAE {mae:.4f}')
    for label in labels:
        if label == 'unscaled':
            continue
        errors = [r['errors'][label] for r in records]
        b, b_se = mean_se(errors, dates)
        d, d_se = mean_se([abs(e) - abs(u) for e, u in zip(errors, base)], dates)
        q, q_se = mean_se([e * e - u * u for e, u in zip(errors, base)], dates)
        verdict = 'better' if d < -2 * d_se else 'worse' if d > 2 * d_se else 'within two standard errors'
        print(f'  {label:13s} bias {b:+.4f} ± {b_se:.4f} | MAE change {d:+.5f} ± {d_se:.5f} ({verdict}) | squared-error change {q:+.4f} ± {q_se:.4f}')


def calibration(title, records):
    """The unscaled estimate against what happened, by evidence behind it and by role before the game."""
    print(f'\n{title}: {len(records)} player-games; predicted % vs actual % on the attempts taken (difference ± one standard error);'
          ' pts = points per player-game of the row')

    def line(name, chosen, kind):
        attempts = sum(r['kinds'][kind][2] for r in chosen)
        if not attempts:
            return None
        made = sum(r['kinds'][kind][1] for r in chosen)
        predicted = sum(r['kinds'][kind][0] * r['kinds'][kind][2] for r in chosen)
        # the standard error of the summed difference over dates, as a share of the attempts
        by = defaultdict(float)
        for r in chosen:
            by[r['date']] += r['kinds'][kind][0] * r['kinds'][kind][2] - r['kinds'][kind][1]
        n = len(by)
        mean = sum(by.values()) / n
        se = math.sqrt(sum((v - mean) ** 2 for v in by.values()) * n / max(1, n - 1))
        return (f'{name:22s} {attempts:7d} attempts | {100 * predicted / attempts:5.2f} vs {100 * made / attempts:5.2f}'
                f' ({100 * (predicted - made) / attempts:+5.2f} ± {100 * se / attempts:.2f})')
    for kind in KINDS:
        print(f'  {kind}')
        print('    ' + line('all', records, kind))
        for low, high in zip(EVIDENCE, EVIDENCE[1:]):
            name = f'evidence {low}+' if high > 10 ** 8 else f'evidence {low}-{high}'
            text = line(name, [r for r in records if low <= r['kinds'][kind][3] < high], kind)
            if text:
                print('    ' + text)
    print('  by role before the game, all shots: predicted minus actual points per player-game')
    for name, _, _ in ROLES:
        chosen = [r for r in records if r['role'] == name]
        if chosen:
            mean, se = mean_se([r['errors']['unscaled'] for r in chosen], [r['date'] for r in chosen])
            parts = ' | '.join(text.split('|')[1].strip() for text in (line(kind, chosen, kind) for kind in KINDS) if text)
            print(f'    {name:12s} {len(chosen):6d} player-games | {mean:+.4f} ± {se:.4f} pts | 2P, 3P, FT: {parts}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--production', type=Path, default=ROOT.parent / 'repo' / 'data' / 'operations' / 'production',
                        help='production directory whose finals/*.json and historical-priors.json give 2026-27 (read only)')
    args = parser.parse_args()
    print('pseudo-attempts K:', dict(K))
    everything, alone, shifts, inputs = {}, {}, {kind: [] for kind in KINDS}, {}
    print('\nleague level: first 50 days of a season against the whole season before (points of percentage)')
    for season, current_name, previous_name in SEASONS:
        previous, current = season_rows(season, current_name, previous_name, args.production)
        inputs[season] = (previous, current)
        records, reference, final = evaluate(season, previous, current)
        everything[season] = records
        alone[season] = evaluate(season, previous, current, seeded=False)[0]
        opening = min(eastern(r) for r in current)
        early = totals([r for r in current if (eastern(r) - opening).days <= 49])
        before = totals(previous)
        line = []
        for kind in KINDS:
            made, attempts = early[kind]
            shift = made / attempts - reference[kind]
            noise = reference[kind] * (1 - reference[kind]) * (1 / attempts + 1 / before[kind][1])
            shifts[kind].append((shift, noise, reference[kind]))
            line.append(f'{kind} {100 * shift:+.2f} (sampling sd {100 * math.sqrt(noise):.2f})')
        print(f'  {season}: {len({r["game_id"] for r in current})} games | ' + ' | '.join(line))
        print('           factor on the last date (2P/3P/FT): ' + ' | '.join(
            f'{label} ' + '/'.join(f'{final[label][kind]:.4f}' for kind in KINDS) for label in ('ratio', 'matched')))
    print('\nbetween-season spread of that shift and the pseudo-attempts it implies, p(1-p)/(mean square shift - sampling variance):')
    for label, count in (('2023-24 to 2025-26', 3), ('all four', 4)):
        parts = []
        for kind in KINDS:
            chosen = shifts[kind][:count]
            square = sum(s * s for s, _, _ in chosen) / len(chosen)
            true = square - sum(n for _, n, _ in chosen) / len(chosen)
            rate = sum(p for _, _, p in chosen) / len(chosen)
            parts.append(f'{kind} rms {100 * math.sqrt(square):.2f}, less noise {100 * math.sqrt(true):.2f} -> K {rate * (1 - rate) / true:,.0f}'
                         if true > 0 else f'{kind} rms {100 * math.sqrt(square):.2f}, no spread beyond sampling noise')
        print(f'  {label}: ' + ' | '.join(parts))
    print('\nwithin a season: days 101+ against days 1-50 (points of percentage)')
    complete = {'2022-23': inputs['2023-24'][0], **{season: inputs[season][1] for season in ('2023-24', '2024-25', '2025-26')}}
    rises = {kind: [] for kind in KINDS}
    for season, rows in complete.items():
        opening = min(eastern(r) for r in rows)
        early = totals([r for r in rows if (eastern(r) - opening).days <= 49])
        late = totals([r for r in rows if (eastern(r) - opening).days >= 100])
        for kind in KINDS:
            rises[kind].append(100 * (late[kind][0] / late[kind][1] - early[kind][0] / early[kind][1]))
        print(f'  {season}: ' + ' | '.join(f'{kind} {rises[kind][-1]:+.2f}' for kind in KINDS))
    print('  mean of the four: ' + ' | '.join(f'{kind} {sum(rises[kind]) / len(rises[kind]):+.2f}' for kind in KINDS))
    for season, records in everything.items():
        report(season, records)
        for label, low, high in WINDOWS:
            chosen = [r for r in records if low <= r['day'] <= high]
            if len({r['date'] for r in chosen}) >= 5:
                report(f'{season} {label}', chosen, MAIN)
    earlier = [r for season in ('2023-24', '2024-25', '2025-26') for r in everything[season]]
    report('2023-24 to 2025-26 pooled (the seasons a seeded replay covers)', earlier)
    report('all four seasons pooled', [r for records in everything.values() for r in records])

    book_path = args.production / 'historical-priors.json'
    if book_path.exists():
        previous, current = inputs['2026-27']
        live = evaluate('2026-27', previous, current, book=json.loads(book_path.read_text()))[0]
        used = defaultdict(int)
        for r in live:
            used[r['prior']] += 1
        print(f'\n2026-27 with the prior live forecasts use: player-games by prior {dict(used)}')
        report('2026-27, live prior', live, MAIN)
        per_game = len(live) / len({r['game_id'] for r in current})
        bias, bias_se = mean_se([r['errors']['unscaled'] for r in live], [r['date'] for r in live])
        print(f'  {per_game:.1f} played player-games a game: unscaled bias {bias * per_game:+.2f} ± {bias_se * per_game:.2f} points of a game total')
        for kind in KINDS:
            mean, se = mean_se([VALUE[kind] * (r['kinds'][kind][0] * r['kinds'][kind][2] - r['kinds'][kind][1]) for r in live], [r['date'] for r in live])
            print(f'  unscaled bias from {kind}: {mean:+.4f} ± {se:.4f} points per player-game')
        report('2026-27, live prior, days 36+ (from 11-25)', [r for r in live if r['day'] >= 36], MAIN)
    calibration('calibration, previous season as the prior, 2023-24 to 2025-26', earlier)
    calibration('calibration, previous season as the prior, 2026-27', everything['2026-27'])
    calibration('calibration, no previous season (the gate), after the first 30% of dates, 2023-24 to 2025-26',
                [r for season in ('2023-24', '2024-25', '2025-26') for r in alone[season]])


if __name__ == '__main__':
    main()
