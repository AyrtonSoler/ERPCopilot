# Copiloto ERP (TC3094)

Copiloto conversacional embebido en un ERP web que responde, analiza, navega y ejecuta transacciones usando solo los datos de la empresa. La demo usa el catálogo y los documentos públicos de TYASA; **todos los datos transaccionales son sintéticos y no representan cifras de TYASA**.

- Diseño: [`docs/ERPCopilot_DesignDocument.md`](docs/ERPCopilot_DesignDocument.md)
- Plan de desarrollo: [`docs/PLAN.md`](docs/PLAN.md)

> Estado: en construcción (Fase 8: evaluación). Las instrucciones completas de instalación, demo y evaluación se completan en la Fase 9.

## Requisitos

- [uv](https://docs.astral.sh/uv/) (Python 3.12 se instala solo)
- Docker con Docker Compose
- Node.js 20+ (solo para desarrollar el front; en Docker no hace falta)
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

### Interfaz web

En dos terminales:

```bash
make api       # API en http://localhost:8000
make front     # front en http://localhost:5173 (reenvía /api a la API)
```

Todo en Docker (base, API y front servido por nginx), sin instalar Python ni Node:

```bash
make docker-up     # http://localhost:8080
make docker-seed   # la primera vez: datos sintéticos y documentos del RAG
```

El front es una PWA (React + Vite + TypeScript + Tailwind + ECharts): selector de los 9
usuarios de demo, inicio por rol, una pantalla de tabla con filtros para Pedidos, Clientes,
Inventario, Cuentas por cobrar y Órdenes, y el panel del copiloto. Detalle en
[`frontend/README.md`](frontend/README.md); contrato de la API en [`docs/api.md`](docs/api.md).

### Evaluación

```bash
make eval MODEL=cloud              # 134 casos; ~4-8 USD con la API de Anthropic
make eval MODEL=cloud CONJUNTOS=permisos,redteam LIMITE=5 SIN_JUEZ=1   # corrida corta
make eval-comparar                 # nube vs local vs híbrido
make eval-humana                   # 20 respuestas + plantillas para 2-3 evaluadores
```

Conjuntos, métricas, detectores de ataque y cómo leer el reporte: [`eval/README.md`](eval/README.md).

Detalle del conjunto de datos y de las anomalías sembradas para la demo: [`data/README.md`](data/README.md).
Capa semántica, niveles de acceso y RLS: [`backend/semantic/README.md`](backend/semantic/README.md).
Documentos, recuperación híbrida y verificador: [`backend/rag/README.md`](backend/rag/README.md).

## Hooks de git

`.githooks/commit-msg` rechaza mensajes de commit con atribución a herramientas de IA. Se activa una vez por clon con `git config core.hooksPath .githooks`.
