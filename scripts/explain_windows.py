#!/usr/bin/env python3
# Explains WHY the query uses SUM(flag) for 15s/1m and COUNT for 5m.
# The base query already selects the 5-minute set; sub-windows are conditional.
import socket, time

HOST, PORT = "127.0.0.1", 56379

def encode(a):
    o = b"*%d\r\n" % len(a)
    for x in a:
        b = str(x).encode(); o += b"$%d\r\n" % len(b) + b + b"\r\n"
    return o

class Conn:
    def __init__(s): s.s = socket.create_connection((HOST, PORT), 5); s.b = b""
    def _l(s):
        while b"\r\n" not in s.b: s.b += s.s.recv(65536)
        l, s.b = s.b.split(b"\r\n", 1); return l
    def _r(s, n):
        while len(s.b) < n + 2: s.b += s.s.recv(65536)
        d = s.b[:n]; s.b = s.b[n + 2:]; return d
    def rep(s):
        l = s._l(); t, r = l[:1], l[1:]
        if t == b'+': return r.decode()
        if t == b'-': return Exception(r.decode())
        if t == b':': return int(r)
        if t == b'$':
            n = int(r); return None if n < 0 else s._r(n).decode()
        if t == b'*':
            n = int(r); return None if n < 0 else [s.rep() for _ in range(n)]
    def cmd(s, *a): s.s.sendall(encode(a)); return s.rep()

c = Conn()
try:
    c.cmd("FT.CREATE", "idx:pix", "ON", "HASH", "PREFIX", "1", "pix:", "SCHEMA",
          "documento", "TAG", "SORTABLE", "conta_origem", "TAG", "conta_destino", "TAG",
          "chave_destino", "TAG", "valor", "NUMERIC", "SORTABLE", "ts", "NUMERIC", "SORTABLE")
except Exception:
    pass

now = int(time.time())
ages = [("t1", 100, 5), ("t2", 200, 30), ("t3", 300, 120), ("t4", 400, 400)]  # (id, valor, segundos atrás)
for tid, val, ago in ages:
    c.cmd("HSET", f"pix:{tid}", "documento", "42", "conta_origem", "c42", "conta_destino", "d",
          "chave_destino", f"k{tid}", "valor", val, "ts", now - ago)

i5, i1, i15 = now - 300, now - 60, now - 15
print("4 PIX do documento 42:  t1=5s atras | t2=30s | t3=120s | t4=400s\n")
print('Base da query: @ts:[now-300 +inf]  -> pega SO os ultimos 5 min (t4 fica de fora).')
print('Cada linha marcada com flags de janela:\n')
rows = c.cmd("FT.AGGREGATE", "idx:pix", f"@documento:{{42}} @ts:[{i5} +inf]",
    "APPLY", f"case(@ts>={i15},1,0)", "AS", "w15",
    "APPLY", f"case(@ts>={i1},1,0)", "AS", "w60",
    "LOAD", "1", "@valor", "SORTBY", "2", "@valor", "ASC", "DIALECT", "2")
for r in rows[1:]:
    d = {r[i]: r[i + 1] for i in range(0, len(r), 2)}
    print(f"  PIX valor={d.get('valor'):>4}   w15={d.get('w15')}  w60={d.get('w60')}   (esta na janela de 15s? {d.get('w15')=='1'})")

g = c.cmd("FT.AGGREGATE", "idx:pix", f"@documento:{{42}} @ts:[{i5} +inf]",
    "APPLY", f"case(@ts>={i15},1,0)", "AS", "w15",
    "APPLY", f"case(@ts>={i1},1,0)", "AS", "w60",
    "GROUPBY", "1", "@documento",
    "REDUCE", "SUM", "1", "@w15", "AS", "pix_15s",
    "REDUCE", "SUM", "1", "@w60", "AS", "pix_1m",
    "REDUCE", "COUNT", "0", "AS", "pix_5m", "DIALECT", "2")
d = {g[1][i]: g[1][i + 1] for i in range(0, len(g[1]), 2)}
print("\nAgregando numa passada so:")
print(f"  pix_15s = SUM(w15) = {d['pix_15s']}   -> soma dos 1s: so t1 caiu em 15s")
print(f"  pix_1m  = SUM(w60) = {d['pix_1m']}   -> t1 e t2")
print(f"  pix_5m  = COUNT    = {d['pix_5m']}   -> conta TODAS as linhas do recorte (t1,t2,t3); t4 nem entrou")

for tid, _, _ in ages:
    c.cmd("DEL", f"pix:{tid}")
