# Redis Online Feature Store — real-time PIX fraud

A small, self-contained demo of **Redis 8 as an online feature store** for real-time
fraud scoring. Velocity features (how many PIX a payer sent in the last 15s / 1m / 5m)
are computed **on read**, in a **single `FT.AGGREGATE` call** — no read-modify-write,
no DynamoDB WCU/RCU. Every incoming PIX is scored live and shown next to the evidence
that drove the decision.

![Fraud blocked](docs/screenshots/ui_fraude_nega.png)

## Quick start (laptop, fully local)

Only Docker is required. No Redis Cloud, no API keys, no cloud anything.

```bash
git clone https://github.com/gacerioni/redis-fraud-feature-store.git
cd redis-fraud-feature-store
docker compose up -d --build
open http://localhost:8850        # macOS  ·  Linux: xdg-open http://localhost:8850
```

This starts two containers (Redis 8 and the app) and seeds synthetic data on startup.
Open the URL and watch three payers get scored in real time.

| Service | URL / port | What it is |
|---|---|---|
| App (dashboard + API) | http://localhost:8850 | FastAPI + WebSocket UI |
| Redis 8 | localhost:56379 | data + query engine (internal 6379) |

Stop with `docker compose down` (add `-v` to also drop the data volume).

## What you see

Three named payers cycle through, each scored from real Redis data:

| Payer | Behavior | Decision |
|---|---|---|
| Gabriel Cerioni | 2 PIX / 15s, normal ticket | APROVA |
| Bruno Nunes | 6 PIX / 15s, higher ticket | ATENCAO |
| Conta invadida | 12 PIX / 15s, R$240k, 12 new keys | NEGA |

The right panel shows the exact features Redis computed and the reasons for the decision.

## How it works

Raw PIX events are stored as indexed hashes with a short TTL (only the recent window
matters, which keeps memory small). At scoring time, one `FT.AGGREGATE` computes all
three time windows in a single pass over the last 5 minutes:

```
FT.AGGREGATE idx:pix "@documento:{DOC} @ts:[{now-300} +inf]"
  APPLY "case(@ts>={now-15},1,0)"  AS in_15s
  APPLY "case(@ts>={now-60},1,0)"  AS in_1m
  GROUPBY 1 @documento
    REDUCE SUM 1 @in_15s AS pix_15s        # SQL: SUM(CASE WHEN ts>=now-15 THEN 1 ELSE 0 END)
    REDUCE SUM 1 @in_1m  AS pix_1m
    REDUCE COUNT 0       AS pix_5m         # SQL: COUNT(*) over the 5-minute set
    REDUCE COUNT_DISTINCT 1 @chave_destino AS destinos_5m
  DIALECT 2
```

The 15s / 1m sub-windows are conditional sums (`SUM(CASE WHEN ...)`); the 5m window is
the whole filtered set, so it is a plain `COUNT(*)`. Profile feature groups are fetched
in a single pipeline. Result: sub-millisecond serving, billed by dataset size, never by
read/write capacity units.

## Reproduce the results

No Python needed on the host; these talk to the running Redis over TCP:

```bash
python3 scripts/verify_serving.py     # velocity + score, normal vs fraud
python3 scripts/explain_windows.py    # why SUM(flag) for 15s/1m and COUNT for 5m
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `REDIS_HOST_PORT` | `56379` | host port for Redis (internal stays 6379) |
| `APP_HOST_PORT` | `8850` | host port for the app |
| `NEGA_THRESHOLD` | `0.8` | risk score at which a transaction is blocked |
| `SEED_CLIENTES` | `300` | synthetic entities seeded on startup |

## Build and publish (multi-arch)

```bash
docker login -u gacerioni
docker buildx create --name multiarch --use          # one time

docker buildx build --platform linux/amd64,linux/arm64 \
  -t gacerioni/redis-fraud-feature-store:0.1.0 \
  -t gacerioni/redis-fraud-feature-store:latest \
  --push .
```

Run the published image without building locally:

```bash
docker compose pull && docker compose up -d
```

## Scope

- **In scope:** online feature serving, query-time aggregation (`FT.AGGREGATE`), velocity
  features, single-call fan-out.
- **Out of scope:** vector / semantic search. Fraud feature serving here is key lookups
  plus aggregation, not similarity search.

## Stack

Redis 8 (Query Engine) · Python 3.12 · FastAPI + WebSocket · Docker Compose · buildx.
