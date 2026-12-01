# Copiloto ERP (TC3094)

Copiloto conversacional embebido en un ERP web que responde, analiza, navega y ejecuta transacciones usando solo los datos de la empresa. La demo usa el catálogo y los documentos públicos de TYASA; **todos los datos transaccionales son sintéticos y no representan cifras de TYASA**.

- Diseño: [`docs/ERPCopilot_DesignDocument.md`](docs/ERPCopilot_DesignDocument.md)
- Plan de desarrollo: [`docs/PLAN.md`](docs/PLAN.md)

> Estado: en construcción (Fase 2: políticas y capa semántica). Las instrucciones completas de instalación, demo y evaluación se completan en la Fase 9.

## Requisitos

- [uv](https://docs.astral.sh/uv/) (Python 3.12 se instala solo)
- Docker con Docker Compose
- Una API key de Anthropic (modo por defecto; no requiere GPU)

## Inicio rápido

```bash
cp .env.example .env          # agrega tu ANTHROPIC_API_KEY
git config core.hooksPath .githooks
make setup
make db
make seed      # datos sintéticos con semilla fija + validaciones
make ingest    # documentos del RAG (descarga e5 y el reranker la 1a vez, ~1.5 GB)
make chat      # copiloto en la terminal; /pendientes y /aprobar <id> resuelven tarjetas
make test
```

Detalle del conjunto de datos y de las anomalías sembradas para la demo: [`data/README.md`](data/README.md).
Capa semántica, niveles de acceso y RLS: [`backend/semantic/README.md`](backend/semantic/README.md).
Documentos, recuperación híbrida y verificador: [`backend/rag/README.md`](backend/rag/README.md).

## Hooks de git

`.githooks/commit-msg` rechaza mensajes de commit con atribución a herramientas de IA. Se activa una vez por clon con `git config core.hooksPath .githooks`.
