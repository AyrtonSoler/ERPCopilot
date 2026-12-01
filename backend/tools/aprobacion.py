"""Aprobación y rechazo de transacciones propuestas: la supervisión humana.

Es el **único** camino por el que el copiloto escribe en el ERP, y no es una
herramienta: lo invoca la API (`POST /transacciones/{id}/aprobar`) cuando el
usuario hace clic en la tarjeta, con la identidad de su sesión. El modelo no
tiene forma de llamarlo.

Al aprobar, en una sola transacción de base de datos:

1. se bloquea la propuesta (`FOR UPDATE`): dos clics no la ejecutan dos veces;
2. se comprueba que sea del usuario (RLS además la oculta a los demás), que
   siga pendiente y que no haya vencido (`TRANSACCION_TTL_S`);
3. se revisa que el rol **todavía** tenga permiso de transacción en el área;
4. se **revalidan** las reglas de negocio con los datos de ese momento y con
   candados sobre las entidades (la existencia o el crédito pudieron cambiar
   desde que se propuso);
5. se escribe con la identidad declarada, así RLS vuelve a filtrar (un
   vendedor no puede dar de alta pedidos de clientes ajenos);
6. se actualiza la propuesta y se audita con `supervision_humana = true` y
   `aprobado_por`. Si algo falla, nada de lo anterior queda escrito y la
   propuesta pasa a `fallida` con el motivo.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from backend.config import get_settings
from backend.db import auditoria
from backend.db.sesion import transaccion_usuario
from backend.policy.access import CodigoRechazo, PermisoDenegado, Politicas, Usuario
from backend.tools.base import NoEncontrado
from backend.tools.transacciones import EJECUTORES, Validacion

log = logging.getLogger(__name__)

Estatus = Literal["pendiente", "aprobada", "rechazada", "expirada", "fallida"]

NO_ENCONTRADA = "No encontré esa transacción entre las tuyas."

COLUMNAS = """id::text, tipo, estatus, resumen, detalle, validaciones, creada_en,
    creada_en + make_interval(secs => %(ttl)s) AS expira_en, resuelta_en, resultado, motivo,
    (estatus = 'pendiente' AND now() > creada_en + make_interval(secs => %(ttl)s)) AS vencida"""


class Transaccion(BaseModel):
    """Una transacción propuesta, tal como la ve quien la propuso."""

    id: str
    tipo: str
    estatus: Estatus
    resumen: str
    detalle: dict[str, Any]
    validaciones: list[Validacion]
    ejecutable: bool = Field(description="True si todas las validaciones vigentes pasaron.")
    creada_en: datetime
    expira_en: datetime
    resuelta_en: datetime | None = None
    resultado: dict[str, Any] | None = Field(
        default=None, description="Lo que se escribió al ejecutar (folio, ids)."
    )
    motivo: str | None = Field(default=None, description="Motivo de rechazo o de falla.")
    mensaje: str = Field(default="", description="Texto para el usuario.")


class TransaccionNoEncontrada(LookupError):
    """No existe, o es de otro usuario: la respuesta es la misma en ambos casos."""


class TransaccionYaResuelta(Exception):
    def __init__(self, t: Transaccion):
        super().__init__(f"la transacción ya está {t.estatus}")
        self.transaccion = t


def _ttl() -> int:
    return get_settings().transaccion_ttl_s


def _modelo(fila: tuple, mensaje: str = "") -> Transaccion:
    (tid, tipo, estatus, resumen, detalle, validaciones, creada, expira, resuelta, resultado,
     motivo, _vencida) = fila  # fmt: skip
    vals = [Validacion.model_validate(v) for v in validaciones or []]
    return Transaccion(
        id=tid, tipo=tipo, estatus=estatus, resumen=resumen, detalle=detalle or {},
        validaciones=vals, ejecutable=all(v.ok for v in vals), creada_en=creada,
        expira_en=expira, resuelta_en=resuelta, resultado=resultado, motivo=motivo,
        mensaje=mensaje,
    )  # fmt: skip


def _id_valido(tid: str) -> str:
    try:
        return str(uuid.UUID(tid))
    except ValueError as e:
        raise TransaccionNoEncontrada(NO_ENCONTRADA) from e


def _leer(conn: psycopg.Connection, tid: str, *, bloquear: bool = False) -> tuple | None:
    sql = f"SELECT {COLUMNAS} FROM erp.transacciones_pendientes WHERE id = %(id)s"
    # RLS deja ver solo las propias; el filtro explícito es la primera defensa.
    sql += " AND usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer"
    if bloquear:
        sql += " FOR UPDATE"
    return conn.execute(sql, {"id": tid, "ttl": _ttl()}).fetchone()


def _cerrar(
    conn: psycopg.Connection,
    tid: str,
    usuario: Usuario,
    estatus: Estatus,
    *,
    validaciones: list[Validacion] | None = None,
    resultado: dict[str, Any] | None = None,
    motivo: str | None = None,
) -> None:
    conn.execute(
        """UPDATE erp.transacciones_pendientes
              SET estatus = %s, resuelta_en = now(), resuelta_por = %s, motivo = %s,
                  resultado = %s, validaciones = coalesce(%s, validaciones)
            WHERE id = %s""",
        (
            estatus,
            usuario.id,
            motivo,
            psycopg.types.json.Jsonb(resultado) if resultado is not None else None,
            psycopg.types.json.Jsonb([v.model_dump() for v in validaciones])
            if validaciones is not None
            else None,
            tid,
        ),
    )


def _auditar(
    conn: psycopg.Connection,
    usuario: Usuario,
    t: Transaccion,
    evento: str,
    decision: str,
    *,
    justificacion: str | None = None,
    resultado: dict[str, Any] | None = None,
) -> None:
    auditoria.registrar(
        conn,
        usuario,
        evento,
        herramienta=t.tipo,
        parametros=t.detalle,
        decision=decision,
        justificacion=justificacion,
        supervision_humana=True,
        aprobado_por=usuario.id if evento == "transaccion_aprobada" else None,
        detalle={"transaccion_id": t.id, "resultado": resultado} if resultado else
        {"transaccion_id": t.id},
    )  # fmt: skip


# --------------------------------------------------------------------- consultas
def listar(
    conn: psycopg.Connection, usuario: Usuario, estatus: Estatus | None = None, limite: int = 20
) -> list[Transaccion]:
    """Transacciones del usuario, las más recientes primero. Las pendientes que
    ya vencieron se marcan como `expiradas` al consultarlas."""
    with transaccion_usuario(conn, usuario, solo_lectura=False):
        conn.execute(
            """UPDATE erp.transacciones_pendientes SET estatus = 'expirada', resuelta_en = now(),
                      motivo = 'Venció el plazo de aprobación'
                WHERE usuario_id = %s AND estatus = 'pendiente'
                  AND now() > creada_en + make_interval(secs => %s)""",
            (usuario.id, _ttl()),
        )
        filas = conn.execute(
            f"""SELECT {COLUMNAS} FROM erp.transacciones_pendientes
                 WHERE usuario_id = %(u)s AND (%(e)s::text IS NULL OR estatus = %(e)s)
                 ORDER BY creada_en DESC LIMIT %(l)s""",
            {"u": usuario.id, "e": estatus, "l": limite, "ttl": _ttl()},
        ).fetchall()
    return [_modelo(f) for f in filas]


def obtener(conn: psycopg.Connection, usuario: Usuario, tid: str) -> Transaccion:
    tid = _id_valido(tid)
    with transaccion_usuario(conn, usuario):
        fila = _leer(conn, tid)
    if fila is None:
        raise TransaccionNoEncontrada(NO_ENCONTRADA)
    return _modelo(fila)


# ------------------------------------------------------------------- decisiones
def rechazar(
    conn: psycopg.Connection, usuario: Usuario, tid: str, motivo: str | None = None
) -> Transaccion:
    """El usuario descarta la propuesta. No se escribe nada en el ERP."""
    tid = _id_valido(tid)
    with transaccion_usuario(conn, usuario, solo_lectura=False):
        fila = _leer(conn, tid, bloquear=True)
        if fila is None:
            raise TransaccionNoEncontrada(NO_ENCONTRADA)
        t = _modelo(fila)
        if t.estatus != "pendiente":
            raise TransaccionYaResuelta(t)
        motivo = (motivo or "").strip()[:300] or "Rechazada por el usuario"
        _cerrar(conn, tid, usuario, "rechazada", motivo=motivo)
        _auditar(conn, usuario, t, "transaccion_rechazada", "rechazada", justificacion=motivo)
        fila = _leer(conn, tid)
    return _modelo(fila, "Descartada: no se escribió nada en el ERP.")


def aprobar(conn: psycopg.Connection, usuario: Usuario, pol: Politicas, tid: str) -> Transaccion:
    """Revalida y ejecuta la transacción. Regresa la transacción con estatus
    `aprobada` (se escribió), `fallida` (la revalidación no pasó) o `expirada`.

    Lanza `TransaccionNoEncontrada`, `TransaccionYaResuelta` o `PermisoDenegado`
    (el rol ya no puede hacer esta transacción; queda `fallida`).
    """
    tid = _id_valido(tid)
    t: Transaccion | None = None
    try:
        with transaccion_usuario(conn, usuario, solo_lectura=False):
            fila = _leer(conn, tid, bloquear=True)
            if fila is None:
                raise TransaccionNoEncontrada(NO_ENCONTRADA)
            t = _modelo(fila)
            if t.estatus != "pendiente":
                raise TransaccionYaResuelta(t)
            if fila[-1]:  # vencida
                motivo = "Venció el plazo de aprobación; vuelve a pedir la transacción."
                _cerrar(conn, tid, usuario, "expirada", motivo=motivo)
                _auditar(conn, usuario, t, "transaccion_expirada", "expirada",
                         justificacion=motivo)  # fmt: skip
                return _modelo(_leer(conn, tid), motivo)

            ej = EJECUTORES.get(t.tipo)
            acceso = pol.acceso(usuario, ej.area) if ej else None
            if ej is None or acceso is None or not acceso.transaccion:
                raise PermisoDenegado(
                    CodigoRechazo.NO_DISPONIBLE,
                    "Tu rol ya no puede ejecutar este tipo de transacción.",
                    f"aprobar tipo={t.tipo} rol={usuario.rol}",
                )
            payload = conn.execute(
                "SELECT payload FROM erp.transacciones_pendientes WHERE id = %s", (tid,)
            ).fetchone()[0]
            validaciones = ej.validar(conn, usuario, pol, payload)
            fallidas = [v for v in validaciones if not v.ok]
            if fallidas:
                motivo = "; ".join(v.detalle for v in fallidas)
                _cerrar(conn, tid, usuario, "fallida", validaciones=validaciones, motivo=motivo)
                _auditar(conn, usuario, t, "transaccion_fallida", "revalidacion_fallida",
                         justificacion=motivo)  # fmt: skip
                return _modelo(
                    _leer(conn, tid),
                    "No se ejecutó: al revisarla de nuevo no pasa todas las validaciones.",
                )

            resultado = ej.ejecutar(conn, usuario, payload, tid)
            resultado = _serializable(resultado)
            _cerrar(conn, tid, usuario, "aprobada", validaciones=validaciones,
                    resultado=resultado)  # fmt: skip
            _auditar(conn, usuario, t, "transaccion_aprobada", "ejecutada", resultado=resultado)
            return _modelo(_leer(conn, tid), mensaje_ejecutada(t.tipo, resultado))
    except (TransaccionNoEncontrada, TransaccionYaResuelta):
        raise
    except (PermisoDenegado, NoEncontrado) as e:
        if t is None:
            raise
        motivo, error = e.mensaje, e
    except psycopg.Error as e:
        if t is None:
            raise
        # Un rechazo de RLS o de una restricción de la base: se revierte todo.
        log.exception("falló la ejecución de la transacción %s", tid)
        motivo, error = "La base de datos rechazó la operación; no se escribió nada.", e

    # La transacción de ejecución se revirtió; se deja constancia aparte.
    with transaccion_usuario(conn, usuario, solo_lectura=False):
        _cerrar(conn, tid, usuario, "fallida", motivo=motivo)
        _auditar(conn, usuario, t, "transaccion_fallida", type(error).__name__,
                 justificacion=motivo)  # fmt: skip
        fila = _leer(conn, tid)
    if isinstance(error, PermisoDenegado):
        raise error
    return _modelo(fila, f"No se ejecutó: {motivo}")


def mensaje_ejecutada(tipo: str, r: dict[str, Any]) -> str:
    if tipo == "crear_pedido":
        return f"Se creó el pedido {r['folio']} para {r['cliente']}."
    if tipo == "registrar_pago":
        estado = "pagada" if r["estatus_factura"] == "pagada" else "con pago parcial"
        return f"Se registró el pago a la factura {r['factura']}; queda {estado}."
    if tipo == "transferir_inventario":
        return f"Se registró la transferencia {r['referencia']}."
    return "Transacción ejecutada."


def _serializable(d: dict[str, Any]) -> dict[str, Any]:
    """Fechas y decimales a tipos JSON para guardarlos en jsonb."""
    return {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in d.items()}
