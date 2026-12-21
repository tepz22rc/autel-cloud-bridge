"""Map Elements + Situational Awareness.

Dua sisi:
1. API untuk app pilot (Autel Enterprise / UAV) sesuai dokumentasi Autel:
   POST /manage/api/v1/login
   GET  /manage/api/v1/workspaces/{ws}/devices/topologies
   GET  /map/api/v1/workspaces/{ws}/element-groups
   POST /map/api/v1/workspaces/{ws}/element-groups/{group_id}/elements
   PUT  /map/api/v1/workspaces/{ws}/elements/{id}
   DELETE /map/api/v1/workspaces/{ws}/elements/{id}
   WebSocket push (biz_code): map_element_create/update/delete, map_group_refresh,
                              device_osd, device_online, device_offline, device_update_topo
   Format respons: {"code": 0, "message": "success", "data": ...}
2. API untuk command center di /api/v1/map/... (lihat main.py), yang memakai fungsi yang sama
   sehingga marker dari command center muncul di layar pilot dan sebaliknya.

CATATAN: bagaimana app remote mengetahui alamat HTTP/WebSocket ini belum terverifikasi di unit asli
(tergantung isian menu Cloud Service). Modul ini disiapkan sesuai dokumentasi dan ditandai eksperimental.
"""
import asyncio
import json
import threading
import time
import uuid

import bridge
import config
import db
import security

WORKSPACE = "default"
GROUP_DEFAULT = "group-default"
GROUP_APP = "group-app-shared"
pilot_sockets = {}   # websocket -> {"loop", "queue", "dev_sn", "user"}


def now_ms():
    return int(time.time() * 1000)


def ok(data=None):
    return {"code": 0, "message": "success", "data": data}


def ensure_groups():
    if not db.q("SELECT 1 FROM map_groups WHERE id=?", (GROUP_DEFAULT,), one=True):
        db.x("INSERT INTO map_groups(id,name,type,is_lock,create_time) VALUES(?,?,?,?,?)",
             (GROUP_DEFAULT, "Command Center", 1, 0, now_ms()))
    if not db.q("SELECT 1 FROM map_groups WHERE id=?", (GROUP_APP,), one=True):
        db.x("INSERT INTO map_groups(id,name,type,is_lock,create_time) VALUES(?,?,?,?,?)",
             (GROUP_APP, "Pilot (app shared)", 2, 0, now_ms()))


def element_out(r):
    return {"id": r["id"], "group_id": r["group_id"], "name": r["name"], "description": r["description"] or "",
            "resource": db.jload(r["resource"], {}), "obj_type": r["obj_type"], "oper_type": r["oper_type"],
            "role": r["role"], "create_time": r["create_time"], "update_time": r["update_time"],
            "created_by": r.get("created_by")}


def groups_tree(group_id=None):
    groups = db.q("SELECT * FROM map_groups" + (" WHERE id=?" if group_id else "") + " ORDER BY create_time",
                  (group_id,) if group_id else ())
    out = []
    for g in groups:
        els = [element_out(e) for e in db.q("SELECT * FROM map_elements WHERE group_id=? ORDER BY create_time", (g["id"],))]
        out.append({"id": g["id"], "name": g["name"], "type": g["type"], "is_lock": bool(g["is_lock"]),
                    "create_time": g["create_time"], "elements": els})
    return out


# ---------------------------------------------------------------- operasi elemen (dipakai pilot & command center)

def create_element(group_id, body: dict, actor: str):
    if not db.q("SELECT 1 FROM map_groups WHERE id=?", (group_id,), one=True):
        raise ValueError("group tidak ditemukan")
    eid = body.get("id") or str(uuid.uuid4())
    t = int(body.get("create_time") or now_ms())
    db.x("INSERT OR REPLACE INTO map_elements(id,group_id,name,description,resource,obj_type,oper_type,role,created_by,create_time,update_time) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (eid, group_id, body.get("name") or "", body.get("description") or "", json.dumps(body.get("resource") or {}),
          int(body.get("obj_type") or 0), int(body.get("oper_type") or 0), int(body.get("role") or 0), actor, t, now_ms()))
    el = element_out(db.q("SELECT * FROM map_elements WHERE id=?", (eid,), one=True))
    _broadcast("map_element_create", el)
    return el


