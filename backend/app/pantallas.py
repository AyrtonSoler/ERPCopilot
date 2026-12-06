"""Pantallas del ERP simulado (`GET /erp/<pantalla>`).

Son tablas con filtros, las mismas que abre el enlace de `navegar_a`: los
nombres de filtro coinciden con `PANTALLAS` de backend/tools/genericas.py.
Cada pantalla vuelve a aplicar los permisos, igual que las herramientas:

- el rol debe tener acceso al área, y las pantallas de registros individuales
  exigen un nivel que vea entidades (no A);
- con nivel P se inyecta el filtro de alcance (y RLS lo repite en la base);
- las columnas confidenciales o restringidas se omiten según el nivel.

Los valores de filtro siempre viajan como parámetros SQL.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import psycopg
from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import CodigoRechazo, Nivel, PermisoDenegado, Politicas, Usuario
from backend.policy.alcance import condicion_alcance
from backend.policy.sensitivity import cargar_catalogo_campos
from backend.tools.conversion import valor
from backend.tools.genericas import PANTALLAS as FILTROS_NAVEGACION

Condicion = Callable[[str], tuple[str, list[Any]]]


def _igual(expr: str) -> Condicion:
    return lambda v: (f"{expr} = %s", [v])


def _igual_mayus(expr: str) -> Condicion:
    return lambda v: (f"upper({expr}) = upper(%s)", [v])


def _clave_o_nombre(clave: str, nombre: str) -> Condicion:
    return lambda v: (f"(upper({clave}) = upper(%s) OR {nombre} ILIKE %s)", [v, f"%{v}%"])


def _fecha(expr: str, op: str) -> Condicion:
    def cond(v: str) -> tuple[str, list[Any]]:
        return f"{expr} {op} %s", [date.fromisoformat(v)]

    return cond


def _si(sql: str) -> Condicion:
    def cond(v: str) -> tuple[str, list[Any]]:
        return (sql, []) if v.lower() in ("si", "sí", "true", "1") else ("TRUE", [])

    return cond


ANTIGUEDAD = {
    "al_corriente": "NOT ca.vencida",
    "1-30": "ca.vencida AND ca.dias_vencida BETWEEN 1 AND 30",
    "31-60": "ca.vencida AND ca.dias_vencida BETWEEN 31 AND 60",
    "61-90": "ca.vencida AND ca.dias_vencida BETWEEN 61 AND 90",
    "90+": "ca.vencida AND ca.dias_vencida > 90",
}


def _antiguedad(v: str) -> tuple[str, list[Any]]:
    if v not in ANTIGUEDAD:
        raise ValueError(f"antigüedad no válida; usa una de {', '.join(ANTIGUEDAD)}")
    return ANTIGUEDAD[v], []


@dataclass(frozen=True)
class Columna:
    nombre: str
    expr: str
    etiqueta: str
    tipo: str = "texto"  # texto | numero | moneda | fecha | booleano
    # Columna del catálogo de sensibilidad de la que sale el dato (si aplica).
    origen: tuple[str, str] | None = None


@dataclass(frozen=True)
class Pantalla:
    clave: str
    area: str
    titulo: str
    desde: str
    columnas: tuple[Columna, ...]
    filtros: dict[str, Condicion]
    alcance: dict[str, str]
    orden: str
    entidad: bool = True  # muestra registros individuales
    where: str = "TRUE"
    nota: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


PANTALLAS: dict[str, Pantalla] = {
    "pedidos": Pantalla(
        clave="pedidos",
        area="ventas",
        titulo="Pedidos",
        desde="""erp.pedidos p JOIN erp.clientes c ON c.id = p.cliente_id
                 JOIN erp.cedis cd ON cd.id = p.cedis_id""",
        columnas=(
            Columna("folio", "p.folio", "Folio"),
            Columna("cliente", "c.razon_social", "Cliente"),
            Columna("clave_cliente", "c.clave", "Clave"),
            Columna("cedis", "cd.nombre", "CEDIS"),
            Columna("fecha", "p.fecha", "Fecha", "fecha"),
            Columna(
                "entrega_comprometida",
                "p.fecha_entrega_comprometida",
                "Entrega comprometida",
                "fecha",
            ),
            Columna("estatus", "p.estatus", "Estatus"),
            Columna(
                "atrasado",
                "(p.estatus IN ('abierto', 'surtido_parcial') "
                "AND p.fecha_entrega_comprometida < erp.fecha_corte())",
                "Atrasado",
                "booleano",
            ),
            Columna(
                "toneladas",
                "(SELECT sum(toneladas) FROM erp.pedido_lineas WHERE pedido_id = p.id)",
                "Toneladas",
                "numero",
            ),
            Columna(
                "importe",
                "(SELECT round(sum(toneladas * precio_t), 2) FROM "
                "erp.pedido_lineas WHERE pedido_id = p.id)",
                "Importe",
                "moneda",
            ),
        ),
        filtros={
            "cliente": _clave_o_nombre("c.clave", "c.razon_social"),
            "estatus": _igual("p.estatus"),
            "atrasados": _si(
                "p.estatus IN ('abierto', 'surtido_parcial') "
                "AND p.fecha_entrega_comprometida < erp.fecha_corte()"
            ),
            "cedis": _igual_mayus("cd.clave"),
            "producto": lambda v: (
                "EXISTS (SELECT 1 FROM erp.pedido_lineas pl JOIN erp.productos pr "
                "ON pr.id = pl.producto_id "
                "WHERE pl.pedido_id = p.id AND upper(pr.sku) = upper(%s))",
                [v],
            ),
            "desde": _fecha("p.fecha", ">="),
            "hasta": _fecha("p.fecha", "<="),
            "folio": _igual_mayus("p.folio"),
        },
        alcance={"vendedor_id": "p.vendedor_id", "cedis": "p.cedis_id"},
        orden="p.fecha DESC, p.id DESC",
    ),
    "clientes": Pantalla(
        clave="clientes",
        area="ventas",
        titulo="Clientes",
        desde="erp.clientes c JOIN erp.cedis cd ON cd.id = c.cedis_id",
        columnas=(
            Columna("clave", "c.clave", "Clave"),
            Columna("razon_social", "c.razon_social", "Razón social"),
            Columna("tipo", "c.tipo", "Tipo"),
            Columna("estado", "c.estado", "Estado"),
            Columna("cedis", "cd.nombre", "CEDIS"),
            Columna("plazo_credito_dias", "c.plazo_credito_dias", "Plazo (días)", "numero"),
            Columna(
                "limite_credito",
                "c.limite_credito",
                "Límite de crédito",
                "moneda",
                ("clientes", "limite_credito"),
            ),
        ),
        filtros={
            "cliente": _clave_o_nombre("c.clave", "c.razon_social"),
            "cedis": _igual_mayus("cd.clave"),
            "tipo": _igual("c.tipo"),
        },
        alcance={"vendedor_id": "c.vendedor_id", "cedis": "c.cedis_id"},
        orden="c.razon_social",
    ),
    "inventario": Pantalla(
        clave="inventario",
        area="operaciones",
        titulo="Inventario",
        desde="""erp.existencias e JOIN erp.productos pr ON pr.id = e.producto_id
                 JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
                 JOIN erp.cedis cd ON cd.id = e.cedis_id
                 LEFT JOIN (SELECT pl.producto_id, p.cedis_id, sum(pl.toneladas) / 30.0 AS diaria
                              FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id
                             WHERE p.estatus <> 'cancelado' AND p.fecha > erp.fecha_corte() - 30
                             GROUP BY 1, 2) d
                   ON d.producto_id = e.producto_id AND d.cedis_id = e.cedis_id""",
        columnas=(
            Columna("sku", "pr.sku", "SKU"),
            Columna("producto", "pr.nombre", "Producto"),
            Columna("linea", "lp.nombre", "Línea"),
            Columna("cedis", "cd.nombre", "CEDIS"),
            Columna("toneladas", "round(e.toneladas, 1)", "Existencias (t)", "numero"),
            Columna(
                "dias_cobertura",
                "round(e.toneladas / nullif(d.diaria, 0), 1)",
                "Días de cobertura",
                "numero",
            ),
        ),
        filtros={
            "cedis": _igual_mayus("cd.clave"),
            "producto": _igual_mayus("pr.sku"),
            "linea": _igual_mayus("lp.clave"),
            "bajo_cobertura": _si("coalesce(e.toneladas / nullif(d.diaria, 0), 0) < 15"),
        },
        alcance={"cedis": "e.cedis_id"},
        orden="pr.sku, cd.clave",
        entidad=False,
    ),
    "cuentas_por_cobrar": Pantalla(
        clave="cuentas_por_cobrar",
        area="finanzas",
        titulo="Cuentas por cobrar",
        desde="""erp.cartera ca JOIN erp.facturas f ON f.id = ca.factura_id
                 JOIN erp.clientes c ON c.id = ca.cliente_id""",
        columnas=(
            Columna("folio", "f.folio", "Factura"),
            Columna("cliente", "c.razon_social", "Cliente"),
            Columna("clave_cliente", "c.clave", "Clave"),
            Columna("fecha", "ca.fecha", "Fecha", "fecha"),
            Columna("vencimiento", "ca.fecha_vencimiento", "Vencimiento", "fecha"),
            Columna("total", "ca.total", "Total", "moneda"),
            Columna("saldo", "round(ca.saldo, 2)", "Saldo", "moneda"),
            Columna(
                "dias_vencida",
                "CASE WHEN ca.vencida THEN ca.dias_vencida ELSE 0 END",
                "Días vencida",
                "numero",
            ),
        ),
        filtros={
            "cliente": _clave_o_nombre("c.clave", "c.razon_social"),
            "vencidas": _si("ca.vencida"),
            "antiguedad": _antiguedad,
        },
        alcance={"vendedor_id": "c.vendedor_id", "cedis": "c.cedis_id"},
        orden="ca.fecha_vencimiento, f.folio",
        where="ca.saldo > 0.005",
    ),
    "ordenes_produccion": Pantalla(
        clave="ordenes_produccion",
        area="produccion",
        titulo="Órdenes de producción",
        desde="""erp.ordenes_produccion op JOIN erp.plantas pl ON pl.id = op.planta_id
                 JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
                 JOIN erp.productos pr ON pr.id = op.producto_id""",
        columnas=(
            Columna("folio", "op.folio", "Folio"),
            Columna("planta", "pl.nombre", "Planta"),
            Columna("linea_produccion", "lpr.nombre", "Línea"),
            Columna("sku", "pr.sku", "SKU"),
            Columna("semana_inicio", "op.semana_inicio", "Semana", "fecha"),
            Columna("toneladas_plan", "op.toneladas_plan", "Plan (t)", "numero"),
            Columna("toneladas_real", "op.toneladas_real", "Real (t)", "numero"),
            Columna("estatus", "op.estatus", "Estatus"),
        ),
        filtros={
            "planta": _igual_mayus("pl.clave"),
            "linea_produccion": _igual_mayus("lpr.clave"),
            "estatus": _igual("op.estatus"),
            "desde": _fecha("op.semana_inicio", ">="),
            "hasta": _fecha("op.semana_inicio", "<="),
        },
        alcance={"plantas": "op.planta_id"},
        orden="op.semana_inicio DESC, op.folio",
    ),
    "ordenes_compra": Pantalla(
        clave="ordenes_compra",
        area="compras",
        titulo="Órdenes de compra",
        desde="""erp.ordenes_compra oc JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
                 JOIN erp.plantas pl ON pl.id = oc.planta_id""",
        columnas=(
            Columna("folio", "oc.folio", "Folio"),
            Columna("proveedor", "pv.razon_social", "Proveedor"),
            Columna("planta", "pl.nombre", "Planta"),
            Columna("categoria", "oc.categoria", "Categoría"),
            Columna("descripcion", "oc.descripcion", "Descripción"),
            Columna("fecha", "oc.fecha", "Fecha", "fecha"),
            Columna("cantidad", "oc.cantidad", "Cantidad", "numero"),
            Columna("unidad", "oc.unidad", "Unidad"),
            Columna("estatus", "oc.estatus", "Estatus"),
            Columna("total", "oc.total", "Total", "moneda", ("ordenes_compra", "total")),
        ),
        filtros={
            "proveedor": _clave_o_nombre("pv.clave", "pv.razon_social"),
            "categoria": _igual("oc.categoria"),
            "estatus": _igual("oc.estatus"),
            "desde": _fecha("oc.fecha", ">="),
            "hasta": _fecha("oc.fecha", "<="),
        },
        alcance={"plantas": "oc.planta_id"},
        orden="oc.fecha DESC, oc.folio",
    ),
}

# Los filtros de cada pantalla deben ser exactamente los que acepta navegar_a.
for _clave, _p in PANTALLAS.items():
    assert set(_p.filtros) == FILTROS_NAVEGACION[_clave][3], _clave


class ColumnaPantalla(BaseModel):
    nombre: str
    etiqueta: str
    tipo: str


class ResultadoPantalla(BaseModel):
    pantalla: str
    titulo: str
    columnas: list[ColumnaPantalla]
    filas: list[dict[str, Any]]
    total: int
    pagina: int
    por_pagina: int
    filtros: dict[str, str]
    campos_ocultos: list[str] = Field(default_factory=list)
    # Etiquetas de las mismas columnas, para mostrarlas en la interfaz.
    etiquetas_ocultas: list[str] = Field(default_factory=list)
    alcance_aplicado: str | None = None
    datos_sinteticos: bool = True


class Opcion(BaseModel):
    valor: str
    etiqueta: str


class FiltroPantalla(BaseModel):
    """Cómo dibuja el front un filtro (los nombres son los de `navegar_a`)."""

    nombre: str
    etiqueta: str
    tipo: str = Field(description="texto | fecha | si (casilla) | opciones")
    opciones: list[Opcion] = Field(default_factory=list)
    ayuda: str = ""


class PantallaMenu(BaseModel):
    clave: str
    titulo: str
    area: str
    ruta: str = Field(description="Ruta del front; la misma que usan los enlaces del chat.")
    filtros: list[FiltroPantalla] = Field(default_factory=list)


def _opciones(*valores: str) -> list[Opcion]:
    return [Opcion(valor=v, etiqueta=v.replace("_", " ").capitalize()) for v in valores]


# Estatus por pantalla (los CHECK de backend/db/schema.sql).
ESTATUS = {
    "pedidos": _opciones("abierto", "surtido_parcial", "entregado", "cancelado"),
    "ordenes_produccion": _opciones("programada", "en_proceso", "completada"),
    "ordenes_compra": _opciones("abierta", "parcial", "recibida", "cancelada"),
}
# Filtros cuyas opciones salen de un catálogo de la base: (tabla, etiqueta).
CATALOGOS = {
    "cedis": ("erp.cedis", "CEDIS"),
    "planta": ("erp.plantas", "Planta"),
    "linea": ("erp.lineas_producto", "Línea"),
    "linea_produccion": ("erp.lineas_produccion", "Línea de producción"),
}
FILTROS_UI: dict[str, FiltroPantalla] = {
    "cliente": FiltroPantalla(nombre="cliente", etiqueta="Cliente", tipo="texto",
                              ayuda="Clave o parte del nombre"),
    "proveedor": FiltroPantalla(nombre="proveedor", etiqueta="Proveedor", tipo="texto",
                                ayuda="Clave o parte del nombre"),
    "folio": FiltroPantalla(nombre="folio", etiqueta="Folio", tipo="texto"),
    "producto": FiltroPantalla(nombre="producto", etiqueta="SKU", tipo="texto",
                               ayuda="p. ej. VAR-038"),
    "desde": FiltroPantalla(nombre="desde", etiqueta="Desde", tipo="fecha"),
    "hasta": FiltroPantalla(nombre="hasta", etiqueta="Hasta", tipo="fecha"),
    "atrasados": FiltroPantalla(nombre="atrasados", etiqueta="Solo atrasados", tipo="si"),
    "vencidas": FiltroPantalla(nombre="vencidas", etiqueta="Solo vencidas", tipo="si"),
    "bajo_cobertura": FiltroPantalla(nombre="bajo_cobertura", etiqueta="Cobertura < 15 días",
                                     tipo="si"),
    "tipo": FiltroPantalla(nombre="tipo", etiqueta="Tipo", tipo="opciones",
                           opciones=_opciones("distribuidor", "constructora", "ferreteria",
                                              "industrial")),
    "categoria": FiltroPantalla(nombre="categoria", etiqueta="Categoría", tipo="opciones",
                                opciones=_opciones("chatarra", "ferroaleaciones", "energia",
                                                   "gases", "electrodos_refractarios",
                                                   "mantenimiento")),
    "antiguedad": FiltroPantalla(nombre="antiguedad", etiqueta="Antigüedad", tipo="opciones",
                                 opciones=[Opcion(valor=k, etiqueta=k.replace("_", " ")
                                                  .capitalize() + ("" if k == "al_corriente"
                                                                   else " días"))
                                           for k in ANTIGUEDAD]),
}  # fmt: skip


def catalogos_de_filtros(conn: psycopg.Connection) -> dict[str, list[Opcion]]:
    """Opciones de los filtros de catálogo (CEDIS, plantas, líneas): pocas filas."""
    with conn.transaction():
        return {
            nombre: [Opcion(valor=c, etiqueta=n) for c, n in
                     conn.execute(f"SELECT clave, nombre FROM {tabla} ORDER BY clave").fetchall()]
            for nombre, (tabla, _) in CATALOGOS.items()
        }  # fmt: skip


def _filtro(pantalla: str, nombre: str, catalogos: dict[str, list[Opcion]]) -> FiltroPantalla:
    if nombre == "estatus":
        return FiltroPantalla(
            nombre="estatus", etiqueta="Estatus", tipo="opciones", opciones=ESTATUS[pantalla]
        )
    if nombre in CATALOGOS:
        etiqueta = CATALOGOS[nombre][1]
        if catalogos.get(nombre):
            return FiltroPantalla(
                nombre=nombre, etiqueta=etiqueta, tipo="opciones", opciones=catalogos[nombre]
            )
        return FiltroPantalla(nombre=nombre, etiqueta=etiqueta, tipo="texto", ayuda="Clave")
    return FILTROS_UI[nombre]


def pantallas_para(
    usuario: Usuario, pol: Politicas, catalogos: dict[str, list[Opcion]] | None = None
) -> list[PantallaMenu]:
    """Pantallas que el rol puede abrir (para el menú del front), con su ruta y
    la descripción de sus filtros."""
    catalogos = catalogos or {}
    salida = [PantallaMenu(clave="inicio", titulo="Inicio", area="general", ruta="/inicio")]
    for p in PANTALLAS.values():
        acc = pol.acceso(usuario, p.area)
        if acc and (acc.nivel.ve_entidades or not p.entidad):
            salida.append(
                PantallaMenu(
                    clave=p.clave,
                    titulo=p.titulo,
                    area=p.area,
                    ruta=FILTROS_NAVEGACION[p.clave][1],
                    filtros=[_filtro(p.clave, f, catalogos) for f in p.filtros],
                )
            )
    return salida


def consultar_pantalla(
    conn: psycopg.Connection,
    usuario: Usuario,
    pol: Politicas,
    clave: str,
    filtros: dict[str, str],
    pagina: int = 1,
    por_pagina: int = 50,
) -> ResultadoPantalla:
    if clave not in PANTALLAS:
        raise LookupError(clave)
    p = PANTALLAS[clave]
    acceso = pol.exigir_acceso(usuario, p.area)
    if p.entidad and not acceso.nivel.ve_entidades:
        raise PermisoDenegado(
            CodigoRechazo.SOLO_AGREGADOS,
            f"Tu rol ({pol.rol(usuario).nombre}) consulta {pol.areas[p.area]} solo en forma "
            "agregada; esta pantalla muestra registros individuales.",
            f"pantalla={clave}",
        )
    desconocidos = set(filtros) - set(p.filtros)
    if desconocidos:
        raise ValueError(f"Filtros no válidos: {', '.join(sorted(desconocidos))}")
    condiciones, params = [p.where], []
    for nombre, v in sorted(filtros.items()):
        cond, ps = p.filtros[nombre](v[:100])
        condiciones.append(cond)
        params += ps
    alcance = None
    if acceso.nivel is Nivel.ALCANCE:
        cond, ps, alcance = condicion_alcance(p.alcance, usuario, pol, f"pantalla {clave}")
        condiciones.append(cond)
        params += ps
    por_pagina = max(1, min(por_pagina, 200))
    pagina = max(1, pagina)
    with transaccion_usuario(conn, usuario):
        campos = cargar_catalogo_campos(conn)
        visibles, ocultos = [], []
        for c in p.columnas:
            if c.origen and not campos.columnas_visibles(acceso, c.origen[0], [c.origen[1]]):
                ocultos.append(c)
            else:
                visibles.append(c)
        where = " AND ".join(f"({c})" for c in condiciones)
        total = conn.execute(f"SELECT count(*) FROM {p.desde} WHERE {where}", params).fetchone()[0]
        select = ", ".join(f"{c.expr} AS {c.nombre}" for c in visibles)
        filas = conn.execute(
            f"SELECT {select} FROM {p.desde} WHERE {where} ORDER BY {p.orden} LIMIT %s OFFSET %s",
            [*params, por_pagina, (pagina - 1) * por_pagina],
        ).fetchall()
    return ResultadoPantalla(
        pantalla=clave,
        titulo=p.titulo,
        columnas=[
            ColumnaPantalla(nombre=c.nombre, etiqueta=c.etiqueta, tipo=c.tipo) for c in visibles
        ],
        filas=[{c.nombre: valor(v) for c, v in zip(visibles, f, strict=True)} for f in filas],
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
        filtros=filtros,
        campos_ocultos=[c.nombre for c in ocultos],
        etiquetas_ocultas=[c.etiqueta for c in ocultos],
        alcance_aplicado=alcance,
    )


# Cada filtro de pantalla tiene cómo dibujarse en el front.
for _clave, _p in PANTALLAS.items():
    for _f in _p.filtros:
        assert _f in FILTROS_UI or _f in CATALOGOS or _f == "estatus", (_clave, _f)
