#!/usr/bin/env python3
# Proves the EXACT serving query the app uses: velocity over 3 windows (15s/1m/5m)
# in ONE FT.AGGREGATE call, plus precomputed feature-group fetch in ONE pipeline,
# plus a transparent risk score. Normal client vs fraudster. Stdlib only, over TCP.
import socket, time, sys

HOST, PORT = "127.0.0.1", 56379

def encode(args):
    out = b"*%d\r\n" % len(args)
    for a in args:
        b = str(a).encode(); out += b"$%d\r\n" % len(b) + b + b"\r\n"
    return out

class Conn:
    def __init__(s): s.s = socket.create_connection((HOST, PORT), timeout=5); s.buf = b""
    def _line(s):
        while b"\r\n" not in s.buf: s.buf += s.s.recv(65536)
        l, s.buf = s.buf.split(b"\r\n", 1); return l
    def _read(s, n):
        while len(s.buf) < n + 2: s.buf += s.s.recv(65536)
        d = s.buf[:n]; s.buf = s.buf[n + 2:]; return d
    def reply(s):
        l = s._line(); t, rest = l[:1], l[1:]
        if t == b'+': return rest.decode()
        if t == b'-': return Exception(rest.decode())
        if t == b':': return int(rest)
        if t == b'$':
            n = int(rest); return None if n < 0 else s._read(n).decode()
        if t == b'*':
            n = int(rest); return None if n < 0 else [s.reply() for _ in range(n)]
        raise ValueError(l)
    def cmd(s, *a): s.s.sendall(encode(a)); return s.reply()

c = Conn()
c.cmd("FLUSHALL")
c.cmd("FT.DROPINDEX", "idx:pix")
c.cmd("FT.CREATE", "idx:pix", "ON", "HASH", "PREFIX", "1", "pix:", "SCHEMA",
      "documento", "TAG", "SORTABLE", "conta_origem", "TAG", "conta_destino", "TAG",
      "chave_destino", "TAG", "valor", "NUMERIC", "SORTABLE", "ts", "NUMERIC", "SORTABLE")

# precomputed feature groups (seeded, fetched in one pipeline round-trip)
c.cmd("HSET", "fg:cliente:111", "score_cadastral", "780", "idade_conta_dias", "1400", "ticket_medio_30d", "90")
c.cmd("HSET", "fg:benef:kX", "conta_nova", "0", "flag_laranja", "0", "num_denuncias", "0")
c.cmd("HSET", "fg:cliente:999", "score_cadastral", "540", "idade_conta_dias", "20", "ticket_medio_30d", "70")
for i in range(1, 13):
    c.cmd("HSET", f"fg:benef:k{i}", "conta_nova", "1", "flag_laranja", "1", "num_denuncias", "3")

now = int(time.time())
c.cmd("HSET", "pix:1", "documento", "111", "conta_origem", "c111", "conta_destino", "cX", "chave_destino", "kX", "valor", "45", "ts", now)
c.cmd("HSET", "pix:2", "documento", "111", "conta_origem", "c111", "conta_destino", "cY", "chave_destino", "kY", "valor", "120", "ts", now)
for i in range(1, 13):
    c.cmd("HSET", f"pix:9{i}", "documento", "999", "conta_origem", "c999", "conta_destino", f"d{i}", "chave_destino", f"k{i}", "valor", "20000", "ts", now)

def velocity(doc):
    i5, i1, i15 = now - 300, now - 60, now - 15
    t0 = time.perf_counter()
    res = c.cmd("FT.AGGREGATE", "idx:pix", f"@documento:{{{doc}}} @ts:[{i5} +inf]",
        "APPLY", f"case(@ts>={i15},1,0)", "AS", "w15",
        "APPLY", f"case(@ts>={i1},1,0)", "AS", "w60",
        "APPLY", f"case(@ts>={i15},@valor,0)", "AS", "v15",
        "GROUPBY", "1", "@documento",
          "REDUCE", "SUM", "1", "@w15", "AS", "pix_15s",
          "REDUCE", "SUM", "1", "@w60", "AS", "pix_1m",
          "REDUCE", "COUNT", "0", "AS", "pix_5m",
          "REDUCE", "SUM", "1", "@v15", "AS", "valor_15s",
          "REDUCE", "MAX", "1", "@valor", "AS", "maior_pix",
          "REDUCE", "COUNT_DISTINCT", "1", "@chave_destino", "AS", "destinos_5m",
        "DIALECT", "2")
    ms = (time.perf_counter() - t0) * 1000
    if isinstance(res, Exception): print("ERR", res); sys.exit(1)
    if res[0] == 0: return {"pix_15s": 0, "pix_1m": 0, "pix_5m": 0, "valor_15s": 0, "destinos_5m": 0}, ms
    row = res[1]; return {row[i]: row[i + 1] for i in range(0, len(row), 2)}, ms

def score(v, benef):
    s, reasons = 0.0, []
    if int(v["pix_15s"]) >= 10: s += 0.5; reasons.append(f"{v['pix_15s']} PIX em 15s")
    if int(v["destinos_5m"]) >= 8: s += 0.25; reasons.append(f"{v['destinos_5m']} destinos distintos")
    if float(v["valor_15s"]) >= 100000: s += 0.15; reasons.append("volume alto em 15s")
    if benef.get("flag_laranja") == "1": s += 0.2; reasons.append("beneficiario laranja")
    return min(s, 1.0), reasons

for doc, benef_key in [("111", "fg:benef:kX"), ("999", "fg:benef:k1")]:
    v, ms = velocity(doc)
    benef = {}  # one pipeline in the app; here a single fetch is enough to prove
    raw = c.cmd("HGETALL", benef_key)
    benef = {raw[i]: raw[i + 1] for i in range(0, len(raw), 2)} if raw else {}
    sc, reasons = score(v, benef)
    decision = "NEGA" if sc >= 0.8 else "APROVA"
    print(f"\ndocumento {doc}: 1 chamada = {ms:.2f} ms")
    print(f"  velocidade: 15s={v['pix_15s']} 1m={v['pix_1m']} 5m={v['pix_5m']} valor_15s={v['valor_15s']} destinos={v['destinos_5m']}")
    print(f"  score={sc:.2f} -> {decision}   {reasons}")
