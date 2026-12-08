"""
First-boot read-only seed copy with SHA-256 verification for PRAGYA_DATA_DIR.

When running in a container with a mounted persistent disk (PRAGYA_DATA_DIR),
the disk is empty on first boot. If PRAGYA_SEED_DIR is configured and
PRAGYA_DATA_DIR/index/index_manifest.json does not yet exist, this module
copies ONLY the active generation and baseline state files from PRAGYA_SEED_DIR
into PRAGYA_DATA_DIR and verifies every copied file's SHA-256 digest.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path
from typing import Optional

logger = logging.getLogger("pragya.seed")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _copy_and_verify(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_hash = _sha256(src)
    shutil.copy2(src, dst)
    dst_hash = _sha256(dst)
    if src_hash != dst_hash:
        raise RuntimeError(f"Seed copy SHA-256 mismatch for {src.name}: {src_hash} != {dst_hash}")
    return dst_hash


def ensure_seeded_data_dir(*, seed_dir: Optional[Path], data_dir: Path) -> dict:
    """
    Populate an empty PRAGYA_DATA_DIR from a read-only PRAGYA_SEED_DIR on first boot.

    Never overwrites an already-initialized data directory.
    """
    data_dir = Path(data_dir)
    if seed_dir is None:
        return {"seeded": False, "reason": "no_seed_dir"}
    seed_dir = Path(seed_dir)
    seed_manifest_path = seed_dir / "index" / "index_manifest.json"
    if not seed_manifest_path.exists():
        return {"seeded": False, "reason": "seed_manifest_missing"}

    target_manifest_path = data_dir / "index" / "index_manifest.json"
    if target_manifest_path.exists():
        return {"seeded": False, "reason": "already_initialized"}

    manifest = json.loads(seed_manifest_path.read_text(encoding="utf-8"))
    gen = int(manifest.get("generation") or 0)
    if gen <= 0:
        raise RuntimeError(f"Seed manifest has invalid active generation: {gen}")

    seed_gen_dir = seed_dir / "index" / "generations" / f"gen_{gen}"
    target_gen_dir = data_dir / "index" / "generations" / f"gen_{gen}"

    copied: list[tuple[Path, Path]] = [
        (seed_gen_dir / "pragya_pdf.faiss", target_gen_dir / "pragya_pdf.faiss"),
        (seed_gen_dir / "metadata_pdf.json", target_gen_dir / "metadata_pdf.json"),
        (seed_manifest_path, target_manifest_path),
    ]
    # Optional compat top-level files and state files
    for rel in (
        "index/pragya_pdf.faiss",
        "index/metadata_pdf.json",
        "state/document_registry.json",
        "state/eval_report.json",
    ):
        s = seed_dir / rel
        if s.exists():
            copied.append((s, data_dir / rel))

    verified = 0
    for src, dst in copied:
        if not src.exists():
            raise FileNotFoundError(f"Required seed file missing: {src}")
        _copy_and_verify(src, dst)
        verified += 1

    (data_dir / "pdfs").mkdir(parents=True, exist_ok=True)
    (data_dir / "state").mkdir(parents=True, exist_ok=True)

    logger.info("Seeded PRAGYA_DATA_DIR=%s from %s (gen_%d, %d files SHA-256 verified)", data_dir, seed_dir, gen, verified)
    return {
        "seeded": True,
        "generation": gen,
        "verified_files": verified,
    }
