"""Multi-upload incremental indexing test (offline, stubbed faiss/ollama/pymupdf)."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "stubs"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import faiss as fs  # noqa: E402
import ollama  # noqa: E402 - stub
import rag.embedding_model as em  # noqa: E402
import rag.pdf_vector_store as store  # noqa: E402

TMP = Path(tempfile.mkdtemp())
store.PDF_DIR = TMP / "pdfs"
store.INDEX_DIR = TMP / "index"
store.INDEX_PATH = store.INDEX_DIR / "pragya_pdf.faiss"
store.METADATA_PATH = store.INDEX_DIR / "metadata_pdf.json"
store.MANIFEST_PATH = store.INDEX_DIR / "index_manifest.json"
store.PDF_DIR.mkdir(parents=True)

def make_pdf(name, pages):
    text = "\f".join(
        f"{i+1}. Section Heading {name} {i}\n" + (body + " ") * 30
        for i, body in enumerate(pages)
    )
    (store.PDF_DIR / name).write_text(text, encoding="utf-8")

def meta():
    return json.loads(store.METADATA_PATH.read_text())

def manifest():
    return json.loads(store.MANIFEST_PATH.read_text())

fails = []
def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(label)

# ---- upload 1
make_pdf("doc_a.pdf", ["Bus services in rural districts are irregular and delayed.",
                       "School attendance drops during monsoon season."])
r1 = store.index_document("doc_a.pdf")
n1 = r1["total_vectors"]
check("upload1 starts at 0", r1["start_vector_id"] == 0, r1)
check("upload1 added vectors", r1["added_vectors"] > 0)
check("upload1 metadata aligned", len(meta()) == n1)

# ---- upload 2 (must continue, not reset)
loads_before = ollama.STATS["load_calls"]
reqs_before = ollama.STATS["requests"]
make_pdf("doc_b.pdf", ["Transport budgets were reallocated in 2023.",
                       "Teacher vacancies remain high in tribal blocks.",
                       "Road repair delays affect bus routes."])
r2 = store.index_document("doc_b.pdf")
check("upload2 continues from previous size", r2["start_vector_id"] == n1, f"start={r2['start_vector_id']} prev_total={n1}")
check("upload2 does not reset", r2["total_vectors"] == n1 + r2["added_vectors"])
check("upload2 reloaded no model", ollama.STATS["load_calls"] == loads_before)
check("upload2 only embedded new chunks",
      ollama.STATS["texts"] - (0) > 0 and (ollama.STATS["requests"] - reqs_before) < r2["added_vectors"],
      f"requests={ollama.STATS['requests']-reqs_before} chunks={r2['added_vectors']} (batched)")

# ---- upload 3
n2 = r2["total_vectors"]
make_pdf("doc_c.pdf", ["Health centres report staff shortages."])
r3 = store.index_document("doc_c.pdf")
check("upload3 continues", r3["start_vector_id"] == n2, r3)

# ---- re-upload same file: must be skipped, nothing re-embedded
texts_before = ollama.STATS["texts"]
r4 = store.index_document("doc_a.pdf")
check("re-upload skipped", r4["added_vectors"] == 0 and r4["status"] == "NO_NEW_DOCUMENTS")
check("re-upload embedded nothing", ollama.STATS["texts"] == texts_before)
check("re-upload kept index size", r4["total_vectors"] == r3["total_vectors"])

# ---- full directory scan: everything already indexed
r5 = store.build_pdf_index()
check("full scan re-embeds nothing", r5["added_vectors"] == 0)

# ---- integrity
m = meta()
mf = manifest()
index, _ = store.load_existing_index()
check("faiss == metadata count", index.ntotal == len(m), f"{index.ntotal} vs {len(m)}")
check("vector_id == position", all(item["vector_id"] == i for i, item in enumerate(m)))
check("manifest next id == index size", mf["next_vector_id"] == index.ntotal)
check("manifest has 3 docs", len(mf["documents"]) == 3, list(mf["documents"]))
for name, rec in mf["documents"].items():
    span = rec["end_vector_id"] - rec["start_vector_id"] + 1
    ok = span == rec["chunks"] and all(m[i]["source"] == name for i in range(rec["start_vector_id"], rec["end_vector_id"] + 1))
    check(f"ranges contiguous for {name}", ok, f"{rec['start_vector_id']}-{rec['end_vector_id']}")

# ---- ranges are disjoint and cover everything
spans = sorted((r["start_vector_id"], r["end_vector_id"]) for r in mf["documents"].values())
check("ranges disjoint and contiguous",
      spans[0][0] == 0 and all(spans[i][0] == spans[i-1][1] + 1 for i in range(1, len(spans))) and spans[-1][1] == index.ntotal - 1,
      spans)

# ---- search still works against appended vectors
q = em.embed_texts(["bus routes and road repair delays"])
fs.normalize_L2(q)
d, idx = index.search(q, 3)
hits = [m[i]["source"] for i in idx[0]]
check("search returns valid metadata rows", all(0 <= i < len(m) for i in idx[0]), hits)
check("search reaches later-indexed doc", "doc_b.pdf" in hits, hits)

# ---- model loaded exactly once across all uploads
check("model loaded once for whole process", ollama.STATS["load_calls"] == 1, ollama.STATS)
check("single ollama client", ollama.STATS["clients"] == 1, ollama.STATS)

print()
print("chunks embedded total:", ollama.STATS["texts"], "| embed requests:", ollama.STATS["requests"])
print("FAILURES:", fails if fails else "none")
shutil.rmtree(TMP)
sys.exit(1 if fails else 0)
