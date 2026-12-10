#!/usr/bin/env bash
# Bot-check probe, curl part. Read only: GET of one public PROD page and one
# github.io file. Each result is one line "PROBE {json}" in the job log.
set -u
PAGE="https://weteraniszermierki.pl/ranking/"
CHROME_UA='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
OUT="$(mktemp -d)"

ip=$(curl -s --max-time 10 https://api.ipify.org || echo unknown)
echo "PROBE {\"step\":\"address\",\"ip\":\"$ip\",\"runner\":\"${RUNNER_NAME:-}\"}"

get() {  # $1 step name, $2 user agent, $3 url
  local hdr="$OUT/h" body="$OUT/b"
  local r
  r=$(curl -s --compressed --max-time 30 -D "$hdr" -o "$body" -w '%{http_code} %{size_download}' -A "$2" -H 'Accept-Language: pl-PL,pl;q=0.9' "$3")
  local server title challenge=false
  server=$(grep -i '^server:' "$hdr" | tail -1 | cut -d' ' -f2- | tr -d '\r')
  title=$(grep -o -i '<title>[^<]*' "$body" | head -1 | sed 's/<title>//I' | tr -d '"\\')
  if grep -q -i -E 'One moment, please|being verified' "$body"; then challenge=true; fi
  echo "PROBE {\"step\":\"$1\",\"status\":\"${r%% *}\",\"bytes\":\"${r##* }\",\"server\":\"$server\",\"title\":\"$title\",\"challenge\":$challenge}"
}

get curl-chrome-1 "$CHROME_UA" "$PAGE"; sleep 20
get curl-chrome-2 "$CHROME_UA" "$PAGE"; sleep 20
get curl-chrome-3 "$CHROME_UA" "$PAGE"; sleep 5
get curl-python-requests "python-requests/2.32.3" "$PAGE"; sleep 5
get curl-github-io "$CHROME_UA" "https://fencer4life.github.io/spws-automated-ranklist/version.json"