def update_element(eid, body: dict, actor: str):
    r = db.q("SELECT * FROM map_elements WHERE id=?", (eid,), one=True)
    if not r:
        raise KeyError("elemen tidak ditemukan")
    res = db.jload(r["resource"], {})
    if body.get("content") is not None:
        res["content"] = body["content"]
    if body.get("resource") is not None:
        res = body["resource"]
    db.x("UPDATE map_elements SET name=?, description=?, resource=?, obj_type=?, oper_type=?, role=?, group_id=?, update_time=? WHERE id=?",
         (body.get("name", r["name"]), body.get("description", r["description"]), json.dumps(res),
          int(body.get("obj_type", r["obj_type"]) or 0), int(body.get("oper_type", r["oper_type"]) or 0),
          int(body.get("role", r["role"]) or 0), body.get("group_id") or r["group_id"], now_ms(), eid))
    el = element_out(db.q("SELECT * FROM map_elements WHERE id=?", (eid,), one=True))
    _broadcast("map_element_update", el)
    return el


def delete_element(eid, actor: str):
    r = db.q("SELECT * FROM map_elements WHERE id=?", (eid,), one=True)
    if not r:
        raise KeyError("elemen tidak ditemukan")
    db.x("DELETE FROM map_elements WHERE id=?", (eid,))
    _broadcast("map_element_delete", {"id": eid, "group_id": r["group_id"]})
    return {"id": eid}


def _broadcast(biz_code, data):
    push_pilots({"bizId": str(uuid.uuid4()), "biz_code": biz_code, "version": "1.0", "timestamp": now_ms(),
                 "devSn": "", "data": data})
    bridge.emit({"type": "map_element", "action": biz_code.replace("map_element_", ""), "element": data})


# ---------------------------------------------------------------- WebSocket pilot

def push_pilots(msg: dict):
    txt = json.dumps(msg, default=str)
    for ws, info in list(pilot_sockets.items()):
        def put(q=info["queue"]):
            if not q.full():
                q.put_nowait(txt)
        try:
            info["loop"].call_soon_threadsafe(put)
        except Exception:
            pilot_sockets.pop(ws, None)


async def serve_pilot_ws(websocket, token: str):
    p = security.resolve_token(token) if token else None
    if not p:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=500)
    pilot_sockets[websocket] = {"loop": loop, "queue": queue, "user": p.name}
    try:
        async def sender():
            while True:
                await websocket.send_text(await queue.get())

        async def receiver():
            while True:
                await websocket.receive_text()   # app tidak wajib mengirim apa pun; abaikan

        await asyncio.gather(sender(), receiver())
    except Exception:
        pass
    finally:
        pilot_sockets.pop(websocket, None)


def topology():
    """Daftar perangkat untuk app pilot (format tsa.DeviceTopoRsp)."""
    lst = []
    for gw, info in list(bridge.gateways.items()):
        online = time.time() - info["last_seen"] < 15
        topo = info.get("topo") or {}
        parent = {"sn": gw, "online_status": online, "device_callsign": gw, "user_callsign": "", "user_id": "",
                  "device_model": {"domain": str(topo.get("domain", 2)), "type": str(topo.get("type", "")),
                                   "sub_type": str(topo.get("sub_type", 0)),
                                   "key": f"{topo.get('domain', 2)}-{topo.get('type', '')}-{topo.get('sub_type', 0)}"},
                  "icon_urls": {}}
        hosts = []
        for sd in topo.get("sub_devices") or []:
            hosts.append({"sn": sd.get("sn"), "online_status": online, "device_callsign": sd.get("sn"),
                          "user_callsign": "", "user_id": "", "icon_urls": {},
                          "device_model": {"domain": str(sd.get("domain", 0)), "type": str(sd.get("type", "")),
                                           "sub_type": str(sd.get("sub_type", 0)),
                                           "key": f"{sd.get('domain', 0)}-{sd.get('type', '')}-{sd.get('sub_type', 0)}"}})
        lst.append({"parents": [parent], "hosts": hosts})
    return {"list": lst}


def _sa_loop():
    """Situational awareness: dorong posisi semua drone ke semua app pilot tiap 1 detik."""
    while True:
        try:
            if pilot_sockets:
                for gw, info in list(bridge.gateways.items()):
                    sn = info.get("drone_sn")
                    d = (bridge.osd.get(sn) or {}).get("data") or {}
                    if not d:
                        continue
                    push_pilots({"bizId": str(uuid.uuid4()), "biz_code": "device_osd", "version": "1.0",
                                 "timestamp": now_ms(), "data": {"sn": sn, "host": {
                                     "latitude": d.get("latitude"), "longitude": d.get("longitude"),
                                     "height": d.get("height"), "attitude_head": d.get("attitude_head"),
                                     "elevation": d.get("elevation"), "horizontal_speed": d.get("horizontal_speed"),
                                     "vertical_speed": d.get("vertical_speed")}}})
        except Exception:
            pass
        time.sleep(1)


def _on_status(gw, online):
    push_pilots({"biz_code": "device_update_topo", "version": "1.0", "timestamp": now_ms(), "data": {}})


def start():
    ensure_groups()
    bridge.status_hooks.append(_on_status)
    threading.Thread(target=_sa_loop, daemon=True).start()
