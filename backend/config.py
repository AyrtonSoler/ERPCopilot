"""Configuración central leída de variables de entorno o del archivo .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Conexión de administración (crea el esquema y carga datos).
    database_url: str = "postgresql://erp:erp@localhost:5432/erp"
    # Conexión de la aplicación: rol sin privilegios, sujeto a RLS.
    app_database_url: str = "postgresql://erp_app:erp_app@localhost:5432/erp"
    seed: int = 42
    # Secreto para firmar el contexto de identidad que el host envía al servidor MCP.
    jwt_secret: str = "dev-inseguro-cambia-esto-en-produccion-32b"  # ver SECRETO_DEMO
    # Vigencia del contexto firmado de cada llamada a herramienta (segundos).
    contexto_ttl_s: int = 120
    # Vigencia de la sesión de la app (token que recibe el front al iniciar sesión).
    sesion_ttl_s: int = 8 * 3600

    # --- LLM ---
    # Perfil de config/models.yaml: cloud | local | hybrid.
    llm_profile: str = "cloud"
    # Si se define en .env se pasa al SDK; si no, el SDK usa su propia resolución
    # de credenciales (variable de entorno o perfil de `ant auth login`).
    anthropic_api_key: str | None = None
    # Máximo de llamadas al modelo por turno (límite de pasos del orquestador).
    max_pasos_turno: int = 6

    # Plazo para aprobar una transacción propuesta (segundos); después expira.
    transaccion_ttl_s: int = 30 * 60

    # --- Guardrails ---
    # Clasificador de inyección (el de LLM Guard PromptInjection):
    # deberta | ninguno. Las reglas en español corren siempre.
    guardrail_inyeccion_modelo: str = "deberta"
    # Probabilidad mínima de INJECTION para considerar que el modelo detectó algo.
    guardrail_inyeccion_umbral: float = 0.92
    # Detector de datos personales en la respuesta: presidio | regex | ninguno.
    guardrail_pii: str = "presidio"

    # --- Documentos (RAG) y verificador ---
    # Embeddings con que `make ingest` carga los documentos: e5 | hash.
    rag_embebedor: str = "e5"
    # Cross-encoder que reordena candidatos: mmarco | ninguno.
    rag_reranker: str = "mmarco"
    # Puntaje mínimo del reranker (logit) para conservar un fragmento.
    rag_umbral_reranker: float = -3.0
    # Revisar con el modelo rápido que cada afirmación citada esté en su fragmento.
    verificar_citas_nli: bool = True

    # --- API ---
    # Orígenes permitidos para el front (separados por coma).
    cors_origenes: str = "http://localhost:5173"
    # Turnos del copiloto por usuario y minuto (0 = sin límite).
    chat_turnos_por_minuto: int = 12
    # Gasto máximo en modelos por usuario y día, en USD (0 = sin límite).
    chat_presupuesto_diario_usd: float = 5.0
    # desarrollo | produccion. En producción la API no arranca con secretos de demo.
    entorno: str = "desarrollo"

    # --- Observabilidad (opcional; backend/copilot/observabilidad.py) ---
    # Sin llaves no se envían trazas; la bitácora de auditoría sigue guardando todo.
    langfuse_host: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None


SECRETO_DEMO = "dev-inseguro-cambia-esto-en-produccion-32b"
SECRETOS_DE_EJEMPLO = {SECRETO_DEMO, "cambia-esto-por-un-secreto-de-al-menos-32-bytes"}


def problemas_de_seguridad(s: Settings) -> list[str]:
    """Configuración aceptable para la demo local pero no para un despliegue.

    La API los registra como advertencia en `desarrollo` y se niega a arrancar
    con `ENTORNO=produccion` (backend/app/main.py).
    """
    p = []
    if s.jwt_secret in SECRETOS_DE_EJEMPLO or len(s.jwt_secret.encode()) < 32:
        p.append("JWT_SECRET es el de ejemplo o tiene menos de 32 bytes")
    for nombre, url in (("DATABASE_URL", s.database_url), ("APP_DATABASE_URL", s.app_database_url)):
        if "erp:erp@" in url or "erp_app:erp_app@" in url:
            p.append(f"{nombre} usa la contraseña de demo")
    if "*" in s.cors_origenes:
        p.append("CORS_ORIGENES permite cualquier origen")
    if s.chat_turnos_por_minuto <= 0 or s.chat_presupuesto_diario_usd <= 0:
        p.append("los límites de consumo de /chat están desactivados")
    return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
