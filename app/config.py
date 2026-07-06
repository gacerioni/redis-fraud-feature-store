import os

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:56379/0")
PIX_TTL = int(os.getenv("PIX_TTL", "600"))              # raw PIX events live only for the recent window
NEGA_THRESHOLD = float(os.getenv("NEGA_THRESHOLD", "0.8"))
SEED_CLIENTES = int(os.getenv("SEED_CLIENTES", "300"))
