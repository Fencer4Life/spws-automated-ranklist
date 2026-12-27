#!/usr/bin/env bash
# commit-check-records.sh — put the check records of the EVF parity check on main.
#
# Usage:  scripts/commit-check-records.sh MESSAGE
#
# evf-parity-sweep.yml runs it before the send step, so a Telegram message never tells
# the admin about a record that is not on main (FR-207). It commits every change below
# doc/staging/evf-parity, a deleted season folder included, and nothing else. With no
# change it ends green. A rejected push (another workflow pushed to main meanwhile)
# fetches main, puts the commit on top and tries again; no other workflow writes these
# files. The commit carries [skip ci], and the Release gate reads doc/ as documentation
# (ADR-094). Tests: python/tests/test_evf_parity_workflow.py (EVFCHK.46).
#
# Env: COMMIT_CHECK_RECORDS_ATTEMPTS (default 5), COMMIT_CHECK_RECORDS_PAUSE (most
# seconds between attempts, default 5).
set -euo pipefail

message="${1:?usage: commit-check-records.sh MESSAGE}"
attempts="${COMMIT_CHECK_RECORDS_ATTEMPTS:-5}"
pause="${COMMIT_CHECK_RECORDS_PAUSE:-5}"

git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"
git add -A -- doc/staging/evf-parity
if git diff --cached --quiet; then
  echo "No check record changed"
  exit 0
fi
git commit -q -m "$message [skip ci]"

for attempt in $(seq 1 "$attempts"); do
  if git push -q origin HEAD:main; then
    echo "Pushed on attempt $attempt"
    exit 0
  fi
  if [ "$attempt" -lt "$attempts" ]; then
    echo "Push rejected (main moved) -- fetching main and trying again ($attempt/$attempts)"
    sleep $((RANDOM % (pause + 1)))
    git fetch -q origin main
    git rebase -q FETCH_HEAD
  fi
done

echo "::error::Failed to push the check records after $attempts attempts" >&2
exit 1
