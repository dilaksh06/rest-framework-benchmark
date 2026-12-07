#!/usr/bin/env bash
# Contract check: calls every endpoint (valid and invalid requests) on a FRESHLY
# SEEDED database and writes status + body of each response to
#   results/contract_<framework>.txt
# Values that legitimately differ are masked: the JWT and the created_at of new users.
# The files of the three frameworks must be byte-for-byte identical (diff).
#
# Usage:  scripts/contract_check.sh express|nestjs|fastapi
# Needs:  the API running as container "benchmark-api", db as "benchmark-db"; curl, jq
set -u
FW=${1:?usage: contract_check.sh express|nestjs|fastapi}
cd "$(dirname "$0")/.."
if [ -z "${BASE:-}" ]; then
  IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' benchmark-api) || exit 1
  BASE=http://$IP:8080
fi
PSQL=${PSQL:-docker exec -i benchmark-db psql -U bench -d bench -XtAq}
OUT=results/contract_$FW.txt
mkdir -p results; : > "$OUT"
N=0

mask() { jq -c 'if type=="object" then
          (if has("access_token") then .access_token="<JWT>" else . end)
          | (if (has("id") and has("created_at") and (.id|type)=="number" and .id>10000) then .created_at="<NOW>" else . end)
        else . end' 2>/dev/null || cat; }

# call METHOD PATH [BODY] [AUTH-HEADER]
call() {
  local m=$1 p=$2 b=${3-} a=${4-}
  local args=(-s -o /tmp/cc_body -w '%{http_code}' -X "$m")
  [ -n "$b" ] && args+=(-H 'Content-Type: application/json' --data-binary "$b")
  [ -n "$a" ] && args+=(-H "Authorization: $a")
  local code; code=$(curl "${args[@]}" "$BASE$p")
  N=$((N+1))
  # raw body (exact bytes) unless a value had to be masked
  local shown; shown=$(mask < /tmp/cc_body)
  [ "$shown" = "$(jq -c . < /tmp/cc_body 2>/dev/null)" ] && shown=$(cat /tmp/cc_body)
  printf '%02d %-6s %-28s %s %s\n' "$N" "$m" "$p" "$code" "$shown" >> "$OUT"
  LAST=$(cat /tmp/cc_body)
}

# --- health
call GET  /health
call GET  /nope
# --- one user
call GET  /users/1
call GET  /users/10000
call GET  /users/10001
call GET  /users/0
call GET  /users/abc
call GET  /users/1.5
call GET  /users/-1
call GET  /users/2147483648
# --- list
call GET  /users
call GET  '/users?page=2'
call GET  '/users?page=200'
call GET  '/users?page=201'
call GET  '/users?page=0'
call GET  '/users?page=x'
# --- create
call POST /users '{"name":"Test","email":"test@example.com","age":30}'
call POST /users '{"name":"Test","email":"test@example.com","age":30}'
call POST /users '{"name":"  Ann  ","email":"ann@example.com","age":0,"extra":true}'
call POST /users '{"email":"x1@example.com","age":30}'
call POST /users '{"name":"   ","email":"x2@example.com","age":30}'
call POST /users "{\"name\":\"$(printf 'a%.0s' {1..101})\",\"email\":\"x3@example.com\",\"age\":30}"
call POST /users '{"name":123,"email":"x4@example.com","age":30}'
call POST /users '{"name":"T","email":"not-an-email","age":30}'
call POST /users '{"name":"T","email":"x5@example.com","age":"30"}'
call POST /users '{"name":"T","email":"x6@example.com","age":30.5}'
call POST /users '{"name":"T","email":"x7@example.com","age":151}'
call POST /users '{"name":"T","email":"x8@example.com","age":-1}'
call POST /users '{"name":"T","email":"x9@example.com"'
call POST /users ''
# --- login
call POST /login '{"email":"user1@example.com","password":"Password123!"}'
TOKEN=$(echo "$LAST" | jq -r .access_token)
call POST /login '{"email":"user1@example.com","password":"wrong"}'
call POST /login '{"email":"nobody@example.com","password":"Password123!"}'
call POST /login '{"email":"user1@example.com"}'
call POST /login '{"email":"user1@example.com","password":""}'
call POST /login '{"email":"bad","password":"Password123!"}'
# --- me
call GET  /me '' "Bearer $TOKEN"
call GET  /me
call GET  /me '' "Bearer abc.def.ghi"
call GET  /me '' "Bearer"
call GET  /me '' "Token $TOKEN"
# token of a user that is deleted afterwards -> 404
call POST /login '{"email":"ann@example.com","password":"Password123!"}'
T2=$(echo "$LAST" | jq -r .access_token)
echo "DELETE FROM users WHERE email = 'ann@example.com';" | $PSQL
call GET  /me '' "Bearer $T2"

# --- JWT structure (same for all frameworks)
b64() { local s=$1; s=${s//-/+}; s=${s//_//}; while [ $(( ${#s} % 4 )) -ne 0 ]; do s="$s="; done; echo "$s" | base64 -d 2>/dev/null; }
H=$(b64 "$(cut -d. -f1 <<<"$TOKEN")"); P=$(b64 "$(cut -d. -f2 <<<"$TOKEN")")
echo "JWT header alg=$(jq -r .alg <<<"$H") typ=$(jq -r .typ <<<"$H")  payload keys=$(jq -c 'keys' <<<"$P") sub=$(jq -r .sub <<<"$P") sub_type=$(jq -r '.sub|type' <<<"$P") exp-iat=$(jq '.exp-.iat' <<<"$P")" >> "$OUT"

echo "$N requests -> $OUT"
