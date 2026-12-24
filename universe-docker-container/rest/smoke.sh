#!/usr/bin/env bash
# Полный CRUD-прогон против запущенного REST API.
#   ./smoke.sh [base-url]
set -euo pipefail
B="${1:-http://127.0.0.1:8099}"
j() { python3 -m json.tool 2>/dev/null || cat; }

echo "== health";            curl -s "$B/health" | j | head -5
echo "== POST";              LOC=$(curl -s -D- -o /tmp/smoke_body -X POST "$B/customers" \
                                -H 'Content-Type: application/json' \
                                -d '{"name":"Smoke Test","age":33,"city":"Oslo"}' \
                              | awk 'tolower($1)=="location:"{print $2}' | tr -d '\r')
                             cat /tmp/smoke_body | j; ID="${LOC##*/}"; echo "created id=$ID"
echo "== GET one";           curl -s "$B/customers/$ID" | j
echo "== PATCH";             curl -s -X PATCH "$B/customers/$ID" -H 'Content-Type: application/json' \
                                -d '{"age":34}' | j
echo "== PUT";               curl -s -X PUT "$B/customers/$ID" -H 'Content-Type: application/json' \
                                -d '{"name":"Smoke Test 2","age":35,"city":"Bergen"}' | j
echo "== LIST";              curl -s "$B/customers?limit=2&offset=0" | j | head -12
echo -n "== DELETE status: "; curl -s -o /dev/null -w '%{http_code}\n' -X DELETE "$B/customers/$ID"
echo -n "== GET after delete: "; curl -s -o /dev/null -w '%{http_code}\n' "$B/customers/$ID"
echo -n "== validation 422: "; curl -s -o /dev/null -w '%{http_code}\n' -X POST "$B/customers" \
                                -H 'Content-Type: application/json' -d '{"name":"X","age":999}'
