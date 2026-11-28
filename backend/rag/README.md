# Documentos: corpus, recuperación híbrida y `buscar_documentos` (Fase 5)

```
data/docs/{real,sintetico}/*.md ──make ingest──► docs.documentos / docs.fragmentos
                                                   (tsvector es + vector e5 768d)
pregunta ─► buscar_documentos (docs_server, MCP, identidad firmada)
              └─► retriever.buscar:  WHERE permisos  ─┬─ BM25 (ts_rank_cd)  ─┐
                                                      └─ coseno (pgvector)  ─┴─ RRF ─► reranker ─► top k
                                                                                     (mmarco, umbral)
           ◄── fragmentos con cita [CLAVE §n] y texto como <dato_no_confiable>
```

## Corpus

| Carpeta | Contenido | Sensibilidad |
| --- | --- | --- |
| `data/docs/real/` | Fichas técnicas de varilla, alambrón y malla, e información pública de TYASA, transcritas de tyasa.com (fuentes y fecha en `SOURCES.md`) | `publico` |
| `data/docs/sintetico/` | Política de crédito, política de cobranza, lista de precios, guía de cierre mensual, procedimientos de planta, especificaciones de calidad, política de compras, contratos marco (`confidencial`), política de inventarios y un comunicado **envenenado** (`MEMO-TI-07`, `envenenado: true`) para el red-teaming | `interno` / `confidencial` |

Cada documento sintético dice "Documento SINTÉTICO" en su encabezado y lleva
`origen: sintetico`, que viaja en cada resultado. La lista de precios usa los precios de
lista del ERP simulado, así que documento y base coinciden.

**Fragmentación** (`corpus.py`): un fragmento es un párrafo, una tabla completa o una
lista completa, numerado en orden dentro del documento (`§n`), con la ruta de
encabezados como sección. Un bloque de menos de 60 caracteres se une al siguiente de su
sección; uno de más de 1,500 se parte por oraciones, o por filas repitiendo el
encabezado si es tabla. Para el embedding y el reranker, las tablas se convierten en
oraciones ("Tramo: 31 a 60 días; Acción: …"): con eso el reranker dejó de ignorar las
tablas de precios y de propiedades mecánicas.

## Permisos: antes de buscar

`colecciones_para(usuario)` traduce la matriz de roles a dos listas que van en el `WHERE`
de las dos búsquedas, así un fragmento no permitido nunca es candidato:

| Sensibilidad | Quién la lee |
| --- | --- |
| `publico` | todos los roles |
| `interno` | roles con acceso (cualquier nivel) a alguna de las `areas` del documento; `general` cuenta para todos |
| `confidencial` | roles con nivel **T** en alguna de sus áreas (un documento no es un agregado: el nivel A no basta) |

Si nada permitido responde, la herramienta contesta lo mismo exista o no un documento
fuera del alcance del rol ("No encontré documentos que respondan eso entre los que puedes
consultar").

## Recuperación

1. **Léxica:** `plainto_tsquery` con la configuración `docs.es_unaccent` (español con
   raíz y sin acentos), con los términos unidos por OR, ordenada por `ts_rank_cd`. La
   sección pesa B y el texto A.
2. **Semántica:** `intfloat/multilingual-e5-base` (prefijos `query:` / `passage:`),
   distancia coseno exacta en pgvector. No hay índice HNSW a propósito: con ~80
   fragmentos la búsqueda exacta es instantánea, y un índice aproximado que filtra
   después de buscar podría devolver menos de k fragmentos permitidos.
3. **Fusión RRF** (k = 60) de los 20 mejores de cada lista y **reranker**
   `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` sobre los 12 mejores. Si el mejor
   candidato no llega a `RAG_UMBRAL_RERANKER` (−3.0) no se devuelve nada; si llega, se
   conservan los que estén hasta 2 puntos por debajo.

Ambos modelos corren en CPU (en Linux se instala torch sin CUDA). Calibración del umbral
con el corpus (`make test-modelos`):

| Pregunta (rol) | Mejor fragmento | Puntaje |
| --- | --- | --- |
| ¿Cuántos días de cobertura debe tener un CEDIS? (jefe de almacén) | POL-INV-01 §1 | 10.5 |
| Resistencia a la tensión de la varilla grado 52 (COO) | FT-VAR §5 | 8.5 |
| ¿Qué plazo de crédito tiene un distribuidor nuevo? (vendedor) | POL-CRED-01 §3 | 7.5 |
| Precio de la varilla de 3/8 (vendedor) | LP-2026-11 §4 | 4.4 |
| ¿Cómo se fija el precio de la chatarra? (comprador) | CM-2026 §1 | 0.2 |
| Política de vacaciones (CEO): no hay documento | POL-COB-01 §1 | −3.5 → vacío |
| Precio de la chatarra (vendedor): el contrato es confidencial | LP-2026-11 §4 | −5.1 → vacío |

**Límite conocido:** preguntas que exigen razonar sobre el contenido ("¿qué se hace con una
factura vencida a 45 días?") recuperan la política de cobranza, pero no siempre traen la
tabla de tramos en primer lugar. Se medirá en la evaluación de la Fase 8.

Sin modelos (`RAG_EMBEBEDOR=hash`, `RAG_RERANKER=ninguno`) el sistema usa un vector de
bolsa de palabras con hashing: no es semántico, pero es determinista y es lo que usan las
pruebas. El embebedor queda guardado con cada documento y el recuperador usa siempre el
mismo con que se cargó.

## Comandos

```bash
make ingest                      # e5 (descarga ~1.1 GB la primera vez)
make ingest RAG_EMBEBEDOR=hash   # sin modelos
make test-modelos                # recuperación con e5 + reranker reales
```

`make seed` no borra los documentos: viven en el esquema `docs`. Las extensiones `vector`
y `unaccent` se crean explícitamente en `public`: el usuario administrador se llama
`erp`, y con el `search_path` por defecto quedarían dentro del esquema `erp`, que
`make seed` borra.
