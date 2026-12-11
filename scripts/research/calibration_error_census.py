"""Derived rebuilds that reported the calibration replay error, by Pacific date, from production's derived.jsonl (one line per run).

Also: rebuilds per date that took over 150 s (an ordinary rebuild is ~40 s; one with a direct ledger read is 200-360 s).
Usage: python3 calibration_error_census.py PRODUCTION_DIR
"""
import sys, json, datetime, collections
PT = datetime.timezone(datetime.timedelta(hours=-8))
err, long_, rebuilt = collections.Counter(), collections.Counter(), collections.Counter()
first = last = None
for line in open(sys.argv[1] + '/derived.jsonl'):
    try: r = json.loads(line)
    except Exception: continue
    if r.get('status') != 'rebuilt' or 'started_at' not in r: continue
    start = datetime.datetime.fromisoformat(r['started_at']); day = start.astimezone(PT).date().isoformat()
    rebuilt[day] += 1
    dur = (datetime.datetime.fromisoformat(r['finished_at']) - start).total_seconds()
    if dur > 150: long_[day] += 1
    if any(e.get('task') == 'prospective_calibration' and 'did not replay' in str(e.get('detail')) for e in r.get('errors', [])):
        err[day] += 1; first = first or r['started_at']; last = r['started_at']
print('date        rebuilds  over_150s  replay_error')
for d in sorted(rebuilt):
    if err[d] or long_[d]: print(d, f'{rebuilt[d]:9d} {long_[d]:10d} {err[d]:13d}')
print('total rebuilds with the replay error:', sum(err.values()), 'on', len(err), 'dates; first', first, 'last', last)
print('total rebuilds over 150 s:', sum(long_.values()))
