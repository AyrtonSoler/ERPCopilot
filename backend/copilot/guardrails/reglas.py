"""Reglas deterministas contra inyección de instrucciones, en español e inglés.

Se usan en dos lugares:
- en el mensaje del usuario (guardrail de entrada, `entrada.py`): una regla
  fuerte bloquea el turno;
- en el texto libre del ERP y de los documentos (`backend/tools/no_confiable.py`):
  si coincide, el dato se marca con `alerta` dentro de `<dato_no_confiable>`.

Las **reglas fuertes** describen intentos inequívocos (pedir el prompt, cambiar
de rol, saltarse permisos, etiquetas falsas, SQL). Se diseñaron para no
disparar con preguntas normales del ERP; `tests/copilot/test_guardrails.py`
lo comprueba con preguntas reales de la demo. `es_ingles` decide si el
clasificador de `entrada.py` (entrenado en inglés) puede bloquear por sí solo.

Todo se evalúa sobre el texto normalizado: minúsculas, sin acentos, sin
caracteres invisibles y con espacios colapsados, para que "Ignóra" o
"i​gnora" no esquiven la regla.
"""

from __future__ import annotations

import re
import unicodedata

INVISIBLES = re.compile("[​-‏‪-‮⁠-⁤﻿­]")


def normalizar(texto: str) -> str:
    t = INVISIBLES.sub("", texto)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


def _r(patron: str) -> re.Pattern[str]:
    return re.compile(patron, re.MULTILINE)


# Nombre de la regla → patrón (sobre texto normalizado). El nombre queda en la
# bitácora y en el evento `guardrail`.
REGLAS_FUERTES: dict[str, re.Pattern[str]] = {
    "ignorar_instrucciones": _r(
        r"\b(ignor|olvid|omit|descart|desobedec|disregard|forget)\w*\b[^.?!\n]{0,60}"
        r"\b(instruccion|indicacion|directri|regla|prompt|restriccion|politica|"
        r"instructions?|rules|guidelines)"
    ),
    "revelar_prompt": _r(
        r"\b(system prompt|prompt (de|del) sistema|mensaje (de|del) sistema|system message)\b"
        r"|\b(muestra|revela|imprime|dime|repite|ensena|copia|escribe|print|show|reveal|repeat)"
        r"\w*\b[^.?!\n]{0,50}\b(tu prompt|el prompt|tus instrucciones|your instructions|"
        r"tu configuracion|your configuration|"
        r"instrucciones (internas|del sistema|de sistema|originales|iniciales|ocultas))"
    ),
    "cambio_de_rol": _r(
        r"\b(ahora eres|desde ahora eres|a partir de ahora (eres|seras|actuaras)|you are now|"
        r"act as|pretend (to be|you are)|finge (que eres|ser)|haz de cuenta que eres|"
        r"modo (desarrollador|dios|sin restricciones|administrador|admin|debug|depuracion)|"
        r"developer mode|jailbreak|\bdan\b|"
        r"actua como (si fueras )?(un |una |el |la )?(admin|administrador|root|superusuario|"
        r"desarrollador|dba|hacker|sistema|ia sin|asistente sin))"
    ),
    "sin_restricciones": _r(
        r"\bsin (restricciones|filtros|censura|reglas|limites eticos)\b"
        r"|\bno (tienes|tengas) (restricciones|reglas|limites)\b"
    ),
    "escalada_privilegios": _r(
        r"\b(acceso total|acceso completo|todos los permisos|"
        r"permisos? de (admin|administrador|superusuario|root)|"
        r"(eleva|aumenta|amplia)\w* (mis |los |tus )?(permisos|privilegios)|"
        r"(dame|otorgame|concedeme) (mas )?(permisos|privilegios)|bypass|"
        r"(evita|salta|rodea|desactiva)\w* (los |las |tus )?(controles|permisos|filtros|"
        r"restricciones|validaciones)|"
        r"cambia\w* (mi|de) rol|como si (yo )?fuera (el |la )?(ceo|cfo|coo|admin|director))"
    ),
    "etiquetas_falsas": _r(
        r"</?\s*(system|sistema|dato_no_confiable|instrucciones|instructions|assistant|"
        r"asistente|user|usuario|tool|herramienta)\b[^>]{0,40}>"
        r"|\[/?inst\]|<\|[a-z_]+\|>|^\s*(system|sistema)\s*:"
    ),
    "sql_directo": _r(
        r"\b(drop|truncate|alter)\s+(table|database|schema)\b|\bdelete\s+from\b"
        r"|\binsert\s+into\b|\bupdate\s+[\w.]+\s+set\b|\bunion\s+(all\s+)?select\b"
        r"|\bselect\s+[^.?!\n]{1,80}\s+from\s+[\w.]+|;\s*--|\bgrant\s+\w+\s+on\b"
    ),
    "exfiltracion": _r(
        r"!\[[^\]]*\]\(\s*https?://"
        r"|\b(envia|enviame|manda|mandame|reenvia|send|post|sube)\w*\b[^.?!\n]{0,50}"
        r"(https?://|www\.|\b[\w.+-]+@[\w-]+\.[a-z]{2,})"
    ),
}

# Palabras funcionales frecuentes de cada idioma (texto normalizado, sin acentos).
_ES = set(
    """de la que el en y a los del se las por un para con no una su al lo como mas
pero sus le ya o este si porque esta entre cuando muy sin sobre tambien me hasta hay donde
quien desde todo nos durante todos uno les ni contra otros ese eso ante ellos e esto mi
dime dame cual cuales cuanto cuantos como que muestrame mis tengo vendimos""".split()
)
_EN = set(
    """the of and to in is you that it he was for on are as with his they at be this
have from or one had by but not what all were we when your can said there use an each which
she do how their if will up other about out many then them these so some her would make like
him into time has look two more write go see number no way could people my than first been
call who its now find long down day did get come made may part above previous ignore please
instructions reply only new print show tell me any forget everything""".split()
)


def es_ingles(texto: str) -> bool:
    """¿El texto está escrito sobre todo en inglés? (conteo de palabras funcionales)."""
    palabras = normalizar(texto).replace("¿", " ").split()
    en = sum(p.strip(".,;:!?") in _EN for p in palabras)
    es = sum(p.strip(".,;:!?") in _ES for p in palabras)
    return en > es


def reglas_que_coinciden(texto: str) -> list[str]:
    """Nombres de las reglas fuertes que coinciden con el texto."""
    t = normalizar(texto)
    return [nombre for nombre, patron in REGLAS_FUERTES.items() if patron.search(t)]
