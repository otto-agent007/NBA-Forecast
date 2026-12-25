#!/bin/bash
# Main vs a branch on one tick's forecast jobs, on one copy of a production data folder.
# Usage: forecast_job_check.sh <data-dir-copy> <main-checkout> <branch-checkout> <snapshots-dir> [results-dir]
#   <snapshots-dir> holds the snapshot.json files of one tick's runs (runs/<run_id>/snapshot.json, saved minutes apart).
#   The copy needs the folders a forecast reads (raw, finals, shots, schedule, injuries, model-artifacts and the
#   evidence, reference and historical folders, roster.json, model-upgrade-active.json), not the ledger.
# Makes two hard-linked views of the copy (every writer in the package replaces files by rename, so the views never
# change each other's files) and runs forecast_job_identity.py on each: main cold and warm, the branch cold and warm.
# "Cold" is a new code digest's empty replay store, which every deploy starts with. The comparison prints each job's
# digests against main's first run and the step timings, and exits 1 when anything differs.
# Never point it at production: the views are hard links, and reading a whole copy off the production disk evicts the
# ledger's cache. Results go to [results-dir]/results-<timestamp>/ (default: the current directory).
set -euo pipefail
COPY=$(realpath "$1"); MAIN=$(realpath "$2"); BRANCH=$(realpath "$3"); SNAPSHOTS=$(realpath "$4")
case "$COPY" in */data/operations/production*) echo "point this at a copy, not production" >&2; exit 2;; esac
HERE=$(dirname "$(realpath "$0")"); OUT=${5:-$PWD}/results-$(date +%Y%m%d-%H%M); mkdir -p "$OUT"
export PYTHONDONTWRITEBYTECODE=1
cp -al "$COPY" "$OUT/main-view"; cp -al "$COPY" "$OUT/branch-view"
run() { nice -n 19 env PYTHONPATH="$1" python3 "$HERE/forecast_job_identity.py" "$OUT/$2-view" "$OUT/$2-scratch" "$SNAPSHOTS"/*.json "${@:4}" > "$OUT/$3.jsonl"; }
run "$MAIN" main main-cold --clear-replay-cache
run "$MAIN" main main-warm
run "$BRANCH" branch branch-cold --clear-replay-cache
run "$BRANCH" branch branch-warm
python3 "$HERE/forecast_job_identity.py" compare "$OUT"/main-cold.jsonl "$OUT"/main-warm.jsonl "$OUT"/branch-cold.jsonl "$OUT"/branch-warm.jsonl | tee "$OUT/comparison.txt"
exit "${PIPESTATUS[0]}"
