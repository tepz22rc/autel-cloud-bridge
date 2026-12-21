"""Jembatan MQTT ke remote (Autel Cloud API).

- Menyimpan status perangkat (remote = gateway, drone = sub-device) dan telemetri terakhir
- Mengirim service dan menunggu services_reply (dicocokkan lewat tid)
- Menangani event/request: status, HMS, progres, upload media, kredensial storage
- Loop DRC (joystick) 10 Hz + heartbeat
- Menyebarkan semua kejadian ke subscriber (WebSocket)
"""
import json
import threading
import time
import uuid
from collections import deque

import paho.mqtt.client as mqtt

import config
import db
import hms

lock = threading.RLock()
gateways = {}      # gw -> {drone_sn, last_seen, topo, online_since}
osd = {}           # sn -> {"data", "t"}
state = {}         # sn -> merged state
progress = {}      # gw -> {"method","data","t"}
controllers = {}   # gw -> {"flight": label, "payload": label, "t"}
live = {}          # gw -> {"video_id","lens","quality","urls","t"}
active_alerts = {} # gw -> {code: alert_id}
log = deque(maxlen=1000)
_log_seq = 0
_pending = {}      # tid -> {"event","reply"}
_subscribers = set()
progress_hooks = []   # fungsi(gw, method, data) dipanggil untuk setiap event progres (dipakai sequencer rute)
status_hooks = []     # fungsi(gw, online:bool) saat remote online/berubah topologi (dipakai situational awareness)
detections = {}       # gw -> hasil target recognition terakhir
connected = False

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"acc-bridge-{uuid.uuid4().hex[:6]}")


def now_ms():
    return int(time.time() * 1000)


# ---------------------------------------------------------------- pub/sub ke WebSocket

def subscribe(cb):
    _subscribers.add(cb)


def unsubscribe(cb):
    _subscribers.discard(cb)


def emit(msg: dict):
    for cb in list(_subscribers):
        try:
            cb(msg)
        except Exception:
            pass


def add_log(direction, topic, payload):
    global _log_seq
    with lock:
        _log_seq += 1
        entry = {"n": _log_seq, "t": time.time(), "dir": direction, "topic": topic,
                 "method": payload.get("method") if isinstance(payload, dict) else None, "payload": payload}
        log.append(entry)
    emit({"type": "log", "entry": entry})


def make_msg(method, data, bid=None, tid=None, gateway=None):
    m = {"tid": tid or str(uuid.uuid4()), "bid": bid or str(uuid.uuid4()),
         "timestamp": now_ms(), "method": method, "data": data}
    if gateway:
        m["gateway"] = gateway
    return m


def publish(topic, payload, log_it=True):
    client.publish(topic, json.dumps(payload), qos=1 if log_it else 0)
    if log_it:
        add_log("out", topic, payload)


# ---------------------------------------------------------------- perintah dengan balasan

def call(gw, method, data=None, channel="services", wait=True, timeout=None):
    """Kirim service ke remote. Return dict {sent, tid, result, reply} (result None = tidak ada balasan)."""
    msg = make_msg(method, data if data is not None else {}, gateway=gw)
    ev = threading.Event()
    if wait:
        _pending[msg["tid"]] = {"event": ev, "reply": None}
    publish(f"thing/product/{gw}/{channel}", msg)
    if not wait:
        return {"sent": True, "tid": msg["tid"], "result": None, "reply": None}
    ok = ev.wait(timeout or config.REPLY_TIMEOUT)
    rec = _pending.pop(msg["tid"], {})
    reply = rec.get("reply")
    result = None
    if reply is not None:
        d = reply.get("data") or {}
        result = d.get("result", 0) if isinstance(d, dict) else 0
    return {"sent": True, "tid": msg["tid"], "result": result, "reply": reply, "timeout": not ok}


def _resolve_pending(p):
    tid = p.get("tid")
    if tid in _pending:
        _pending[tid]["reply"] = p
        _pending[tid]["event"].set()


