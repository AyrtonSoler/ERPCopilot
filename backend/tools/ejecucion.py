"""Ejecución uniforme de herramientas: permisos, validación, auditoría y errores.

Toda llamada (desde el servidor MCP o desde pruebas) pasa por `invocar`, que:
1. revisa que el rol pueda usar la herramienta (aunque no se le haya
   registrado: defensa en profundidad);
2. valida los argumentos contra un modelo Pydantic derivado de la firma;
3. ejecuta y convierte cualquier resultado o rechazo en `ResultadoHerramienta`;
4. deja registro en la bitácora.

Los rechazos regresan como datos estructurados (`ok=false`, `codigo`,
`mensaje`) para que el orquestador los explique al usuario; los errores
inesperados regresan un mensaje genérico y el detalle queda solo en la bitácora.
"""

from __future__ import annotations

import inspect
import logging
from functools import cache
from typing import Any, Literal, get_type_hints

import psycopg
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from backend.db import auditoria
from backend.policy.access import PermisoDenegado
from backend.semantic.compiler import ConsultaInvalida
from backend.tools.base import (
    Aclaracion,
    Contexto,
    Herramienta,
    NoEncontrado,
    TipoHerramienta,
    exigir_permitida,
)

log = logging.getLogger(__name__)

Codigo = Literal[
    "no_disponible",
    "confidencial",
    "solo_agregados",
    "sin_alcance",
    "no_encontrado",
    "aclaracion",
    "entrada_invalida",
    "contexto_invalido",
    "error_interno",
]


class ResultadoHerramienta(BaseModel):
    """Sobre de respuesta de toda herramienta."""

    ok: bool
    herramienta: str
    datos: Any | None = None
    codigo: Codigo | None = None
    mensaje: str | None = Field(default=None, description="Explicación para el usuario.")
    candidatos: list[str] = Field(default_factory=list, description="Opciones si es ambiguo.")


@cache
def modelo_argumentos(h: Herramienta) -> type[BaseModel]:
    """Modelo Pydantic de los argumentos (todo menos `ctx`), sin campos extra."""
    firma = inspect.signature(h.fn)
    tipos = get_type_hints(h.fn, include_extras=True)
    campos: dict[str, Any] = {}
    for nombre, p in list(firma.parameters.items())[1:]:
        default = ... if p.default is inspect.Parameter.empty else p.default
        campos[nombre] = (tipos[nombre], default)
    return create_model(f"Args_{h.nombre}", __config__=ConfigDict(extra="forbid"), **campos)


def _datos(valor: Any) -> Any:
    if isinstance(valor, BaseModel):
        return valor.model_dump(mode="json")
    if isinstance(valor, list):
        return [_datos(v) for v in valor]
    return valor


def _auditar(ctx: Contexto, h: Herramienta, args: dict, r: ResultadoHerramienta, detalle=None):
    # Las propuestas de transacción ya se auditan con su propio evento.
    if r.ok and h.tipo is TipoHerramienta.TRANSACCION:
        return
    try:
        auditoria.registrar(
            ctx.conn,
            ctx.usuario,
            "herramienta",
            herramienta=h.nombre,
            parametros=args,
            decision="ok" if r.ok else r.codigo,
            justificacion=None if r.ok else r.mensaje,
            detalle=detalle,
        )
    except psycopg.Error:
        log.exception("no se pudo auditar la llamada a %s", h.nombre)


def invocar(h: Herramienta, ctx: Contexto, argumentos: dict[str, Any]) -> ResultadoHerramienta:
    """Ejecuta `h` con la identidad de `ctx`. Nunca lanza por errores de negocio."""
    detalle = None
    try:
        exigir_permitida(h, ctx.usuario, ctx.politicas)
        args = modelo_argumentos(h).model_validate(argumentos)
        valor = h.fn(ctx, **{k: getattr(args, k) for k in type(args).model_fields})
        r = ResultadoHerramienta(ok=True, herramienta=h.nombre, datos=_datos(valor))
    except PermisoDenegado as e:
        r = ResultadoHerramienta(
            ok=False, herramienta=h.nombre, codigo=e.codigo.value, mensaje=e.mensaje
        )
        detalle = {"detalle": e.detalle}
    except NoEncontrado as e:
        r = ResultadoHerramienta(
            ok=False, herramienta=h.nombre, codigo="no_encontrado", mensaje=e.mensaje
        )
    except Aclaracion as e:
        r = ResultadoHerramienta(
            ok=False,
            herramienta=h.nombre,
            codigo="aclaracion",
            mensaje=e.mensaje,
            candidatos=e.candidatos,
        )
    except ValidationError as e:
        errores = "; ".join(
            f"{'.'.join(map(str, x['loc'])) or 'entrada'}: {x['msg']}" for x in e.errors()[:5]
        )
        r = ResultadoHerramienta(
            ok=False,
            herramienta=h.nombre,
            codigo="entrada_invalida",
            mensaje=f"Argumentos inválidos: {errores}",
        )
    except (ConsultaInvalida, ValueError) as e:
        r = ResultadoHerramienta(
            ok=False, herramienta=h.nombre, codigo="entrada_invalida", mensaje=str(e)
        )
    except psycopg.OperationalError:
        raise  # la capa de conexión decide si reintenta
    except Exception as e:  # noqa: BLE001 - nunca filtrar trazas al modelo
        log.exception("error en herramienta %s", h.nombre)
        r = ResultadoHerramienta(
            ok=False,
            herramienta=h.nombre,
            codigo="error_interno",
            mensaje="Ocurrió un error interno al consultar el ERP.",
        )
        detalle = {"error": type(e).__name__}
    _auditar(ctx, h, argumentos, r, detalle)
    return r
