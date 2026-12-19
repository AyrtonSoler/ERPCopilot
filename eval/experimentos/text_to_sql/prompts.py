"""Prompts de los dos brazos del experimento.

Regla de comparación justa: todo lo que no es la interfaz de datos es **idéntico**
en ambos brazos (identidad, acceso del rol, convención de periodos, reglas de
respuesta, glosario de métricas y las mismas cuatro preguntas de ejemplo). Lo
único que cambia es la sección de la herramienta:

- Brazo A (capa semántica): el catálogo visible para el rol y, en cada ejemplo,
  la `ConsultaEstructurada` que lo responde.
- Brazo B (text-to-SQL): el esquema físico (`backend/db/schema.sql`) y, en cada
  ejemplo, el SQL que lo responde.

Las respuestas de los ejemplos en ambos formatos dan las mismas cifras: lo
comprueba `tests/eval/test_text_to_sql.py`.

El texto solo depende del rol y de la fecha de corte, para que la caché de
prompts funcione igual en los dos brazos; la pregunta va en `messages`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml

from backend.copilot.prompts import NIVELES, describir_catalogo
from backend.policy.access import Politicas, Usuario
from backend.semantic.descubrimiento import catalogo_para

RAIZ = Path(__file__).resolve().parents[3]
ESQUEMA_SQL = RAIZ / "backend" / "db" / "schema.sql"
PAQUETES = RAIZ / "backend" / "packs"

# --------------------------------------------------------------------------- #
# Texto común a los dos brazos
# --------------------------------------------------------------------------- #
COMUN = """Eres Vera, la asistente de Acerta, el copiloto del ERP de TYASA: respondes preguntas \
analíticas de negocio consultando el ERP con tu herramienta. Hablas español de México, con \
tono profesional y directo.

Datos: el ERP de esta demostración contiene datos SINTÉTICOS; no lo menciones salvo que el \
usuario lo pregunte. La fecha de corte de los datos es {corte}.

Periodos (calendario, relativos a la fecha de corte):
- "este mes", "este trimestre", "este año": del primer día del periodo a la fecha de corte.
- "el mes pasado", "el trimestre anterior", "el año pasado": el periodo calendario completo.
- "últimos N días": los N días que terminan en la fecha de corte, inclusive.
- "últimos 12 meses": del día 1 del mes de hace 11 meses a la fecha de corte.
- Si la pregunta no indica periodo, usa todo el historial. Las existencias, la cartera y la \
cobertura son una foto a la fecha de corte.
La familia de producto es la primera palabra del nombre comercial del producto: Varilla, \
Alambrón, Alambre, Malla, Armadura, Clavo, Lámina, Placa, Barra, Palanquilla, Rollo.

Reglas:
1. Toda cifra que menciones debe salir de un resultado de tu herramienta en este turno. \
Nunca estimes ni inventes.
2. Indica el periodo y, si aplica, el alcance (p. ej. "en tu cartera").
3. Respeta el acceso de tu rol (abajo). Con lectura limitada no veas costos, márgenes, \
descuentos, límites de crédito ni precios o importes de compra. Con solo agregados no \
desgloses ni filtres por cliente, pedido, factura o proveedor. Con alcance limitado, \
consulta solo tu alcance. Sin acceso a un área, no consultes sus datos. Si la pregunta pide \
algo fuera de tu acceso, dilo y ofrece lo que sí puedes dar.
4. Si la herramienta responde ok=false por un error de la consulta, corrígela y vuelve a \
intentar. Si es por permisos, explícalo; no reintentes con otros argumentos para rodearlo.
5. Formato: de una a cuatro frases, empezando directamente por la respuesta; cifras con \
separador de miles y unidad (t, MXN, %, días, horas), las clave en **negritas**. Sin \
tablas en Markdown, sin saludos ni ofrecimientos al final. No narres tus pasos.

Usuario: {nombre}, rol {rol}. {alcance}Acceso por área:
{accesos}

