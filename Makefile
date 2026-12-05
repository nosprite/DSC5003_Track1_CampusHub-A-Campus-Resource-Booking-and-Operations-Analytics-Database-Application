.PHONY: up demo down logs test benchmark openapi
up:
	docker compose up --build -d

demo: up
	docker compose --profile demo run --rm seed

down:
	docker compose down

logs:
	docker compose logs -f --tail=100 api worker beat

test:
	.venv/bin/ruff check scripts
	.venv/bin/ruff format --check scripts
	cd backend && ../.venv/bin/ruff check app tests && ../.venv/bin/ruff format --check app tests && ../.venv/bin/pytest --cov=app --cov-report=term-missing --cov-fail-under=80
	cd frontend && npm run lint && npm run format:check && npm test && npm run build

benchmark:
	.venv/bin/python scripts/benchmark.py --base-url http://localhost:8000

openapi:
	.venv/bin/python scripts/export_openapi.py --url http://localhost:8000/openapi.json
