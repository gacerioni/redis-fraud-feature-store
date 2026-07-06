"""FastAPI + WebSocket. Cycles the 3 hero scenarios, scores each via a real
FT.AGGREGATE on Redis, and streams the evidence to the dashboard."""
import asyncio
import json
import os
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from . import serving, seed, scenarios

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web")
app = FastAPI(title="Redis Fraud Feature Store")
clients: set = set()


async def broadcast(ev):
    for ws in list(clients):
        try:
            await ws.send_text(json.dumps(ev))
        except Exception:
            clients.discard(ws)


async def loop():
    n = 0
    while True:
        hero = scenarios.HEROES[n % 3]
        last, meta = scenarios.inject(hero)
        ev = serving.evaluate(last)
        await broadcast({
            "focus": n % 3,
            "p": {"name": meta["name"], "cpf": meta["cpf"], "color": meta["color"], "band": ev["band"]},
            "tx": {"valor": last["valor"], "dest": meta["dest"], "dev": meta["dev"]},
            "f": ev["features"], "score": ev["score"], "reasons": ev["reasons"],
            "lat": round(ev["latency_ms"], 2),
        })
        for _ in range(6):
            atx, anm = scenarios.ambient_tx()
            serving.record_pix(atx)
            await broadcast({"ambient": True, "p": {"name": anm}, "tx": {"valor": atx["valor"]}})
            await asyncio.sleep(0.55)
        n += 1


@app.on_event("startup")
async def _startup():
    serving.ensure_index()
    seed.seed_if_empty()
    asyncio.create_task(loop())


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        clients.discard(ws)


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
