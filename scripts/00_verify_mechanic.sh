#!/usr/bin/env bash
# Proof of mechanic (no Python yet): velocity feature computed ON THE FLY with
# a single FT.AGGREGATE call, no read-modify-write, no WCU/RCU.
# Scenario: one normal client (2 small PIX) vs one fraudster (12x R$20k in ~10s).
set -euo pipefail
cd "$(dirname "$0")/.."

R() { docker compose exec -T redis redis-cli "$@"; }

echo "==> reset"
R FLUSHALL >/dev/null
R FT.DROPINDEX idx:pix >/dev/null 2>&1 || true

echo "==> create index over raw PIX events"
R FT.CREATE idx:pix ON HASH PREFIX 1 pix: SCHEMA \
  documento TAG SORTABLE \
  conta_origem TAG \
  conta_destino TAG \
  chave_destino TAG \
  valor NUMERIC SORTABLE \
  ts NUMERIC SORTABLE

NOW=$(date +%s)

echo "==> seed: normal client (documento 111) -> 2 small PIX"
R HSET pix:1 documento 111 conta_origem c111 conta_destino cX chave_destino kX valor 45   ts "$NOW" >/dev/null
R HSET pix:2 documento 111 conta_origem c111 conta_destino cY chave_destino kY valor 120  ts "$NOW" >/dev/null

echo "==> seed: fraudster (documento 999) -> 12x R\$20.000 to 12 new keys in the window"
for i in $(seq 1 12); do
  R HSET "pix:9$i" documento 999 conta_origem c999 conta_destino "d$i" chave_destino "k$i" valor 20000 ts "$NOW" >/dev/null
done

INI=$((NOW - 15))
echo
echo "==> FT.AGGREGATE: velocity per documento in the last 15s + fraud flag (ONE call)"
echo "    (pix_15s = count, valor_15s = sum, destinos_15s = distinct dest keys)"
echo
R FT.AGGREGATE idx:pix "@ts:[$INI +inf]" \
  GROUPBY 1 @documento \
    REDUCE COUNT 0 AS pix_15s \
    REDUCE SUM 1 @valor AS valor_15s \
    REDUCE AVG 1 @valor AS ticket_medio \
    REDUCE MAX 1 @valor AS maior_pix \
    REDUCE COUNT_DISTINCT 1 @chave_destino AS destinos_15s \
  APPLY "case(@pix_15s>=10 && @valor_15s>=100000,1,0)" AS suspeito \
  SORTBY 2 @pix_15s DESC \
  DIALECT 2
