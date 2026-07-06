#!/usr/bin/env python3
# Dependency-free (stdlib only) proof over TCP: velocity feature via ONE FT.AGGREGATE.
# Normal client (111) vs fraudster (999: 12x R$20k in the window).
import socket, time, sys

HOST, PORT = "127.0.0.1", 56379

def encode(args):
    out = b"*%d\r\n" % len(args)
    for a in args:
        b = str(a).encode()
        out += b"$%d\r\n" % len(b) + b + b"\r\n"
    return out

class Conn:
    def __init__(self):
        self.s = socket.create_connection((HOST, PORT), timeout=5)
        self.buf = b""
    def _line(self):
        while b"\r\n" not in self.buf:
            self.buf += self.s.recv(65536)
        line, self.buf = self.buf.split(b"\r\n", 1)
        return line
    def _read(self, n):
        while len(self.buf) < n + 2:
            self.buf += self.s.recv(65536)
        d = self.buf[:n]; self.buf = self.buf[n + 2:]; return d
    def reply(self):
        line = self._line(); t = line[:1]; rest = line[1:]
        if t == b'+': return rest.decode()
        if t == b'-': return Exception(rest.decode())
        if t == b':': return int(rest)
        if t == b'$':
            n = int(rest); return None if n < 0 else self._read(n).decode()
        if t == b'*':
            n = int(rest); return None if n < 0 else [self.reply() for _ in range(n)]
        raise ValueError(line)
    def cmd(self, *args):
        self.s.sendall(encode(args)); return self.reply()

c = Conn()
print("PING ->", c.cmd("PING"))
c.cmd("FLUSHALL")
c.cmd("FT.DROPINDEX", "idx:pix")  # ignore if absent
print("CREATE ->", c.cmd("FT.CREATE", "idx:pix", "ON", "HASH", "PREFIX", "1", "pix:", "SCHEMA",
    "documento", "TAG", "SORTABLE", "conta_origem", "TAG", "conta_destino", "TAG",
    "chave_destino", "TAG", "valor", "NUMERIC", "SORTABLE", "ts", "NUMERIC", "SORTABLE"))

now = int(time.time())
c.cmd("HSET", "pix:1", "documento", "111", "conta_origem", "c111", "conta_destino", "cX", "chave_destino", "kX", "valor", "45", "ts", now)
c.cmd("HSET", "pix:2", "documento", "111", "conta_origem", "c111", "conta_destino", "cY", "chave_destino", "kY", "valor", "120", "ts", now)
for i in range(1, 13):
    c.cmd("HSET", f"pix:9{i}", "documento", "999", "conta_origem", "c999", "conta_destino", f"d{i}", "chave_destino", f"k{i}", "valor", "20000", "ts", now)

ini = now - 15
res = c.cmd("FT.AGGREGATE", "idx:pix", f"@ts:[{ini} +inf]",
    "GROUPBY", "1", "@documento",
      "REDUCE", "COUNT", "0", "AS", "pix_15s",
      "REDUCE", "SUM", "1", "@valor", "AS", "valor_15s",
      "REDUCE", "AVG", "1", "@valor", "AS", "ticket_medio",
      "REDUCE", "MAX", "1", "@valor", "AS", "maior_pix",
      "REDUCE", "COUNT_DISTINCT", "1", "@chave_destino", "AS", "destinos_15s",
    "APPLY", "case(@pix_15s>=10 && @valor_15s>=100000,1,0)", "AS", "suspeito",
    "SORTBY", "2", "@pix_15s", "DESC",
    "DIALECT", "2")

if isinstance(res, Exception):
    print("AGG ERROR ->", res); sys.exit(1)

print("\n=== FT.AGGREGATE: velocidade por documento nos ultimos 15s (UMA chamada) ===")
for row in res[1:]:
    d = {row[i]: row[i + 1] for i in range(0, len(row), 2)}
    flag = "   >>> SUSPEITO (FRAUDE)" if d.get("suspeito") == "1" else ""
    print(f"documento={d['documento']:>4}  pix_15s={d['pix_15s']:>2}  "
          f"valor_15s={d['valor_15s']:>8}  ticket_medio={float(d['ticket_medio']):>7.0f}  "
          f"destinos={d['destinos_15s']:>2}{flag}")
