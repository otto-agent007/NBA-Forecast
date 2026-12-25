"""One tick's forecast jobs on saved snapshots, every step of operations._forecast_job in one process: timings and digests.

Run once with main and once (cold, then warm) with a branch on hard-linked views of one production copy
(forecast_job_check.sh does it); every digest must match, the timings are what the change is worth.
Usage: PYTHONPATH=<checkout> python3 forecast_job_identity.py <data-dir-copy> <scratch-dir> <snapshot.json> [...] [--clear-replay-cache]
       python3 forecast_job_identity.py compare <baseline.jsonl> <other.jsonl> [...]   (exit 1 when a digest differs)

The snapshots should be one tick's (taken minutes apart). The history is cut at the earliest snapshot's as_of, so every
job's cutoff lies beyond the history's horizon and the jobs share what a live tick's jobs share. The first job is a
one-run tick's cost; later jobs are the second, third ... game of a slate.

Digests cover the whole prepared objects, both profile builds, the forecast, the stored forecast, the run files and the
ledger row as the ledger stores it (its four digest columns and the bytes of the three texts). Preflight's clock is held
at each snapshot's as_of (for main and the branch alike), so the stored snapshot is the same on both; the run is saved as
a replay, which skips only the live-clock checks. Network is blocked: the ESPN cross-check is a noted absence on both.
wall and cpu are seconds; cpu is this process only (pdftotext runs as a child).
PROFILE=step,step and PROFILE_JOB=<index> (default 1, the second job) write cProfile tables of those steps to the scratch
folder; a profiled step's own timing is then inflated.
"""
import sys, json, time, hashlib, shutil, sqlite3, os, cProfile, pstats, io, inspect
from copy import deepcopy
from pathlib import Path
STEPS = ('report_parse', 'eligible_history', 'reported_unavailable', 'prepare', 'shot_profiles', 'role_context', 'shot_quality',
         'build_profiles', 'preflight', 'build_profiles_2', 'forecast', 'stored_forecast', 'save_run', 'run_files')


def compare(paths):
    """Each output's jobs against the first output's: every digest, run file and ledger field; then the step timings."""
    load = lambda path: [json.loads(line) for line in open(path) if line.startswith('{')]
    reference = {d['game']: d for d in load(paths[0]) if 'game' in d}
    differing = 0
    for path in paths:
        rows = load(path)
        print('==', Path(path).name, next((f"history {d['history']} rows {d['history_rows']}" for d in rows if 'history_rows' in d), ''))
        for d in (d for d in rows if 'game' in d):
            r = reference.get(d['game'])
            differs = ['job missing from the baseline'] if r is None else [
                kind+name for kind, key in (('', 'digests'), ('file:', 'files'), ('ledger:', 'ledger'))
                for name in sorted(set(d[key]) | set(r[key])) if d[key].get(name) != r[key].get(name)]
            differing += bool(differs)
            print(f"  {d['game']} {d['stage']:<11} preflight {d['preflight']:<7} wall {d['wall']:5.1f} cpu {d['cpu']:5.1f}  "
                  + ('IDENTICAL' if not differs else 'DIFFERS: '+', '.join(differs)))
            print('      '+'  '.join(f"{name} {d['timings'][name][0]:.1f}" for name in STEPS if d['timings'].get(name, [0])[0] >= 0.05))
    print('every job identical to the baseline' if not differing else f'{differing} job outputs differ from the baseline')
    return 1 if differing else 0


