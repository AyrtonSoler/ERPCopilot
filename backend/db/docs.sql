-- =============================================================================
-- Repositorio de documentos del RAG (esquema `docs`).
--
-- Separado del esquema `erp` para que `make seed` no borre los documentos y
-- viceversa. Lo crea y llena `make ingest` (backend/rag/ingest.py).
--
-- Los documentos de data/docs/sintetico son SINTÉTICOS; los de data/docs/real
-- transcriben información pública de TYASA (ver data/docs/real/SOURCES.md).
-- =============================================================================

-- Las extensiones van en `public`, explícito: el usuario administrador se llama
-- `erp`, así que con el search_path por defecto ("$user", public) se crearían
-- dentro del esquema `erp`, y `make seed` (DROP SCHEMA erp CASCADE) se las
-- llevaría junto con la columna de embeddings.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;
DO $$
DECLARE e record;
BEGIN
    FOR e IN SELECT x.extname FROM pg_extension x JOIN pg_namespace n ON n.oid = x.extnamespace
              WHERE x.extname IN ('vector', 'unaccent') AND n.nspname <> 'public'
    LOOP
        EXECUTE format('ALTER EXTENSION %I SET SCHEMA public', e.extname);
    END LOOP;
END $$;
SET search_path TO docs, public;

CREATE SCHEMA IF NOT EXISTS docs;
COMMENT ON SCHEMA docs IS 'Documentos del copiloto (RAG): fragmentos con texto, tsvector y embedding.';

-- Búsqueda léxica en español sin acentos: "crédito" y "credito" dan el mismo lexema.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_ts_config c JOIN pg_namespace n ON n.oid = c.cfgnamespace
         WHERE c.cfgname = 'es_unaccent' AND n.nspname = 'docs'
    ) THEN
        CREATE TEXT SEARCH CONFIGURATION docs.es_unaccent (COPY = pg_catalog.spanish);
        ALTER TEXT SEARCH CONFIGURATION docs.es_unaccent
            ALTER MAPPING FOR hword, hword_part, word WITH public.unaccent, spanish_stem;
    END IF;
END $$;

DROP TABLE IF EXISTS docs.fragmentos;
DROP TABLE IF EXISTS docs.documentos;

CREATE TABLE docs.documentos (
    id            serial PRIMARY KEY,
    clave         text NOT NULL UNIQUE,          -- se usa en las citas: [POL-CRED-01 §3]
    titulo        text NOT NULL,
    -- Áreas a las que pertenece ('general' = cualquier rol con algún acceso).
    areas         text[] NOT NULL,
    -- publico: cualquier rol · interno: roles con acceso a alguna de sus áreas ·
    -- confidencial: roles con nivel T en alguna de sus áreas.
    sensibilidad  text NOT NULL CHECK (sensibilidad IN ('publico', 'interno', 'confidencial')),
    origen        text NOT NULL CHECK (origen IN ('real', 'sintetico')),
    version       text,
    fecha         date,
    fuente        text,
    archivo       text NOT NULL,
    sha256        text NOT NULL,
    embebedor     text NOT NULL,                 -- modelo con que se calcularon los vectores
    metadatos     jsonb NOT NULL DEFAULT '{}'    -- resto del front matter (no se muestra al modelo)
);

CREATE TABLE docs.fragmentos (
    id            serial PRIMARY KEY,
    documento_id  int NOT NULL REFERENCES docs.documentos(id) ON DELETE CASCADE,
    parrafo       int NOT NULL,                  -- número de párrafo dentro del documento
    seccion       text NOT NULL,
    texto         text NOT NULL,
    tsv           tsvector GENERATED ALWAYS AS (
                      setweight(to_tsvector('docs.es_unaccent'::regconfig, seccion), 'B') ||
                      setweight(to_tsvector('docs.es_unaccent'::regconfig, texto), 'A')
                  ) STORED,
    embedding     public.vector(768) NOT NULL,
    UNIQUE (documento_id, parrafo)
);

CREATE INDEX fragmentos_tsv ON docs.fragmentos USING gin (tsv);
-- Sin índice HNSW a propósito: con unos cientos de fragmentos la búsqueda
-- exacta es instantánea y no pierde resultados al combinarse con el filtro de
-- permisos (un índice aproximado filtra después de buscar y puede devolver
-- menos de k fragmentos permitidos).

-- La aplicación solo lee. El filtro de permisos lo pone backend/rag/retriever.py
-- en la misma consulta de búsqueda.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
        GRANT USAGE ON SCHEMA docs TO erp_app;
        GRANT SELECT ON ALL TABLES IN SCHEMA docs TO erp_app;
    END IF;
END $$;
