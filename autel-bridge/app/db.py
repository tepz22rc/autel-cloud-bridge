"""Penyimpanan SQLite: pengguna, API key, audit, misi, media, peringatan."""
import json
import os
import sqlite3
import threading
import time

import config

_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  role TEXT NOT NULL, full_name TEXT, active INTEGER DEFAULT 1, created REAL);
CREATE TABLE IF NOT EXISTS api_keys (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, key_hash TEXT UNIQUE NOT NULL, prefix TEXT,
  role TEXT NOT NULL, active INTEGER DEFAULT 1, created REAL, created_by TEXT, last_used REAL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY, ts REAL, actor TEXT, actor_type TEXT, action TEXT,
  target TEXT, detail TEXT, result TEXT, ip TEXT);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
CREATE TABLE IF NOT EXISTS missions (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, waypoints TEXT NOT NULL, settings TEXT NOT NULL,
  created_by TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS mission_runs (
  flight_id TEXT PRIMARY KEY, mission_id INTEGER, gateway TEXT, started REAL, started_by TEXT,
  status TEXT, progress TEXT, file_md5 TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS media (
  id INTEGER PRIMARY KEY, ts REAL, gateway TEXT, flight_id TEXT, object_key TEXT, name TEXT,
  path TEXT, metadata TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY, ts REAL, gateway TEXT, code TEXT, level INTEGER, module INTEGER,
  device_type TEXT, in_the_sky INTEGER, text TEXT, cleared REAL, raw TEXT);
CREATE INDEX IF NOT EXISTS alerts_ts ON alerts(ts);
CREATE TABLE IF NOT EXISTS map_groups (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, type INTEGER NOT NULL, is_lock INTEGER DEFAULT 0, create_time INTEGER);
CREATE TABLE IF NOT EXISTS map_elements (
  id TEXT PRIMARY KEY, group_id TEXT NOT NULL, name TEXT, description TEXT, resource TEXT NOT NULL,
  obj_type INTEGER DEFAULT 0, oper_type INTEGER DEFAULT 0, role INTEGER DEFAULT 0,
  created_by TEXT, create_time INTEGER, update_time INTEGER);
CREATE TABLE IF NOT EXISTS saved_routes (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, points TEXT NOT NULL, settings TEXT NOT NULL,
  created_by TEXT, created REAL, updated REAL);
"""


def conn():
    global _conn
    if _conn is None:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        _conn = sqlite3.connect(os.path.join(config.DATA_DIR, "app.db"), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


def q(sql, args=(), one=False):
    with _lock:
        cur = conn().execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows


def x(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def audit(actor, actor_type, action, target=None, detail=None, result=None, ip=None):
    x("INSERT INTO audit(ts,actor,actor_type,action,target,detail,result,ip) VALUES(?,?,?,?,?,?,?,?)",
      (time.time(), actor, actor_type, action, target,
       json.dumps(detail, ensure_ascii=False) if detail is not None else None,
       result if isinstance(result, str) or result is None else json.dumps(result), ip))


def jload(s, default=None):
    try:
        return json.loads(s) if s else default
    except Exception:
        return default
