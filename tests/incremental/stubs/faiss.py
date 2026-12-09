"""Minimal in-memory FAISS stub for offline testing."""
import pickle
import numpy as np

class _Base:
    def __init__(self, d):
        self.d = d
        self._v = np.empty((0, d), dtype="float32")
    @property
    def ntotal(self):
        return self._v.shape[0]
    def add(self, x):
        x = np.asarray(x, dtype="float32")
        assert x.shape[1] == self.d
        self._v = np.vstack([self._v, x])
    def search(self, q, k):
        q = np.asarray(q, dtype="float32")
        if self.ntotal == 0:
            return np.zeros((len(q), k), "float32"), -np.ones((len(q), k), "int64")
        s = self._score(q)
        idx = np.argsort(-s, axis=1)[:, :k]
        return np.take_along_axis(s, idx, 1).astype("float32"), idx.astype("int64")

class IndexFlatIP(_Base):
    def _score(self, q):
        return q @ self._v.T

class IndexFlatL2(_Base):
    def _score(self, q):
        return -((q[:, None, :] - self._v[None, :, :]) ** 2).sum(-1)

def normalize_L2(x):
    n = np.linalg.norm(x, axis=1, keepdims=True)
    n[n == 0] = 1
    x /= n

def write_index(index, path):
    with open(path, "wb") as f:
        pickle.dump({"cls": type(index).__name__, "d": index.d, "v": index._v}, f)

def read_index(path):
    with open(path, "rb") as f:
        data = pickle.load(f)
    index = {"IndexFlatIP": IndexFlatIP, "IndexFlatL2": IndexFlatL2}[data["cls"]](data["d"])
    index._v = data["v"]
    return index
