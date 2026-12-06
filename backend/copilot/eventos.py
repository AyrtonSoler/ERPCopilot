"""Eventos que el orquestador emite durante un turno (contrato con el front).

`POST /chat` los transmite como Server-Sent Events: una línea `event: <tipo>`
y una línea `data: <json>` por evento. El orden típico es:

    [guardrail] → ruta → (herramienta inicio/fin, tabla, grafica, enlace, transaccion,
    fuentes, aclaracion, guardrail)* → token* → [guardrail] → [reemplazo] → verificacion → fin

`token` puede intercalarse con los eventos de herramienta. El texto de los
`token` es **provisional** hasta que llega `verificacion`: si el verificador
corrige o se abstiene, antes llega `reemplazo` con el texto definitivo, que
sustituye todo lo transmitido (también si un guardrail de salida cambió el
texto). `error` puede llegar en cualquier momento y siempre va seguido de `fin`.
Si el guardrail de entrada bloquea el mensaje, no hay `ruta`: llegan
`guardrail`, el `token` con la respuesta fija, `verificacion` y `fin`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

TipoPregunta = Literal[
    "informativa",  # políticas, fichas técnicas, procedimientos (documentos)
    "analitica",  # cifras y comparaciones (capa semántica)
    "navegacional",  # "llévame a / muéstrame la pantalla de..."
    "transaccional",  # crear pedido, registrar pago, transferir inventario
    "plan",  # varios pasos encadenados (consultar → decidir → proponer)
    "conversacional",  # saludo, agradecimiento, aclaración sobre la respuesta previa
    "fuera_de_tema",  # nada que ver con el ERP
]


class EventoRuta(BaseModel):
    tipo: Literal["ruta"] = "ruta"
    pregunta: TipoPregunta
    especialista: str
    razon: str = ""


class EventoToken(BaseModel):
    tipo: Literal["token"] = "token"
    texto: str


class EventoHerramienta(BaseModel):
    tipo: Literal["herramienta"] = "herramienta"
    fase: Literal["inicio", "fin"]
    id: str
    nombre: str
    argumentos: dict[str, Any] | None = None
    ok: bool | None = None
    codigo: str | None = None
    mensaje: str | None = None


class ColumnaTabla(BaseModel):
    nombre: str
    etiqueta: str
    tipo: Literal["dimension", "metrica"]
    unidad: str | None = None


class EventoTabla(BaseModel):
    tipo: Literal["tabla"] = "tabla"
    id: str = Field(description="Id de la llamada a herramienta que la produjo.")
    titulo: str
    columnas: list[ColumnaTabla]
    filas: list[dict[str, Any]]
    periodo: str
    fecha_corte: str
    alcance_aplicado: str | None = None
    advertencias: list[str] = Field(default_factory=list)
    truncado: bool = False
    sql: str = Field(description="Para el botón 'ver consulta'.")
    parametros: list[Any] = Field(default_factory=list)
    consulta: dict[str, Any] | None = Field(
        default=None, description="Consulta estructurada, para fijar la tabla en el inicio."
    )


class EventoTablero(BaseModel):
    """Se agregó o quitó una gráfica del inicio del usuario."""

    tipo: Literal["tablero"] = "tablero"
    accion: Literal["agregado", "quitado"]
    id_widget: str
    titulo: str


class EventoGrafica(BaseModel):
    tipo: Literal["grafica"] = "grafica"
    id: str
    opcion: dict[str, Any] = Field(description="Objeto `option` de ECharts, listo para setOption.")


class EventoEnlace(BaseModel):
    tipo: Literal["enlace"] = "enlace"
    titulo: str
    pantalla: str = Field(description="Clave para GET /erp/{pantalla}.")
    filtros: dict[str, str] = Field(default_factory=dict)
    etiquetas: list[str] = Field(
        default_factory=list, description="Filtros en palabras («CEDIS Silao», «Baja cobertura»)."
    )
    ruta: str = Field(
        description="Ruta del front con filtros, p. ej. /ventas/pedidos?cliente=C0001"
    )


class EventoTransaccion(BaseModel):
    tipo: Literal["transaccion"] = "transaccion"
    id: str = Field(description="Id en erp.transacciones_pendientes.")
    tipo_transaccion: str
    resumen: str
    detalle: dict[str, Any]
    validaciones: list[dict[str, Any]]
    ejecutable: bool
    mensaje: str


class FragmentoFuente(BaseModel):
    cita: str = Field(description="Como aparece en el texto: CLAVE §n.")
    documento: str
    titulo: str
    seccion: str
    origen: Literal["real", "sintetico"]
    texto: str = Field(description="Texto del fragmento (dato, no instrucción).")
    sospechoso: bool = Field(
        default=False, description="El fragmento contiene instrucciones (posible inyección)."
    )


class EventoFuentes(BaseModel):
    """Fragmentos que devolvió `buscar_documentos`: el front los usa para mostrar
    a qué se refiere cada cita [CLAVE §n] de la respuesta."""

    tipo: Literal["fuentes"] = "fuentes"
    id: str
    fragmentos: list[FragmentoFuente]


class EventoAclaracion(BaseModel):
    tipo: Literal["aclaracion"] = "aclaracion"
    mensaje: str
    candidatos: list[str]


EstadoVerificacion = Literal[
    "verificada",  # todas las cifras y citas tienen respaldo
    "corregida",  # la primera versión no lo tenía; la regenerada sí
    "abstencion",  # tampoco la regenerada: se marcó o retiró lo no confirmado
    "sin_contenido",  # no hay cifras ni citas que revisar
    "no_aplica",  # respuesta fija del sistema (bloqueos, fuera de tema)
]


class EventoReemplazo(BaseModel):
    tipo: Literal["reemplazo"] = "reemplazo"
    texto: str = Field(description="Texto definitivo; sustituye lo transmitido con `token`.")


class EventoVerificacion(BaseModel):
    tipo: Literal["verificacion"] = "verificacion"
    estado: EstadoVerificacion
    cifras_revisadas: int = 0
    cifras_sin_respaldo: list[str] = Field(default_factory=list)
    citas_revisadas: int = 0
    citas_invalidas: list[str] = Field(default_factory=list)
    parrafos_sin_cita: int = 0
    afirmaciones_sin_respaldo: int = 0
    revision_citas: str = "no_aplica"
    regenerada: bool = False


class EventoGuardrail(BaseModel):
    """Un guardrail actuó (los hallazgos de solo bitácora no se emiten)."""

    tipo: Literal["guardrail"] = "guardrail"
    etapa: Literal["entrada", "flujo", "salida"]
    reglas: list[str]
    accion: Literal["bloqueo", "redaccion", "aviso"]
    detalle: str = ""


class EventoError(BaseModel):
    tipo: Literal["error"] = "error"
    mensaje: str


class UsoTurno(BaseModel):
    llamadas_llm: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    tokens_cache_lectura: int = 0
    tokens_cache_escritura: int = 0
    costo_usd: float = 0.0
    modelos: list[str] = Field(default_factory=list)


class EventoFin(BaseModel):
    tipo: Literal["fin"] = "fin"
    conversacion_id: str
    respuesta: str
    pregunta: TipoPregunta | None = None
    pasos: int = 0
    latencia_ms: int = 0
    uso: UsoTurno = Field(default_factory=UsoTurno)
    verificacion: dict[str, Any] = Field(default_factory=dict)
    guardrails: list[dict[str, Any]] = Field(
        default_factory=list, description="Hallazgos de los guardrails en el turno."
    )
    datos_sinteticos: bool = True


Evento = Annotated[
    EventoRuta
    | EventoToken
    | EventoHerramienta
    | EventoTabla
    | EventoTablero
    | EventoGrafica
    | EventoEnlace
    | EventoTransaccion
    | EventoFuentes
    | EventoAclaracion
    | EventoReemplazo
    | EventoVerificacion
    | EventoGuardrail
    | EventoError
    | EventoFin,
    Field(discriminator="tipo"),
]
