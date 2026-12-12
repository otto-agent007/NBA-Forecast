"""Replay of the 2026-12-10 margin-calibration incident against a checkout's fit_prospective_margin.

Copies production's saved attempt (window 0) into a temporary folder, then hands the fit the window's samples as the
collection sees them now: each game's CURRENT final bytes and known_at (four were revised after the attempt).
Prints what main answers and what the checkout under test answers. Reads only the attempt and the window's final files.

Usage: PYTHONPATH=<checkout> python3 margin_incident_replay.py PRODUCTION_DIR
"""
import sys, json, hashlib, pathlib, shutil, tempfile
from unittest.mock import patch
import nba_forecast.prospective_margin_calibration as pmc
root = pathlib.Path(sys.argv[1])
folder = next((root / 'margin-calibration-attempts').iterdir())
attempt = json.loads((folder / '0.json').read_text())
family = attempt['margin_family']
now_rows, changed = [], 0
for r in attempt['evidence_samples']:
    raw = (root / 'finals' / (r['game_id'] + '.json')).read_bytes()
    known = max(x['known_at'] for x in json.loads(raw))
    row = dict(r, actuals_sha256=hashlib.sha256(raw).hexdigest(), actual_known_at=known)
    changed += row != r
    now_rows.append(row)
with tempfile.TemporaryDirectory() as tmp:
    target = pathlib.Path(tmp) / 'margin-calibration-attempts' / folder.name
    target.mkdir(parents=True)
    shutil.copy(folder / '0.json', target / '0.json')
    collected = dict(samples=now_rows, counts=attempt['collection_counts'], exclusions=attempt['collection_exclusions'], errors=[])
    with patch.object(pmc, 'collect_margin_samples', return_value=collected):
        status = pmc.fit_prospective_margin(tmp, family, '2026-12-11T18:27:22.808052+00:00')
print('checkout:', pathlib.Path(pmc.__file__).parents[1].name)
print('window games whose sample differs now from the saved attempt:', changed, 'of', len(now_rows))
print('answer: status=%s reason=%s window_index=%s sample_count=%s equals_saved_attempt=%s' % (
    status['status'], status['reason'], status.get('window_index'), status['sample_count'], status == attempt))
