"""Pembuat file misi WPML (.kmz) sesuai dokumentasi Autel Cloud API (namespace wpmz/1.0.0).

Struktur arsip: wpmz/template.kml + wpmz/waylines.wpml.
Ketinggian waypoint memakai mode relatif terhadap titik takeoff.
"""
import hashlib
import io
import time
import zipfile
from xml.sax.saxutils import escape

import config

NS = 'xmlns:wpml="http://www.autel.com/wpmz/1.0.0" xmlns="http://www.opengis.net/kml/2.2"'

DEFAULT_SETTINGS = {
    "speed": 5.0,                    # m/s, kecepatan global
    "transitional_speed": 8.0,       # m/s, menuju waypoint pertama
    "takeoff_security_height": 20.0, # m
    "finish_action": "goHome",       # goHome | noAction | autoLand | gotoFirstWaypoint
    "rc_lost": "goContinue",         # goContinue | executeLostAction
    "rc_lost_action": "goBack",      # goBack | landing | hover
    "fly_to_wayline_mode": "safely", # safely | pointToPoint
    "heading_mode": "followWayline",
    "rth_altitude": 60,              # m, untuk flighttask_prepare
}


def payload_enum_from_index(payload_index: str) -> int:
    if config.WPML_PAYLOAD_ENUM:
        return config.WPML_PAYLOAD_ENUM
    try:
        t = int(str(payload_index).split("-")[0])
        return t - 10000 if t > 10000 else t
    except Exception:
        return 801


def _f(v):
    return f"{float(v):.7f}".rstrip("0").rstrip(".")


def _actions(i, wp, gid):
    acts = []
    if wp.get("gimbal_pitch") is not None:
        acts.append(("gimbalRotate", f"""
            <wpml:gimbalRotateMode>absoluteAngle</wpml:gimbalRotateMode>
            <wpml:gimbalPitchRotateEnable>1</wpml:gimbalPitchRotateEnable>
            <wpml:gimbalPitchRotateAngle>{_f(wp['gimbal_pitch'])}</wpml:gimbalPitchRotateAngle>
            <wpml:gimbalRollRotateEnable>0</wpml:gimbalRollRotateEnable>
            <wpml:gimbalRollRotateAngle>0</wpml:gimbalRollRotateAngle>
            <wpml:gimbalYawRotateEnable>0</wpml:gimbalYawRotateEnable>
            <wpml:gimbalYawRotateAngle>0</wpml:gimbalYawRotateAngle>
            <wpml:gimbalRotateTimeEnable>0</wpml:gimbalRotateTimeEnable>
            <wpml:gimbalRotateTime>0</wpml:gimbalRotateTime>
            <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>"""))
    if wp.get("hover_s"):
        acts.append(("hover", f"<wpml:hoverTime>{_f(wp['hover_s'])}</wpml:hoverTime>"))
    if wp.get("record") == "start":
        acts.append(("startRecord", "<wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>"))
    if wp.get("photo"):
        acts.append(("takePhoto", f"<wpml:fileSuffix>wp{i}</wpml:fileSuffix><wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>"))
    if wp.get("record") == "stop":
        acts.append(("stopRecord", "<wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>"))
    if not acts:
        return ""
    body = "".join(f"""
        <wpml:action>
          <wpml:actionId>{n}</wpml:actionId>
          <wpml:actionActuatorFunc>{func}</wpml:actionActuatorFunc>
          <wpml:actionActuatorFuncParam>{params}
          </wpml:actionActuatorFuncParam>
        </wpml:action>""" for n, (func, params) in enumerate(acts))
    return f"""
      <wpml:actionGroup>
        <wpml:actionGroupId>{gid}</wpml:actionGroupId>
        <wpml:actionGroupStartIndex>{i}</wpml:actionGroupStartIndex>
        <wpml:actionGroupEndIndex>{i}</wpml:actionGroupEndIndex>
        <wpml:actionGroupMode>sequence</wpml:actionGroupMode>
        <wpml:actionTrigger><wpml:actionTriggerType>reachPoint</wpml:actionTriggerType></wpml:actionTrigger>{body}
      </wpml:actionGroup>"""


def _mission_config(s, payload_enum):
    lost_action = f"\n    <wpml:executeRCLostAction>{s['rc_lost_action']}</wpml:executeRCLostAction>" \
        if s["rc_lost"] == "executeLostAction" else "\n    <wpml:executeRCLostAction>hover</wpml:executeRCLostAction>"
    return f"""
  <wpml:missionConfig>
    <wpml:flyToWaylineMode>{s['fly_to_wayline_mode']}</wpml:flyToWaylineMode>
    <wpml:finishAction>{s['finish_action']}</wpml:finishAction>
    <wpml:exitOnRCLost>{s['rc_lost']}</wpml:exitOnRCLost>{lost_action}
    <wpml:takeOffSecurityHeight>{_f(s['takeoff_security_height'])}</wpml:takeOffSecurityHeight>
    <wpml:globalTransitionalSpeed>{_f(s['transitional_speed'])}</wpml:globalTransitionalSpeed>
    <wpml:droneInfo>
      <wpml:droneEnumValue>{config.WPML_DRONE_ENUM}</wpml:droneEnumValue>
      <wpml:droneSubEnumValue>{config.WPML_DRONE_SUB}</wpml:droneSubEnumValue>
    </wpml:droneInfo>
    <wpml:payloadInfo>
      <wpml:payloadEnumValue>{payload_enum}</wpml:payloadEnumValue>
      <wpml:payloadSubEnumValue>{config.WPML_PAYLOAD_SUB}</wpml:payloadSubEnumValue>
      <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>
    </wpml:payloadInfo>
  </wpml:missionConfig>"""


