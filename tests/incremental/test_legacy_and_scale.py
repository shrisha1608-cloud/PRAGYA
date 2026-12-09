"""Legacy-index migration, large-index continuity, retriever + demo store tests."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "stubs"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import faiss  # noqa: E402
import numpy as np  # noqa: E402
import ollama  # noqa: E402
import rag.embedding_model as em  # noqa: E402
import rag.loader as loader  # noqa: E402
import rag.pdf_retriever as ret  # noqa: E402
import rag.pdf_vector_store as store  # noqa: E402
import rag.vector_store as vs  # noqa: E402

fails = []


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(label)


TMP = Path(tempfile.mkdtemp())
store.PDF_DIR = TMP / "pdfs"
store.INDEX_DIR = TMP / "index"
store.INDEX_PATH = store.INDEX_DIR / "pragya_pdf.faiss"
store.METADATA_PATH = store.INDEX_DIR / "metadata_pdf.json"
store.MANIFEST_PATH = store.INDEX_DIR / "index_manifest.json"
store.PDF_DIR.mkdir(parents=True)
store.INDEX_DIR.mkdir(parents=True)

# --- Build a LEGACY index of 501 vectors (ids 0-500), no manifest, no vector_id field
legacy = faiss.IndexFlatIP(em.EXPECTED_DIMENSION)
vecs = np.asarray(em.embed_texts([f"legacy chunk {i}" for i in range(501)]), dtype="float32")
faiss.normalize_L2(vecs)
legacy.add(vecs)
faiss.write_index(legacy, str(store.INDEX_PATH))
meta = [{"source":"legacy_report.pdf","page":1,"pages":[1],"chunk_id":f"c{i}","section":"S","text":f"legacy chunk {i}"} for i in range(501)]
store.METADATA_PATH.write_text(json.dumps(meta))
check("legacy index has 0-500", legacy.ntotal == 501)

# --- New upload must start at 501
text = "\f".join(f"{i+1}. New Section {i}\n" + "Bus and school evidence sentence. "*30 for i in range(3))
(store.PDF_DIR/"new_doc.pdf").write_text(text, encoding="utf-8")
r = store.index_document("new_doc.pdf")
check("legacy migration: starts at 501", r["start_vector_id"] == 501, r)
check("legacy migration: no rebuild", r["total_vectors"] == 501 + r["added_vectors"])
m = json.loads(store.METADATA_PATH.read_text())
check("legacy rows preserved", all(m[i]["text"] == f"legacy chunk {i}" for i in range(501)))
check("legacy rows untouched count", len(m) == 501 + r["added_vectors"])
mf = json.loads(store.MANIFEST_PATH.read_text())
check("manifest adopted legacy doc", mf["documents"]["legacy_report.pdf"]["start_vector_id"] == 0
      and mf["documents"]["legacy_report.pdf"]["end_vector_id"] == 500, mf["documents"]["legacy_report.pdf"])
check("new doc range 501+", mf["documents"]["new_doc.pdf"]["start_vector_id"] == 501)
check("new vector_ids correct", [x["vector_id"] for x in m[501:]] == list(range(501, len(m))))

# --- legacy doc never re-embedded
before = ollama.STATS["texts"]
store.build_pdf_index()
check("second scan embeds nothing", ollama.STATS["texts"] == before)

# --- retriever works on the appended index
ret.INDEX_PATH = store.INDEX_PATH
ret.METADATA_PATH = store.METADATA_PATH
ret.clear_index_cache()
res = ret.search("bus and school evidence", top_k=3) if "top_k" in ret.search.__code__.co_varnames else ret.search("bus and school evidence")
check("retriever search returns results", isinstance(res, list) and len(res) > 0, f"{len(res) if isinstance(res,list) else res}")
check("retriever results carry metadata", all("source" in r_ and "text" in r_ for r_ in res))

# --- demo text store incremental
DEMO = TMP / "demo"
DEMO.mkdir()
(DEMO / "a.txt").write_text("Rural bus routes are irregular. " * 40, encoding="utf-8")
loader.DATA_DIR = DEMO
vs.INDEX_DIR = TMP / "index2"
vs.INDEX_FILE = vs.INDEX_DIR / "pragya.faiss"
vs.METADATA_FILE = vs.INDEX_DIR / "metadata.json"
i1, c1 = vs.build_index()
n = i1.ntotal
(DEMO/"b.txt").write_text("Teacher vacancies persist in remote blocks. "*40, encoding="utf-8")
before = ollama.STATS["texts"]
i2, c2 = vs.build_index()
check("demo store continues from size", c2[n]["vector_id"] == n, f"n={n}")
check("demo store appended", i2.ntotal > n and len(c2) == i2.ntotal)
check("demo store re-embedded only new", (ollama.STATS["texts"] - before) == (i2.ntotal - n))
before = ollama.STATS["texts"]
vs.build_index()
check("demo store idempotent", ollama.STATS["texts"] == before)

print()
print("FAILURES:", fails if fails else "none")
shutil.rmtree(TMP)
sys.exit(1 if fails else 0)
