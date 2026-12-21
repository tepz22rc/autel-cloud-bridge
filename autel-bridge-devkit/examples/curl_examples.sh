#!/usr/bin/env bash
# Contoh pemanggilan Autel Bridge API dengan curl.
# Pemakaian: B=http://IP:8000 K=acc_xxx GW=TH0000000001 bash curl_examples.sh
set -e
: "${B:?isi B=http://IP-bridge:8000}"; : "${K:?isi K=api-key}"; : "${GW:?isi GW=SN-remote}"
J='Content-Type: application/json'; A="X-API-Key: $K"
p() { echo -e "\n# $1"; }

p "Kesehatan layanan";        curl -s $B/api/v1/health
p "Daftar perangkat";         curl -s -H "$A" $B/api/v1/devices
p "Telemetri GeoJSON";        curl -s -H "$A" $B/api/v1/telemetry.geojson
p "Mulai live (URL video)";   curl -s -H "$A" -H "$J" -X POST $B/api/v1/devices/$GW/live/start -d '{"lens":"zoom","quality":3}'
p "Ambil kendali terbang";    curl -s -H "$A" -H "$J" -X POST $B/api/v1/devices/$GW/authority/flight -d '{}'
p "Zoom 10x";                 curl -s -H "$A" -H "$J" -X POST $B/api/v1/devices/$GW/camera/zoom -d '{"factor":10}'
p "Marker untuk pilot";       curl -s -H "$A" -H "$J" -X POST $B/api/v1/map/elements -d '{"name":"Titik kumpul","lat":-6.9146,"lon":107.6099}'
p "Status rute";              curl -s -H "$A" $B/api/v1/devices/$GW/route
echo -e "\n\n# Perintah terbang (jalankan manual, area aman):"
echo "curl -H \"$A\" -H \"$J\" -X POST $B/api/v1/devices/$GW/flyto -d '{\"lat\":-6.9146,\"lon\":107.6099,\"height\":30,\"speed\":5}'"
echo "curl -H \"$A\" -X POST $B/api/v1/devices/$GW/flyto/stop    # STOP"
echo "curl -H \"$A\" -X POST $B/api/v1/devices/$GW/rth           # RTH"
