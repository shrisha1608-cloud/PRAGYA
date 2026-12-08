from builtins import open as io_open
"""Tiny PDF stub: reads a .pdf file that actually holds plain text pages split by \f."""
class _Page:
    def __init__(self, text): self._t = text
    def get_text(self, _mode="text"): return self._t
class _Doc:
    def __init__(self, path):
        raw = io_open(path, "r", encoding="utf-8", errors="ignore").read()
        self._pages = [_Page(p) for p in raw.split("\f") if p.strip()]
    def __iter__(self): return iter(self._pages)
    def close(self): pass
def open(path): return _Doc(str(path))
