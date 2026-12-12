#!/usr/bin/env bash
# End-to-end smoke test of sign-in, family creation and logout against a running API that
# uses the development OTP adapter. Reads the code from the API's log output, so it only
# works where codes are logged (local/CI); production refuses that adapter.
#   scripts/smoke-auth.sh <base-url> <command that prints the API log>
# e.g. scripts/smoke-auth.sh http://127.0.0.1:8000 "docker logs api"
set -euo pipefail
base="${1:?base URL}/api/v1"
log_cmd="${2:?command printing the API log}"
identifier="smoke-$(date +%s)-$RANDOM@example.com"
field() { python3 -c "import sys, json; print(json.load(sys.stdin)[sys.argv[1]])" "$1"; }
expect() { [[ "$2" == "$3" ]] || { echo "FAIL: $1: expected $3, got $2" >&2; exit 1; }; echo "ok: $1"; }

challenge="$(curl -fsS -X POST "$base/auth/otp/request" -H 'content-type: application/json' \
  -d "{\"identifier\":\"$identifier\"}")"
code=""
for _ in $(seq 1 20); do
  code="$($log_cmd 2>&1 | grep -o 'DEVELOPMENT OTP[^0-9]*code [0-9]*' | tail -1 | grep -o '[0-9]*$' || true)"
  [[ -n "$code" ]] && break
  sleep 0.5
done
[[ -n "$code" ]] || { echo "FAIL: no development OTP in the log" >&2; exit 1; }

challenge_id="$(echo "$challenge" | field challenge_id)"
signin="$(curl -fsS -X POST "$base/auth/otp/verify" -H 'content-type: application/json' \
  -d "{\"challenge_id\":\"$challenge_id\",\"code\":\"$code\",\"device\":{\"device_name\":\"smoke\"}}")"
token="$(echo "$signin" | field access_token)"
auth=(-H "authorization: Bearer $token")
expect "new user" "$(echo "$signin" | field is_new_user)" "True"

status="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$base/families" "${auth[@]}" \
  -H 'content-type: application/json' -d '{"name":"Smoke family"}')"
expect "create family" "$status" "201"
expect "anonymous family list" "$(curl -s -o /dev/null -w '%{http_code}' "$base/families")" "401"
expect "logout" "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$base/auth/logout" "${auth[@]}")" "204"
expect "token after logout" "$(curl -s -o /dev/null -w '%{http_code}' "$base/users/me" "${auth[@]}")" "401"
