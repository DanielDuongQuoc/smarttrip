# Tiện ích cho bash/macOS/Linux (Windows: xem lệnh PowerShell trong README.md)
PY ?= backend/.venv/bin/python

.PHONY: up down reset ps seed seed-check psql

up:
	docker compose up -d --wait

down:
	docker compose down

reset:
	docker compose down -v && docker compose up -d --wait

ps:
	docker compose ps

seed:
	cd backend && ../$(PY) db/seed.py --with-schema

seed-check:
	cd backend && ../$(PY) db/seed.py --dry-run

psql:
	docker exec -it smarttrip-postgres psql -U $${POSTGRES_USER:-smarttrip} -d $${POSTGRES_DB:-smarttrip}
