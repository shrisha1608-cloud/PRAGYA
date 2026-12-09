"""One process = one 'backend run'. Usage: restart_step.py <tmpdir> <pdfname> [--make]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent / "stubs"))
sys.path.insert(0, str(ROOT))

import rag.pdf_vector_store as store  # noqa: E402

TMP = Path(sys.argv[1])
name = sys.argv[2]
store.PDF_DIR = TMP / "pdfs"
store.INDEX_DIR = TMP / "index"
store.INDEX_PATH = store.INDEX_DIR / "pragya_pdf.faiss"
store.METADATA_PATH = store.INDEX_DIR / "metadata_pdf.json"
store.MANIFEST_PATH = store.INDEX_DIR / "index_manifest.json"
store.PDF_DIR.mkdir(parents=True, exist_ok=True)
(store.PDF_DIR/name).write_text("\f".join(f"{j+1}. Section Heading {name} {j}\n" + ("Bus services in rural districts are irregular and delayed. "*30) for j in range(2)), encoding="utf-8")
before = store.index_size()
r = store.index_document(name)
print("RESULT " + json.dumps({"file": name, "count_before": before, "start": r["start_vector_id"], "added": r["added_vectors"], "total": r["total_vectors"]}))
