"""Kamus kode error Autel Cloud API (sumber: dokumen resmi 'Error Codes').

describe(code) -> teks penjelasan (bahasa Inggris, sesuai dokumen) atau None.
"""
import json
import os

_PATH = os.path.join(os.path.dirname(__file__), "error_codes.json")
try:
    with open(_PATH, encoding="utf-8") as f:
        CODES = {int(k): v for k, v in json.load(f).items()}
except Exception:  # pragma: no cover
    CODES = {}


def describe(code):
    if code in (None, 0, "0"):
        return None
    try:
        c = int(code)
    except (TypeError, ValueError):
        return None
    return CODES.get(c) or f"Unknown error code {c}"


def label(code):
    """'kode 319022 – Point flight execution failed'"""
    t = describe(code)
    return f"kode {code}" + (f" – {t}" if t else "")
