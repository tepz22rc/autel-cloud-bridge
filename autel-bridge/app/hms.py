"""Terjemahan kode peringatan HMS memakai kamus resmi Autel (hms.json)."""
import json
import os
import threading
import urllib.request

import config

_dict = {}
_loaded = False
CACHE = os.path.join(config.DATA_DIR, "hms.json")
LEVELS = {0: "Notifikasi", 1: "Pengingat", 2: "Peringatan"}


def _load():
    global _dict, _loaded
    try:
        if os.path.exists(CACHE):
            with open(CACHE, encoding="utf-8") as f:
                _dict = json.load(f)
        else:
            with urllib.request.urlopen(config.HMS_JSON_URL, timeout=15) as r:
                data = r.read()
            _dict = json.loads(data)
            os.makedirs(config.DATA_DIR, exist_ok=True)
            with open(CACHE, "wb") as f:
                f.write(data)
    except Exception:
        _dict = {}
    _loaded = True


def load_async():
    threading.Thread(target=_load, daemon=True).start()


def translate(code: str, device_type: str = "") -> str:
    """device_type format {domain-type-subtype}. domain 0 = drone, 2 = remote, lainnya dock."""
    code = str(code or "")
    domain = str(device_type or "").split("-")[0]
    order = {"0": ["fpv_tip_", "rc_tip_", "dock_tip_"], "2": ["rc_tip_", "fpv_tip_", "dock_tip_"]}.get(
        domain, ["dock_tip_", "fpv_tip_", "rc_tip_"])
    variants = {code, code.lower()}
    if code.lower().startswith("0x"):
        variants.add("0x" + code[2:].upper())
    for pre in order:
        for c in variants:
            item = _dict.get(pre + c)
            if item:
                return item.get("en") or item.get("zh") or ""
    return ""


def ready():
    return _loaded and bool(_dict)
