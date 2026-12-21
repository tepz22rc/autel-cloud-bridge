"""Autel Bridge – layanan API (tanpa UI) yang membungkus Autel Cloud API.

Dipakai oleh: sistem command center dan Field Dashboard (aplikasi uji lapangan terpisah).
Dokumentasi interaktif: /api/docs  (OpenAPI: /api/openapi.json)
"""
import asyncio
import json
import math
import os
import time
import uuid
from datetime import timedelta
from typing import List, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

import bridge
import config
import db
import hms
import mapshare
import routes
import security
import errors
import wpml
from security import Principal, need

BASE = os.path.dirname(__file__)
WAYLINE_DIR = os.path.join(config.DATA_DIR, "waylines")

TAGS = [
    {"name": "auth", "description": "Login dan identitas"},
    {"name": "devices", "description": "Remote (gateway) dan drone: status & telemetri"},
    {"name": "flight", "description": "Hak kendali, takeoff, terbang ke titik, STOP, RTH"},
    {"name": "camera", "description": "Kamera, zoom, gimbal"},
    {"name": "live", "description": "Live streaming video"},
    {"name": "drc", "description": "Kendali real-time (joystick)"},
    {"name": "missions", "description": "Misi waypoint (WPML)"},
    {"name": "media", "description": "Foto/video yang di-upload remote"},
    {"name": "alerts", "description": "Peringatan kesehatan (HMS)"},
    {"name": "routes", "description": "Rute multi-titik saat drone di udara (sequencer flyto)"},
    {"name": "ai", "description": "AI target recognition"},
    {"name": "map", "description": "Map elements: marker bersama command center ⇄ pilot"},
    {"name": "admin", "description": "Pengguna, API key, audit, perintah mentah"},
    {"name": "pilot-app", "description": "Endpoint yang dipanggil app remote (Map Elements & Situational Awareness, eksperimental)"},
]

app = FastAPI(title="Autel Bridge API", version="1.0.0", docs_url="/api/docs",
              redoc_url="/api/redoc", openapi_url="/api/openapi.json", openapi_tags=TAGS,
              description="API umum untuk menghubungkan command center dengan drone Autel (EVO Max) lewat Cloud API. "
                          "Autentikasi: header `X-API-Key: <key>` (integrasi sistem) atau `Authorization: Bearer <token>` (login pengguna).")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    db.conn()
    security.ensure_admin()
    os.makedirs(WAYLINE_DIR, exist_ok=True)
    hms.load_async()
    bridge.start()
    mapshare.start()


@app.get("/", include_in_schema=False)
def index():
    return {"service": "Autel Bridge API", "version": app.version, "docs": "/api/docs", "openapi": "/api/openapi.json",
            "health": "/api/v1/health"}


@app.get("/api/v1/errors", tags=["devices"])
def error_codes(code: Optional[int] = None, p: Principal = Depends(security.current)):
    """Kamus kode error Autel. ?code=319022 untuk satu kode."""
    if code is not None:
        return {"code": code, "text": errors.describe(code)}
    return {"count": len(errors.CODES), "codes": errors.CODES}


@app.get("/api/v1/health", tags=["devices"])
def health():
    """Cek kesehatan layanan tanpa autentikasi (untuk monitoring / load balancer)."""
    return {"status": "ok", "broker_connected": bridge.connected, "devices_online":
            sum(1 for i in bridge.gateways.values() if time.time() - i["last_seen"] < 15), "time": time.time()}


@app.get("/files/wayline/{name}", include_in_schema=False)
def wayline_file(name: str):
    # Diunduh remote saat flighttask_prepare. Nama file = flight_id (UUID acak).
    safe = os.path.basename(name)
    path = os.path.join(WAYLINE_DIR, safe)
    if not os.path.exists(path):
        raise HTTPException(404)
    return FileResponse(path, media_type="application/octet-stream", filename=safe)


# ================================================================= helpers

def ip_of(req: Request):
    return req.client.host if req and req.client else None


def device(gw: str):
    if gw not in bridge.gateways:
        raise HTTPException(404, f"Remote {gw} tidak dikenal / belum pernah online")
    return bridge.gateways[gw]


def drone_pos(gw):
    sn = device(gw).get("drone_sn")
    d = (bridge.osd.get(sn) or {}).get("data") or {}
    la, lo = d.get("latitude"), d.get("longitude")
    if isinstance(la, (int, float)) and isinstance(lo, (int, float)) and not (la == 0 and lo == 0):
        return la, lo
    return None


def payload_index(gw, given=None):
    if given:
        return given
    sn = device(gw).get("drone_sn")
    d = (bridge.osd.get(sn) or {}).get("data") or {}
    for k in d:
        parts = k.split("-")
        if len(parts) == 3 and all(x.isdigit() for x in parts):
            return k
    raise HTTPException(400, "payload_index kamera belum terdeteksi dari telemetri; kirim di body")


