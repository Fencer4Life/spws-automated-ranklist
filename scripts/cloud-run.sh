#!/usr/bin/env bash
# =============================================================================
# cloud-run.sh — run one command against CERT or PROD with the API URL and the
# service-role key of that project (plan budapest-listings-from-screenshots
# rev 3, Q8 A; ADR-122).
#
# Usage:
#   scripts/cloud-run.sh <cert|prod> -- <command> [arguments...]
#
# The pipeline opens its database client with SUPABASE_URL and SUPABASE_KEY
# (python/pipeline/db_connector.py). On the computer that holds the local files
# of a listing they name LOCAL, and no service-role key of CERT or PROD is kept
# there. This script asks the Management API for the keys of the project, with
# the access token of the shared reader (supabase-token.sh: .env wins), and
# gives the URL and the service-role key to the one command, in its
# environment only.
#
# The key is never printed, never written to a file and never put on a command
# line. The token goes to curl on its standard input (-H @-), so it is not on
# the command line of curl either. The project refs come from the environment,
# else from the .env file that the token reader reads (SUPABASE_CERT_REF,
# SUPABASE_PROD_REF), as in cloud-sql.sh.
#
# Bash 3.2 and its builtins, plus curl and python3: python/tests/
# test_cloud_run_script.py runs it with a PATH that holds stubs only
# (CLOUDRUN.01–05).
# =============================================================================
set -euo pipefail

usage() {
  echo "Usage: scripts/cloud-run.sh <cert|prod> -- <command> [arguments...]" >&2
}

ENV_NAME="${1:-}"
case "$ENV_NAME" in
  cert) LABEL="CERT"; REF_NAME="SUPABASE_CERT_REF" ;;
  prod) LABEL="PROD"; REF_NAME="SUPABASE_PROD_REF" ;;
  *)
    echo "ERROR: first argument must be 'cert' or 'prod'" >&2
    usage
    exit 1
    ;;
esac
shift
if [ "${1:-}" != "--" ] || [ "$#" -lt 2 ]; then
  echo "ERROR: give the command after --" >&2
  usage
  exit 1
fi
shift

case "${BASH_SOURCE[0]}" in
  */*) SCRIPT_DIR="${BASH_SOURCE[0]%/*}" ;;
  *) SCRIPT_DIR="." ;;
esac
REPO_ROOT="$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="${SUPABASE_TOKEN_ENV_FILE:-$REPO_ROOT/.env}"

# The first NAME= line's value in the .env file, without quotes or carriage
# returns, or nothing. Builtins only; the value is used, never printed.
env_lookup() {
  local line value=""
  [ -f "$ENV_FILE" ] && [ -r "$ENV_FILE" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" == "$1="* ]]; then
      value="${line#"$1"=}"
      value="${value//\"/}"
      value="${value//\'/}"
      value="${value//$'\r'/}"
      break
    fi
  done < "$ENV_FILE"
  printf '%s' "$value"
}

# shellcheck source=scripts/supabase-token.sh
source "$REPO_ROOT/scripts/supabase-token.sh"
TOKEN="$(supabase_access_token)"
if [ -z "$TOKEN" ]; then
  echo "ERROR: SUPABASE_ACCESS_TOKEN not found in .env or environment" >&2
  exit 1
fi

REF="${!REF_NAME:-}"
if [ -z "$REF" ]; then
  REF="$(env_lookup "$REF_NAME")"
fi
if [ -z "$REF" ]; then
  echo "ERROR: project ref for '$ENV_NAME' not found in environment or .env (expected $REF_NAME)" >&2
  exit 1
fi

echo "cloud-run: $LABEL (project ${REF:0:6}***)" >&2

# printf is a builtin: the token reaches curl through a pipe, not an argument.
if ! RESPONSE="$(printf 'Authorization: Bearer %s\n' "$TOKEN" \
  | curl -sS -w '\n%{http_code}' -H @- \
    "https://api.supabase.com/v1/projects/${REF}/api-keys?reveal=true")"; then
  echo "ERROR: no answer from the Management API for the keys of $LABEL" >&2
  exit 1
fi
unset TOKEN
HTTP_CODE="${RESPONSE##*$'\n'}"
BODY="${RESPONSE%$'\n'*}"
unset RESPONSE
if [ "$HTTP_CODE" != "200" ]; then
  # The body is not printed: an answer can hold a key.
  echo "ERROR: the Management API refused the keys of $LABEL (HTTP $HTTP_CODE)" >&2
  exit 1
fi

# The service-role key of the answer, never the anon key.
if ! KEY="$(printf '%s' "$BODY" | python3 -I -c '
import json, sys
try:
    keys = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
for k in keys if isinstance(keys, list) else []:
    if isinstance(k, dict) and k.get("name") == "service_role" and k.get("api_key"):
        sys.stdout.write(str(k["api_key"]))
        sys.exit(0)
sys.exit(1)
')"; then
  unset BODY
  echo "ERROR: the answer of the Management API holds no service-role key for $LABEL" >&2
  exit 1
fi
unset BODY

export SUPABASE_URL="https://${REF}.supabase.co"
export SUPABASE_KEY="$KEY"
unset KEY
exec "$@"
