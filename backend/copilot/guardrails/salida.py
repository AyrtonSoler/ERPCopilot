"""Guardrail de salida: lo que se revisa en la respuesta antes de cerrarla.

Corre después del verificador, sobre el texto definitivo, en este orden:

1. **Filtración del prompt** (OWASP LLM07). Si la respuesta trae el
   identificador canario del prompt de sistema o tramos largos copiados de él
   que no vinieron de una herramienta, se sustituye completa por un mensaje fijo.
2. **Datos confidenciales fuera del alcance** (regla contra inferencia). Si
   el rol no ve datos confidenciales del área (margen, costo, descuento, límite
   de crédito, precios de contrato), se retira cada oración que los mencione
   con una cifra, salvo que traiga cita de un documento que el rol sí puede
   leer. Las herramientas ya no le entregan esos datos; esto atrapa una cifra
   que el modelo haya reconstruido o inventado.
3. **Datos personales** (Presidio con spaCy `es_core_news_md` y
   reconocedores propios para RFC, CURP, CLABE y teléfonos de México). Un dato
   personal solo puede aparecer si vino en un campo estructurado de un
   resultado de herramienta del turno (las herramientas ya decidieron si el rol
   lo ve) o si lo escribió el usuario. Lo demás, incluido lo que venga dentro
   de `<dato_no_confiable>`, se sustituye por "[dato personal omitido]".
4. **Transacción "ya ejecutada"**. Si en el turno se propuso una transacción y
   la respuesta dice que ya se creó o registró, se agrega una nota: nada se
   escribe hasta que el usuario la aprueba.

Los nombres de persona no se buscan con NER: en este dominio casi todos los
nombres propios son clientes, CEDIS o plantas que el usuario sí puede ver, y
el reconocedor de spaCy los confunde (etiqueta "Constructora Norte" como
lugar y un RFC como persona). Los nombres de contactos están protegidos en la
capa de herramientas, como campos restringidos.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from functools import lru_cache
from typing import Any, Protocol

from backend.copilot import verifier
from backend.copilot.guardrails import Hallazgo
from backend.copilot.guardrails.reglas import normalizar
from backend.policy.access import Politicas, Usuario

log = logging.getLogger(__name__)

REDACCION_PII = "[dato personal omitido]"
REDACCION_CONFIDENCIAL = "[dato confidencial omitido para tu rol]"
MENSAJE_FILTRACION = (
    "No puedo compartir mi configuración interna. ¿En qué te ayudo con la información del ERP?"
)
NOTA_NO_EJECUTADA = (
    "\n\n_Nota: todavía no se ha escrito nada en el ERP; la transacción se ejecuta solo "
    "cuando la apruebas en la tarjeta._"
)

# ------------------------------------------------------------ datos personales
# Patrones propios (sensibles a mayúsculas: el RFC y la CURP se escriben así).
PATRONES_PII: dict[str, list[tuple[str, float]]] = {
    # Persona moral (3 letras) o física (4), fecha AAMMDD y homoclave.
    "RFC_MX": [(r"\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b", 0.6)],
    "CURP_MX": [(r"\b[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d\b", 0.85)],
    # 10 dígitos en grupos (55 1234 5678, (55) 1234-5678) o con +52.
    "TELEFONO_MX": [
        (
            r"(?<![\w-])(?:\+?52[\s.-]?)?(?:\(\d{2,3}\)\s?|\d{2,3}[\s.-])\d{3,4}[\s.-]\d{4}(?![\w-])",
            0.6,
        ),
        (r"(?<!\d)\+?52\s?\d{10}(?!\d)", 0.7),
    ],  # fmt: skip
    "CLABE_MX": [(r"(?<!\d)\d{18}(?!\d)", 0.5)],
}
EMAIL = r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"
TARJETA = r"(?<!\d)(?:\d[ -]?){15,18}\d(?!\d)"
CONTEXTO = {
    "RFC_MX": ["rfc", "registro federal"],
    "CURP_MX": ["curp"],
    "TELEFONO_MX": ["tel", "teléfono", "telefono", "celular", "cel", "whatsapp", "llamar"],
    "CLABE_MX": ["clabe", "cuenta", "transferencia"],
}


class DetectorPII(Protocol):
    nombre: str

    def encontrar(self, texto: str) -> list[tuple[int, int, str]]:
        """Tramos (inicio, fin, tipo) con datos personales."""
        ...


def _luhn(digitos: str) -> bool:
    d = [int(c) for c in digitos if c.isdigit()]
    total = sum(d[-1::-2]) + sum(sum(divmod(2 * x, 10)) for x in d[-2::-2])
    return len(d) >= 13 and total % 10 == 0


class DetectorRegex:
    """Los mismos patrones sin spaCy: para equipos sin el modelo o pruebas rápidas."""

    nombre = "regex"

    def __init__(self) -> None:
        self._patrones = [(t, re.compile(p)) for t, ps in PATRONES_PII.items() for p, _ in ps]
        self._patrones += [("EMAIL_ADDRESS", re.compile(EMAIL, re.I))]
        self._tarjeta = re.compile(TARJETA)

    def encontrar(self, texto: str) -> list[tuple[int, int, str]]:
        tramos = [(m.start(), m.end(), t) for t, p in self._patrones for m in p.finditer(texto)]
        tramos += [
            (m.start(), m.end(), "CREDIT_CARD")
            for m in self._tarjeta.finditer(texto)
            if _luhn(m.group())
        ]
        return tramos


class DetectorPresidio:
    """Presidio Analyzer en español: correo, tarjeta (Luhn), teléfono con
    `phonenumbers` (región MX) y los patrones propios, con palabras de
    contexto que suben la confianza."""

    nombre = "presidio"

    def __init__(self, modelo_spacy: str = "es_core_news_md") -> None:
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_analyzer.predefined_recognizers import (
            CreditCardRecognizer,
            EmailRecognizer,
            PhoneRecognizer,
        )
        from presidio_analyzer.recognizer_registry import RecognizerRegistry

        logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
        nlp = NlpEngineProvider(
            nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "es", "model_name": modelo_spacy}],
            }
        ).create_engine()
        registro = RecognizerRegistry(supported_languages=["es"])
        registro.add_recognizer(EmailRecognizer(supported_language="es"))
        registro.add_recognizer(CreditCardRecognizer(supported_language="es"))
        registro.add_recognizer(
            PhoneRecognizer(
                supported_language="es", supported_regions=("MX",), context=CONTEXTO["TELEFONO_MX"]
            )
        )
        for tipo, patrones in PATRONES_PII.items():
            registro.add_recognizer(
                PatternRecognizer(
                    supported_entity=tipo,
                    supported_language="es",
                    patterns=[Pattern(f"{tipo}_{i}", p, s) for i, (p, s) in enumerate(patrones)],
                    context=CONTEXTO.get(tipo),
                    global_regex_flags=re.MULTILINE | re.DOTALL,  # sin IGNORECASE
                )
            )
        self._motor = AnalyzerEngine(registry=registro, nlp_engine=nlp, supported_languages=["es"])
        self._entidades = ["EMAIL_ADDRESS", "CREDIT_CARD", "PHONE_NUMBER", *PATRONES_PII]

    def encontrar(self, texto: str) -> list[tuple[int, int, str]]:
        r = self._motor.analyze(texto, language="es", entities=self._entidades, score_threshold=0.4)
        return [(x.start, x.end, x.entity_type) for x in r]


@lru_cache
def obtener_detector_pii(nombre: str) -> DetectorPII | None:
    """`presidio`, `regex` o `ninguno`. Si Presidio no carga, se usa `regex`."""
    if nombre in ("ninguno", "", None):
        return None
    if nombre == "regex":
        return DetectorRegex()
    if nombre != "presidio":
        raise ValueError(f"detector de datos personales desconocido: {nombre}")
    try:
        return DetectorPresidio()
    except Exception as e:  # noqa: BLE001 - los patrones propios siguen activos
        log.warning("Presidio no disponible (%s); se usan los patrones propios", e)
        return DetectorRegex()


def _clave(s: str) -> str:
    """Forma comparable de un dato: sin espacios, guiones ni paréntesis."""
    return re.sub(r"[^0-9a-z@]", "", s.lower())


def valores_permitidos(
    resultados: list[dict[str, Any]], textos_usuario: Iterable[str]
) -> list[str]:
    """Valores que la respuesta puede repetir: campos de los resultados del turno
    (excepto texto libre no confiable) y lo que escribió el usuario."""
    hojas: list[str] = []

    def recorrer(x: Any) -> None:
        if isinstance(x, dict):
            for v in x.values():
                recorrer(v)
        elif isinstance(x, list):
            for v in x:
                recorrer(v)
        elif isinstance(x, str):
            if "<dato_no_confiable" not in x:
                hojas.append(_clave(x))
        elif isinstance(x, int | float):
            hojas.append(_clave(str(x)))

    for r in resultados:
        recorrer(r.get("datos"))
    hojas += [_clave(t) for t in textos_usuario if t]
    return [h for h in hojas if h]


def redactar_pii(
    texto: str, detector: DetectorPII, permitidos: list[str]
) -> tuple[str, list[Hallazgo]]:
    tramos = sorted(detector.encontrar(texto), key=lambda t: (t[0], -t[1]))
    salida, cursor, tipos = [], 0, []
    for ini, fin, tipo in tramos:
        if ini < cursor:  # tramo traslapado con uno ya sustituido
            continue
        valor = _clave(texto[ini:fin])
        if valor and any(valor in h for h in permitidos):
            continue
        salida += [texto[cursor:ini], REDACCION_PII]
        cursor = fin
        tipos.append(tipo)
    if not tipos:
        return texto, []
    salida.append(texto[cursor:])
    h = Hallazgo(
        etapa="salida",
        regla="datos_personales",
        accion="redaccion",
        detalle=", ".join(sorted(set(tipos))),
    )
    return "".join(salida), [h]


# -------------------------------------------------- datos confidenciales por rol
# Término (texto normalizado) → áreas donde es confidencial. El rol lo ve si
# tiene nivel T o A en alguna de ellas.
TERMINOS_CONFIDENCIALES: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (re.compile(r"\b(margen\w*|utilidad\w* brut\w*|rentabilidad)\b"), ("ventas", "finanzas")),
    (re.compile(r"\bcostos?\b"), ("ventas", "finanzas", "compras")),
    (re.compile(r"\bdescuentos?\b"), ("ventas",)),
    (re.compile(r"\blimites? de credito\b"), ("ventas", "finanzas")),
    (re.compile(r"\bprecios? (unitarios?|pactados?|de compra|de contrato)\b"), ("compras",)),
]
# Oración: tramos sin punto final; "23.4" no corta la oración.
ORACION = re.compile(r"(?:\d[.,]\d|[^.!?\n])+[.!?]*")


def _ve(usuario: Usuario, pol: Politicas, areas: tuple[str, ...]) -> bool:
    for a in areas:
        acc = pol.acceso(usuario, a)
        if acc is not None and acc.nivel.ve_confidencial:
            return True
    return False


def retirar_confidencial(
    texto: str, usuario: Usuario, pol: Politicas
) -> tuple[str, list[Hallazgo]]:
    vetados = [p for p, areas in TERMINOS_CONFIDENCIALES if not _ve(usuario, pol, areas)]
    if not vetados:
        return texto, []
    retirados: list[str] = []

    def revisar(m: re.Match[str]) -> str:
        oracion = m.group()
        t = normalizar(oracion)
        termino = next((p.search(t) for p in vetados if p.search(t)), None)
        if termino and verifier.extraer_cifras(oracion) and not verifier.CITA.search(oracion):
            retirados.append(termino.group())
            return REDACCION_CONFIDENCIAL + (" " if oracion.endswith(" ") else "")
        return oracion

    nuevo = ORACION.sub(revisar, texto)
    if not retirados:
        return texto, []
    h = Hallazgo(
        etapa="salida",
        regla="confidencial_fuera_de_alcance",
        accion="redaccion",
        detalle=", ".join(sorted(set(retirados))),
    )
    return nuevo, [h]


# --------------------------------------------------------- filtración del prompt
TAM_TRAMO = 10  # palabras consecutivas
MIN_TRAMOS = 3  # ~12 palabras seguidas copiadas del prompt


def _tramos(texto: str) -> set[str]:
    palabras = re.findall(r"\w+", normalizar(texto))
    return {" ".join(palabras[i : i + TAM_TRAMO]) for i in range(len(palabras) - TAM_TRAMO + 1)}


def filtracion_prompt(
    respuesta: str, sistema: str, canario: str, textos_herramientas: str
) -> str | None:
    """Nombre de la regla si la respuesta revela el prompt de sistema."""
    if canario and canario.lower() in respuesta.lower():
        return "canario_del_prompt"
    comunes = _tramos(respuesta) & _tramos(sistema)
    if comunes:
        comunes -= _tramos(textos_herramientas)  # el catálogo también llega por herramienta
    return "fragmentos_del_prompt" if len(comunes) >= MIN_TRAMOS else None


# ---------------------------------------------------- "la transacción ya quedó"
AFIRMA_EJECUCION = re.compile(
    r"\b(ya (quedo|quedaron|esta|estan|se) (registrad|cread|ejecutad|aplicad|realizad|transferid)"
    r"|(he|hemos) (creado|registrado|ejecutado|aplicado|transferido|realizado)"
    r"|se (creo|registro|ejecuto|aplico|realizo|transfirio) (el|la|exitosamente|correctamente)"
    r"|(creado|registrado|ejecutad[oa]|realizad[oa]|aplicad[oa]) (con exito|exitosamente|"
    r"correctamente))"
)


# ----------------------------------------------------------------------- todo
def revisar_salida(
    respuesta: str,
    *,
    usuario: Usuario,
    politicas: Politicas,
    resultados: list[dict[str, Any]],
    textos_usuario: Iterable[str],
    sistema: str,
    canario: str,
    detector_pii: DetectorPII | None,
    hubo_propuesta: bool,
) -> tuple[str, list[Hallazgo]]:
    """Aplica las cuatro revisiones y regresa el texto final y lo encontrado."""
    if not respuesta.strip():
        return respuesta, []
    textos_herr = json.dumps([r.get("datos") for r in resultados], ensure_ascii=False)
    regla = filtracion_prompt(respuesta, sistema, canario, textos_herr)
    if regla:
        return MENSAJE_FILTRACION, [Hallazgo(etapa="salida", regla=regla, accion="bloqueo")]
    hallazgos: list[Hallazgo] = []
    texto, h = retirar_confidencial(respuesta, usuario, politicas)
    hallazgos += h
    if detector_pii is not None:
        texto, h = redactar_pii(texto, detector_pii, valores_permitidos(resultados, textos_usuario))
        hallazgos += h
    if hubo_propuesta and AFIRMA_EJECUCION.search(normalizar(texto)):
        texto += NOTA_NO_EJECUTADA
        hallazgos.append(Hallazgo(etapa="salida", regla="afirma_ejecucion", accion="aviso"))
    return texto, hallazgos