# ---------------------------------------------------------------- handler MQTT

def on_connect(c, userdata, flags, reason_code, properties):
    global connected
    connected = not reason_code.is_failure
    for t in ["sys/product/+/status", "thing/product/+/osd", "thing/product/+/state",
              "thing/product/+/events", "thing/product/+/requests", "thing/product/+/services_reply",
              "thing/product/+/property/set_reply", "thing/product/+/drc/up"]:
        c.subscribe(t, qos=1)
    emit({"type": "broker", "connected": connected})


def on_disconnect(c, userdata, flags, reason_code, properties):
    global connected
    connected = False
    emit({"type": "broker", "connected": False})


def drone_position(gw):
    sn = (gateways.get(gw) or {}).get("drone_sn")
    d = (osd.get(sn) or {}).get("data") or {}
    la, lo = d.get("latitude"), d.get("longitude")
    if isinstance(la, (int, float)) and isinstance(lo, (int, float)) and not (la == 0 and lo == 0):
        return la, lo
    return None


def gw_of(sn):
    if sn in gateways:
        return sn
    for g, info in gateways.items():
        if info.get("drone_sn") == sn:
            return g
    return None


def on_message(c, userdata, m):
    try:
        p = json.loads(m.payload.decode("utf-8"))
    except Exception:
        add_log("in", m.topic, {"raw": m.payload[:500].decode("utf-8", "replace")})
        return
    parts = m.topic.split("/")
    sn, kind = parts[2], "/".join(parts[3:])
    try:
        if kind == "osd":
            return _on_osd(sn, p)
        if kind == "drc/up":
            return _on_drc_up(sn, p)
        if not (kind == "state" and p.get("method") == "target_detect_result_report"):
            add_log("in", m.topic, p)   # hasil deteksi AI (sering) tidak dicatat di log
        if parts[0] == "sys" and kind == "status":
            _on_status(sn, p)
        elif kind == "state":
            if p.get("method") == "target_detect_result_report":
                # Hasil AI target recognition dikirim lewat topic state
                g = gw_of(sn) or sn
                with lock:
                    detections[g] = {"data": p.get("data", {}), "t": time.time()}
                emit({"type": "detection", "gateway": g, "data": p.get("data", {})})
                return
            with lock:
                state.setdefault(sn, {}).update(p.get("data", {}))
            emit({"type": "state", "sn": sn, "gateway": gw_of(sn), "data": p.get("data", {})})
        elif kind in ("services_reply", "property/set_reply"):
            _resolve_pending(p)
            emit({"type": "reply", "gateway": sn, "method": p.get("method"), "data": p.get("data"), "tid": p.get("tid")})
        elif kind == "events":
            _on_event(sn, p)
        elif kind == "requests":
            _on_request(sn, p)
    except Exception as e:
        add_log("sys", m.topic, {"error": f"handler: {e}"})


def _on_osd(sn, p):
    data = p.get("data", {})
    t = time.time()
    with lock:
        osd[sn] = {"data": data, "t": t}
        g = gw_of(sn)
        if g:
            gateways[g]["last_seen"] = t
    emit({"type": "telemetry", "sn": sn, "gateway": g, "data": data, "t": t})


def _on_status(gw, p):
    data = p.get("data", {})
    subs = data.get("sub_devices") or []
    with lock:
        prev = gateways.get(gw, {})
        gateways[gw] = {"drone_sn": subs[0].get("sn") if subs else None, "last_seen": time.time(),
                        "topo": data, "online_since": prev.get("online_since") or time.time()}
    publish(f"sys/product/{gw}/status_reply",
            make_msg(p.get("method", "update_topo"), {"result": 0}, bid=p.get("bid"), tid=p.get("tid")))
    emit({"type": "device", "gateway": gw, "info": gateways[gw]})
    for h in list(status_hooks):
        try:
            h(gw, True)
        except Exception:
            pass


