# Comandos del proyecto. Requiere uv (https://docs.astral.sh/uv/) y Docker.
.PHONY: setup db test lint fmt

setup:          ## Instala dependencias de Python
	uv sync

db:             ## Levanta PostgreSQL + pgvector
	docker compose up -d db

test:           ## Corre la suite de pruebas
	uv run pytest

lint:           ## Revisa estilo
	uv run ruff check .
	uv run ruff format --check .

fmt:            ## Formatea el código
	uv run ruff format .
	uv run ruff check --fix .
