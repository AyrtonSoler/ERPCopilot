"""Compilador de consultas estructuradas a SQL con los permisos del rol.

Entrada: una `ConsultaEstructurada` (que propone el LLM) y el `Usuario` (que
inyecta el host). Salida: SQL **parametrizado** más metadatos para mostrar.

Orden de las comprobaciones (todas en código, ninguna en el prompt):
1. Nombres: métricas, dimensiones y filtros deben existir en el catálogo.
2. Área: el paquete de cada métrica (y de sus componentes) debe estar cargado.
3. Sensibilidad: lo confidencial solo con nivel T o A.
4. Granularidad: el nivel A no desglosa ni filtra por entidad (cliente,
   pedido, factura, proveedor). Regla contra inferencia: una métrica
   confidencial nunca se devuelve por entidad a un nivel distinto de T.
5. Alcance: con nivel P se inyecta el filtro de cartera, CEDIS o planta; si el
   hecho no permite aplicarlo, se rechaza (falla cerrada).

Los únicos textos que se concatenan al SQL vienen del catálogo YAML; los
valores que aporta el LLM (filtros) viajan siempre como parámetros.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from backend.policy.access import (
    CodigoRechazo,
    Nivel,
    PermisoDenegado,
    Politicas,
    Usuario,
    cargar_politicas,
)
from backend.policy.sensitivity import Sensibilidad
from backend.semantic.catalog import (
    FORMATO_TIEMPO,
    REF,
    Catalogo,
    Dimension,
    Hecho,
    Metrica,
    cargar_catalogo,
)
from backend.semantic.models import (
    ColumnaResultado,
    ConsultaEstructurada,
    Periodo,
    PeriodoResuelto,
)


class ConsultaInvalida(ValueError):
    """La consulta no es válida contra el catálogo (no es un tema de permisos)."""

    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


@dataclass
class ConsultaCompilada:
    sql: str
    parametros: list[Any]
    columnas: list[ColumnaResultado]
    periodo: PeriodoResuelto
    limite: int
    alcance_aplicado: str | None = None
    niveles: dict[str, Nivel] = field(default_factory=dict)
    advertencias: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Periodos
# --------------------------------------------------------------------------- #


def _inicio_mes(d: date) -> date:
    return d.replace(day=1)


def _mes_anterior(d: date) -> date:
    return (_inicio_mes(d) - timedelta(days=1)).replace(day=1)


def _inicio_trimestre(d: date) -> date:
    return date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def _trimestre_anterior(d: date) -> date:
    return _inicio_trimestre(_inicio_trimestre(d) - timedelta(days=1))


def _hace_meses(d: date, n: int) -> date:
    """Primer día del mes que está n meses antes del mes de d."""
    total = d.year * 12 + d.month - 1 - n
    return date(total // 12, total % 12 + 1, 1)


def resolver_periodo(periodo: Periodo | None, corte: date) -> PeriodoResuelto:
    """Traduce el periodo a fechas concretas relativas a la fecha de corte."""
    if periodo is None or periodo.relativo == "todo":
        return PeriodoResuelto(descripcion="todo el historial")
    if periodo.relativo is None:
        return PeriodoResuelto(
            descripcion=f"{periodo.desde} a {periodo.hasta}",
            desde=periodo.desde,
            hasta=periodo.hasta,
        )
    r = periodo.relativo
    fin_mes_ant = _inicio_mes(corte) - timedelta(days=1)
    fin_trim_ant = _inicio_trimestre(corte) - timedelta(days=1)
    rangos = {
        "este_mes": (_inicio_mes(corte), corte, "este mes"),
        "mes_anterior": (_mes_anterior(corte), fin_mes_ant, "el mes anterior"),
        "mes_actual_y_anterior": (_mes_anterior(corte), corte, "este mes y el anterior"),
        "este_trimestre": (_inicio_trimestre(corte), corte, "este trimestre"),
        "trimestre_anterior": (_trimestre_anterior(corte), fin_trim_ant, "el trimestre anterior"),
        "trimestre_actual_y_anterior": (
            _trimestre_anterior(corte),
            corte,
            "este trimestre y el anterior",
        ),
        "este_anio": (date(corte.year, 1, 1), corte, "este año"),
        "anio_anterior": (
            date(corte.year - 1, 1, 1),
            date(corte.year - 1, 12, 31),
            "el año anterior",
        ),
        "anio_actual_y_anterior": (date(corte.year - 1, 1, 1), corte, "este año y el anterior"),
        "ultimos_30_dias": (corte - timedelta(days=29), corte, "los últimos 30 días"),
        "ultimos_90_dias": (corte - timedelta(days=89), corte, "los últimos 90 días"),
        "ultimos_12_meses": (_hace_meses(corte, 11), corte, "los últimos 12 meses"),
    }
    desde, hasta, texto = rangos[r]
    return PeriodoResuelto(descripcion=f"{texto} ({desde} a {hasta})", desde=desde, hasta=hasta)


# --------------------------------------------------------------------------- #
# Utilidades de SQL (solo sobre texto del catálogo)
# --------------------------------------------------------------------------- #


def _q(ident: str) -> str:
    """Identificador entre comillas; los nombres ya se validaron contra IDENT."""
    return '"' + ident + '"'


def _sustituir(plantilla: str, hecho: Hecho) -> str:
    """Reemplaza {llave} por la expresión que el hecho declara para esa llave."""
    return REF.sub(lambda m: hecho.llaves[m.group(1)], plantilla)


def _expr_dimension(dim: Dimension, hecho: Hecho) -> str:
    if dim.tiempo:
        return FORMATO_TIEMPO[dim.tiempo].format(f=hecho.fecha)
    return _sustituir(dim.etiqueta, hecho)


def _expandir_formula(cat: Catalogo, m: Metrica) -> str:
    """Fórmula de una métrica derivada en términos de columnas de los CTE."""

    def reemplazo(match: re.Match) -> str:
        comp = cat.metricas[match.group(1)]
        return f"({_expandir_formula(cat, comp)})" if comp.es_derivada else _q(comp.nombre)

    return REF.sub(reemplazo, m.formula or "")


# --------------------------------------------------------------------------- #
# Permisos
# --------------------------------------------------------------------------- #

_DESC_NIVEL = {
    Nivel.LIMITADO: "lectura limitada",
    Nivel.ALCANCE: "acceso solo a tu propio alcance",
}


def _verificar_permisos(
    cat: Catalogo,
    pol: Politicas,
    usuario: Usuario,
    metricas: list[Metrica],
    dims_entidad: list[Dimension],
) -> dict[str, Nivel]:
    rol = pol.rol(usuario)
    niveles: dict[str, Nivel] = {}
    for pedida in metricas:
        for m in cat.cerradura(pedida.nombre):
            acceso = pol.exigir_acceso(usuario, m.area)
            niveles[m.area] = acceso.nivel
            area_ui = pol.areas[m.area]
            confidencial = m.sensibilidad is Sensibilidad.CONFIDENCIAL
            if confidencial and not acceso.nivel.ve_confidencial:
                raise PermisoDenegado(
                    CodigoRechazo.CONFIDENCIAL,
                    f"{pedida.etiqueta_ui} usa información confidencial de {area_ui} "
                    f"({m.etiqueta_ui}). Tu rol ({rol.nombre}) tiene "
                    f"{_DESC_NIVEL[acceso.nivel]} en {area_ui}, sin datos confidenciales.",
                    f"rol={usuario.rol} metrica={pedida.nombre} componente={m.nombre}",
                )
            if dims_entidad and not acceso.nivel.ve_entidades:
                raise PermisoDenegado(
                    CodigoRechazo.SOLO_AGREGADOS,
                    f"Tu rol ({rol.nombre}) consulta {area_ui} solo en forma agregada "
                    f"(por periodo, línea, producto, CEDIS o planta), no por "
                    f"{dims_entidad[0].etiqueta_ui.lower()}.",
                    f"rol={usuario.rol} metrica={pedida.nombre} dim={dims_entidad[0].nombre}",
                )
            # Regla contra inferencia (defensa en profundidad): confidencial por
            # entidad solo con nivel T, aunque cambien los niveles de arriba.
            if confidencial and dims_entidad and acceso.nivel is not Nivel.TOTAL:
                raise PermisoDenegado(
                    CodigoRechazo.CONFIDENCIAL,
                    f"{pedida.etiqueta_ui} no se puede consultar por "
                    f"{dims_entidad[0].etiqueta_ui.lower()} con tu rol ({rol.nombre}).",
                    f"regla_inferencia rol={usuario.rol} metrica={pedida.nombre}",
                )
    return niveles


def _condicion_alcance(
    hecho: Hecho, usuario: Usuario, pol: Politicas
) -> tuple[str, list[Any], str]:
    """Filtro de alcance para un hecho consultado con nivel P (falla cerrada)."""
    a = usuario.alcance or {}
    rechazo = PermisoDenegado(
        CodigoRechazo.SIN_ALCANCE,
        f"No puedo limitar esta consulta a tu alcance ({pol.rol(usuario).nombre}), "
        "así que no puedo responderla.",
        f"rol={usuario.rol} hecho={hecho.nombre} alcance={a}",
    )
    if "vendedor_id" in a and "vendedor_id" in hecho.alcance:
        return f"{hecho.alcance['vendedor_id']} = %s", [int(a["vendedor_id"])], "tu cartera"
    if "cedis" in a and "cedis" in hecho.alcance:
        cedis = [str(c) for c in a["cedis"]]
        cond = f"{hecho.alcance['cedis']} IN (SELECT id FROM erp.cedis WHERE clave = ANY(%s))"
        return cond, [cedis], "CEDIS " + ", ".join(cedis)
    if "plantas" in a and "plantas" in hecho.alcance:
        plantas = [str(p) for p in a["plantas"]]
        cond = f"{hecho.alcance['plantas']} IN (SELECT id FROM erp.plantas WHERE clave = ANY(%s))"
        return cond, [plantas], "planta " + ", ".join(plantas)
    raise rechazo


# --------------------------------------------------------------------------- #
# Compilación
# --------------------------------------------------------------------------- #


def compilar(
    consulta: ConsultaEstructurada,
    usuario: Usuario,
    fecha_corte: date,
    *,
    catalogo: Catalogo | None = None,
    politicas: Politicas | None = None,
) -> ConsultaCompilada:
    cat = catalogo or cargar_catalogo()
    pol = politicas or cargar_politicas()

    # 1. Nombres ------------------------------------------------------------
    nombres_m = list(dict.fromkeys(consulta.metricas))
    nombres_d = list(dict.fromkeys(consulta.dimensiones))
    desconocidas = [n for n in nombres_m if n not in cat.metricas]
    if desconocidas:
        raise ConsultaInvalida(
            f"Métrica desconocida: {', '.join(desconocidas)}. Consulta el catálogo disponible."
        )
    for n in nombres_d + [f.dimension for f in consulta.filtros]:
        if n not in cat.dimensiones:
            raise ConsultaInvalida(f"Dimensión desconocida: {n}. Consulta el catálogo disponible.")
    for f in consulta.filtros:
        if cat.dimensiones[f.dimension].tiempo:
            raise ConsultaInvalida(
                f"No se filtra por {f.dimension}; usa el campo `periodo` para acotar fechas."
            )
    if consulta.orden and consulta.orden.por not in nombres_m + nombres_d:
        raise ConsultaInvalida("`orden.por` debe ser una métrica o dimensión de la consulta.")

    metricas = [cat.metricas[n] for n in nombres_m]
    dims = [cat.dimensiones[n] for n in nombres_d]
    dims_filtro = [cat.dimensiones[f.dimension] for f in consulta.filtros]
    dims_entidad = [d for d in dims + dims_filtro if d.es_entidad]

    # 2-4. Área, sensibilidad, granularidad --------------------------------
    niveles = _verificar_permisos(cat, pol, usuario, metricas, dims_entidad)

    # Agrupa las métricas simples por hecho (cada hecho será un CTE).
    por_hecho: dict[str, list[Metrica]] = {}
    for m in metricas:
        for b in cat.bases(m.nombre):
            lista = por_hecho.setdefault(b.hecho, [])
            if b not in lista:
                lista.append(b)

    periodo = resolver_periodo(consulta.periodo, fecha_corte)
    advertencias: list[str] = []
    parametros: list[Any] = []
    ctes: list[str] = []
    alcances: set[str] = set()

    for i, (nombre_hecho, bases) in enumerate(por_hecho.items()):
        hecho = cat.hechos[nombre_hecho]
        for d in dims + dims_filtro:
            if not d.aplica_a(hecho):
                metrica = bases[0].etiqueta_ui
                if d.tiempo and hecho.es_foto:
                    raise ConsultaInvalida(
                        f"{metrica} es una foto a la fecha de corte; no se desglosa por {d.nombre}."
                    )
                raise ConsultaInvalida(f"La dimensión {d.nombre} no aplica a {metrica}.")

        selects = [f"{_expr_dimension(d, hecho)} AS {_q(d.nombre)}" for d in dims]
        selects += [f"{b.expr} AS {_q(b.nombre)}" for b in bases]
        joins = list(hecho.joins)
        for d in dims + dims_filtro:
            if d.join:
                j = _sustituir(d.join, hecho)
                if j not in joins:
                    joins.append(j)

        condiciones: list[str] = []
        params_cte: list[Any] = []
        if hecho.filtro:
            condiciones.append(hecho.filtro)
        if periodo.desde and not hecho.es_foto:
            condiciones.append(f"{hecho.fecha} BETWEEN %s AND %s")
            params_cte += [periodo.desde, periodo.hasta]
        elif periodo.desde and hecho.es_foto:
            advertencias.append(
                f"{', '.join(b.etiqueta_ui for b in bases)}: es una foto a la fecha de corte "
                f"({fecha_corte}); el periodo no aplica."
            )
        for f, d in zip(consulta.filtros, dims_filtro, strict=True):
            expr = f"lower({_expr_dimension(d, hecho)}) = ANY(%s)"
            valores = [v.strip().lower() for v in f.valores]
            params_f: list[Any] = [valores]
            if d.clave:
                expr = f"({expr} OR lower({_sustituir(d.clave, hecho)}) = ANY(%s))"
                params_f.append(valores)
            condiciones.append(f"NOT {expr}" if f.operador == "no_en" else expr)
            params_cte += params_f
        # 5. Alcance: si alguna métrica del hecho viene de un área con nivel P.
        if any(niveles.get(b.area) is Nivel.ALCANCE for b in bases):
            cond, params_a, texto = _condicion_alcance(hecho, usuario, pol)
            condiciones.append(cond)
            params_cte += params_a
            alcances.add(texto)

        sql = f"SELECT {', '.join(selects)}\n  FROM {hecho.desde}"
        if joins:
            sql += "\n  " + "\n  ".join(joins)
        if condiciones:
            sql += "\n WHERE " + "\n   AND ".join(f"({c})" for c in condiciones)
        if dims:
            sql += "\n GROUP BY " + ", ".join(str(k + 1) for k in range(len(dims)))
        ctes.append(f"h{i} AS (\n{sql}\n)")
        parametros += params_cte

    # Consulta exterior: une los CTE por las dimensiones y calcula derivadas.
    salida = [_q(d.nombre) for d in dims]
    for m in metricas:
        if m.es_derivada:
            salida.append(f"{_expandir_formula(cat, m)} AS {_q(m.nombre)}")
        else:
            salida.append(_q(m.nombre))
    origen = "h0"
    for i in range(1, len(ctes)):
        if dims:
            usando = ", ".join(_q(d.nombre) for d in dims)
            origen += f" FULL JOIN h{i} USING ({usando})"
        else:
            origen += f" CROSS JOIN h{i}"
    sql = "WITH " + ",\n".join(ctes) + f"\nSELECT {', '.join(salida)}\n  FROM {origen}"
    if consulta.orden:
        sentido = "DESC" if consulta.orden.descendente else "ASC"
        sql += f"\n ORDER BY {_q(consulta.orden.por)} {sentido} NULLS LAST"
    elif any(d.tiempo for d in dims):
        sql += "\n ORDER BY " + ", ".join(_q(d.nombre) for d in dims if d.tiempo)
    elif dims:
        sql += f"\n ORDER BY {_q(metricas[0].nombre)} DESC NULLS LAST"
    # Se pide una fila extra para saber si el resultado se truncó.
    sql += f"\n LIMIT {int(consulta.limite) + 1}"

    columnas = [
        ColumnaResultado(nombre=d.nombre, etiqueta=d.etiqueta_ui, tipo="dimension") for d in dims
    ]
    columnas += [
        ColumnaResultado(nombre=m.nombre, etiqueta=m.etiqueta_ui, tipo="metrica", unidad=m.unidad)
        for m in metricas
    ]
    return ConsultaCompilada(
        sql=sql,
        parametros=parametros,
        columnas=columnas,
        periodo=periodo,
        limite=consulta.limite,
        alcance_aplicado=", ".join(sorted(alcances)) or None,
        niveles=niveles,
        advertencias=advertencias,
    )
