"""Konfigurasi dari environment (.env)."""
import os


def env(name, default=None, cast=str):
    v = os.getenv(name)
    if v is None or v == "":
        return default
    try:
        return cast(v)
    except Exception:
        return default


PUBLIC_HOST = env("PUBLIC_HOST", "localhost")
DATA_DIR = env("DATA_DIR", "/data")

# MQTT
MQTT_HOST = env("MQTT_HOST", "mosquitto")
MQTT_PORT = env("MQTT_PORT", 1883, int)
MQTT_USER = env("MQTT_USER", "server")
MQTT_PASS = env("MQTT_PASS", "") or env("MQTT_SERVER_PASS", "")   # fallback saat jalan di luar Docker (VS Code debug)
# Akun yang diberikan ke remote untuk jalur DRC (drc_mode_enter)
DRC_MQTT_USER = env("DRC_MQTT_USER", "drc")
DRC_MQTT_PASS = env("DRC_MQTT_PASS", "")
DRC_MQTT_ADDRESS = env("DRC_MQTT_ADDRESS", f"{PUBLIC_HOST}:1883")

# Web / auth
JWT_SECRET = env("JWT_SECRET", "change-me")
JWT_HOURS = env("JWT_HOURS", 12, int)
ADMIN_USER = env("ADMIN_USER", "admin")
ADMIN_PASS = env("ADMIN_PASS", "")
CORS_ORIGINS = [o.strip() for o in env("CORS_ORIGINS", "*").split(",") if o.strip()]

# Media server (MediaMTX)
RTMP_PUSH_BASE = env("RTMP_PUSH_BASE", f"rtmp://{PUBLIC_HOST}:1935/live")
HLS_BASE = env("HLS_BASE", f"http://{PUBLIC_HOST}:8888/live")
WEBRTC_BASE = env("WEBRTC_BASE", f"http://{PUBLIC_HOST}:8889/live")
RTSP_BASE = env("RTSP_BASE", f"rtsp://{PUBLIC_HOST}:8554/live")

# Object storage (MinIO) untuk media dari remote
S3_INTERNAL_ENDPOINT = env("S3_INTERNAL_ENDPOINT", "minio:9000")
S3_PUBLIC_ENDPOINT = env("S3_PUBLIC_ENDPOINT", f"http://{PUBLIC_HOST}:9000")
S3_BUCKET = env("S3_BUCKET", "media")
S3_REGION = env("S3_REGION", "us-east-1")
S3_ADMIN_KEY = env("S3_ADMIN_KEY", "") or env("MINIO_ROOT_USER", "")
S3_ADMIN_SECRET = env("S3_ADMIN_SECRET", "") or env("MINIO_ROOT_PASSWORD", "")
S3_UPLOAD_KEY = env("S3_UPLOAD_KEY", "")        # akun khusus upload yang diberikan ke remote
S3_UPLOAD_SECRET = env("S3_UPLOAD_SECRET", "")

# File misi (WPML) – nilai enum model, bisa disesuaikan bila remote menolak file
APP_BASE_URL = env("APP_BASE_URL", f"http://{PUBLIC_HOST}:8000")
WPML_DRONE_ENUM = env("WPML_DRONE_ENUM", 11000, int)      # EVO Max 4T/4N menurut dokumentasi WPML
WPML_DRONE_SUB = env("WPML_DRONE_SUB", 0, int)            # 0 = 4T
WPML_PAYLOAD_ENUM = env("WPML_PAYLOAD_ENUM", 0, int)      # 0 = otomatis dari payload_index (mis. 10801 -> 801)
WPML_PAYLOAD_SUB = env("WPML_PAYLOAD_SUB", 0, int)
WPML_FILE_EXT = env("WPML_FILE_EXT", "kmz")

# HMS (kamus peringatan resmi Autel)
HMS_JSON_URL = env("HMS_JSON_URL", "https://doc.autelrobotics.cn/assets/files/00.hms-4139ec58083198ec19996608974becf9.json")

# Batas keamanan default (bisa diubah per perintah, tapi tidak melebihi ini)
LIMIT_MAX_HEIGHT = env("LIMIT_MAX_HEIGHT", 120.0, float)
LIMIT_MAX_DISTANCE = env("LIMIT_MAX_DISTANCE", 1000.0, float)
LIMIT_MAX_SPEED = env("LIMIT_MAX_SPEED", 12.0, float)
REPLY_TIMEOUT = env("REPLY_TIMEOUT", 8.0, float)