def _reply_event(gw, p):
    if p.get("need_reply") == 1:
        publish(f"thing/product/{gw}/events_reply",
                make_msg(p.get("method"), {"result": 0}, bid=p.get("bid"), tid=p.get("tid")))


def _on_event(gw, p):
    method, data = p.get("method"), p.get("data", {}) or {}
    if isinstance(data, dict) and data.get("result") not in (None, 0):
        import errors
        data["result_text"] = errors.describe(data.get("result"))
    if method in ("fly_to_point_progress", "takeoff_to_point_progress", "flighttask_progress"):
        with lock:
            progress[gw] = {"method": method, "data": data, "t": time.time()}
        if method == "flighttask_progress":
            out = data.get("output", {}) or {}
            fid = (out.get("ext") or {}).get("flight_id")
            if fid:
                db.x("UPDATE mission_runs SET status=?, progress=?, updated=? WHERE flight_id=?",
                     (out.get("status"), json.dumps(data), time.time(), fid))
        emit({"type": "progress", "gateway": gw, "method": method, "data": data})
        for h in list(progress_hooks):
            try:
                h(gw, method, data)
            except Exception:
                pass
    elif method == "hms":
        _on_hms(gw, data)
    elif method == "file_upload_callback":
        f = data.get("file", {}) or {}
        db.x("INSERT INTO media(ts,gateway,flight_id,object_key,name,path,metadata,raw) VALUES(?,?,?,?,?,?,?,?)",
             (time.time(), gw, (f.get("ext") or {}).get("flight_id"), f.get("object_key"), f.get("name"),
              f.get("path"), json.dumps(f.get("metadata")), json.dumps(data)))
        emit({"type": "media", "gateway": gw, "file": f})
    elif method == "target_detect_result_report":
        emit({"type": "detection", "gateway": gw, "data": data})
    else:
        emit({"type": "event", "gateway": gw, "method": method, "data": data})
    _reply_event(gw, p)


def _on_hms(gw, data):
    items = data.get("list") or []
    now = time.time()
    seen = set()
    with lock:
        act = active_alerts.setdefault(gw, {})
    for it in items:
        code = str(it.get("code"))
        key = f"{it.get('device_type')}|{code}"
        seen.add(key)
        if key in act:
            continue
        text = hms.translate(code, it.get("device_type")) or f"Kode HMS {code}"
        aid = db.x("INSERT INTO alerts(ts,gateway,code,level,module,device_type,in_the_sky,text,raw) VALUES(?,?,?,?,?,?,?,?,?)",
                   (now, gw, code, it.get("level"), it.get("module"), it.get("device_type"),
                    it.get("in_the_sky"), text, json.dumps(it)))
        act[key] = aid
        emit({"type": "alert", "gateway": gw, "id": aid, "code": code, "level": it.get("level"), "text": text})
    # Kode yang tidak muncul lagi berarti sudah teratasi
    for key in list(act):
        if key not in seen:
            db.x("UPDATE alerts SET cleared=? WHERE id=?", (now, act.pop(key)))
            emit({"type": "alert_cleared", "gateway": gw, "key": key})


def _on_request(gw, p):
    method = p.get("method")
    if method == "storage_config_get":
        out = {
            "bucket": config.S3_BUCKET,
            "credentials": {"access_key_id": config.S3_UPLOAD_KEY, "access_key_secret": config.S3_UPLOAD_SECRET,
                            "expire": 3600, "security_token": ""},
            "endpoint": config.S3_PUBLIC_ENDPOINT, "provider": "minio", "region": config.S3_REGION,
            "object_key_prefix": f"{gw}/{time.strftime('%Y%m%d')}",
        }
        publish(f"thing/product/{gw}/requests_reply",
                make_msg(method, {"result": 0, "output": out}, bid=p.get("bid"), tid=p.get("tid")))


# ---------------------------------------------------------------- DRC (kendali real-time)