def haversine(a, b, c, d):
    r = math.pi / 180
    h = math.sin((c - a) * r / 2) ** 2 + math.cos(a * r) * math.cos(c * r) * math.sin((d - b) * r / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def check_flight_lock(p: Principal, gw: str, takeover=False):
    c = bridge.controllers.get(gw, {}).get("flight")
    if c and c != p.label() and not takeover:
        raise HTTPException(409, f"Kendali terbang sedang dipegang oleh '{c}'. Kirim takeover=true untuk mengambil alih.")


def run(p: Principal, req: Request, gw: str, action: str, method: str, data=None, channel="services", wait=True):
    device(gw)
    if not bridge.connected:
        raise HTTPException(503, "Server belum terhubung ke broker MQTT")
    r = bridge.call(gw, method, data if data is not None else {}, channel=channel, wait=wait)
    res = "timeout" if r.get("timeout") else (f"result={r['result']}" if r["result"] is not None else "sent")
    db.audit(p.label(), p.kind, action, gw, {"method": method, "data": data}, res, ip_of(req))
    out = {"ok": (r["result"] == 0) if wait else True, "method": method, "tid": r["tid"], "result": r["result"],
           "timeout": bool(r.get("timeout")), "reply": (r.get("reply") or {}).get("data"),
           "result_text": errors.describe(r["result"])}
    return out


def ensure_ok(out):
    if out["timeout"]:
        raise HTTPException(504, {"message": "Remote tidak membalas dalam batas waktu", **out})
    if out["result"] not in (0, None):
        raise HTTPException(502, {"message": f"Remote menolak perintah ({errors.label(out['result'])})", **out})
    return out


# ================================================================= auth

class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/v1/auth/login", tags=["auth"])
def login(body: LoginIn, req: Request):
    u = db.q("SELECT * FROM users WHERE username=? AND active=1", (body.username,), one=True)
    if not u or not security.check_pw(body.password, u["pw_hash"]):
        db.audit(body.username, "user", "login_failed", ip=ip_of(req))
        raise HTTPException(401, "Username atau password salah")
    db.audit(u["username"], "user", "login", ip=ip_of(req))
    return {"token": security.make_token(u["username"], u["role"]), "username": u["username"], "role": u["role"],
            "expires_in": config.JWT_HOURS * 3600}


@app.get("/api/v1/auth/me", tags=["auth"])
def me(p: Principal = Depends(security.current)):
    return {"name": p.name, "role": p.role, "kind": p.kind}


# ================================================================= system & devices

@app.get("/api/v1/system", tags=["devices"])
def system(p: Principal = Depends(security.current)):
    return {"broker_connected": bridge.connected, "hms_dictionary": hms.ready(), "public_host": config.PUBLIC_HOST,
            "limits": {"max_height": config.LIMIT_MAX_HEIGHT, "max_distance": config.LIMIT_MAX_DISTANCE,
                       "max_speed": config.LIMIT_MAX_SPEED},
            "rc_connection": {"mqtt_host": config.PUBLIC_HOST, "mqtt_port": 1883},
            "video": {"hls": config.HLS_BASE, "webrtc": config.WEBRTC_BASE, "rtsp": config.RTSP_BASE}}


def device_summary(gw):
    info = bridge.gateways[gw]
    sn = info.get("drone_sn")
    d = (bridge.osd.get(sn) or {}).get("data") or {}
    rc = (bridge.osd.get(gw) or {}).get("data") or {}
    pos = drone_pos(gw)
    return {
        "gateway_sn": gw, "drone_sn": sn, "online": time.time() - info["last_seen"] < 15,
        "last_seen": info["last_seen"], "drone_connected": bool(sn),
        "position": {"lat": pos[0], "lon": pos[1], "height": d.get("height"), "elevation": d.get("elevation")} if pos else None,
        "attitude": {"heading": d.get("attitude_head"), "pitch": d.get("attitude_pitch"), "roll": d.get("attitude_roll")},
        "speed": {"horizontal": d.get("horizontal_speed"), "vertical": d.get("vertical_speed")},
        "battery": {"drone": (d.get("battery") or {}).get("capacity_percent", d.get("capacity_percent")),
                    "remote": rc.get("capacity_percent")},
        "controller": bridge.controllers.get(gw, {}),
        "live": bridge.live.get(gw),
        "drc": {"active": gw in bridge.drc_sessions,
                "owner": getattr(bridge.drc_sessions.get(gw), "owner", None),
                "latency_ms": getattr(bridge.drc_sessions.get(gw), "latency_ms", None)},
        "task": bridge.progress.get(gw),
        "route": routes.active[gw].info() if gw in routes.active else None,
    }


@app.get("/api/v1/devices", tags=["devices"])
def list_devices(p: Principal = Depends(security.current)):
    return [device_summary(g) for g in list(bridge.gateways)]


@app.get("/api/v1/devices/{gw}", tags=["devices"])
def get_device(gw: str, p: Principal = Depends(security.current)):
    device(gw)
    return device_summary(gw)


@app.get("/api/v1/devices/{gw}/telemetry", tags=["devices"])
def telemetry(gw: str, p: Principal = Depends(security.current)):
    info = device(gw)
    sn = info.get("drone_sn")
    return {"gateway_sn": gw, "drone_sn": sn, "drone": bridge.osd.get(sn), "remote": bridge.osd.get(gw),
            "drone_state": bridge.state.get(sn), "remote_state": bridge.state.get(gw)}


@app.get("/api/v1/telemetry.geojson", tags=["devices"])
def geojson(p: Principal = Depends(security.current)):
    feats = []
    for g in list(bridge.gateways):
        s = device_summary(g)
        if s["position"]:
            feats.append({"type": "Feature",
                          "geometry": {"type": "Point", "coordinates": [s["position"]["lon"], s["position"]["lat"], s["position"]["height"]]},
                          "properties": {k: s[k] for k in ("gateway_sn", "drone_sn", "online", "attitude", "speed", "battery")}})
    return {"type": "FeatureCollection", "features": feats}


@app.get("/api/v1/logs", tags=["devices"])
def logs(since: int = 0, p: Principal = Depends(need("pilot"))):
    with bridge.lock:
        return [e for e in bridge.log if e["n"] > since][-300:]


# ================================================================= flight

class Takeover(BaseModel):
    takeover: bool = False


class PayloadGrab(BaseModel):
    payload_index: Optional[str] = None
    takeover: bool = False


class Target(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    height: float = Field(..., ge=2, description="meter, relatif titik takeoff")
    speed: float = Field(5, ge=1, le=15, description="m/s")
    takeover: bool = False


def validate_target(gw, t: Target, require_pos=True):
    if t.height > config.LIMIT_MAX_HEIGHT:
        raise HTTPException(400, f"Tinggi melebihi batas {config.LIMIT_MAX_HEIGHT} m")
    if t.speed > config.LIMIT_MAX_SPEED:
        raise HTTPException(400, f"Kecepatan melebihi batas {config.LIMIT_MAX_SPEED} m/s")
    pos = drone_pos(gw)
    if not pos:
        if require_pos:
            raise HTTPException(409, "Posisi GPS drone belum valid")
        return None
    dist = haversine(pos[0], pos[1], t.lat, t.lon)
    if dist > config.LIMIT_MAX_DISTANCE:
        raise HTTPException(400, f"Target {dist:.0f} m dari drone, melebihi batas {config.LIMIT_MAX_DISTANCE:.0f} m")
    return dist


@app.post("/api/v1/devices/{gw}/authority/flight", tags=["flight"])
def grab_flight(gw: str, body: Takeover, req: Request, p: Principal = Depends(need("pilot"))):
    check_flight_lock(p, gw, body.takeover)
    out = run(p, req, gw, "authority_flight", "flight_authority_grab", {})
    if out["result"] == 0:
        bridge.controllers.setdefault(gw, {})["flight"] = p.label()
        bridge.controllers[gw]["t"] = time.time()
        bridge.emit({"type": "controller", "gateway": gw, "controllers": bridge.controllers[gw]})
    return out


@app.post("/api/v1/devices/{gw}/authority/payload", tags=["flight"])
def grab_payload(gw: str, body: PayloadGrab, req: Request, p: Principal = Depends(need("pilot"))):
    out = run(p, req, gw, "authority_payload", "payload_authority_grab", {"payload_index": payload_index(gw, body.payload_index)})
    if out["result"] == 0:
        bridge.controllers.setdefault(gw, {})["payload"] = p.label()
        bridge.emit({"type": "controller", "gateway": gw, "controllers": bridge.controllers[gw]})
    return out


@app.post("/api/v1/devices/{gw}/authority/release", tags=["flight"])
def release(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    """Melepas kunci kendali di sisi server (agar operator lain bisa memerintah). Tidak mengirim perintah ke drone."""
    device(gw)
    c = bridge.controllers.pop(gw, {})
    db.audit(p.label(), p.kind, "authority_release", gw, c, None, ip_of(req))
    bridge.emit({"type": "controller", "gateway": gw, "controllers": {}})
    return {"ok": True}


@app.post("/api/v1/devices/{gw}/takeoff", tags=["flight"])
def takeoff(gw: str, t: Target, req: Request, p: Principal = Depends(need("pilot"))):
    """Takeoff otomatis dari darat lalu terbang ke titik target dan hover."""
    check_flight_lock(p, gw, t.takeover)
    validate_target(gw, t)
    routes.cancel(gw, send_stop=False, reason="diganti perintah takeoff manual")
    return run(p, req, gw, "takeoff", "takeoff_to_point",
               {"flight_id": str(uuid.uuid4()), "target_latitude": t.lat, "target_longitude": t.lon,
                "target_height": t.height, "max_speed": int(round(t.speed))})


@app.post("/api/v1/devices/{gw}/flyto", tags=["flight"])
def flyto(gw: str, t: Target, req: Request, p: Principal = Depends(need("pilot"))):
    """Terbang ke satu titik saat drone sudah di udara."""
    check_flight_lock(p, gw, t.takeover)
    validate_target(gw, t)
    routes.cancel(gw, send_stop=False, reason="diganti perintah flyto manual")
    return run(p, req, gw, "flyto", "fly_to_point",
               {"fly_to_id": str(uuid.uuid4()), "max_speed": int(round(t.speed)),
                "points": [{"latitude": t.lat, "longitude": t.lon, "height": t.height}]})


@app.post("/api/v1/devices/{gw}/flyto/stop", tags=["flight"])
def flyto_stop(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    """STOP: hentikan flyto/rute, drone hover. Selalu diizinkan untuk pilot mana pun (keselamatan)."""
    routes.cancel(gw, send_stop=False, reason="STOP")
    return run(p, req, gw, "flyto_stop", "fly_to_point_stop", {})


@app.post("/api/v1/devices/{gw}/rth", tags=["flight"])
def rth(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    """Pulang ke titik home dan mendarat. Selalu diizinkan untuk pilot mana pun (keselamatan)."""
    routes.cancel(gw, send_stop=False, reason="RTH")
    return run(p, req, gw, "rth", "return_home", {})


@app.post("/api/v1/devices/{gw}/rth/cancel", tags=["flight"])
def rth_cancel(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    check_flight_lock(p, gw)
    return run(p, req, gw, "rth_cancel", "return_home_cancel", {})


# ================================================================= camera

class CamBase(BaseModel):
    payload_index: Optional[str] = None


class Zoom(CamBase):
    factor: float = Field(..., ge=2, le=200)
    camera_type: Literal["zoom", "wide", "ir"] = "zoom"


class ZoomCont(CamBase):
    action: Literal["in", "out", "stop"]
    camera_type: Literal["zoom", "wide", "ir"] = "zoom"


class GimbalMove(CamBase):
    pitch_speed: float = 0
    yaw_speed: float = 0
    locked: bool = False


class GimbalReset(CamBase):
    mode: Literal["center", "down", "yaw_center", "down45"] = "center"


class LookAt(BaseModel):
    lat: float
    lon: float
    height: float = Field(2, ge=2)


@app.post("/api/v1/devices/{gw}/camera/photo", tags=["camera"])
def photo(gw: str, body: CamBase, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "camera_photo", "camera_photo_take", {"payload_index": payload_index(gw, body.payload_index)})


@app.post("/api/v1/devices/{gw}/camera/record/{action}", tags=["camera"])
def record(gw: str, action: Literal["start", "stop"], body: CamBase, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, f"camera_record_{action}", f"camera_recording_{action}", {"payload_index": payload_index(gw, body.payload_index)})


@app.post("/api/v1/devices/{gw}/camera/zoom", tags=["camera"])
def zoom(gw: str, body: Zoom, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "camera_zoom", "camera_focal_length_set",
               {"payload_index": payload_index(gw, body.payload_index), "camera_type": body.camera_type, "zoom_factor": body.factor})


@app.post("/api/v1/devices/{gw}/camera/zoom/continuous", tags=["camera"])
def zoom_cont(gw: str, body: ZoomCont, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "camera_zoom_continuous", "camera_focal_length_drag",
               {"payload_index": payload_index(gw, body.payload_index), "camera_type": body.camera_type,
                "zoom_type": {"out": 0, "in": 1, "stop": 2}[body.action]}, wait=False)


@app.post("/api/v1/devices/{gw}/gimbal/move", tags=["camera"])
def gimbal_move(gw: str, body: GimbalMove, req: Request, p: Principal = Depends(need("pilot"))):
    """Gerak gimbal dengan kecepatan (°/s). yaw_speed hanya bekerja bila locked=true (badan drone ikut berputar). Kirim 0 untuk berhenti."""
    return run(p, req, gw, "gimbal_move", "camera_screen_drag",
               {"payload_index": payload_index(gw, body.payload_index), "locked": body.locked,
                "pitch_speed": body.pitch_speed, "yaw_speed": body.yaw_speed}, wait=False)


@app.post("/api/v1/devices/{gw}/gimbal/reset", tags=["camera"])
def gimbal_reset(gw: str, body: GimbalReset, req: Request, p: Principal = Depends(need("pilot"))):
    mode = {"center": 0, "down": 1, "yaw_center": 2, "down45": 3}[body.mode]
    return run(p, req, gw, "gimbal_reset", "gimbal_reset", {"payload_index": payload_index(gw, body.payload_index), "reset_mode": mode})


@app.post("/api/v1/devices/{gw}/camera/look-at", tags=["camera"])
def look_at(gw: str, body: LookAt, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "camera_look_at", "camera_look_at", {"latitude": body.lat, "longitude": body.lon, "height": body.height})


# ================================================================= live

class LiveStart(BaseModel):
    lens: Literal["normal", "wide", "zoom", "ir"] = "normal"
    quality: Literal[2, 3] = 3


def stream_urls(sn):
    return {"hls": f"{config.HLS_BASE}/{sn}/index.m3u8", "hls_player": f"{config.HLS_BASE}/{sn}",
            "webrtc_player": f"{config.WEBRTC_BASE}/{sn}", "webrtc_whep": f"{config.WEBRTC_BASE}/{sn}/whep",
            "rtsp": f"{config.RTSP_BASE}/{sn}", "rtmp": f"{config.RTMP_PUSH_BASE}/{sn}"}


@app.post("/api/v1/devices/{gw}/live/start", tags=["live"])
def live_start(gw: str, body: LiveStart, req: Request, p: Principal = Depends(need("pilot"))):
    """Mulai streaming. Response berisi URL video untuk command center (HLS, WebRTC, RTSP)."""
    sn = device(gw).get("drone_sn")
    if not sn:
        raise HTTPException(409, "Drone belum terhubung ke remote")
    vid = f"{sn}/drone-camera-0/normal"
    out = run(p, req, gw, "live_start", "live_start_push",
              {"url_type": 1, "url": f"{config.RTMP_PUSH_BASE}/{sn}", "video_id": vid,
               "video_quality": body.quality, "video_type": body.lens})
    if out["result"] == 0:
        bridge.live[gw] = {"video_id": vid, "lens": body.lens, "quality": body.quality, "urls": stream_urls(sn), "t": time.time()}
        bridge.emit({"type": "live", "gateway": gw, "live": bridge.live[gw]})
    out["urls"] = stream_urls(sn)
    return out


@app.post("/api/v1/devices/{gw}/live/stop", tags=["live"])
def live_stop(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    sn = device(gw).get("drone_sn")
    out = run(p, req, gw, "live_stop", "live_stop_push", {"video_id": f"{sn}/drone-camera-0/normal"})
    if out["result"] == 0:
        bridge.live.pop(gw, None)
        bridge.emit({"type": "live", "gateway": gw, "live": None})
    return out


class LiveLens(BaseModel):
    lens: Literal["normal", "wide", "zoom", "ir"]


class LiveQuality(BaseModel):
    quality: Literal[2, 3]


@app.post("/api/v1/devices/{gw}/live/lens", tags=["live"])
def live_lens(gw: str, body: LiveLens, req: Request, p: Principal = Depends(need("pilot"))):
    sn = device(gw).get("drone_sn")
    out = run(p, req, gw, "live_lens", "live_lens_change", {"video_id": f"{sn}/drone-camera-0/normal", "video_type": body.lens})
    if out["result"] == 0 and gw in bridge.live:
        bridge.live[gw]["lens"] = body.lens
    return out


@app.post("/api/v1/devices/{gw}/live/quality", tags=["live"])
def live_quality(gw: str, body: LiveQuality, req: Request, p: Principal = Depends(need("pilot"))):
    sn = device(gw).get("drone_sn")
    return run(p, req, gw, "live_quality", "live_set_quality", {"video_id": f"{sn}/drone-camera-0/normal", "video_quality": body.quality})


@app.get("/api/v1/devices/{gw}/live", tags=["live"])
def live_info(gw: str, p: Principal = Depends(security.current)):
    sn = device(gw).get("drone_sn")
    return {"active": gw in bridge.live, "session": bridge.live.get(gw), "urls": stream_urls(sn) if sn else None}


# ================================================================= DRC

class DRCEnter(BaseModel):
    osd_hz: int = Field(10, ge=1, le=30)
    takeover: bool = False


class Stick(BaseModel):
    x: float = Field(0, description="maju(+)/mundur(-) m/s")
    y: float = Field(0, description="kanan(+)/kiri(-) m/s")
    h: float = Field(0, description="naik(+)/turun(-) m/s")
    w: float = Field(0, description="putar kanan(+)/kiri(-) °/s")


@app.post("/api/v1/devices/{gw}/drc/enter", tags=["drc"])
def drc_enter(gw: str, body: DRCEnter, req: Request, p: Principal = Depends(need("pilot"))):
    """Masuk mode kendali real-time. Server lalu mengirim drone_control 10 Hz + heartbeat. Drone harus sudah terbang."""
    check_flight_lock(p, gw, body.takeover)
    if not config.DRC_MQTT_PASS:
        raise HTTPException(500, "Akun MQTT DRC belum dikonfigurasi (DRC_MQTT_PASS)")
    data = {"mqtt_broker": {"address": config.DRC_MQTT_ADDRESS, "client_id": f"drc-{gw}",
                            "username": config.DRC_MQTT_USER, "password": config.DRC_MQTT_PASS,
                            "expire_time": int(time.time()) + 3600, "enable_tls": False},
            "osd_frequency": body.osd_hz, "hsi_frequency": 1}
    routes.cancel(gw, reason="masuk mode DRC")
    out = run(p, req, gw, "drc_enter", "drc_mode_enter", data)
    if out["result"] == 0:
        bridge.drc_start(gw, p.label())
        bridge.emit({"type": "drc", "gateway": gw, "active": True, "owner": p.label()})
    return out


@app.post("/api/v1/devices/{gw}/drc/exit", tags=["drc"])
def drc_exit(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    bridge.drc_stop(gw)
    out = run(p, req, gw, "drc_exit", "drc_mode_exit", {})
    bridge.emit({"type": "drc", "gateway": gw, "active": False})
    return out


@app.post("/api/v1/devices/{gw}/drc/stick", tags=["drc"])
def drc_stick(gw: str, s: Stick, p: Principal = Depends(need("pilot"))):
    """Set nilai stik. Harus dikirim ulang minimal tiap 0,3 detik selama stik ditahan; bila berhenti, kecepatan otomatis 0 (hover).
    Untuk latensi rendah gunakan WebSocket (`{"type":"drc_stick",...}`)."""
    sess = bridge.drc_sessions.get(gw)
    if not sess:
        raise HTTPException(409, "Mode DRC belum aktif")
    if sess.owner != p.label():
        raise HTTPException(409, f"Sesi DRC dipegang oleh '{sess.owner}'")
    sess.set_stick(s.x, s.y, s.h, s.w)
    return {"ok": True, "stick": sess.stick}


@app.post("/api/v1/devices/{gw}/drc/emergency-stop", tags=["drc"])
def drc_estop(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    """Berhenti darurat lewat jalur DRC. Selalu diizinkan untuk pilot mana pun."""
    sess = bridge.drc_sessions.get(gw)
    if sess:
        sess.set_stick(0, 0, 0, 0)
    device(gw)
    routes.cancel(gw, send_stop=False, reason="berhenti darurat")
    bridge.publish(f"thing/product/{gw}/drc/down", {"method": "drone_emergency_stop", "data": {}})
    db.audit(p.label(), p.kind, "drc_emergency_stop", gw, None, "sent", ip_of(req))
    return {"ok": True}


# ================================================================= missions

class Waypoint(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    height: float = Field(..., ge=2, description="meter relatif titik takeoff")
    speed: Optional[float] = Field(None, ge=1, le=15)
    hover_s: Optional[float] = Field(None, ge=0)
    gimbal_pitch: Optional[float] = Field(None, ge=-120, le=45)
    photo: bool = False
    record: Optional[Literal["start", "stop"]] = None


class MissionSettings(BaseModel):
    speed: float = Field(5, ge=1, le=15)
    transitional_speed: float = Field(8, ge=1, le=15)
    takeoff_security_height: float = Field(20, ge=2, le=1500)
    finish_action: Literal["goHome", "noAction", "autoLand", "gotoFirstWaypoint"] = "goHome"
    rc_lost: Literal["goContinue", "executeLostAction"] = "goContinue"
    rc_lost_action: Literal["goBack", "landing", "hover"] = "goBack"
    fly_to_wayline_mode: Literal["safely", "pointToPoint"] = "safely"
    heading_mode: Literal["followWayline", "fixed", "manually"] = "followWayline"
    rth_altitude: int = Field(60, ge=20, le=1500)


class MissionIn(BaseModel):
    name: str
    waypoints: List[Waypoint]
    settings: MissionSettings = MissionSettings()


def mission_row(m):
    return {**m, "waypoints": db.jload(m["waypoints"], []), "settings": db.jload(m["settings"], {})}


def validate_mission(m: MissionIn):
    if len(m.waypoints) < 2:
        raise HTTPException(400, "Misi butuh minimal 2 waypoint")
    for i, w in enumerate(m.waypoints):
        if w.height > config.LIMIT_MAX_HEIGHT:
            raise HTTPException(400, f"Waypoint {i + 1}: tinggi melebihi batas {config.LIMIT_MAX_HEIGHT} m")


@app.get("/api/v1/missions", tags=["missions"])
def missions(p: Principal = Depends(security.current)):
    return [mission_row(m) for m in db.q("SELECT * FROM missions ORDER BY updated DESC")]


@app.post("/api/v1/missions", tags=["missions"])
def create_mission(m: MissionIn, req: Request, p: Principal = Depends(need("pilot"))):
    validate_mission(m)
    now = time.time()
    mid = db.x("INSERT INTO missions(name,waypoints,settings,created_by,created,updated) VALUES(?,?,?,?,?,?)",
               (m.name, json.dumps([w.model_dump() for w in m.waypoints]), m.settings.model_dump_json(), p.label(), now, now))
    db.audit(p.label(), p.kind, "mission_create", str(mid), {"name": m.name, "waypoints": len(m.waypoints)}, None, ip_of(req))
    return mission_row(db.q("SELECT * FROM missions WHERE id=?", (mid,), one=True))


@app.get("/api/v1/missions/{mid}", tags=["missions"])
def get_mission(mid: int, p: Principal = Depends(security.current)):
    m = db.q("SELECT * FROM missions WHERE id=?", (mid,), one=True)
    if not m:
        raise HTTPException(404)
    return mission_row(m)


@app.put("/api/v1/missions/{mid}", tags=["missions"])
def update_mission(mid: int, m: MissionIn, req: Request, p: Principal = Depends(need("pilot"))):
    validate_mission(m)
    if not db.q("SELECT 1 FROM missions WHERE id=?", (mid,), one=True):
        raise HTTPException(404)
    db.x("UPDATE missions SET name=?, waypoints=?, settings=?, updated=? WHERE id=?",
         (m.name, json.dumps([w.model_dump() for w in m.waypoints]), m.settings.model_dump_json(), time.time(), mid))
    db.audit(p.label(), p.kind, "mission_update", str(mid), {"name": m.name, "waypoints": len(m.waypoints)}, None, ip_of(req))
    return get_mission(mid, p)


@app.delete("/api/v1/missions/{mid}", tags=["missions"])
def delete_mission(mid: int, req: Request, p: Principal = Depends(need("pilot"))):
    db.x("DELETE FROM missions WHERE id=?", (mid,))
    db.audit(p.label(), p.kind, "mission_delete", str(mid), None, None, ip_of(req))
    return {"ok": True}


@app.get("/api/v1/missions/{mid}/kmz", tags=["missions"])
def mission_kmz(mid: int, payload: str = "", p: Principal = Depends(security.current)):
    """Unduh file misi WPML (.kmz) untuk diperiksa atau dipakai di aplikasi lain."""
    m = get_mission(mid, p)
    data = wpml.build(m["name"], m["waypoints"], m["settings"], payload, p.label())
    return Response(data, media_type="application/vnd.google-earth.kmz",
                    headers={"Content-Disposition": f'attachment; filename="mission-{mid}.kmz"'})


class Execute(BaseModel):
    takeover: bool = False


@app.post("/api/v1/devices/{gw}/missions/{mid}/execute", tags=["missions"])
def execute_mission(gw: str, mid: int, body: Execute, req: Request, p: Principal = Depends(need("pilot"))):
    """Kirim dan jalankan misi (flighttask_prepare lalu flighttask_execute). Drone harus di darat, motor mati."""
    check_flight_lock(p, gw, body.takeover)
    m = get_mission(mid, p)
    s = m["settings"]
    try:
        pidx = payload_index(gw)
    except HTTPException:
        pidx = ""
    data = wpml.build(m["name"], m["waypoints"], s, pidx, p.label())
    fid = str(uuid.uuid4())
    fname = f"{fid}.{config.WPML_FILE_EXT}"
    with open(os.path.join(WAYLINE_DIR, fname), "wb") as f:
        f.write(data)
    digest = wpml.md5(data)
    prep = {"flight_id": fid, "execute_time": bridge.now_ms(), "task_type": 0, "wayline_type": 0,
            "file": {"url": f"{config.APP_BASE_URL}/files/wayline/{fname}", "fingerprint": digest},
            "rth_altitude": int(s.get("rth_altitude", 60)), "out_of_control_action": 0,
            "exit_wayline_when_rc_lost": 0 if s.get("rc_lost", "goContinue") == "goContinue" else 1,
            "wayline_precision_type": 0, "takeoff_altitude": int(s.get("takeoff_security_height", 20)),
            "first_waypoint_speed": int(s.get("transitional_speed", 8)), "return_speed": int(s.get("transitional_speed", 8)),
            "media_upload_method": 0}
    db.x("INSERT INTO mission_runs(flight_id,mission_id,gateway,started,started_by,status,file_md5,updated) VALUES(?,?,?,?,?,?,?,?)",
         (fid, mid, gw, time.time(), p.label(), "preparing", digest, time.time()))
    out1 = ensure_ok(run(p, req, gw, "mission_prepare", "flighttask_prepare", prep))
    out2 = run(p, req, gw, "mission_execute", "flighttask_execute", {"flight_id": fid})
    db.x("UPDATE mission_runs SET status=?, updated=? WHERE flight_id=?",
         ("executing" if out2["result"] == 0 else f"execute_failed:{errors.label(out2['result'])}", time.time(), fid))
    return {"ok": out2["result"] == 0, "flight_id": fid, "prepare": out1, "execute": out2}


@app.post("/api/v1/devices/{gw}/mission/{action}", tags=["missions"])
def mission_control(gw: str, action: Literal["pause", "resume", "cancel"], req: Request,
                    flight_id: Optional[str] = None, p: Principal = Depends(need("pilot"))):
    if action == "pause":
        return run(p, req, gw, "mission_pause", "flighttask_pause", {})
    if action == "resume":
        check_flight_lock(p, gw)
        return run(p, req, gw, "mission_resume", "flighttask_recovery", {})
    ids = [flight_id] if flight_id else [r["flight_id"] for r in db.q(
        "SELECT flight_id FROM mission_runs WHERE gateway=? ORDER BY started DESC LIMIT 1", (gw,))]
    return run(p, req, gw, "mission_cancel", "flighttask_undo", {"flight_ids": ids})


@app.get("/api/v1/mission-runs", tags=["missions"])
def mission_runs(limit: int = 50, p: Principal = Depends(security.current)):
    rows = db.q("SELECT r.*, m.name AS mission_name FROM mission_runs r LEFT JOIN missions m ON m.id=r.mission_id ORDER BY started DESC LIMIT ?", (limit,))
    for r in rows:
        r["progress"] = db.jload(r["progress"])
    return rows


# ================================================================= media

def s3_presign(object_key: str):
    from minio import Minio
    from urllib.parse import urlparse
    u = urlparse(config.S3_PUBLIC_ENDPOINT)
    c = Minio(u.netloc, access_key=config.S3_ADMIN_KEY, secret_key=config.S3_ADMIN_SECRET,
              secure=u.scheme == "https", region=config.S3_REGION)
    return c.presigned_get_object(config.S3_BUCKET, object_key, expires=timedelta(hours=1))


@app.get("/api/v1/media", tags=["media"])
def media(limit: int = 100, gateway: Optional[str] = None, flight_id: Optional[str] = None,
          p: Principal = Depends(security.current)):
    sql, args = "SELECT * FROM media WHERE 1=1", []
    if gateway:
        sql += " AND gateway=?"; args.append(gateway)
    if flight_id:
        sql += " AND flight_id=?"; args.append(flight_id)
    rows = db.q(sql + " ORDER BY ts DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["metadata"] = db.jload(r["metadata"])
        r.pop("raw", None)
    return rows


@app.get("/api/v1/media/{mid}/download", tags=["media"])
def media_download(mid: int, p: Principal = Depends(security.current)):
    """Redirect ke URL unduhan sementara (berlaku 1 jam)."""
    r = db.q("SELECT * FROM media WHERE id=?", (mid,), one=True)
    if not r:
        raise HTTPException(404)
    return RedirectResponse(s3_presign(r["object_key"]))


@app.get("/api/v1/media/{mid}/url", tags=["media"])
def media_url(mid: int, p: Principal = Depends(security.current)):
    r = db.q("SELECT * FROM media WHERE id=?", (mid,), one=True)
    if not r:
        raise HTTPException(404)
    return {"url": s3_presign(r["object_key"]), "expires_in": 3600}


# ================================================================= alerts

@app.get("/api/v1/alerts", tags=["alerts"])
def alerts(active: bool = False, limit: int = 200, gateway: Optional[str] = None, p: Principal = Depends(security.current)):
    sql, args = "SELECT * FROM alerts WHERE 1=1", []
    if active:
        sql += " AND cleared IS NULL"
    if gateway:
        sql += " AND gateway=?"; args.append(gateway)
    rows = db.q(sql + " ORDER BY ts DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["level_text"] = hms.LEVELS.get(r["level"], "")
        r.pop("raw", None)
    return rows


# ================================================================= camera (lanjutan)

class CamMode(CamBase):
    mode: Literal["photo", "video"]


class Storage(CamBase):
    lenses: List[Literal["current", "wide", "zoom", "ir"]] = Field(..., min_length=1)


class Volume(BaseModel):
    volume: int = Field(..., ge=0, le=100)


@app.post("/api/v1/devices/{gw}/camera/mode", tags=["camera"])
def camera_mode(gw: str, body: CamMode, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "camera_mode", "camera_mode_switch",
               {"payload_index": payload_index(gw, body.payload_index), "camera_mode": 0 if body.mode == "photo" else 1})


@app.post("/api/v1/devices/{gw}/camera/storage/{kind}", tags=["camera"])
def camera_storage(gw: str, kind: Literal["photo", "video"], body: Storage, req: Request, p: Principal = Depends(need("pilot"))):
    """Pilih lensa yang disimpan saat foto/rekam (boleh lebih dari satu: current, wide, zoom, ir)."""
    key = "photo_storage_settings" if kind == "photo" else "video_storage_settings"
    return run(p, req, gw, f"{kind}_storage", f"{kind}_storage_set",
               {"payload_index": payload_index(gw, body.payload_index), key: body.lenses})


@app.post("/api/v1/devices/{gw}/speaker/volume", tags=["camera"])
def speaker_volume(gw: str, body: Volume, req: Request, p: Principal = Depends(need("pilot"))):
    """Volume speaker (bila aksesori speaker terpasang)."""
    return run(p, req, gw, "speaker_volume", "speaker_play_volume_set", {"play_volume": body.volume})


# ================================================================= AI target recognition

class AIOpen(BaseModel):
    lens: Literal["visible", "ir"] = "visible"
    target_types: List[int] = Field(default_factory=list, description="kosong = semua jenis target")


@app.post("/api/v1/devices/{gw}/ai/start", tags=["ai"])
def ai_start(gw: str, body: AIOpen, req: Request, p: Principal = Depends(need("pilot"))):
    """Nyalakan AI target recognition. Hasil deteksi dikirim lewat WebSocket (`type: detection`)."""
    return run(p, req, gw, "ai_start", "target_detect_open",
               {"ai_lens_type": 0 if body.lens == "visible" else 1, "scene_type": 0, "target_type_list": body.target_types})


@app.post("/api/v1/devices/{gw}/ai/stop", tags=["ai"])
def ai_stop(gw: str, req: Request, p: Principal = Depends(need("pilot"))):
    return run(p, req, gw, "ai_stop", "target_detect_close", {})


@app.get("/api/v1/devices/{gw}/ai/detections", tags=["ai"])
def ai_detections(gw: str, p: Principal = Depends(security.current)):
    """Hasil deteksi terakhir (posisi drone, daftar objek dengan kelas, kotak deteksi, dan koordinat target)."""
    device(gw)
    return bridge.detections.get(gw) or {"data": None, "t": None}


# ================================================================= properti perangkat

class Props(BaseModel):
    properties: dict = Field(..., description="pasangan properti accessMode=rw sesuai dokumentasi Device Attributes")


@app.post("/api/v1/devices/{gw}/properties", tags=["devices"])
def set_properties(gw: str, body: Props, req: Request, p: Principal = Depends(need("pilot"))):
    """Ubah properti perangkat yang bisa ditulis (topic property/set)."""
    return run(p, req, gw, "property_set", "property_set", body.properties, channel="property/set")


# ================================================================= rute multi-titik

class RoutePoint(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    height: float = Field(..., ge=2, description="meter relatif titik takeoff")
    speed: Optional[float] = Field(None, ge=1, le=15)
    hover_s: Optional[float] = Field(None, ge=0, le=600)
    photo: bool = False
    record: Optional[Literal["start", "stop"]] = None


class RouteIn(BaseModel):
    name: str = ""
    points: List[RoutePoint] = Field(..., min_length=1)
    speed: float = Field(5, ge=1, le=15)
    takeoff_first: bool = Field(False, description="true = takeoff otomatis ke titik pertama (drone di darat)")
    finish: Literal["hover", "rth", "loop"] = "hover"
    loops: int = Field(1, ge=0, le=100, description="untuk finish=loop: jumlah putaran, 0 = terus sampai dihentikan")
    takeover: bool = False


def validate_route(gw, pts):
    pos = drone_pos(gw)
    if not pos:
        raise HTTPException(409, "Posisi GPS drone belum valid")
    prev = {"lat": pos[0], "lon": pos[1]}
    total = 0.0
    for i, pt in enumerate(pts):
        if pt.height > config.LIMIT_MAX_HEIGHT:
            raise HTTPException(400, f"Titik {i + 1}: tinggi melebihi batas {config.LIMIT_MAX_HEIGHT} m")
        if (pt.speed or 0) > config.LIMIT_MAX_SPEED:
            raise HTTPException(400, f"Titik {i + 1}: kecepatan melebihi batas")
        if haversine(pos[0], pos[1], pt.lat, pt.lon) > config.LIMIT_MAX_DISTANCE:
            raise HTTPException(400, f"Titik {i + 1} lebih dari {config.LIMIT_MAX_DISTANCE:.0f} m dari posisi drone")
        total += haversine(prev["lat"], prev["lon"], pt.lat, pt.lon)
        prev = {"lat": pt.lat, "lon": pt.lon}
    return total


@app.post("/api/v1/devices/{gw}/route", tags=["routes"])
def route_start(gw: str, body: RouteIn, req: Request, p: Principal = Depends(need("pilot"))):
    """Terbangkan drone melewati banyak titik secara berurutan (drone sudah di udara, atau takeoff_first=true).
    Server mengirim fly_to_point per titik dan menunggu drone sampai sebelum lanjut. STOP/RTH menghentikan rute."""
    check_flight_lock(p, gw, body.takeover)
    if body.speed > config.LIMIT_MAX_SPEED:
        raise HTTPException(400, f"Kecepatan melebihi batas {config.LIMIT_MAX_SPEED} m/s")
    total = validate_route(gw, body.points)
    try:
        pidx = payload_index(gw)
    except HTTPException:
        pidx = ""
    pts = [pt.model_dump() for pt in body.points]
    r = routes.start(gw, pts, body.speed, p.label(), body.takeoff_first, body.finish, body.loops, pidx, body.name)
    db.audit(p.label(), p.kind, "route_start", gw, {"route_id": r.id, "points": len(pts), "length_m": round(total),
             "finish": body.finish, "takeoff_first": body.takeoff_first}, None, ip_of(req))
    return {"ok": True, "route": r.info(), "length_m": round(total)}


@app.get("/api/v1/devices/{gw}/route", tags=["routes"])
def route_status(gw: str, p: Principal = Depends(security.current)):
    device(gw)
    r = routes.active.get(gw)
    return {"active": bool(r and r.status in ("starting", "running", "paused")), "route": r.info() if r else None}


@app.post("/api/v1/devices/{gw}/route/{action}", tags=["routes"])
def route_control(gw: str, action: Literal["pause", "resume", "stop"], req: Request, p: Principal = Depends(need("pilot"))):
    r = routes.active.get(gw)
    if not r or r.status not in ("starting", "running", "paused"):
        raise HTTPException(409, "Tidak ada rute yang berjalan")
    if action != "stop":
        check_flight_lock(p, gw)
    {"pause": r.pause, "resume": r.resume, "stop": r.stop}[action]()
    db.audit(p.label(), p.kind, f"route_{action}", gw, {"route_id": r.id}, None, ip_of(req))
    return {"ok": True, "route": r.info()}


class SavedRouteIn(BaseModel):
    name: str
    points: List[RoutePoint] = Field(..., min_length=1)
    speed: float = Field(5, ge=1, le=15)
    finish: Literal["hover", "rth", "loop"] = "hover"
    loops: int = Field(1, ge=0, le=100)


def route_row(r):
    return {**r, "points": db.jload(r["points"], []), "settings": db.jload(r["settings"], {})}


@app.get("/api/v1/routes", tags=["routes"])
def saved_routes(p: Principal = Depends(security.current)):
    return [route_row(r) for r in db.q("SELECT * FROM saved_routes ORDER BY updated DESC")]


@app.post("/api/v1/routes", tags=["routes"])
def save_route(body: SavedRouteIn, req: Request, p: Principal = Depends(need("pilot"))):
    now = time.time()
    rid = db.x("INSERT INTO saved_routes(name,points,settings,created_by,created,updated) VALUES(?,?,?,?,?,?)",
               (body.name, json.dumps([x.model_dump() for x in body.points]),
                json.dumps({"speed": body.speed, "finish": body.finish, "loops": body.loops}), p.label(), now, now))
    db.audit(p.label(), p.kind, "route_save", str(rid), {"name": body.name, "points": len(body.points)}, None, ip_of(req))
    return route_row(db.q("SELECT * FROM saved_routes WHERE id=?", (rid,), one=True))


@app.put("/api/v1/routes/{rid}", tags=["routes"])
def update_route(rid: int, body: SavedRouteIn, req: Request, p: Principal = Depends(need("pilot"))):
    if not db.q("SELECT 1 FROM saved_routes WHERE id=?", (rid,), one=True):
        raise HTTPException(404)
    db.x("UPDATE saved_routes SET name=?, points=?, settings=?, updated=? WHERE id=?",
         (body.name, json.dumps([x.model_dump() for x in body.points]),
          json.dumps({"speed": body.speed, "finish": body.finish, "loops": body.loops}), time.time(), rid))
    return route_row(db.q("SELECT * FROM saved_routes WHERE id=?", (rid,), one=True))


@app.delete("/api/v1/routes/{rid}", tags=["routes"])
def delete_route(rid: int, req: Request, p: Principal = Depends(need("pilot"))):
    db.x("DELETE FROM saved_routes WHERE id=?", (rid,))
    db.audit(p.label(), p.kind, "route_delete", str(rid), None, None, ip_of(req))
    return {"ok": True}


class RouteRunIn(BaseModel):
    takeoff_first: bool = False
    takeover: bool = False


@app.post("/api/v1/devices/{gw}/routes/{rid}/start", tags=["routes"])
def start_saved_route(gw: str, rid: int, body: RouteRunIn, req: Request, p: Principal = Depends(need("pilot"))):
    r = db.q("SELECT * FROM saved_routes WHERE id=?", (rid,), one=True)
    if not r:
        raise HTTPException(404)
    r = route_row(r)
    s = r["settings"]
    return route_start(gw, RouteIn(name=r["name"], points=[RoutePoint(**x) for x in r["points"]], speed=s.get("speed", 5),
                                   takeoff_first=body.takeoff_first, finish=s.get("finish", "hover"),
                                   loops=s.get("loops", 1), takeover=body.takeover), req, p)


# ================================================================= map elements (command center)

class Marker(BaseModel):
    name: str
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    color: str = "#E23C39"
    description: str = ""
    obj_type: int = Field(0, description="0 default, 1 UAV, 2 orang, 11 hewan, 12 kapal, 13 mobil kecil, 16 mobil besar, 35 asap, 36 api, 99 tidak dikenal")
    oper_type: int = Field(0, description="0 berbagi info, 1 pengintaian, 2 pengintaian UAV")
    group_id: Optional[str] = None
    geometry: Optional[dict] = Field(None, description="GeoJSON geometry (Point/LineString/Polygon). Bila diisi, lat/lon diabaikan")


def marker_resource(m: Marker, user: str):
    geom = m.geometry or {"type": "Point", "coordinates": [m.lon, m.lat, 0]}
    rtype = {"Point": 0, "LineString": 1, "Polygon": 2}.get(geom.get("type"), 0)
    return {"type": rtype, "user_name": user,
            "content": {"type": "Feature", "geometry": geom, "properties": {"color": m.color, "clampToGround": True}}}


@app.get("/api/v1/map/groups", tags=["map"])
def map_groups(p: Principal = Depends(security.current)):
    """Semua grup marker beserta elemennya. Grup 'Pilot (app shared)' berisi marker yang dibuat pilot di app remote."""
    return mapshare.groups_tree()


@app.post("/api/v1/map/elements", tags=["map"])
def map_create(m: Marker, req: Request, p: Principal = Depends(need("pilot"))):
    """Buat marker. Dikirim real-time ke app pilot dan ke semua klien WebSocket (`type: map_element`)."""
    if not m.geometry and (m.lat is None or m.lon is None):
        raise HTTPException(400, "Isi lat/lon atau geometry")
    el = mapshare.create_element(m.group_id or mapshare.GROUP_DEFAULT,
                                 {"name": m.name, "description": m.description, "resource": marker_resource(m, p.name),
                                  "obj_type": m.obj_type, "oper_type": m.oper_type}, p.label())
    db.audit(p.label(), p.kind, "map_create", el["id"], {"name": m.name}, None, ip_of(req))
    return el


@app.put("/api/v1/map/elements/{eid}", tags=["map"])
def map_update(eid: str, m: Marker, req: Request, p: Principal = Depends(need("pilot"))):
    try:
        body = {"name": m.name, "description": m.description, "obj_type": m.obj_type, "oper_type": m.oper_type}
        if m.geometry or (m.lat is not None and m.lon is not None):
            body["resource"] = marker_resource(m, p.name)
        el = mapshare.update_element(eid, body, p.label())
    except KeyError:
        raise HTTPException(404)
    db.audit(p.label(), p.kind, "map_update", eid, {"name": m.name}, None, ip_of(req))
    return el


@app.delete("/api/v1/map/elements/{eid}", tags=["map"])
def map_delete(eid: str, req: Request, p: Principal = Depends(need("pilot"))):
    try:
        out = mapshare.delete_element(eid, p.label())
    except KeyError:
        raise HTTPException(404)
    db.audit(p.label(), p.kind, "map_delete", eid, None, None, ip_of(req))
    return out


# ================================================================= endpoint untuk app pilot (format dokumentasi Autel)

class PilotLogin(BaseModel):
    username: str
    password: str
    devSn: str = ""


def pilot_principal(request: Request):
    tok = request.headers.get("x-auth-token") or request.query_params.get("x-auth-token")
    p = security.resolve_token(tok) if tok else None
    if not p:
        raise HTTPException(401, "x-auth-token tidak valid")
    return p


@app.post("/manage/api/v1/login", tags=["pilot-app"])
def pilot_login(body: PilotLogin, req: Request):
    u = db.q("SELECT * FROM users WHERE username=? AND active=1", (body.username,), one=True)
    if not u or not security.check_pw(body.password, u["pw_hash"]):
        db.audit(body.username, "pilot-app", "pilot_login_failed", body.devSn, ip=ip_of(req))
        return {"code": 401, "message": "username atau password salah", "data": None}
    db.audit(u["username"], "pilot-app", "pilot_login", body.devSn, ip=ip_of(req))
    return mapshare.ok({"username": u["username"], "user_id": str(u["id"]), "workspace_id": mapshare.WORKSPACE,
                        "user_type": 1, "access_token": security.make_token(u["username"], u["role"]),
                        "expired": config.JWT_HOURS * 3600, "tenant_id": "1"})


@app.get("/manage/api/v1/workspaces/{ws}/devices/topologies", tags=["pilot-app"])
def pilot_topology(ws: str, p: Principal = Depends(pilot_principal)):
    return mapshare.ok(mapshare.topology())


@app.get("/map/api/v1/workspaces/{ws}/element-groups", tags=["pilot-app"])
def pilot_groups(ws: str, group_id: Optional[str] = None, is_distributed: bool = True, p: Principal = Depends(pilot_principal)):
    return mapshare.ok(mapshare.groups_tree(group_id))


@app.post("/map/api/v1/workspaces/{ws}/element-groups/{group_id}/elements", tags=["pilot-app"])
async def pilot_create(ws: str, group_id: str, request: Request, p: Principal = Depends(pilot_principal)):
    body = await request.json()
    try:
        el = await asyncio.to_thread(mapshare.create_element, group_id, body, f"pilot:{p.name}")
    except ValueError as e:
        return {"code": 404, "message": str(e), "data": None}
    return mapshare.ok({"id": el["id"]})


@app.put("/map/api/v1/workspaces/{ws}/elements/{eid}", tags=["pilot-app"])
async def pilot_update(ws: str, eid: str, request: Request, p: Principal = Depends(pilot_principal)):
    body = await request.json()
    try:
        await asyncio.to_thread(mapshare.update_element, eid, body, f"pilot:{p.name}")
    except KeyError as e:
        return {"code": 404, "message": str(e), "data": None}
    return mapshare.ok({"id": eid})


@app.delete("/map/api/v1/workspaces/{ws}/elements/{eid}", tags=["pilot-app"])
def pilot_delete(ws: str, eid: str, p: Principal = Depends(pilot_principal)):
    try:
        mapshare.delete_element(eid, f"pilot:{p.name}")
    except KeyError as e:
        return {"code": 404, "message": str(e), "data": None}
    return mapshare.ok({"id": eid})


# ================================================================= admin

class UserIn(BaseModel):
    username: str = Field(..., min_length=3)
    password: str = Field(..., min_length=8)
    role: Literal["admin", "pilot", "viewer"] = "viewer"
    full_name: Optional[str] = None


class UserPatch(BaseModel):
    password: Optional[str] = Field(None, min_length=8)
    role: Optional[Literal["admin", "pilot", "viewer"]] = None
    full_name: Optional[str] = None
    active: Optional[bool] = None


@app.get("/api/v1/users", tags=["admin"])
def users(p: Principal = Depends(need("admin"))):
    return db.q("SELECT id,username,role,full_name,active,created FROM users ORDER BY id")


@app.post("/api/v1/users", tags=["admin"])
def create_user(u: UserIn, req: Request, p: Principal = Depends(need("admin"))):
    if db.q("SELECT 1 FROM users WHERE username=?", (u.username,), one=True):
        raise HTTPException(409, "Username sudah dipakai")
    uid = db.x("INSERT INTO users(username,pw_hash,role,full_name,created) VALUES(?,?,?,?,?)",
               (u.username, security.hash_pw(u.password), u.role, u.full_name, time.time()))
    db.audit(p.label(), p.kind, "user_create", u.username, {"role": u.role}, None, ip_of(req))
    return {"id": uid, "username": u.username, "role": u.role}


@app.patch("/api/v1/users/{uid}", tags=["admin"])
def patch_user(uid: int, u: UserPatch, req: Request, p: Principal = Depends(need("admin"))):
    row = db.q("SELECT * FROM users WHERE id=?", (uid,), one=True)
    if not row:
        raise HTTPException(404)
    if u.password:
        db.x("UPDATE users SET pw_hash=? WHERE id=?", (security.hash_pw(u.password), uid))
    if u.role:
        db.x("UPDATE users SET role=? WHERE id=?", (u.role, uid))
    if u.full_name is not None:
        db.x("UPDATE users SET full_name=? WHERE id=?", (u.full_name, uid))
    if u.active is not None:
        db.x("UPDATE users SET active=? WHERE id=?", (1 if u.active else 0, uid))
    db.audit(p.label(), p.kind, "user_update", row["username"],
             {k: v for k, v in u.model_dump().items() if v is not None and k != "password"} | ({"password": "changed"} if u.password else {}),
             None, ip_of(req))
    return {"ok": True}


class KeyIn(BaseModel):
    name: str
    role: Literal["admin", "pilot", "viewer"] = "viewer"


@app.get("/api/v1/api-keys", tags=["admin"])
def api_keys(p: Principal = Depends(need("admin"))):
    return db.q("SELECT id,name,prefix,role,active,created,created_by,last_used FROM api_keys ORDER BY id")


@app.post("/api/v1/api-keys", tags=["admin"])
def create_key(k: KeyIn, req: Request, p: Principal = Depends(need("admin"))):
    """Buat API key untuk sistem command center. Key hanya ditampilkan sekali."""
    key, h, prefix = security.new_api_key()
    kid = db.x("INSERT INTO api_keys(name,key_hash,prefix,role,created,created_by) VALUES(?,?,?,?,?,?)",
               (k.name, h, prefix, k.role, time.time(), p.label()))
    db.audit(p.label(), p.kind, "apikey_create", k.name, {"role": k.role, "prefix": prefix}, None, ip_of(req))
    return {"id": kid, "name": k.name, "role": k.role, "key": key}


@app.delete("/api/v1/api-keys/{kid}", tags=["admin"])
def revoke_key(kid: int, req: Request, p: Principal = Depends(need("admin"))):
    db.x("UPDATE api_keys SET active=0 WHERE id=?", (kid,))
    db.audit(p.label(), p.kind, "apikey_revoke", str(kid), None, None, ip_of(req))
    return {"ok": True}


@app.get("/api/v1/audit", tags=["admin"])
def audit_log(limit: int = Query(200, le=2000), actor: Optional[str] = None, action: Optional[str] = None,
              target: Optional[str] = None, p: Principal = Depends(need("admin"))):
    sql, args = "SELECT * FROM audit WHERE 1=1", []
    for col, val in (("actor", actor), ("action", action), ("target", target)):
        if val:
            sql += f" AND {col} LIKE ?"; args.append(f"%{val}%")
    rows = db.q(sql + " ORDER BY ts DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["detail"] = db.jload(r["detail"], r["detail"])
    return rows


class Raw(BaseModel):
    method: str
    data: dict = {}
    channel: Literal["services", "drc/down", "property/set"] = "services"
    wait: bool = True


@app.post("/api/v1/devices/{gw}/raw", tags=["admin"])
def raw(gw: str, body: Raw, req: Request, p: Principal = Depends(need("admin"))):
    """Kirim method Cloud API apa pun (untuk uji/fitur yang belum dibungkus)."""
    return run(p, req, gw, f"raw:{body.method}", body.method, body.data, body.channel,
               wait=body.wait and body.channel != "drc/down")


# ================================================================= WebSocket

@app.websocket("/api/v1/ws")
async def ws(websocket: WebSocket, token: Optional[str] = None, api_key: Optional[str] = None,
             pilot_token: Optional[str] = Query(None, alias="x-auth-token")):
    """Aliran kejadian real-time: telemetry, device, progress, alert, live, drc, log, dll.
    Autentikasi lewat query `?token=` atau `?api_key=`. Klien boleh mengirim {"type":"drc_stick","gateway":..,"x":..,"y":..,"h":..,"w":..}.
    Bila memakai `?x-auth-token=` (app pilot), koneksi masuk mode pilot: menerima push map element & situational awareness."""
    if pilot_token and not token and not api_key:
        return await mapshare.serve_pilot_ws(websocket, pilot_token)
    p = security.resolve_api_key(api_key) if api_key else (security.resolve_token(token) if token else None)
    if not p:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=2000)
    show_log = p.can("pilot")

    def cb(msg):
        if msg.get("type") == "log" and not show_log:
            return
        def put():
            if not queue.full():
                queue.put_nowait(msg)
        loop.call_soon_threadsafe(put)

    bridge.subscribe(cb)
    try:
        snap = bridge.snapshot()
        snap["routes"] = {g: r.info() for g, r in routes.active.items()}
        snap["detections"] = bridge.detections
        await websocket.send_text(json.dumps({"type": "snapshot", "data": snap,
                                              "principal": {"name": p.name, "role": p.role}}, default=str))

        async def sender():
            while True:
                msg = await queue.get()
                await websocket.send_text(json.dumps(msg, default=str))

        async def receiver():
            while True:
                txt = await websocket.receive_text()
                try:
                    m = json.loads(txt)
                except Exception:
                    continue
                if m.get("type") == "drc_stick" and p.can("pilot"):
                    s = bridge.drc_sessions.get(m.get("gateway"))
                    if s and s.owner == p.label():
                        s.set_stick(m.get("x", 0), m.get("y", 0), m.get("h", 0), m.get("w", 0))
                elif m.get("type") == "ping":
                    await websocket.send_text(json.dumps({"type": "pong", "t": time.time()}))

        await asyncio.gather(sender(), receiver())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bridge.unsubscribe(cb)