def build(name: str, waypoints: list, settings: dict, payload_index: str = "", author: str = "cloud") -> bytes:
    if len(waypoints) < 2:
        raise ValueError("Misi butuh minimal 2 waypoint")
    s = {**DEFAULT_SETTINGS, **(settings or {})}
    pe = payload_enum_from_index(payload_index)
    now = int(time.time() * 1000)
    mc = _mission_config(s, pe)

    tpl_marks, wl_marks = [], []
    for i, wp in enumerate(waypoints):
        h = float(wp["height"])
        spd = float(wp.get("speed") or s["speed"])
        coord = f"{_f(wp['lon'])},{_f(wp['lat'])}"
        pitch = wp.get("gimbal_pitch")
        acts = _actions(i, wp, i)
        tpl_marks.append(f"""
    <Placemark>
      <Point><coordinates>{coord}</coordinates></Point>
      <wpml:index>{i}</wpml:index>
      <wpml:ellipsoidHeight>{_f(h)}</wpml:ellipsoidHeight>
      <wpml:height>{_f(h)}</wpml:height>
      <wpml:waypointSpeed>{_f(spd)}</wpml:waypointSpeed>
      <wpml:useGlobalHeight>0</wpml:useGlobalHeight>
      <wpml:useGlobalSpeed>0</wpml:useGlobalSpeed>
      <wpml:useGlobalHeadingParam>1</wpml:useGlobalHeadingParam>
      <wpml:useGlobalTurnParam>1</wpml:useGlobalTurnParam>
      <wpml:gimbalPitchAngle>{_f(pitch) if pitch is not None else 0}</wpml:gimbalPitchAngle>{acts}
    </Placemark>""")
        wl_marks.append(f"""
      <Placemark>
        <Point><coordinates>{coord}</coordinates></Point>
        <wpml:index>{i}</wpml:index>
        <wpml:executeHeight>{_f(h)}</wpml:executeHeight>
        <wpml:waypointSpeed>{_f(spd)}</wpml:waypointSpeed>
        <wpml:waypointHeadingParam><wpml:waypointHeadingMode>{s['heading_mode']}</wpml:waypointHeadingMode></wpml:waypointHeadingParam>
        <wpml:waypointTurnParam>
          <wpml:waypointTurnMode>toPointAndStopWithDiscontinuityCurvature</wpml:waypointTurnMode>
          <wpml:waypointTurnDampingDist>0</wpml:waypointTurnDampingDist>
        </wpml:waypointTurnParam>{acts}
      </Placemark>""")

    template = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml {NS}>
<Document>
  <wpml:author>{escape(author)}</wpml:author>
  <wpml:createTime>{now}</wpml:createTime>
  <wpml:updateTime>{now}</wpml:updateTime>{mc}
  <Folder>
    <wpml:templateType>waypoint</wpml:templateType>
    <wpml:useGlobalTransitionalSpeed>0</wpml:useGlobalTransitionalSpeed>
    <wpml:templateId>0</wpml:templateId>
    <wpml:waylineCoordinateSysParam>
      <wpml:coordinateMode>WGS84</wpml:coordinateMode>
      <wpml:heightMode>relativeToStartPoint</wpml:heightMode>
      <wpml:positioningType>GPS</wpml:positioningType>
    </wpml:waylineCoordinateSysParam>
    <wpml:autoFlightSpeed>{_f(s['speed'])}</wpml:autoFlightSpeed>
    <wpml:transitionalSpeed>{_f(s['transitional_speed'])}</wpml:transitionalSpeed>
    <wpml:gimbalPitchMode>usePointSetting</wpml:gimbalPitchMode>
    <wpml:globalWaypointHeadingParam><wpml:waypointHeadingMode>{s['heading_mode']}</wpml:waypointHeadingMode></wpml:globalWaypointHeadingParam>
    <wpml:globalWaypointTurnMode>toPointAndStopWithDiscontinuityCurvature</wpml:globalWaypointTurnMode>
    <wpml:globalUseStraightLine>1</wpml:globalUseStraightLine>{''.join(tpl_marks)}
  </Folder>
</Document>
</kml>
"""
    waylines = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml {NS}>
  <Document>{mc}
    <Folder>
      <wpml:templateId>0</wpml:templateId>
      <wpml:executeHeightMode>relativeToStartPoint</wpml:executeHeightMode>
      <wpml:waylineId>0</wpml:waylineId>
      <wpml:autoFlightSpeed>{_f(s['speed'])}</wpml:autoFlightSpeed>{''.join(wl_marks)}
    </Folder>
  </Document>
</kml>
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("wpmz/template.kml", template)
        z.writestr("wpmz/waylines.wpml", waylines)
    return buf.getvalue()


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()
