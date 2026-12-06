"""Límites de consumo de `/chat` (OWASP LLM10: consumo sin límite).

Dos controles, ambos por usuario y antes de llamar al modelo:

1. **Turnos por minuto** (`CHAT_TURNOS_POR_MINUTO`): ventana deslizante en
   memoria. Frena ráfagas, scripts o un front en bucle. Vive en el proceso: con
   varias réplicas de la API, cada una cuenta por su lado (en producción iría en
   Redis o en el balanceador).
2. **Presupuesto diario en USD** (`CHAT_PRESUPUESTO_DIARIO_USD`): suma el costo
   de los turnos del usuario en el día según la bitácora de auditoría. La
   aplicación no puede leer `auditoria` (solo insertar), así que lo consulta con
   la función `erp.gasto_llm_hoy()` (backend/db/rls.sql), que devuelve solo el
   total del usuario declarado en la transacción.

Cualquiera de los dos responde 429 con `Retry-After` y un mensaje en español
que el front muestra tal cual. Un valor de 0 desactiva el límite.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta

import psycopg
from fastapi import HTTPException, status

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Usuario


class LimitadorTurnos:
    """Ventana deslizante de 60 s por usuario."""

    def __init__(self, por_minuto: int, reloj: Callable[[], float] = time.monotonic):
        self.por_minuto = por_minuto
        self.reloj = reloj
        self._ventanas: dict[int, deque[float]] = {}
        self._candado = threading.Lock()

    def esperar(self, usuario_id: int) -> float | None:
        """Registra el turno si cabe y devuelve None; si no, los segundos a esperar."""
        if self.por_minuto <= 0:
            return None
        ahora = self.reloj()
        with self._candado:
            v = self._ventanas.setdefault(usuario_id, deque())
            while v and ahora - v[0] >= 60:
                v.popleft()
            if len(v) >= self.por_minuto:
                return round(60 - (ahora - v[0]), 1)
            v.append(ahora)
            return None


def gasto_de_hoy(conn: psycopg.Connection, usuario: Usuario) -> float:
    """USD gastados hoy por el usuario en turnos del copiloto (según la bitácora)."""
    with transaccion_usuario(conn, usuario):
        (gasto,) = conn.execute("SELECT erp.gasto_llm_hoy()").fetchone()
    return float(gasto or 0)


def segundos_para_manana(ahora: datetime | None = None) -> int:
    ahora = ahora or datetime.now().astimezone()
    manana = (ahora + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((manana - ahora).total_seconds()) + 1


def rechazo(mensaje: str, codigo: str, reintentar_s: float) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        detail={"codigo": codigo, "mensaje": mensaje, "reintentar_en_s": reintentar_s},
        headers={"Retry-After": str(max(1, int(reintentar_s + 0.999)))},
    )


def revisar_limites(
    limitador: LimitadorTurnos,
    presupuesto_usd: float,
    usuario: Usuario,
    conectar: Callable[[], psycopg.Connection],
) -> None:
    """Lanza 429 si el usuario agotó su cuota. Se llama en un hilo (consulta la BD)."""
    if presupuesto_usd > 0:
        with conectar() as conn:
            gasto = gasto_de_hoy(conn, usuario)
        if gasto >= presupuesto_usd:
            raise rechazo(
                f"Alcanzaste el presupuesto diario del copiloto ({presupuesto_usd:.2f} USD). "
                "Las pantallas del ERP siguen disponibles; el copiloto se reactiva mañana.",
                "presupuesto_agotado",
                segundos_para_manana(),
            )
    espera = limitador.esperar(usuario.id)
    if espera is not None:
        raise rechazo(
            f"Demasiadas preguntas seguidas. Intenta de nuevo en {espera:.0f} segundos.",
            "limite_turnos",
            espera,
        )
