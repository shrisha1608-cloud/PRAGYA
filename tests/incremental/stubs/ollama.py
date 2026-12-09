"""Deterministic Ollama stub: counts model loads and embed requests."""
import hashlib
import numpy as np

DIM = 1024
STATS = {"clients": 0, "requests": 0, "texts": 0, "models_loaded": set(), "load_calls": 0}

def _vec(text):
    h = hashlib.sha256(text.encode()).digest()
    rng = np.random.default_rng(int.from_bytes(h[:8], "big"))
    v = rng.normal(size=DIM)
    return (v / np.linalg.norm(v)).tolist()

class Client:
    def __init__(self, host=None):
        STATS["clients"] += 1
        self.host = host
    def embed(self, model=None, input=None, keep_alive=None):
        if model not in STATS["models_loaded"]:
            STATS["models_loaded"].add(model)
            STATS["load_calls"] += 1
        texts = [input] if isinstance(input, str) else list(input)
        STATS["requests"] += 1
        STATS["texts"] += len(texts)
        return {"embeddings": [_vec(t) for t in texts]}
    def chat(self, **kw):
        return {"message": {"content": ""}}

_default = None
def _c():
    global _default
    if _default is None:
        _default = Client()
    return _default
def embed(model=None, input=None, keep_alive=None):
    return _c().embed(model=model, input=input, keep_alive=keep_alive)
def chat(**kw):
    return _c().chat(**kw)
