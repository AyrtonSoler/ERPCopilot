# CLAUDE.md — Copiloto ERP (TC3094)

Copiloto conversacional sobre un ERP simulado de TYASA. Diseño: `docs/ERPCopilot_DesignDocument.md`. Rúbricas: `docs/rubricas.md`. **Plan por fases: `docs/PLAN.md` — léelo al iniciar cada sesión** y trabaja solo en la fase indicada.

## Reglas no negociables

1. **Sin atribución.** Ningún commit ni PR lleva `Co-Authored-By: Claude`, "Generated with Claude Code" ni similar. El hook `.githooks/commit-msg` lo rechaza.
2. **El LLM nunca escribe SQL.** Produce una `ConsultaEstructurada` (métrica, dimensiones, filtros, periodo) que valida y compila `backend/semantic/compiler.py`. El SQL siempre va parametrizado.
3. **Los permisos se aplican en código**, en la capa de políticas y herramientas, nunca en el prompt. Lo que el rol no puede usar no se registra como herramienta.
4. **Identidad la pone el host**, no el modelo: los esquemas de herramientas que ve el LLM no incluyen usuario ni rol.
5. **Toda herramienta tiene entrada y salida Pydantic.**
6. **Nada se escribe en la BD sin aprobación explícita del usuario.** Las transacciones se proponen, se validan en código y se ejecutan solo tras el clic; todo queda en `auditoria`.
7. **Texto libre del ERP = dato no confiable**: se envuelve en `<dato_no_confiable>` antes de pasarlo al modelo.
8. **Ninguna cifra sin respaldo**: el verificador compara cada cifra de la respuesta con los resultados de herramientas del turno.
9. **Datos sintéticos marcados como tales** en la app y en el repo; no representan cifras de TYASA.
10. Regla contra inferencia: margen y costo nunca se devuelven por cliente o pedido a roles con lectura limitada.

## Convenciones

- Python 3.12 con `uv`. Backend en `backend/`, datos en `data/`, evaluación en `eval/`, front en `frontend/`.
- Nombres del dominio en español (`ventas_netas`, `crear_pedido`, `cartera_vencida`). Código comentado: la rúbrica evalúa documentación.
- Cada PR incluye tests y pasa `make test` y `make lint`.
- Una rama por fase (`feat/<fase>`), PR a `main`; el merge lo hace el autor.
- Al implementar la capa LLM (`backend/copilot/llm.py`), carga el skill `claude-api` para usar IDs y parámetros vigentes.
- Si una fase se alarga, aplica la regla de corte de `docs/PLAN.md` en lugar de ampliar alcance.

## Comandos

- `make setup` — instala dependencias
- `make db` — levanta PostgreSQL + pgvector
- `make test` / `make lint` / `make fmt`
