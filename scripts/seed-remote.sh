#!/usr/bin/env bash
# seed-remote.sh — Truncate and re-seed a remote Supabase database.
#
# Usage:  SUPABASE_REF=... ./scripts/seed-remote.sh
#         (SUPABASE_ACCESS_TOKEN from .env, else the environment; supabase-token.sh)
#
# Steps:
#   1. TRUNCATE all data tables in FK-safe order
#   2. Push seed_prod_latest.sql (monolithic dump, ADR-036)
#
# Safety:
#   - Refuses to run against PROD ref (ywgymtgcyturldazcpmw) without --force
#   - SQL sent via Supabase Management API POST
#   - Stops on first error

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# The token by the one rule: .env first, then the environment (supabase-token.sh).
source "$SCRIPT_DIR/supabase-token.sh"
export_supabase_access_token

PROD_REF="ywgymtgcyturldazcpmw"
SEED_FILE="$PROJECT_ROOT/supabase/seed_prod_latest.sql"

if [ -z "${SUPABASE_ACCESS_TOKEN:-}" ]; then
  echo "ERROR: SUPABASE_ACCESS_TOKEN env var required" >&2
  exit 1
fi
if [ -z "${SUPABASE_REF:-}" ]; then
  echo "ERROR: SUPABASE_REF env var required" >&2
  exit 1
fi
if [ ! -f "$SEED_FILE" ]; then
  echo "ERROR: Seed file not found: $SEED_FILE" >&2
  echo "  Run ./scripts/export-prod.sh first" >&2
  exit 1
fi

# Safety: block PROD unless --force
if [ "$SUPABASE_REF" = "$PROD_REF" ] && [ "${1:-}" != "--force" ]; then
  echo "ERROR: Refusing to seed PROD without --force flag" >&2
  exit 1
fi

API_URL="https://api.supabase.com/v1/projects/${SUPABASE_REF}/database/query"

# The SQL and the JSON body go through files, never through a command-line
# argument: Linux limits one argument to 128 KB, and the seed file has MBs
# (SQLBODY.06). printf is a builtin: no limit.
SQL_FILE="$(mktemp "${TMPDIR:-/tmp}/spws-sql.XXXXXX")"
BODY_FILE="$(mktemp "${TMPDIR:-/tmp}/spws-body.XXXXXX")"
trap 'rm -f "$SQL_FILE" "$BODY_FILE"' EXIT

# ── Helper: send the SQL of a file via Management API ───────────────────────
run_sql_file() {
  local label="$1"
  local file="$2"

  jq -n --rawfile q "$file" '{query: $q}' > "$BODY_FILE"
  RESPONSE=$(curl -s -w "\n%{http_code}" \
    -X POST "$API_URL" \
    -H "Authorization: Bearer ${SUPABASE_ACCESS_TOKEN}" \
    -H "Content-Type: application/json" \
    --data-binary @"$BODY_FILE")

  HTTP_CODE=$(echo "$RESPONSE" | tail -1)
  BODY=$(echo "$RESPONSE" | sed '$d')

  if [ "$HTTP_CODE" != "200" ] && [ "$HTTP_CODE" != "201" ]; then
    echo "ERROR: $label failed (HTTP $HTTP_CODE):" >&2
    echo "$BODY" >&2
    exit 1
  fi
}

# ── Step 1: Truncate all data tables (FK-safe order) ────────────────────────
echo "=== Step 1: Truncating all data tables ==="
TRUNCATE_SQL="
TRUNCATE TABLE
  tbl_audit_log,
  tbl_match_candidate,
  tbl_result,
  tbl_scoring_config,
  tbl_tournament,
  tbl_event,
  tbl_fencer,
  tbl_organizer,
  tbl_season
RESTART IDENTITY CASCADE;
"
printf '%s' "$TRUNCATE_SQL" > "$SQL_FILE"
run_sql_file "TRUNCATE" "$SQL_FILE"
echo "  Truncated all tables."
sleep 1

# ── Step 2: Push monolithic seed file (ADR-036) ───────────────────────────
echo "=== Step 2: Seeding from $(basename "$SEED_FILE") ==="
run_sql_file "seed_prod" "$SEED_FILE"
echo "  Seed applied."
sleep 1

# ── Step 3: Quick verification ──────────────────────────────────────────────
echo "=== Verifying seed data ==="
VERIFY_SQL="
SELECT json_build_object(
  'seasons', (SELECT count(*) FROM tbl_season),
  'organizers', (SELECT count(*) FROM tbl_organizer),
  'fencers', (SELECT count(*) FROM tbl_fencer),
  'events', (SELECT count(*) FROM tbl_event),
  'tournaments', (SELECT count(*) FROM tbl_tournament),
  'results', (SELECT count(*) FROM tbl_result)
);
"

printf '%s' "$VERIFY_SQL" > "$SQL_FILE"
jq -n --rawfile q "$SQL_FILE" '{query: $q}' > "$BODY_FILE"
RESPONSE=$(curl -s -w "\n%{http_code}" \
  -X POST "$API_URL" \
  -H "Authorization: Bearer ${SUPABASE_ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  --data-binary @"$BODY_FILE")

HTTP_CODE=$(echo "$RESPONSE" | tail -1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [ "$HTTP_CODE" = "200" ] || [ "$HTTP_CODE" = "201" ]; then
  echo "$BODY" | jq '.[0].json_build_object // .[0]' 2>/dev/null || echo "$BODY"
else
  echo "WARNING: Verification query failed (HTTP $HTTP_CODE)" >&2
fi

echo ""
echo "Done."