class DRCSession:
    def __init__(self, gw, owner):
        self.gw, self.owner = gw, owner
        self.stick = {"x": 0.0, "y": 0.0, "h": 0.0, "w": 0.0}
        self.stick_t = 0.0
        self.seq = 0
        self.hb_seq = 0
        self.running = True
        self.last_up = None
        self.latency_ms = None
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def set_stick(self, x, y, h, w):
        lim = config.LIMIT_MAX_SPEED
        clamp = lambda v, lo, hi: max(lo, min(hi, float(v or 0)))
        self.stick = {"x": clamp(x, -lim, lim), "y": clamp(y, -lim, lim), "h": clamp(h, -4, 5), "w": clamp(w, -90, 90)}
        self.stick_t = time.time()

    def _loop(self):
        last_hb = 0
        while self.running:
            t = time.time()
            # Stik dianggap dilepas bila tidak ada update 0,4 detik (mis. koneksi operator putus) -> kecepatan 0
            s = self.stick if t - self.stick_t < 0.4 else {"x": 0.0, "y": 0.0, "h": 0.0, "w": 0.0}
            self.seq += 1
            publish(f"thing/product/{self.gw}/drc/down",
                    {"method": "drone_control", "data": {"seq": self.seq, "x": s["x"], "y": s["y"], "h": s["h"], "w": s["w"], "freq": 10}},
                    log_it=False)
            if t - last_hb >= 1.0:
                self.hb_seq += 1
                publish(f"thing/product/{self.gw}/drc/down",
                        {"method": "heart_beat", "data": {"seq": self.hb_seq, "timestamp": now_ms()}}, log_it=False)
                last_hb = t
            time.sleep(0.1)

    def stop(self):
        self.running = False


drc_sessions = {}  # gw -> DRCSession


def _on_drc_up(gw, p):
    method, data = p.get("method"), p.get("data", {}) or {}
    s = drc_sessions.get(gw)
    if method == "heart_beat" and s and isinstance(data, dict) and data.get("timestamp"):
        s.latency_ms = max(0, now_ms() - int(data["timestamp"]))
        s.last_up = time.time()
        emit({"type": "drc", "gateway": gw, "latency_ms": s.latency_ms})
    elif method == "drone_control":
        if s:
            s.last_up = time.time()
        if isinstance(data, dict) and data.get("result"):
            emit({"type": "drc", "gateway": gw, "error": data.get("result")})
    else:
        add_log("in", f"thing/product/{gw}/drc/up", p)
        if method == "drone_emergency_stop":
            emit({"type": "drc", "gateway": gw, "emergency_stop": data})
        elif method == "hsi_info_push":
            emit({"type": "hsi", "gateway": gw, "data": data})
        elif method == "joystick_invalid_notify":
            emit({"type": "drc", "gateway": gw, "invalid": data})


def drc_start(gw, owner):
    drc_stop(gw)
    drc_sessions[gw] = DRCSession(gw, owner)
    return drc_sessions[gw]


def drc_stop(gw):
    s = drc_sessions.pop(gw, None)
    if s:
        s.stop()


# ---------------------------------------------------------------- start

def start():
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    client.reconnect_delay_set(min_delay=1, max_delay=10)

    def run():
        while True:
            try:
                client.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
                client.loop_forever(retry_first_connection=True)
            except Exception as e:
                add_log("sys", "mqtt", {"error": str(e)})
                time.sleep(3)

    threading.Thread(target=run, daemon=True).start()


def snapshot():
    with lock:
        return {
            "broker_connected": connected,
            "now": time.time(),
            "gateways": {g: {**i, "online": time.time() - i["last_seen"] < 15} for g, i in gateways.items()},
            "osd": osd, "state": state, "progress": progress, "controllers": controllers, "live": live,
            "drc": {g: {"owner": s.owner, "latency_ms": s.latency_ms} for g, s in drc_sessions.items()},
        }
