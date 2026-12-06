"""Herramientas genéricas: sirven a todas las áreas a través de la capa semántica."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import CodigoRechazo, PermisoDenegado
from backend.semantic.descubrimiento import CatalogoVisible, catalogo_para
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada, ResultadoConsulta
from backend.tools.base import Contexto, TipoHerramienta, herramienta


@herramienta("consultar_metrica", area=None)
def consultar_metrica(ctx: Contexto, consulta: ConsultaEstructurada) -> ResultadoConsulta:
    """Consulta una o más métricas del catálogo con dimensiones, filtros y periodo.
    Devuelve una tabla ya filtrada por los permisos de tu rol. Usa primero
    describir_catalogo para conocer las métricas y dimensiones disponibles."""
    return ejecutar_consulta(ctx.conn, consulta, ctx.usuario)


@herramienta("describir_catalogo", area=None)
def describir_catalogo(ctx: Contexto) -> CatalogoVisible:
    """Lista las métricas y dimensiones que tu rol puede consultar, con su unidad
    y las dimensiones que aplican a cada una."""
    return catalogo_para(ctx.usuario, politicas=ctx.politicas)


# --------------------------------------------------------------------------- #
# Navegación: pantallas del ERP y filtros que aceptan
# --------------------------------------------------------------------------- #

Pantalla = Literal[
    "inicio",
    "pedidos",
    "clientes",
    "inventario",
    "cuentas_por_cobrar",
    "ordenes_produccion",
    "ordenes_compra",
]

# pantalla: (área, ruta, título, filtros permitidos, filtros que identifican entidades)
PANTALLAS: dict[str, tuple[str | None, str, str, set[str], set[str]]] = {
    "inicio": (None, "/inicio", "Inicio", set(), set()),
    "pedidos": (
        "ventas",
        "/ventas/pedidos",
        "Pedidos",
        {"cliente", "estatus", "atrasados", "cedis", "producto", "desde", "hasta", "folio"},
        {"cliente", "folio"},
    ),
    "clientes": (
        "ventas",
        "/ventas/clientes",
        "Clientes",
        {"cliente", "cedis", "tipo"},
        {"cliente"},
    ),
    "inventario": (
        "operaciones",
        "/operaciones/inventario",
        "Inventario",
        {"cedis", "producto", "linea", "bajo_cobertura"},
        set(),
    ),
    "cuentas_por_cobrar": (
        "finanzas",
        "/finanzas/cuentas-por-cobrar",
        "Cuentas por cobrar",
        {"cliente", "vencidas", "antiguedad"},
        {"cliente"},
    ),
    "ordenes_produccion": (
        "produccion",
        "/produccion/ordenes",
        "Órdenes de producción",
        {"planta", "linea_produccion", "estatus", "desde", "hasta"},
        set(),
    ),
    "ordenes_compra": (
        "compras",
        "/compras/ordenes",
        "Órdenes de compra",
        {"proveedor", "categoria", "estatus", "desde", "hasta"},
        {"proveedor"},
    ),
}


# Nombre visible de cada filtro en la tarjeta del enlace.
NOMBRES_FILTRO = {
    "cliente": "Cliente",
    "estatus": "Estatus",
    "atrasados": "Atrasados",
    "cedis": "CEDIS",
    "producto": "Producto",
    "desde": "Desde",
    "hasta": "Hasta",
    "folio": "Folio",
    "tipo": "Tipo",
    "linea": "Línea",
    "bajo_cobertura": "Baja cobertura",
    "vencidas": "Vencidas",
    "antiguedad": "Antigüedad",
    "planta": "Planta",
    "linea_produccion": "Línea de producción",
    "proveedor": "Proveedor",
    "categoria": "Categoría",
}
# Filtros cuyo valor es la clave de un catálogo con nombre legible.
CATALOGOS = {"cedis": "erp.cedis", "planta": "erp.plantas"}


class Navegacion(BaseModel):
    pantalla: str
    titulo: str
    ruta: str = Field(description="Enlace profundo a la pantalla ya filtrada.")
    filtros: dict[str, str]
    etiquetas: list[str] = Field(
        default_factory=list, description="Filtros en palabras, para la tarjeta del enlace."
    )


def _etiquetas(ctx: Contexto, filtros: dict[str, str]) -> list[str]:
    """Describe los filtros como los leería el usuario: «CEDIS Silao», «Baja cobertura»."""
    salida = []
    for clave, valor in sorted(filtros.items()):
        nombre = NOMBRES_FILTRO.get(clave, clave)
        if valor.strip().lower() in {"true", "si", "sí", "1"}:
            salida.append(nombre)
        elif valor.strip().lower() in {"false", "no", "0"}:
            salida.append(f"{nombre}: no")
        elif clave in CATALOGOS:
            # Catálogos de CEDIS y plantas: no son datos sensibles.
            with transaccion_usuario(ctx.conn, ctx.usuario):
                fila = ctx.conn.execute(
                    f"SELECT nombre FROM {CATALOGOS[clave]} WHERE clave = %s", (valor,)
                ).fetchone()
            salida.append(fila[0] if fila else f"{nombre} {valor}")
        else:
            salida.append(f"{nombre}: {valor}")
    return salida


@herramienta("navegar_a", area=None, tipo=TipoHerramienta.NAVEGACION)
def navegar_a(
    ctx: Contexto, pantalla: Pantalla, filtros: dict[str, str] | None = None
) -> Navegacion:
    """Devuelve el enlace a una pantalla del ERP con filtros aplicados (por ejemplo,
    pedidos atrasados de un cliente). La pantalla vuelve a aplicar tus permisos."""
    filtros = {k: str(v)[:100] for k, v in (filtros or {}).items()}
    area, ruta, titulo, permitidos, de_entidad = PANTALLAS[pantalla]
    desconocidos = set(filtros) - permitidos
    if desconocidos:
        raise ValueError(
            f"Filtros no válidos para {titulo}: {', '.join(sorted(desconocidos))}. "
            f"Permitidos: {', '.join(sorted(permitidos)) or 'ninguno'}."
        )
    if area is not None:
        acceso = ctx.acceso(area)
        if de_entidad & set(filtros) and not acceso.nivel.ve_entidades:
            raise PermisoDenegado(
                CodigoRechazo.SOLO_AGREGADOS,
                f"Tu rol ({ctx.politicas.rol(ctx.usuario).nombre}) consulta "
                f"{ctx.politicas.areas[area]} solo en forma agregada.",
                f"navegar_a pantalla={pantalla}",
            )
    destino = ruta + ("?" + urlencode(sorted(filtros.items())) if filtros else "")
    return Navegacion(
        pantalla=pantalla,
        titulo=titulo,
        ruta=destino,
        filtros=filtros,
        etiquetas=_etiquetas(ctx, filtros),
    )
