import io
import zipfile
import xml.dom.minidom

import pytest
import wpml

WPS = [
    {"lat": -6.9147, "lon": 107.6098, "height": 40},
    {"lat": -6.9150, "lon": 107.6100, "height": 40, "photo": True, "gimbal_pitch": -45},
    {"lat": -6.9152, "lon": 107.6095, "height": 50, "hover_s": 5},
]


def test_kmz_structure_and_xml_valid():
    kmz = wpml.build("Uji", WPS, {}, payload_index="10801-0-0")
    z = zipfile.ZipFile(io.BytesIO(kmz))
    names = set(z.namelist())
    assert {"wpmz/template.kml", "wpmz/waylines.wpml"} <= names
    for n in ("wpmz/template.kml", "wpmz/waylines.wpml"):
        xml.dom.minidom.parseString(z.read(n))  # gagal bila XML rusak


def test_waypoint_count_and_namespace():
    kmz = wpml.build("Uji", WPS, {}, payload_index="10801-0-0")
    wl = zipfile.ZipFile(io.BytesIO(kmz)).read("wpmz/waylines.wpml").decode()
    assert "http://www.autel.com/wpmz/1.0.0" in wl
    assert wl.count("<Placemark>") == len(WPS)


def test_payload_enum_from_index():
    assert wpml.payload_enum_from_index("10801-0-0") == 801


def test_needs_two_waypoints():
    with pytest.raises(ValueError):
        wpml.build("Uji", WPS[:1], {})


def test_md5_is_stable():
    assert wpml.md5(b"abc") == "900150983cd24fb0d6963f7d28e17f72"
