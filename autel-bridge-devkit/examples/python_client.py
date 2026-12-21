"""Contoh klien Autel Bridge API untuk programmer command center.

pip install requests websocket-client
python python_client.py --bridge http://IP:8000 --key acc_xxx

Alur: daftar perangkat -> mulai live (ambil URL RTSP) -> ambil kendali -> rute 3 titik -> pantau via WebSocket.
Jalankan terhadap bridge sandbox + fake_remote.py dulu, BUKAN drone asli.
"""
import argparse
import json
import threading
import time

import requests
import websocket

ap = argparse.ArgumentParser()
ap.add_argument("--bridge", default="http://localhost:8000")
ap.add_argument("--key", required=True, help="API key (peran pilot)")
args = ap.parse_args()
B, H = args.bridge.rstrip("/"), {"X-API-Key": args.key}


def api(method, path, body=None):
    r = requests.request(method, B + path, headers=H, json=body, timeout=20)
    if r.status_code >= 400:
        raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text}")
    return r.json()


# 1. perangkat
devices = api("GET", "/api/v1/devices")
online = [d for d in devices if d["online"] and d["drone_connected"]]
if not online:
    raise SystemExit("Tidak ada remote+drone online")
dev = online[0]
gw, pos = dev["gateway_sn"], dev["position"]
print("Remote:", gw, "| drone:", dev["drone_sn"], "| posisi:", pos)

# 2. WebSocket: cetak telemetri & progres rute
def ws_loop():
    ws = websocket.create_connection(f"{B.replace('http', 'ws', 1)}/api/v1/ws?api_key={args.key}")
    while True:
        m = json.loads(ws.recv())
        if m["type"] == "telemetry" and m.get("gateway") == gw and m.get("sn") == dev["drone_sn"]:
            d = m["data"]
            if d.get("latitude") is not None:
                print(f"  [telemetri] {d['latitude']:.6f},{d['longitude']:.6f} rel {d.get('elevation')} m")
        elif m["type"] == "route" and m["gateway"] == gw:
            r = m["route"]
            print(f"  [rute] {r['status']} - {r['message']}")
        elif m["type"] == "alert":
            print("  [PERINGATAN]", m["text"])


threading.Thread(target=ws_loop, daemon=True).start()

# 3. live video
live = api("POST", f"/api/v1/devices/{gw}/live/start", {"lens": "zoom", "quality": 3})
print("Video RTSP untuk VMS:", live["urls"]["rtsp"])

# 4. kendali + rute 3 titik (takeoff otomatis, RTH di akhir)
api("POST", f"/api/v1/devices/{gw}/authority/flight", {})
la, lo = pos["lat"], pos["lon"]
route = api("POST", f"/api/v1/devices/{gw}/route", {
    "name": "Contoh rute", "speed": 6, "takeoff_first": True, "finish": "rth",
    "points": [{"lat": la + 0.0003, "lon": lo, "height": 30},
               {"lat": la + 0.0003, "lon": lo + 0.0003, "height": 30, "hover_s": 3, "photo": True},
               {"lat": la, "lon": lo + 0.0003, "height": 30}]})
print("Rute dimulai, panjang", route["length_m"], "m")

# 5. tunggu selesai
while True:
    st = api("GET", f"/api/v1/devices/{gw}/route")["route"]
    if st["status"] in ("done", "failed", "stopped"):
        print("Selesai:", st["status"], st["message"])
        break
    time.sleep(2)
