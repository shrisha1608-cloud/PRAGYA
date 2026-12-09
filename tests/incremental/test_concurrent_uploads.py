"""Two uploads landing at the same time must not collide or reset ids."""
import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "stubs"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import rag.pdf_vector_store as store  # noqa: E402

TMP = Path(tempfile.mkdtemp())
store.PDF_DIR = TMP / "pdfs"
store.INDEX_DIR = TMP / "index"
store.INDEX_PATH = store.INDEX_DIR / "pragya_pdf.faiss"
store.METADATA_PATH = store.INDEX_DIR / "metadata_pdf.json"
store.MANIFEST_PATH = store.INDEX_DIR / "index_manifest.json"
store.PDF_DIR.mkdir(parents=True)

names=[f"d{i}.pdf" for i in range(6)]
for i,n in enumerate(names):
    (store.PDF_DIR/n).write_text("\f".join(f"{j+1}. Section Heading {n} {j}\n" + (f"Bus services in district {i} are irregular and delayed. "*30) for j in range(2)), encoding="utf-8")

errors=[]
def run(n):
    try:
        store.index_document(n)
    except Exception as e:
        errors.append(repr(e))

threads = [threading.Thread(target=run, args=(n,)) for n in names]
for t in threads:
    t.start()
for t in threads:
    t.join()

m = json.loads(store.METADATA_PATH.read_text())
mf = json.loads(store.MANIFEST_PATH.read_text())
index,_=store.load_existing_index()
ok_ids=[x["vector_id"] for x in m]==list(range(len(m)))
spans=sorted((r["start_vector_id"],r["end_vector_id"]) for r in mf["documents"].values())
contig=spans[0][0]==0 and all(spans[i][0]==spans[i-1][1]+1 for i in range(1,len(spans))) and spans[-1][1]==index.ntotal-1
srcs_ok=all(all(m[i]["source"]==n for i in range(r["start_vector_id"],r["end_vector_id"]+1)) for n,r in mf["documents"].items())
print("errors:", errors)
print("PASS" if not errors else "FAIL", "no exceptions under concurrency")
print("PASS" if index.ntotal==len(m) else "FAIL", f"faiss==metadata ({index.ntotal}/{len(m)})")
print("PASS" if ok_ids else "FAIL", "vector_ids sequential")
print("PASS" if contig else "FAIL", f"doc ranges contiguous {spans}")
print("PASS" if srcs_ok else "FAIL", "metadata-to-vector mapping intact")
print("PASS" if len(mf["documents"])==6 else "FAIL", f"all 6 docs indexed ({len(mf['documents'])})")
shutil.rmtree(TMP)
