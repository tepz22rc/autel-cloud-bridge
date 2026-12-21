"""Simulator remote Autel untuk development tanpa drone.

Meniru remote yang sudah tersambung ke Cloud Service:
- mengirim update_topo (online) dan telemetri OSD 2x per detik (drone bergerak pelan)
- membalas SEMUA services dengan result 0 (atau --fail-method untuk mensimulasikan penolakan)
- mensimulasikan progres flyto/takeoff, peringatan HMS, upload media, request storage
- membalas heartbeat DRC dan menghitung perintah joystick

Contoh:
  python tools/fake_remote.py --host localhost --user rc01 --password <MQTT_RC_PASS>
  python tools/fake_remote.py --fail-method fly_to_point --fail-code 319001
"""
import argparse
import json
import math
import threading
import time
import uuid

import paho.mqtt.client as mqtt

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="localhost")
ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--user", default="rc01")
ap.add_argument("--password", default="")
ap.add_argument("--gateway", default="TH0000000001", help="SN remote palsu")
ap.add_argument("--drone", default="1748FEV3HMA000000001", help="SN drone palsu")
ap.add_argument("--lat", type=float, default=-6.914744)
ap.add_argument("--lon", type=float, default=107.609810)
ap.add_argument("--fail-method", default="", help="method yang akan dibalas dengan kode error")
ap.add_argument("--fail-code", type=int, default=314001)
args = ap.parse_args()
GW, DR = args.gateway, args.drone

pos = {"lat": args.lat, "lon": args.lon, "h": 0.0, "head": 0.0}
target = {"active": False}
drc = {"count": 0, "x": 0.0, "y": 0.0, "h": 0.0, "w": 0.0}
ai = {"on": False}


def msg(method, data, **k):
    return json.dumps({"tid": str(uuid.uuid4()), "bid": str(uuid.uuid4()), "timestamp": int(time.time() * 1000),
                       "method": method, "data": data, **k})


def on_message(c, u, m):
    p = json.loads(m.payload)
    t = m.topic
    if t.endswith("/services"):
        method = p.get("method")
        code = args.fail_code if method == args.fail_method else 0
        print(f"<- {method} {json.dumps(p.get('data'))[:160]}  => result {code}")
        c.publish(f"thing/product/{GW}/services_reply", json.dumps(
            {"tid": p["tid"], "bid": p["bid"], "timestamp": int(time.time() * 1000), "method": method, "data": {"result": code}}))
        if code:
            return
        d = p.get("data") or {}
        if method == "takeoff_to_point":
            target.update(active=True, lat=d["target_latitude"], lon=d["target_longitude"], h=d["target_height"],
                          speed=d.get("max_speed", 5), method="takeoff_to_point_progress", id=d.get("flight_id"))
        elif method == "fly_to_point":
            pt = d["points"][0]
            target.update(active=True, lat=pt["latitude"], lon=pt["longitude"], h=pt["height"],
                          speed=d.get("max_speed", 5), method="fly_to_point_progress", id=d.get("fly_to_id"))
        elif method in ("fly_to_point_stop", "return_home"):
            if target.get("active"):
                c.publish(f"thing/product/{GW}/events", msg(target.get("method", "fly_to_point_progress"), {
                    "status": "wayline_cancel", "result": 0, "fly_to_id": target.get("id"), "flight_id": target.get("id")}, need_reply=1))
            target["active"] = False
        elif method == "target_detect_open":
            ai["on"] = True
        elif method == "target_detect_close":
            ai["on"] = False
    elif t.endswith("/property/set"):
        print(f"<- property/set {json.dumps(p.get('data'))[:160]}")
        c.publish(f"thing/product/{GW}/property/set_reply", json.dumps(
            {"tid": p["tid"], "bid": p["bid"], "timestamp": int(time.time() * 1000), "method": p.get("method"), "data": {"result": 0}}))
    elif t.endswith("/drc/down"):
        d = p.get("data") or {}
        if p.get("method") == "heart_beat":
            c.publish(f"thing/product/{GW}/drc/up", json.dumps({"method": "heart_beat", "data": d}))
        elif p.get("method") == "drone_control":
            drc.update(count=drc["count"] + 1, x=d.get("x", 0), y=d.get("y", 0), h=d.get("h", 0), w=d.get("w", 0))
    elif t.endswith("/requests_reply"):
        print("<- requests_reply", json.dumps(p.get("data"))[:200])


