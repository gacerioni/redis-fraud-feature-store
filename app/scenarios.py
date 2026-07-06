"""Three named hero scenarios (Itau PIX), driven live so the UI tells a story:
Gabriel (legit -> APROVA), Bruno (elevated velocity -> ATENCAO), Conta invadida
(golpe -> NEGA). PIX are injected with SPREAD timestamps so the 15s / 1m / 5m
windows show realistic, different counts (acceleration = fraud signal). Fresh
documento each cycle so velocity() reflects exactly this scenario."""
import time
import uuid
import random
from . import serving

_r = random.Random()

# ages = seconds-ago for each PIX. Crafted so 15s < 1m < 5m windows differ.
# npool = how many distinct destination keys the payer reuses (legit = few).
HEROES = [
    {"pfx": "3", "name": "Gabriel Cerioni", "cpf": "•••.•••.321-00", "color": "#26D07C",
     "ages": [3, 9, 35, 120, 240], "lo": 40, "hi": 260, "npool": 2,
     "dest": "joao@pix", "dev": "iPhone conhecido"},
    {"pfx": "7", "name": "Bruno Nunes", "cpf": "•••.•••.774-10", "color": "#F6B93B",
     "ages": [2, 4, 6, 9, 11, 14, 22, 40, 55, 95, 150, 200, 250, 285],
     "lo": 2500, "hi": 6000, "npool": 4, "dest": "loja-xyz@pix", "dev": "Android conhecido"},
    {"fraud": True, "name": "Conta invadida", "cpf": "doc 7906 • •••.•••.906-33",
     "color": "#FF4438", "dev": "device novo / emulador"},
]


def _tx(doc, valor, chave, dev, ts):
    return {"id": uuid.uuid4().hex[:12], "documento": doc, "conta_origem": f"c{doc[-4:]}",
            "conta_destino": f"cd{_r.randint(1, 9999)}", "chave_destino": chave,
            "valor": valor, "ts": ts, "device": dev}


def inject(hero):
    """Write this scenario's PIX (spread over time) into Redis; return (rep_tx, meta)."""
    now = int(time.time())
    txs = []
    if hero.get("fraud"):
        doc = f"7906{_r.randint(100, 999)}"
        # 12 rapid high-value PIX to 12 fresh laranja keys, all in the last ~15s
        for i, age in enumerate([1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 13, 14]):
            chave = f"kf{doc[-4:]}{i}"
            serving.r.hset(f"fg:benef:{chave}", mapping={
                "conta_nova": 1, "flag_laranja": 1, "num_denuncias": _r.randint(1, 6)})
            serving.r.expire(f"fg:benef:{chave}", 900)  # keep laranja keys bounded
            tx = _tx(doc, 20000, chave, hero["dev"], now - age)
            serving.record_pix(tx); txs.append((age, tx))
        # a little older "normal" history so 1m / 5m exceed 15s
        for j, age in enumerate([32, 48, 150, 260]):
            tx = _tx(doc, round(_r.uniform(50, 400), 2), f"kn{doc[-4:]}{j % 2}", hero["dev"], now - age)
            serving.record_pix(tx); txs.append((age, tx))
    else:
        doc = f"{hero['pfx']}{_r.randint(10000, 99999)}"
        for age in hero["ages"]:
            chave = f"k{doc[-4:]}_{_r.randint(0, hero['npool'] - 1)}"  # few, repeated destinations
            tx = _tx(doc, round(_r.uniform(hero["lo"], hero["hi"]), 2), chave, hero["dev"], now - age)
            serving.record_pix(tx); txs.append((age, tx))

    rep = min(txs, key=lambda t: t[0])[1]  # most recent PIX = the one being scored
    dest = (rep["chave_destino"] + " (nova)") if hero.get("fraud") else hero["dest"]
    meta = {"name": hero["name"], "cpf": hero["cpf"], "color": hero["color"],
            "dev": hero["dev"], "dest": dest}
    return rep, meta


def ambient_tx():
    nm = _r.choice(["Marcos A.", "Julia R.", "Pedro L.", "Sofia M.", "Rafa P.", "Bia C."])
    return _tx(f"a{_r.randint(1000, 9999)}", round(_r.uniform(30, 800), 2),
               f"kx{_r.randint(1, 9999)}", "app", int(time.time())), nm
