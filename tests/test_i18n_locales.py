"""Tests verifying complete EN, HI, TA, and TE frontend localization files."""

import json
import re
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parents[1] / "frontend" / "src" / "locales"


def _flatten(obj, prefix=""):
    items = {}
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            items.update(_flatten(v, key))
        else:
            items[key] = v
    return items


def test_all_four_locale_files_exist_and_match_keys():
    en_data = _flatten(json.loads((LOCALES_DIR / "en.json").read_text(encoding="utf-8")))
    assert len(en_data) >= 100

    for code in ("hi", "ta", "te"):
        path = LOCALES_DIR / f"{code}.json"
        assert path.exists(), f"Missing locale file: {path}"
        data = _flatten(json.loads(path.read_text(encoding="utf-8")))
        missing = set(en_data) - set(data)
        assert not missing, f"{code}.json is missing keys: {sorted(missing)}"
        empty = [k for k, v in data.items() if not isinstance(v, str) or not v.strip()]
        assert not empty, f"{code}.json has empty values: {empty}"


def test_non_english_locales_contain_native_unicode_scripts():
    script_patterns = {
        "hi": re.compile(r"[\u0900-\u097F]"),
        "ta": re.compile(r"[\u0B80-\u0BFF]"),
        "te": re.compile(r"[\u0C00-\u0C7F]"),
    }
    for code, pattern in script_patterns.items():
        raw = (LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8")
        data = _flatten(json.loads(raw))
        # Verify core navigation, dashboard, ask, claims, and footer keys are translated in native script
        for key in (
            "nav.dashboard",
            "nav.askPragya",
            "nav.claimValidation",
            "nav.evidenceLibrary",
            "dashboard.title",
            "ask.title",
            "claims.title",
            "footer.disclaimer",
        ):
            assert pattern.search(data[key]), f"{code}.json key {key!r} is not in native script: {data[key]!r}"
