"""Count the replay rows a change moved: player, team and game rows that differ from a reference.

Usage: python scripts/research/row_changes.py REFERENCE_DIR CANDIDATE_DIR [...more pairs]

Rows are paired on their first two fields (game and player, or game and team; ``*_fields``
names every column). A row counts as changed when any
value differs by more than 1e-12; the players' last value is the participation
probability, so a row whose probability was exactly one in the reference and is
below one in the candidate is counted separately.
"""
import gzip
import json
import sys


def load(path):
    with gzip.open(f'{path}/rows.json.gz') as f:
        return json.load(f)


def keyed(data, kind):
    rows = {tuple(r[:2]): r for r in data[kind]}
    if len(rows) != len(data[kind]):
        raise ValueError(f'duplicate {kind} keys')
    return rows


def differs(a, b):
    return len(a) != len(b) or any(
        (abs(x - y) > 1e-12) if isinstance(x, float) and isinstance(y, float) else x != y for x, y in zip(a, b))


def compare(reference, candidate):
    ref, new = load(reference), load(candidate)
    print(f'{candidate} vs {reference}')
    for kind in ('players', 'teams', 'games'):
        a, b = keyed(ref, kind), keyed(new, kind)
        shared = a.keys() & b.keys()
        changed = [k for k in shared if differs(a[k], b[k])]
        line = f'  {kind:8s} paired {len(shared):6d}  changed {len(changed):5d}  only in one {len(a.keys() ^ b.keys())}'
        if kind == 'players':
            off_one = sum(1 for k in changed if a[k][-1] == 1.0 and b[k][-1] is not None and b[k][-1] < 1.0)
            moved = [abs(b[k][-1] - a[k][-1]) for k in changed if a[k][-1] is not None and b[k][-1] is not None]
            line += (f'  probability one -> below one {off_one}  largest probability move {max(moved, default=0.):.4f}'
                     f'  games touched {len({k[0] for k in changed})}')
        print(line)


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or len(args) % 2:
        sys.exit(__doc__)
    for i in range(0, len(args), 2):
        compare(args[i], args[i + 1])
