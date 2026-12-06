# Comandos del proyecto. Requiere uv (https://docs.astral.sh/uv/) y Docker.
.PHONY: setup db seed ingest validate test test-llm test-modelos lint fmt api chat openapi \
	front-setup front front-test front-lint front-build docker-up docker-seed \
	eval eval-humana eval-humana-calificar eval-humana-agregar eval-comparar operacion observabilidad

setup:          ## Instala dependencias de Python y del front
	uv sync
	cd frontend && npm ci --no-audit --no-fund

db:             ## Levanta PostgreSQL + pgvector
	docker compose up -d db

seed:           ## Genera los datos sintéticos (semilla fija), los carga y los valida
	uv run python -m data.generator.seed

ingest:         ## Carga los documentos del RAG (embeddings e5; RAG_EMBEBEDOR=hash sin modelos)
	uv run python -m backend.rag.ingest $(if $(RAG_EMBEBEDOR),--embebedor $(RAG_EMBEBEDOR))

validate:       ## Corre solo las validaciones sobre la base cargada
	uv run python -m data.generator.validate

test:           ## Corre la suite de pruebas
	uv run pytest

test-llm:       ## Pruebas contra el modelo real (requiere ANTHROPIC_API_KEY; tiene costo)
	RUN_LLM_TESTS=1 uv run pytest -m llm -s

test-modelos:   ## e5, reranker y clasificador de inyección reales (descarga ~2.2 GB la 1a vez)
	RUN_MODEL_TESTS=1 uv run pytest -m modelos -s

eval:           ## Evaluación: make eval MODEL=cloud|local|hybrid [CONJUNTOS=a,b] [LIMITE=n] (tiene costo)
	uv run python -m eval.run_eval --modelo $(or $(MODEL),cloud) \
		$(if $(CONJUNTOS),--conjuntos $(CONJUNTOS)) $(if $(LIMITE),--limite $(LIMITE)) \
		$(if $(CASOS),--casos $(CASOS)) $(if $(SIN_JUEZ),--sin-juez)

eval-humana:    ## Exporta 20 respuestas y las plantillas CSV para 2-3 evaluadores
	uv run python -m eval.human.exportar $(if $(CORRIDA),$(CORRIDA))

eval-humana-calificar: ## Página para calificar las 20 respuestas en el navegador (descarga el CSV)
	uv run python -m eval.human.calificar
	@echo "Abre eval/human/calificar.html en el navegador"

eval-humana-agregar: ## Agrega las calificaciones humanas en eval/human/agregado.md
	uv run python -m eval.human.agregar

eval-comparar:  ## Tabla nube vs local vs híbrido con la última corrida de cada uno
	uv run python -m eval.comparar

operacion:      ## Costo, latencia, bloqueos y transacciones desde la bitácora: make operacion DIAS=7
	uv run python -m backend.copilot.operacion --dias $(or $(DIAS),7)

observabilidad: ## Langfuse en http://localhost:3000 (perfil opcional, ~2 GB de RAM)
	docker compose --profile observability up -d langfuse-web langfuse-worker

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

front-setup:    ## Instala dependencias del front (Node 20+)
	cd frontend && npm ci --no-audit --no-fund

front:          ## Front en http://localhost:5173 (reenvía /api a make api)
	cd frontend && npm run dev

front-test:     ## Pruebas del front (Vitest)
	cd frontend && npm test

front-lint:     ## Tipos (tsc) y ESLint del front
	cd frontend && npm run lint

front-build:    ## Compila el front (PWA) a frontend/dist
	cd frontend && npm run build

docker-up:      ## Base + API + front en Docker: http://localhost:8080
	docker compose up -d --build

docker-seed:    ## Carga datos sintéticos y documentos del RAG dentro de Docker
	docker compose run --rm api python -m data.generator.seed
	docker compose run --rm api python -m backend.rag.ingest
