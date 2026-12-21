#!/usr/bin/env bash
# =============================================================================
# ADR-083 — verify the deny-by-default security posture of a REMOTE environment.
# =============================================================================
# Usage:  scripts/check-security-posture.sh <project-ref> [label]
# Needs:  SUPABASE_ACCESS_TOKEN in .env or the environment (supabase-token.sh).
#
# Why this exists as well as pgTAP 52.1-52.12.
#
# `supabase test db` runs against LOCAL only, in CI, and release.yml's gate job
# goes on for a manual workflow_dispatch whatever CI did:
#
#     if: ${{ github.event_name == 'workflow_dispatch' || ... }}
#            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ unconditional
#
# and release-gate.sh deploys every manual dispatch, so a hand-triggered
# release deploys without CI and therefore without pgTAP. That makes
# the standing guard optional in practice. This script closes that route by
# asserting the posture against the ACTUAL deployed database, from inside the
# deploy job, where nothing can be routed around it.
#
# It is also the honest check: pgTAP proves what LOCAL looks like after the
# migrations replay. This proves what CERT/PROD actually look like right now —
# which is the thing that was wrong for four months while LOCAL looked fine.
# =============================================================================

set -euo pipefail

REF="${1:?usage: check-security-posture.sh <project-ref> [label]}"
LABEL="${2:-$REF}"

# The token by the one rule: .env first, then the environment (supabase-token.sh).
source "$(dirname "${BASH_SOURCE[0]}")/supabase-token.sh"
export_supabase_access_token

if [ -z "${SUPABASE_ACCESS_TOKEN:-}" ]; then
  echo "FAIL: SUPABASE_ACCESS_TOKEN is not set" >&2
  exit 2
fi

# The anon-EXECUTEable allowlist. MUST stay in sync with assertion 52.7 in
# supabase/tests/52_security_posture.sql — that file is the source of truth and
# explains why each name is on it. Three of these are the ADR-079 / FR-122 public
# self-registration path (register.html is served to anonymous visitors); the
# rest are the public ranking and calendar read surface.
#
# ADDING A FUNCTION HERE IS TWO EDITS, ALWAYS. This list and 52.7 are separate
# copies that can disagree, and they did on 2026-09-12: 52.7 was updated for the
# identity block and the FTL export page, this was not, and pgTAP stayed green
# all the way through CI. The disagreement only surfaced at deploy time, where
# it failed CERT's posture check and blocked the PROD job — which is the gate
# working, but it is a slow place to learn. If you edit 52.7, edit this in the
# same change.
read -r -d '' ALLOWLIST <<'EOF' || true
'fn_age_category','fn_compare_carryover_engines','fn_copy_prior_scoring_config',
'fn_create_registration','fn_effective_gender','fn_event_position',
'fn_export_scoring_config','fn_fencer_scores_rolling',
'fn_fencer_scores_rolling_event_code_matching','fn_fencer_scores_rolling_event_fk_matching',
'fn_match_registration_fencer','fn_update_registration',
'fn_public_scoring_params','fn_ranking_full','fn_ranking_full_event_code_matching','fn_ranking_full_event_fk_matching',
'fn_ranking_kadra','fn_ranking_kadra_event_code_matching',
'fn_ranking_kadra_event_fk_matching','fn_ranking_ppw','fn_ranking_ppw_event_code_matching',
'fn_ranking_ppw_event_fk_matching','fn_season_summary','fn_vcat_violation_msg',
'fn_registration_identity_candidates','fn_confirm_registration_identity','fn_fold_name',
'fn_ftl_export_entries','fn_ftl_export_events','fn_ftl_roster',
'fn_today','fn_active_season_id','bool_active',
'fn_name_without_title','fn_registration_name_check',
'fn_registration_name_suggestions','fn_set_registration_name_source',
'fn_fencing_club_suggestions',
'fn_registration_entry_ranks','fn_event_revenue_report','fn_event_actual_revenue_report',
'fn_event_letter_key_ok',
'fn_telemetry_record','fn_telemetry_ping'
EOF
# The third-to-last line holds the FR-167 additions of 2026-11-21 (the title
# rule the lookups call, and the name check's two answers); the second-to-last
# the FR-173 additions of 2026-11-22 (the name list under SURNAME, and the record
# of how a name arrived); the last the FR-175 addition of 2026-11-22 (each
# start's ranking place for the entry list, only when the event's switch is on);
# 'fn_event_revenue_report' is the FR-176 addition of 2026-11-22 (the event
# revenue report, answered only to the holder of the event's live key), and
# 'fn_event_actual_revenue_report' the FR-197 addition of 2026-12-19 (its twin,
# counted from the participation list, with the same key check).
# 'fn_event_letter_key_ok' is the FR-205 addition of 2026-12-21 (the Parts page
# of the invitation letter asks if a letter key is live; one Boolean).
# All are justified at 52.7.
# The five names on the 'fn_registration_identity_candidates' and
# 'fn_ftl_export_entries' lines are the 2026-09-12 additions: the
# identity block (ADR-093) and the public FTL export page (ADR-080 amendment).
# Each is justified in full at 52.7. No comments inside the heredoc — it is
# flattened with `tr -d '\n'` below, so a `--` would comment out the rest.
ALLOWLIST=$(echo "$ALLOWLIST" | tr -d '\n')