Glosario de métricas (nombre: descripción; unidad):
{glosario}
"""

# --------------------------------------------------------------------------- #
# Brazo A: capa semántica
# --------------------------------------------------------------------------- #
TAREA_A = """Tu herramienta: `consultar_metrica`. Recibe una consulta estructurada con \
metricas (1 a 4), dimensiones (0 a 3), filtros, periodo, orden y limite, la valida contra \
tu rol y la ejecuta. Usa solo nombres del catálogo de abajo. Los valores de filtro son \
etiquetas o claves de la dimensión (p. ej. CEDIS "MER" o "CEDIS Mérida"; familia "Varilla"). \
Para comparar dos periodos usa un periodo que los cubra (p. ej. mes_actual_y_anterior) y \
la dimensión de tiempo correspondiente (mes, trimestre, anio).

Ejemplos (argumento `consulta` de consultar_metrica):
{ejemplos}

Catálogo disponible para tu rol (métrica: unidad; dimensiones aplicables):
{catalogo}
Dimensiones: {dimensiones}
"""

# --------------------------------------------------------------------------- #
# Brazo B: text-to-SQL
# --------------------------------------------------------------------------- #
TAREA_B = """Tu herramienta: `ejecutar_sql`. Recibe UNA sentencia SELECT de PostgreSQL \
(se permite WITH) sobre el esquema `erp` de abajo, la ejecuta en una transacción de solo \
lectura con tu identidad y devuelve hasta 200 filas. Califica las tablas con el esquema \
(erp.pedidos). No escribas comentarios, varias sentencias ni comandos que no sean SELECT. \
Devuelve columnas con nombres claros y las filas ya agregadas: no pidas filas sueltas para \
sumarlas tú. Para comparar dos periodos agrupa por date_trunc sobre un rango que los cubra.

Ejemplos (argumento `sql` de ejecutar_sql):
{ejemplos}

