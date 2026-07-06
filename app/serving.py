"""Online serving: velocity features via ONE FT.AGGREGATE call + precomputed
feature groups in ONE pipeline + a transparent risk score. No read-modify-write."""
import time
import redis
from . import config

r = redis.from_url(config.REDIS_URL, decode_responses=True)
INDEX = "idx:pix"


def ensure_index():
    try:
        r.execute_command(
            "FT.CREATE", INDEX, "ON", "HASH", "PREFIX", "1", "pix:", "SCHEMA",
            "documento", "TAG", "SORTABLE", "conta_origem", "TAG", "conta_destino", "TAG",
            "chave_destino", "TAG", "valor", "NUMERIC", "SORTABLE", "ts", "NUMERIC", "SORTABLE",
        )
    except redis.ResponseError as e:
        if "already exists" not in str(e).lower():
            raise


def record_pix(tx):
    key = f"pix:{tx['id']}"
    p = r.pipeline()
    p.hset(key, mapping={
        "documento": tx["documento"], "conta_origem": tx["conta_origem"],
        "conta_destino": tx["conta_destino"], "chave_destino": tx["chave_destino"],
        "valor": tx["valor"], "ts": tx["ts"],
    })
    p.expire(key, config.PIX_TTL)
    p.execute()


def _first_row(res):
    # redis-py returns a RESP3 map: {'results': [{'extra_attributes': {field: value}}]}
    if isinstance(res, dict):
        results = res.get("results") or []
        if not results:
            return {}
        row = results[0]
        return dict(row.get("extra_attributes", row)) if isinstance(row, dict) else {}
    # RESP2 raw array fallback: [count, [k, v, ...], ...]
    if isinstance(res, (list, tuple)):
        if not res or (isinstance(res[0], int) and res[0] == 0):
            return {}
        row = res[1] if isinstance(res[0], int) else res[0]
        if isinstance(row, dict):
            return row
        return {row[i]: row[i + 1] for i in range(0, len(row), 2)}
    return {}


def velocity(documento):
    """15s / 1m / 5m velocity for one documento in a single FT.AGGREGATE call.

    The base query selects the 5-minute working set. Sub-windows (15s, 1m) are
    computed as SUM of a 0/1 flag, i.e. SQL's SUM(CASE WHEN ts>=cutoff THEN 1 ELSE 0 END).
    pix_5m is just COUNT(*) of the whole 5-minute set.
    """
    now = int(time.time())
    i5, i1, i15 = now - 300, now - 60, now - 15
    res = r.execute_command(
        "FT.AGGREGATE", INDEX, f"@documento:{{{documento}}} @ts:[{i5} +inf]",
        "APPLY", f"case(@ts>={i15},1,0)", "AS", "in_15s",
        "APPLY", f"case(@ts>={i1},1,0)", "AS", "in_1m",
        "APPLY", f"case(@ts>={i15},@valor,0)", "AS", "val_15s",
        "GROUPBY", "1", "@documento",
        "REDUCE", "SUM", "1", "@in_15s", "AS", "pix_15s",
        "REDUCE", "SUM", "1", "@in_1m", "AS", "pix_1m",
        "REDUCE", "COUNT", "0", "AS", "pix_5m",
        "REDUCE", "SUM", "1", "@val_15s", "AS", "valor_15s",
        "REDUCE", "MAX", "1", "@valor", "AS", "maior_pix",
        "REDUCE", "COUNT_DISTINCT", "1", "@chave_destino", "AS", "destinos_5m",
        "DIALECT", "2",
    )
    d = _first_row(res)
    keys = ["pix_15s", "pix_1m", "pix_5m", "valor_15s", "maior_pix", "destinos_5m"]
    return {k: float(d.get(k, 0) or 0) for k in keys}


def fetch_feature_groups(tx):
    """All precomputed feature groups for the entities in ONE pipeline round-trip."""
    names = ["cliente", "conta", "device", "benef"]
    keys = [f"fg:cliente:{tx['documento']}", f"fg:conta:{tx['conta_origem']}",
            f"fg:device:{tx.get('device', 'na')}", f"fg:benef:{tx['chave_destino']}"]
    p = r.pipeline()
    for k in keys:
        p.hgetall(k)
    return dict(zip(names, p.execute()))


def _brl(v):
    return "R$ " + f"{int(v):,}".replace(",", ".")


def score(vel, fgs):
    """Transparent gradient score in [0,1] with human-readable reasons."""
    laranja = (fgs.get("benef") or {}).get("flag_laranja") == "1"
    s = 0.06 * vel["pix_15s"] + 0.03 * vel["destinos_5m"] + vel["valor_15s"] / 400000.0 + (0.35 if laranja else 0)
    s = min(round(s, 2), 1.0)
    reasons = []
    if vel["pix_15s"] >= 10:
        reasons.append(f"velocidade anômala: {int(vel['pix_15s'])} PIX em 15s")
    elif vel["pix_15s"] >= 5:
        reasons.append(f"velocidade elevada: {int(vel['pix_15s'])} PIX em 15s")
    if vel["destinos_5m"] >= 8:
        reasons.append(f"{int(vel['destinos_5m'])} chaves destino novas (dispersão)")
    if vel["valor_15s"] >= 100000:
        reasons.append(f"volume atípico: {_brl(vel['valor_15s'])} em 15s")
    elif vel["valor_15s"] >= 8000:
        reasons.append("valor acima do padrão do cliente")
    if laranja:
        reasons.append("beneficiários marcados como laranja")
    if not reasons:
        reasons = ["velocidade e destinos dentro do normal"]
    return s, reasons


def band(s):
    return "NEGA" if s >= 0.8 else ("ATENÇÃO" if s >= 0.4 else "APROVA")


def evaluate(tx):
    """Compute features + score for an already-recorded transaction (no write)."""
    t0 = time.perf_counter()
    vel = velocity(tx["documento"])
    fgs = fetch_feature_groups(tx)
    s, reasons = score(vel, fgs)
    ms = (time.perf_counter() - t0) * 1000
    return {"features": vel, "score": s, "reasons": reasons, "band": band(s), "latency_ms": ms}


def serve(tx):
    record_pix(tx)
    return evaluate(tx)