SQL="SELECT json_build_object(
  'rls_off', (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity),
  'anon_write_tables', (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='public' AND c.relkind='r'
                 AND (has_table_privilege('anon',c.oid,'INSERT')
                   OR has_table_privilege('anon',c.oid,'UPDATE')
                   OR has_table_privilege('anon',c.oid,'DELETE')
                   OR has_table_privilege('anon',c.oid,'TRUNCATE'))),
  'anon_alias_view', (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='public' AND c.relname='vw_fencer_aliases'
                 AND has_table_privilege('anon',c.oid,'SELECT')),
  'anon_default_acl', (SELECT count(*) FROM pg_default_acl d
               JOIN pg_namespace n ON n.oid=d.defaclnamespace
               CROSS JOIN LATERAL aclexplode(d.defaclacl) a
               WHERE n.nspname='public' AND pg_get_userbyid(d.defaclrole)='postgres'
                 AND pg_get_userbyid(a.grantee) IN ('anon','authenticated')),
  'anon_extra_functions', (SELECT coalesce(string_agg(p.proname, ', ' ORDER BY p.proname), '')
               FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
               WHERE n.nspname='public' AND p.prokind='f'
                 AND p.prorettype <> 'trigger'::regtype
                 AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid=p.oid AND d.deptype='e')
                 AND has_function_privilege('anon',p.oid,'EXECUTE')
                 AND p.proname NOT IN ($ALLOWLIST))
) AS posture;"

# The SQL and the JSON body go through files, never through a command-line
# argument (Linux: 128 KB for one argument), as in each sender (SQLBODY.07).
SQL_FILE="$(mktemp "${TMPDIR:-/tmp}/spws-sql.XXXXXX")"
BODY_FILE="$(mktemp "${TMPDIR:-/tmp}/spws-body.XXXXXX")"
trap 'rm -f "$SQL_FILE" "$BODY_FILE"' EXIT
printf '%s' "$SQL" > "$SQL_FILE"
jq -n --rawfile q "$SQL_FILE" '{query: $q}' > "$BODY_FILE"

RESP=$(curl -s -X POST \
  -H "Authorization: Bearer $SUPABASE_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  --data-binary @"$BODY_FILE" \
  "https://api.supabase.com/v1/projects/$REF/database/query")

echo "=== ADR-083 security posture: $LABEL ==="

python3 - "$RESP" <<'PYEOF'
import json, sys

try:
    rows = json.loads(sys.argv[1])
except json.JSONDecodeError:
    print(f"FAIL: could not parse Management API response: {sys.argv[1][:300]}")
    sys.exit(2)

if isinstance(rows, dict) and rows.get("message"):
    print(f"FAIL: Management API error: {rows['message']}")
    sys.exit(2)
if not rows:
    print("FAIL: Management API returned no rows")
    sys.exit(2)

p = rows[0]["posture"]
if isinstance(p, str):
    p = json.loads(p)

failures = []

def check(key, label, ok_when_zero=True):
    v = p.get(key)
    good = (v == 0) if ok_when_zero else not v
    status = "PASS" if good else "FAIL"
    print(f"  {status}: {label} = {v!r}")
    if not good:
        failures.append(label)

check("rls_off",           "tables in public with RLS disabled")
check("anon_write_tables", "tables where anon holds INSERT/UPDATE/DELETE/TRUNCATE")
check("anon_alias_view",   "anon SELECT on vw_fencer_aliases")
check("anon_default_acl",  "default privileges granted to anon/authenticated by postgres")
check("anon_extra_functions",
      "anon-EXECUTEable functions outside the 52.7 allowlist", ok_when_zero=False)

print()
if failures:
    print(f"SECURITY POSTURE REGRESSION ({len(failures)}): " + "; ".join(failures))
    sys.exit(1)
print("Security posture OK — deny-by-default holds.")
PYEOF