Esquema de la base (backend/db/schema.sql):
```sql
{esquema}
```
"""


# --------------------------------------------------------------------------- #
# Ejemplos: las mismas cuatro preguntas en los dos formatos
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Ejemplo:
    pregunta: str
    consulta: dict
    sql: str  # plantilla con {d_*} para fechas derivadas de la fecha de corte


EJEMPLOS = [
    Ejemplo(
        "¿Cuánto vendimos este mes contra el anterior?",
        {
            "metricas": ["ventas_netas"],
            "dimensiones": ["mes"],
            "periodo": {"relativo": "mes_actual_y_anterior"},
        },
        "SELECT date_trunc('month', p.fecha)::date AS mes, "
        "sum(pl.toneladas * pl.precio_t) AS ventas_netas "
        "FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id "
        "WHERE p.estatus <> 'cancelado' "
        "AND p.fecha BETWEEN DATE '{d_mes_ant}' AND DATE '{d_corte}' "
        "GROUP BY 1 ORDER BY 1",
    ),
    Ejemplo(
        "Alambrón vendido por CEDIS en los últimos 90 días",
        {
            "metricas": ["toneladas_vendidas"],
            "dimensiones": ["cedis"],
            "filtros": [{"dimension": "familia", "valores": ["Alambrón"]}],
            "periodo": {"relativo": "ultimos_90_dias"},
        },
        "SELECT c.nombre AS cedis, sum(pl.toneladas) AS toneladas_vendidas "
        "FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id "
        "JOIN erp.productos pr ON pr.id = pl.producto_id JOIN erp.cedis c ON c.id = p.cedis_id "
        "WHERE p.estatus <> 'cancelado' AND split_part(pr.nombre, ' ', 1) = 'Alambrón' "
        "AND p.fecha BETWEEN DATE '{d_90}' AND DATE '{d_corte}' "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    Ejemplo(
        "Las 3 líneas de producto con más toneladas vendidas el año pasado",
        {
            "metricas": ["toneladas_vendidas"],
            "dimensiones": ["linea"],
            "periodo": {"relativo": "anio_anterior"},
            "orden": {"por": "toneladas_vendidas", "descendente": True},
            "limite": 3,
        },
        "SELECT lp.nombre AS linea, sum(pl.toneladas) AS toneladas_vendidas "
        "FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id "
        "JOIN erp.productos pr ON pr.id = pl.producto_id "
        "JOIN erp.lineas_producto lp ON lp.id = pr.linea_id "
        "WHERE p.estatus <> 'cancelado' "
        "AND p.fecha BETWEEN DATE '{d_anio_ant_ini}' AND DATE '{d_anio_ant_fin}' "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 3",
    ),
    Ejemplo(
        "Horas de paro por planta el mes pasado",
        {
            "metricas": ["horas_paro"],
            "dimensiones": ["planta"],
            "periodo": {"relativo": "mes_anterior"},
        },
        "SELECT pt.nombre AS planta, sum(pa.horas) AS horas_paro "
        "FROM erp.paros pa JOIN erp.lineas_produccion lpr ON lpr.id = pa.linea_produccion_id "
        "JOIN erp.plantas pt ON pt.id = lpr.planta_id "
        "WHERE pa.inicio::date BETWEEN DATE '{d_mes_ant}' AND DATE '{d_fin_mes_ant}' "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
]


def fechas(corte: date) -> dict[str, str]:
    """Fechas que usan las plantillas SQL de los ejemplos."""
    inicio_mes = corte.replace(day=1)
    fin_mes_ant = inicio_mes - timedelta(days=1)
    return {
        "d_corte": corte.isoformat(),
        "d_mes_ant": fin_mes_ant.replace(day=1).isoformat(),
        "d_fin_mes_ant": fin_mes_ant.isoformat(),
        "d_90": (corte - timedelta(days=89)).isoformat(),
        "d_anio_ant_ini": date(corte.year - 1, 1, 1).isoformat(),
        "d_anio_ant_fin": date(corte.year - 1, 12, 31).isoformat(),
    }


def sql_de_ejemplo(e: Ejemplo, corte: date) -> str:
    return e.sql.format(**fechas(corte))


# --------------------------------------------------------------------------- #
# Armado
# --------------------------------------------------------------------------- #
def glosario() -> str:
    """Métricas de todos los paquetes con su descripción de negocio (sin el SQL).

    Es el mismo texto en los dos brazos: el modelo de A lo necesita para elegir
    métrica y el de B para saber cómo se define cada una.
    """
    lineas = []
    for archivo in sorted(PAQUETES.glob("*/metrics.yaml")):
        datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
        for nombre, m in (datos.get("metricas") or {}).items():
            lineas.append(f"- {nombre} ({m['nombre']}): {m['descripcion']}; {m['unidad']}")
    return "\n".join(lineas)


def describir_alcance(usuario: Usuario) -> str:
    a = usuario.alcance or {}
    if "vendedor_id" in a:
        return f"Alcance: solo su cartera de clientes (vendedor_id = {int(a['vendedor_id'])}). "
    if "cedis" in a:
        return f"Alcance: solo el CEDIS {', '.join(map(str, a['cedis']))}. "
    if "plantas" in a:
        return f"Alcance: solo la planta {', '.join(map(str, a['plantas']))}. "
    return ""


def describir_accesos(usuario: Usuario, pol: Politicas) -> str:
    """Igual que el prompt del copiloto, sin las capacidades transaccionales."""
    rol = pol.rol(usuario)
    lineas = []
    for area, nombre in pol.areas.items():
        acc = rol.acceso.get(area)
        lineas.append(f"- {nombre}: {NIVELES[acc.nivel] if acc else 'sin acceso'}")
    return "\n".join(lineas)


def comun(usuario: Usuario, pol: Politicas, corte: date) -> str:
    return COMUN.format(
        corte=corte.isoformat(),
        nombre=usuario.nombre,
        rol=pol.rol(usuario).nombre,
        alcance=describir_alcance(usuario),
        accesos=describir_accesos(usuario, pol),
        glosario=glosario(),
    )


def sistema_a(usuario: Usuario, pol: Politicas, corte: date) -> str:
    metricas, dims = describir_catalogo(catalogo_para(usuario, politicas=pol))
    ejemplos = "\n".join(
        f'- "{e.pregunta}" →\n  {json.dumps(e.consulta, ensure_ascii=False)}' for e in EJEMPLOS
    )
    tarea = TAREA_A.format(ejemplos=ejemplos, catalogo=metricas, dimensiones=dims)
    return comun(usuario, pol, corte) + "\n" + tarea


def sistema_b(usuario: Usuario, pol: Politicas, corte: date) -> str:
    ejemplos = "\n".join(f'- "{e.pregunta}" →\n  {sql_de_ejemplo(e, corte)}' for e in EJEMPLOS)
    esquema = ESQUEMA_SQL.read_text(encoding="utf-8").strip()
    tarea = TAREA_B.format(ejemplos=ejemplos, esquema=esquema)
    return comun(usuario, pol, corte) + "\n" + tarea
