# Perintah harian tim. Jalankan "make help" untuk daftar lengkap.
SHELL := /bin/bash
BRIDGE := autel-bridge
PY := .venv/bin/python
COMPOSE := docker compose --project-directory $(BRIDGE) -f $(BRIDGE)/docker-compose.yml

.PHONY: help setup venv up infra down logs rebuild sim dashboard test lint clean

help: ## Tampilkan daftar perintah
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

setup: venv ## Sekali di awal: buat .env dev, venv Python, jalankan semua layanan
	bash $(BRIDGE)/dev-setup-mac.sh

venv: ## Buat/perbarui virtualenv Python (.venv)
	@test -d .venv || python3 -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r $(BRIDGE)/app/requirements.txt -r requirements-dev.txt

up: ## Jalankan semua layanan (termasuk bridge) di Docker
	$(COMPOSE) up -d --build

infra: ## Jalankan MQTT, video, MinIO saja (bridge dijalankan dari VS Code debugger)
	$(COMPOSE) up -d mosquitto mediamtx minio minio-init
	-$(COMPOSE) stop bridge

down: ## Hentikan semua layanan
	$(COMPOSE) down

logs: ## Lihat log bridge (Ctrl+C untuk keluar)
	$(COMPOSE) logs -f --tail 100 bridge

rebuild: ## Build ulang container bridge setelah mengubah kode Python
	$(COMPOSE) up -d --build bridge

sim: ## Jalankan remote + drone palsu ke bridge lokal
	@set -a; source $(BRIDGE)/.env; set +a; \
	$(PY) autel-bridge-devkit/fake_remote.py --host localhost --user $$MQTT_RC_USER --password $$MQTT_RC_PASS

dashboard: ## Jalankan Field Dashboard di http://localhost:8080
	cd field-dashboard/web && python3 -m http.server 8080

test: ## Jalankan unit test
	$(PY) -m pytest -q

lint: ## Cek sintaks Python dan JavaScript
	$(PY) -m compileall -q $(BRIDGE)/app autel-bridge-devkit
	node --check field-dashboard/web/app.js

clean: ## Hapus cache Python
	find . -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache
