"""Siapkan import modul bridge (autel-bridge/app) dengan data sementara, tanpa MQTT/Docker."""
import os
import sys
import tempfile

APP = os.path.join(os.path.dirname(__file__), "..", "autel-bridge", "app")
sys.path.insert(0, os.path.abspath(APP))

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="bridge-test-"))
os.environ.setdefault("ADMIN_USER", "admin")
os.environ.setdefault("ADMIN_PASS", "test-admin-pass")
os.environ.setdefault("JWT_SECRET", "test-secret-yang-cukup-panjang-untuk-hs256")
os.environ.setdefault("LIMIT_MAX_HEIGHT", "120")
os.environ.setdefault("LIMIT_MAX_DISTANCE", "1000")
os.environ.setdefault("LIMIT_MAX_SPEED", "12")