if len(sys.argv) > 1 and sys.argv[1] == 'compare':
    sys.exit(compare(sys.argv[2:]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tick_memo_offline import block_network, load_history
block_network()
args = [a for a in sys.argv[1:] if not a.startswith('--')]
folder, scratch, snaps = Path(args[0]), Path(args[1]), args[2:]
assert 'data/operations/production' not in str(folder.resolve()), 'point this at a copy, not production'
scratch.mkdir(parents=True, exist_ok=True)
if '--clear-replay-cache' in sys.argv:
    shutil.rmtree(folder/'cache'/'replay', ignore_errors=True)
import nba_forecast.runner_release as rr
RUNNER = {}
rr.package_digest = lambda package: RUNNER.get('sha256')
from nba_forecast.operations import _merge_finals
from nba_forecast.enhancements import _read, parse_time, prepare
from nba_forecast.shot_profiles import prepare_shot_profiles
from nba_forecast.model_versions import uses_refinements
from nba_forecast.profiles import eligible_history, build_profiles
from nba_forecast.preflight import run_preflight
import nba_forecast.preflight as preflight_module
from nba_forecast.model import forecast
from nba_forecast.store import stored_forecast, save_run
from nba_forecast import replay_cache
from nba_forecast.injury_capture import reported_unavailable
from nba_forecast.injury_parser import pdf_text, parse_report, apply_report
from nba_forecast.schedule import canonical, atomic_json


def pointers():
    """Every model activation the folder records (the live pointer and the activation backups), newest first."""
    unique = {}
    for path in [folder/'model-upgrade-active.json', *sorted((folder/'activation-backups').glob('*/*.json'))]:
        try:
            p = json.loads(path.read_text())
            unique[(p['activated_at'], p['artifact_sha256'])] = p
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(unique.values(), key=lambda p: parse_time(p['activated_at']), reverse=True)


POINTERS = pointers()


def active_at(as_of):
    """The artifact production had active at ``as_of``."""
    for p in POINTERS:
        if parse_time(p['activated_at']) <= parse_time(as_of):
            digest = p['artifact_sha256']
            RUNNER['sha256'] = json.loads((folder/'model-artifacts'/(digest+'.json')).read_text()).get('runner_package_sha256')
            return _read(folder, digest, as_of), digest
    raise ValueError('no model activation at or before ' + as_of)


class SnapshotClock(preflight_module.datetime):
    """Preflight stamps the wall clock into the snapshot; replaying a saved snapshot, the clock is held at its as_of."""
    frozen = None

    @classmethod
    def now(cls, tz=None):
        return cls.frozen.astimezone(tz) if tz else cls.frozen.replace(tzinfo=None)


preflight_module.datetime = SnapshotClock
PROFILE = set(filter(None, os.environ.get('PROFILE', '').split(',')))
PROFILE_JOB = int(os.environ.get('PROFILE_JOB', '1'))
D = lambda v: hashlib.sha256(v if isinstance(v, bytes) else canonical(v)).hexdigest()[:16]
TIME_KEYS = ('as_of', 'prepared_at', 'checked_at', 'retrieved_at', 'observed_at', 'generated_at', 'verified_at', 'computed_at')


def stable(value):
    """``value`` without wall-clock stamps and without the view's own name in error details."""
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items() if not any(t in k for t in TIME_KEYS)}
    if isinstance(value, list):
        return [stable(v) for v in value]
    if isinstance(value, str):
        return value.replace(str(folder.resolve()), 'FOLDER').replace(str(folder), 'FOLDER')
    return value


snapshots = sorted((json.loads(Path(p).read_text()) for p in snaps), key=lambda s: parse_time(s['as_of']))
T0 = time.monotonic()
horizon = min(parse_time(s['as_of']) for s in snapshots)
history = [r for r in _merge_finals(load_history(), folder/'finals', errors=[]) if parse_time(r['known_at']) <= horizon]
print(json.dumps(dict(history_rows=len(history), history=D(history), seconds=round(time.monotonic()-T0, 1), cut_at=horizon.isoformat())))
schedule = json.loads((folder/'schedule'/'latest.json').read_text())
db = scratch/f'ledger-{os.getpid()}.sqlite'
parsed_reports = {}
for snapshot in snapshots:
    for k in ('model_enhancements', 'shot_profiles', 'role_context', 'shot_quality', 'preflight', 'reported_unavailable'):
        snapshot.pop(k, None)
    game, roster = snapshot['games'][0], snapshot['roster']
    timings = {}

    def step(name, fn):
        profile = cProfile.Profile() if name in PROFILE and snapshots.index(snapshot) == PROFILE_JOB else None
        w, c = time.monotonic(), time.process_time()
        v = profile.runcall(fn) if profile else fn()
        timings[name] = [round(time.monotonic()-w, 2), round(time.process_time()-c, 2)]
        if profile:
            text = io.StringIO()
            pstats.Stats(profile, stream=text).sort_stats('cumulative').print_stats(28)
            (scratch/f'profile-{name}.txt').write_text(text.getvalue())
        return v

    def report_parse():
        """The job's own parse of the game's injury report (the saved snapshot already carries its result)."""
        out = []
        for item in snapshot.get('injury_check', {}).get('games', []):
            evidence = item.get('latest_report') or item.get('anchor_report')
            if evidence:
                parsed = parse_report(pdf_text(folder/'raw'/(evidence['sha256']+'.pdf'), evidence['sha256']), schedule, roster, evidence)
                apply_report(deepcopy(snapshot), parsed, allow_not_listed=True)
                out.append(parsed)
        return out
    reports = step('report_parse', report_parse)
    usable = step('eligible_history', lambda: eligible_history(snapshot, history))
    snapshot['reported_unavailable'] = step('reported_unavailable', lambda: reported_unavailable(folder, schedule, roster, usable, game, parsed_reports))
    SnapshotClock.frozen = parse_time(snapshot['as_of'])
    active, digest = active_at(snapshot['as_of'])
    snapshot['model_enhancements'] = step('prepare', lambda: prepare(active, digest, game, snapshot['as_of'], directory=folder))
    rejected = []
    snapshot['shot_profiles'] = step('shot_profiles', lambda: prepare_shot_profiles(folder, snapshot, usable, rejected=rejected))
    if uses_refinements(snapshot):
        from nba_forecast.role_context import prepare_role_context
        from nba_forecast.shot_quality import prepare_shot_quality
        snapshot['role_context'] = step('role_context', lambda: prepare_role_context(folder, snapshot, usable, rejected=rejected))
        snapshot['shot_quality'] = step('shot_quality', lambda: prepare_shot_quality(folder, snapshot, usable, rejected=rejected))
    profiles1 = step('build_profiles', lambda: build_profiles(snapshot, usable))
    verification = step('preflight', lambda: run_preflight(snapshot, usable, profiles1, folder))
    snapshot['preflight'] = verification
    profiles = step('build_profiles_2', lambda: build_profiles(snapshot, usable))
    raw = step('forecast', lambda: forecast(snapshot, usable))
    prediction = step('stored_forecast', lambda: stored_forecast(snapshot, raw))
    shared = dict(shared_history=True) if 'shared_history' in inspect.signature(save_run).parameters else {}  # as _forecast_job saves
    run_id = step('save_run', lambda: save_run(db, snapshot, usable, prediction, mode='replay', **shared))

    def run_files():
        out = scratch/'runs'/run_id
        atomic_json(out/'profiles.json', profiles)
        atomic_json(out/'forecast.json', prediction)
        atomic_json(out/'snapshot.json', snapshot)
        return {name: D((out/name).read_bytes()) for name in ('profiles.json', 'forecast.json', 'snapshot.json')}
    files = step('run_files', run_files)
    conn = sqlite3.connect(db)
    row = conn.execute('SELECT snapshot_json, history_json, forecast_json, snapshot_sha256, history_sha256, forecast_sha256, inputs_sha256, mode, scope, as_of '
                       'FROM runs WHERE run_id=?', (run_id,)).fetchone()
    conn.close()
    ledger = dict(snapshot_sha256=row[3], history_sha256=row[4], forecast_sha256=row[5], inputs_sha256=row[6], mode=row[7], scope=row[8], as_of=row[9],
                  snapshot_text=hashlib.sha256(row[0].encode()).hexdigest(), history_text=hashlib.sha256(row[1].encode()).hexdigest(),
                  forecast_text=hashlib.sha256(row[2].encode()).hexdigest(), history_bytes=len(row[1]))
    del row
    digests = {k: D(snapshot.get(k)) for k in ('reported_unavailable', 'model_enhancements', 'shot_profiles', 'role_context', 'shot_quality', 'preflight')}
    digests.update(report_parse=D(reports), preflight_stable=D(stable(verification)), profiles_first=D(profiles1), profiles=D(profiles), forecast=D(raw),
                   stored_forecast=D(prediction), snapshot_stable=D(stable(snapshot)), usable=D([(r['game_id'], r['player_id'], r['known_at']) for r in usable]))
    print(json.dumps(dict(game=game['game_id'], stage=snapshot['forecast_stage'], artifact=digest[:12], preflight=verification['status'],
                          issues=[(i.get('code'), str(i.get('detail'))[:120]) for i in verification.get('issues', [])][:4], rejected=len(rejected),
                          usable_rows=len(usable), digests=digests, files=files, ledger=ledger, timings=timings,
                          wall=round(sum(v[0] for v in timings.values()), 1), cpu=round(sum(v[1] for v in timings.values()), 1)), sort_keys=True))
league = getattr(replay_cache, '_league', {})
print(json.dumps(dict(league_entries=len(league), league_limit=replay_cache.LEAGUE, league_histories=len({slot[0] for slot in league}),
                      league_keys=sorted({str(slot[1])[:60] for slot in league}))))
