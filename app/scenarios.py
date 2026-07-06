"""Three named hero scenarios (Itau PIX), driven live so the UI tells a story:
Gabriel (legit -> APROVA), Bruno (elevated velocity -> ATENCAO), Conta invadida
(golpe -> NEGA). Each cycle uses a fresh documento so velocity() reflects exactly
that scenario. Ambient normal traffic fills the feed."""
import time
import uuid
import random
from . import serving

_r = random.Random()

HEROES = [
    {"pfx": "3", "name": "Gabriel Cerioni", "cpf": "•••.•••.321-00", "color": "#26D07C",
     "n": 2, "lo": 60, "hi": 300, "dest": "joao@pix", "dev": "iPhone conhecido"},
    {"pfx": "7", "name": "Bruno Nunes", "cpf": "•••.•••.774-10", "color": "#F6B93B",
     "n": 6, "lo": 2500, "hi": 6000, "dest": "loja-xyz@pix", "dev": "Android conhecido"},
    {"fraud": True, "name": "Conta invadida", "cpf": "doc 7906 • •••.•••.906-33", "color": "#FF4438",
     "dev": "device novo / emulador"},
]


def _tx(doc, valor, chave, dev):
    return {"id": uuid.uuid4().hex[:12], "documento": doc, "conta_origem": f"c{doc[-4:]}",
            "conta_destino": f"cd{_r.randint(1, 9999)}", "chave_destino": chave,
            "valor": valor, "ts": int(time.time()), "device": dev}


def inject(hero):
    """Write this scenario's PIX into Redis; return (representative_tx, meta)."""
    if hero.get("fraud"):
        doc = f"7906{_r.randint(100, 999)}"
        last = None
        for i in range(12):
            chave = f"kf{doc[-4:]}{i}"
            serving.r.hset(f"fg:benef:{chave}", mapping={
                "conta_nova": 1, "flag_laranja": 1, "num_denuncias": _r.randint(1, 6)})
            last = _tx(doc, 20000, chave, hero["dev"])
            serving.record_pix(last)
        meta = {"name": hero["name"], "cpf": hero["cpf"], "color": hero["color"],
                "dev": hero["dev"], "dest": last["chave_destino"] + " (nova)"}
        return last, meta
    doc = f"{hero['pfx']}{_r.randint(10000, 99999)}"
    last = None
    for _ in range(hero["n"]):
        last = _tx(doc, round(_r.uniform(hero["lo"], hero["hi"]), 2), f"kx{_r.randint(1, 99999)}", hero["dev"])
        serving.record_pix(last)
    meta = {"name": hero["name"], "cpf": hero["cpf"], "color": hero["color"],
            "dev": hero["dev"], "dest": hero["dest"]}
    return last, meta


def ambient_tx():
    nm = _r.choice(["Marcos A.", "Julia R.", "Pedro L.", "Sofia M.", "Rafa P.", "Bia C."])
    return _tx(f"a{_r.randint(1000, 9999)}", round(_r.uniform(30, 800), 2), f"kx{_r.randint(1, 9999)}", "app"), nm
