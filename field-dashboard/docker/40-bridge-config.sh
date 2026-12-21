#!/bin/sh
# Tulis alamat bridge default ke config.js saat container start
echo "window.BRIDGE_URL = \"${BRIDGE_URL:-}\";" > /usr/share/nginx/html/config.js