c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-rc-{GW}")
c.username_pw_set(args.user, args.password)
c.on_message = on_message
c.connect(args.host, args.port)
c.loop_start()
for s in ("services", "drc/down", "requests_reply", "property/set"):
    c.subscribe(f"thing/product/{GW}/{s}")
c.subscribe(f"sys/product/{GW}/status_reply")
time.sleep(0.5)

c.publish(f"sys/product/{GW}/status", msg("update_topo", {"domain": 2, "type": 119, "sub_type": 0,
          "sub_devices": [{"sn": DR, "domain": 0, "type": 60, "sub_type": 0, "index": "A"}]}))
print(f"Remote palsu {GW} (drone {DR}) online. Ctrl+C untuk berhenti.")

i = 0
while True:
    dt = 0.5
    # gerak menuju target flyto/takeoff
    if target.get("active"):
        dlat = (target["lat"] - pos["lat"]) * 111320
        dlon = (target["lon"] - pos["lon"]) * 111320 * math.cos(math.radians(pos["lat"]))
        dist = math.hypot(dlat, dlon)
        step = target["speed"] * dt
        pos["h"] += max(-3 * dt, min(3 * dt, target["h"] - pos["h"]))
        if dist <= step:
            pos["lat"], pos["lon"] = target["lat"], target["lon"]
            status = "wayline_ok"; target["active"] = False
        else:
            pos["lat"] += (dlat / dist) * step / 111320
            pos["lon"] += (dlon / dist) * step / (111320 * math.cos(math.radians(pos["lat"])))
            pos["head"] = math.degrees(math.atan2(dlon, dlat)); status = "wayline_progress"
        c.publish(f"thing/product/{GW}/events", msg(target.get("method", "fly_to_point_progress"), {
            "status": status, "result": 0, "remaining_distance": round(max(0, dist - step), 1),
            "remaining_time": round(max(0, dist - step) / max(1, target["speed"]), 1),
            "fly_to_id": target.get("id"), "flight_id": target.get("id"),
            "planned_path_points": [{"latitude": target["lat"], "longitude": target["lon"], "height": target["h"]}]}, need_reply=1))
    # gerak dari joystick DRC
    if drc["x"] or drc["y"] or drc["h"] or drc["w"]:
        hr = math.radians(pos["head"])
        n = drc["x"] * math.cos(hr) - drc["y"] * math.sin(hr)
        e = drc["x"] * math.sin(hr) + drc["y"] * math.cos(hr)
        pos["lat"] += n * dt / 111320
        pos["lon"] += e * dt / (111320 * math.cos(math.radians(pos["lat"])))
        pos["h"] = max(0, pos["h"] + drc["h"] * dt)
        pos["head"] = (pos["head"] + drc["w"] * dt) % 360

    c.publish(f"thing/product/{DR}/osd", json.dumps({"data": {
        "latitude": round(pos["lat"], 7), "longitude": round(pos["lon"], 7), "height": 760 + pos["h"],
        "elevation": round(pos["h"], 1), "attitude_head": round(pos["head"], 1), "horizontal_speed": 0,
        "battery": {"capacity_percent": max(10, 95 - i // 120)}, "10801-0-0": {"gimbal_pitch": 0}}}))
    c.publish(f"thing/product/{GW}/osd", json.dumps({"data": {"capacity_percent": 80}}))
    if ai["on"] and i % 4 == 0:
        c.publish(f"thing/product/{DR}/state", msg("target_detect_result_report", {
            "time": int(time.time() * 1000), "uav_id": DR, "camera_id": 0,
            "global_pos": {"lat": pos["lat"], "lng": pos["lon"]}, "obj_cnt": 1,
            "objs": [{"tracker_id": f"T{i}", "cls_id": 2, "bbox": {"x": 0.4, "y": 0.4, "w": 0.1, "h": 0.2},
                      "pos": {"lat": pos["lat"] + 0.0003, "lng": pos["lon"] + 0.0002}}]}))
    if i == 6:
        c.publish(f"thing/product/{GW}/events", msg("hms", {"list": [{"code": "0x0001", "device_type": "0-67-0",
                  "level": 1, "module": 3, "in_the_sky": 0, "imminent": 1}]}, need_reply=1))
    if i == 20:
        c.publish(f"thing/product/{GW}/events", msg("hms", {"list": []}, need_reply=1))
    i += 1
    time.sleep(dt)
