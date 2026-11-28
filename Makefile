# Comandos del proyecto. Requiere uv (https://docs.astral.sh/uv/) y Docker.
.PHONY: setup db seed validate test lint fmt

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
