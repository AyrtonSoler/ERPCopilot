# Comandos del proyecto. Requiere uv (https://docs.astral.sh/uv/) y Docker.
.PHONY: setup db seed validate test lint fmt api chat openapi

setup:          ## Instala dependencias de Python
	uv sync

db:             ## Levanta PostgreSQL + pgvector
	docker compose up -d db

seed:           ## Genera los datos sintéticos (semilla fija), los carga y los valida
	uv run python -m data.generator.seed

validate:       ## Corre solo las validaciones sobre la base cargada
	uv run python -m data.generator.validate

test:           ## Corre la suite de pruebas
	uv run pytest

lint:           ## Revisa estilo
	uv run ruff check .
	uv run ruff format --check .

fmt:            ## Formatea el código
	uv run ruff format .
	uv run ruff check --fix .

api:            ## Levanta la API (FastAPI) en http://localhost:8000
	uv run uvicorn backend.app.main:app --reload --port 8000

chat:           ## Chat en la terminal: make chat USUARIO=vendedor
	uv run python -m backend.copilot.cli --usuario $(or $(USUARIO),cfo)

openapi:        ## Exporta el contrato de la API a docs/openapi.json
	uv run python -m backend.app.openapi
