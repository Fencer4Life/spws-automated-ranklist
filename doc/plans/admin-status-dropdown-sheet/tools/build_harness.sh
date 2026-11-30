#!/bin/bash
# Build the status-dropdown harness from one checkout (I140, Q6 B).
# usage: build_harness.sh <checkout root> <output dir>
# The harness is copied into <checkout>/frontend/.sheet-harness, built with the
# checkout's own components and node_modules, and the copy removed again. The
# Vite settings are those of the revenue sheet (frontend/vite.config.ts's
# Svelte options).
set -euo pipefail
SRC_ROOT=$1
OUT=$2
HERE=$(cd "$(dirname "$0")" && pwd)
H="$SRC_ROOT/frontend/.sheet-harness"
rm -rf "$H"
mkdir -p "$H"
cp "$HERE/harness/index.html" "$HERE/harness/main.ts" "$H/"
cp "$HERE/../../event-revenue-forecast-sheet/tools/harness.vite.config.mjs" "$SRC_ROOT/frontend/.sheet-harness.vite.config.mjs"
cd "$SRC_ROOT/frontend"
npx vite build --config .sheet-harness.vite.config.mjs --outDir "$OUT" --emptyOutDir 2>&1 | tail -1
rm -rf "$H" "$SRC_ROOT/frontend/.sheet-harness.vite.config.mjs"
cp "$SRC_ROOT"/frontend/public/*-logo.* "$OUT/"
