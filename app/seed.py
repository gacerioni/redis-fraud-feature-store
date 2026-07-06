"""Seed precomputed feature groups for the entity pool (synthetic, anonymized)."""
import random
from . import serving, config

POOL = [f"{10000000000 + i}" for i in range(config.SEED_CLIENTES)]


def seed_if_empty():
    if serving.r.exists("fg:cliente:seeded"):
        return POOL
    rnd = random.Random(42)
    p = serving.r.pipeline()
    for cpf in POOL:
        p.hset(f"fg:cliente:{cpf}", mapping={
            "score_cadastral": rnd.randint(320, 950),
            "idade_conta_dias": rnd.randint(30, 3200),
            "ticket_medio_30d": rnd.randint(50, 1800),
            "qtd_pix_30d": rnd.randint(5, 380),
            "uf": rnd.choice(["SP", "RJ", "MG", "BA", "RS", "PR"]),
        })
        conta = f"c{cpf[-4:]}"
        p.hset(f"fg:conta:{conta}", mapping={
            "saldo": rnd.randint(100, 90000),
            "limite_pix_dia": rnd.choice([1000, 5000, 20000, 60000]),
            "limite_usado_dia": rnd.randint(0, 4000),
        })
        p.hset(f"fg:device:d{int(cpf) % 500}", mapping={
            "device_conhecido": 1, "dias_desde_1o_uso": rnd.randint(1, 900),
            "num_contas_no_device": rnd.randint(1, 3), "flag_emulador": 0,
        })
    p.set("fg:cliente:seeded", 1)
    p.execute()
    return POOL
