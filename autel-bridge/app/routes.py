"""Rute multi-titik saat drone di udara (sequencer fly_to_point).

Autel `fly_to_point` hanya menerima 1 titik per perintah. Sequencer ini mengirim titik demi titik:
kirim perintah -> tunggu event progres `wayline_ok` untuk id yang sama -> aksi di titik (hover/foto/rekam)
-> titik berikutnya. Opsional: takeoff otomatis ke titik pertama, dan aksi akhir (hover / RTH / ulang).

STOP, RTH, atau perintah terbang manual lain akan menghentikan sequencer.
"""
import math
import threading
import time
import uuid

import bridge
import errors
import db

active = {}  # gw -> RouteRun


def _dist(a, b):
    r = math.pi / 180
    h = math.sin((b["lat"] - a["lat"]) * r / 2) ** 2 + math.cos(a["lat"] * r) * math.cos(b["lat"] * r) * \
        math.sin((b["lon"] - a["lon"]) * r / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


class RouteRun:
    def __init__(self, gw, points, speed, owner, takeoff_first, finish, loops, payload_index, name=""):
        self.id = str(uuid.uuid4())
        self.gw, self.points, self.speed, self.owner = gw, points, speed, owner
        self.takeoff_first, self.finish, self.loops = takeoff_first, finish, loops
        self.payload_index, self.name = payload_index, name
        self.idx, self.loop_n = 0, 1
        self.status, self.message = "starting", ""
        self.started, self.updated = time.time(), time.time()
        self.cmd_id = None
        self._arrived = threading.Event()
        self._arrive_status = None
        self._pause = threading.Event(); self._pause.set()   # set = boleh jalan
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    # ------------------------------------------------------------ status
    def info(self):
        return {"id": self.id, "name": self.name, "gateway": self.gw, "status": self.status, "message": self.message,
                "index": self.idx, "total": len(self.points), "loop": self.loop_n, "loops": self.loops,
                "points": self.points, "speed": self.speed, "owner": self.owner, "finish": self.finish,
                "takeoff_first": self.takeoff_first, "started": self.started, "updated": self.updated}

    def _set(self, status, message=""):
        self.status, self.message, self.updated = status, message, time.time()
        bridge.emit({"type": "route", "gateway": self.gw, "route": self.info()})

    # ------------------------------------------------------------ kontrol
    def on_progress(self, method, data):
        cid = data.get("fly_to_id") or data.get("flight_id")
        if not self.cmd_id or cid != self.cmd_id:
            return
        st = data.get("status")
        if st in ("wayline_ok", "task_finish", "wayline_failed", "wayline_cancel"):
            self._arrive_status = st if not data.get("result") else f"result: {errors.label(data.get('result'))}"
            self._arrived.set()

    def pause(self):
        self._pause.clear()
        self._arrive_status = "paused"
        self._arrived.set()  # bangunkan penunggu; leg akan diulang saat resume
        bridge.call(self.gw, "fly_to_point_stop", {})
        self._set("paused", f"dijeda di menuju titik {self.idx + 1}")

    def resume(self):
        self._pause.set()

    def stop(self, send_stop=True, reason="dihentikan"):
        self._stop.set(); self._pause.set(); self._arrived.set()
        if send_stop:
            bridge.call(self.gw, "fly_to_point_stop", {})
        self._set("stopped", reason)

    # ------------------------------------------------------------ loop
    def _wait(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self._stop.is_set():
                return False
            time.sleep(0.2)
        return True

    def _actions(self, p):
        pidx = self.payload_index
        if p.get("record") == "start" and pidx:
            bridge.call(self.gw, "camera_recording_start", {"payload_index": pidx})
        if p.get("photo") and pidx:
            bridge.call(self.gw, "camera_photo_take", {"payload_index": pidx})
        if p.get("hover_s"):
            if not self._wait(float(p["hover_s"])):
                return False
        if p.get("record") == "stop" and pidx:
            bridge.call(self.gw, "camera_recording_stop", {"payload_index": pidx})
        return True

    def _leg(self, i, first_ever):
        p = self.points[i]
        spd = int(round(p.get("speed") or self.speed))
        self.cmd_id = str(uuid.uuid4())
        self._arrived.clear(); self._arrive_status = None
        if first_ever and self.takeoff_first:
            r = bridge.call(self.gw, "takeoff_to_point", {"flight_id": self.cmd_id, "target_latitude": p["lat"],
                            "target_longitude": p["lon"], "target_height": p["height"], "max_speed": spd})
            label = "takeoff"
        else:
            r = bridge.call(self.gw, "fly_to_point", {"fly_to_id": self.cmd_id, "max_speed": spd,
                            "points": [{"latitude": p["lat"], "longitude": p["lon"], "height": p["height"]}]})
            label = "flyto"
        if r.get("timeout"):
            return "timeout"
        if r.get("result") not in (0, None):
            return f"ditolak: {errors.label(r.get('result'))}"
        self._set("running", f"{label} ke titik {i + 1}/{len(self.points)}")
        # Batas waktu leg: estimasi jarak/kecepatan x3 + 90 detik
        pos = bridge.drone_position(self.gw)
        d = _dist({"lat": pos[0], "lon": pos[1]}, p) if pos else 500
        timeout = d / max(1, spd) * 3 + 90
        if not self._arrived.wait(timeout):
            return "leg_timeout"
        return self._arrive_status

    def _run(self):
        self._set("running", "mulai")
        first = True
        try:
            while not self._stop.is_set():
                while self.idx < len(self.points) and not self._stop.is_set():
                    self._pause.wait()
                    if self._stop.is_set():
                        break
                    res = self._leg(self.idx, first)
                    if self._stop.is_set():
                        break
                    if res == "paused":
                        continue  # ulangi leg yang sama setelah resume
                    if res not in ("wayline_ok", "task_finish"):
                        bridge.call(self.gw, "fly_to_point_stop", {})
                        self._set("failed", f"titik {self.idx + 1}: {res}")
                        return
                    first = False
                    if not self._actions(self.points[self.idx]):
                        break
                    self.idx += 1
                if self._stop.is_set():
                    break
                if self.finish == "loop" and (self.loops == 0 or self.loop_n < self.loops):
                    self.loop_n += 1; self.idx = 0
                    continue
                break
            if self._stop.is_set():
                return
            if self.finish == "rth":
                bridge.call(self.gw, "return_home", {})
                self._set("done", "rute selesai, RTH")
            else:
                self._set("done", "rute selesai, hover di titik terakhir")
        except Exception as e:  # jangan biarkan thread mati diam-diam
            try:
                bridge.call(self.gw, "fly_to_point_stop", {})
            finally:
                self._set("failed", f"error: {e}")
        finally:
            db.audit(self.owner, "route", "route_end", self.gw, {"route_id": self.id, "index": self.idx}, self.status)


def start(gw, points, speed, owner, takeoff_first=False, finish="hover", loops=1, payload_index="", name=""):
    cancel(gw, send_stop=False, reason="diganti rute baru")
    run = RouteRun(gw, points, speed, owner, takeoff_first, finish, loops, payload_index, name)
    active[gw] = run
    run.thread.start()
    return run


def cancel(gw, send_stop=True, reason="dihentikan"):
    run = active.get(gw)
    if run and run.status in ("starting", "running", "paused"):
        run.stop(send_stop=send_stop, reason=reason)
    return run


def _hook(gw, method, data):
    run = active.get(gw)
    if run:
        run.on_progress(method, data)


bridge.progress_hooks.append(_hook)
