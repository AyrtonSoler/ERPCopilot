"""Caso de negocio del Copiloto ERP para TYASA (Evidencia 2).

Calcula TCO por opción de despliegue (nube, local, híbrido), beneficios,
ROI, VPN, payback, escenarios y sensibilidad a partir de supuestos explícitos.
Cada supuesto lleva su fuente o la razón del valor elegido.

    uv run python docs/evidencia2/caso_negocio.py            # escribe resultados.md y .json
    uv run --with matplotlib python docs/evidencia2/caso_negocio.py --graficas

El costo por consulta se toma de la última corrida de `make eval MODEL=cloud`
(eval/reports/cloud_*.json); si no hay corrida, se usa la estimación de la nota técnica.
Todo está en pesos mexicanos (MXN) salvo que se indique otra cosa.
"""

from __future__ import annotations

import argparse
import copy
import glob
import json
import os
from dataclasses import dataclass
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
ANIOS = 3  # horizonte de evaluación (los modelos de IA cambian rápido; 3 años es conservador)


def costo_medido_usd() -> tuple[float, str]:
    """Costo medio por consulta (USD) de la corrida de evaluación más reciente."""
    corridas = sorted(glob.glob(str(RAIZ / "eval/reports/cloud_*.json")), key=os.path.getmtime)
    for ruta in reversed(corridas):
        d = json.loads(Path(ruta).read_text())
        if d.get("meta", {}).get("completa"):
            return d["global"]["costo_por_consulta_usd"], Path(ruta).name
    return 0.017, "estimación de la nota técnica (caché fría)"


# --------------------------------------------------------------------------- #
# Supuestos (valor base). Las variantes de escenario y sensibilidad se definen abajo.
# --------------------------------------------------------------------------- #
COSTO_CONSULTA_USD, FUENTE_COSTO = costo_medido_usd()

SUPUESTOS: dict[str, dict] = {
    # --- Organización ---
    "ventas_anuales": {
        "valor": 1.4e6 * 17_000,
        "unidad": "MXN/año",
        "fuente": "Supuesto: 1.4 Mt vendidas (≈ 88 % de la capacidad de 1.6 Mt, México "
        "Industry, jun-2026) × 17,000 MXN/t (precio medio de los datos sintéticos). TYASA "
        "no publica sus ventas.",
    },
    "tipo_cambio": {"valor": 18.5, "unidad": "MXN/USD", "fuente": "Supuesto de planeación."},
    # --- Usuarios por fase (asientos habilitados al cierre de cada año) ---
    "usuarios": {
        "valor": [60, 120, 150],
        "unidad": "usuarios",
        "fuente": "Plan de adopción: año 1 Ventas y Finanzas; año 2 Operaciones y Compras; "
        "año 3 Producción y dirección. ≈ 5 % de una plantilla de más de 3,000 personas.",
    },
    "adopcion": {
        "valor": 0.60,
        "unidad": "fracción",
        "fuente": "Supuesto: usuarios activos semanales / habilitados.",
    },
    # --- Productividad por grupo de rol: (fracción de usuarios, MXN/hora cargada, h/semana) ---
    "grupos": {
        "valor": {
            "Dirección": (0.05, 1_200, 1.5),
            "Gerencias y jefaturas": (0.20, 500, 2.0),
            "Vendedores": (0.45, 220, 2.0),
            "Analistas": (0.18, 200, 3.0),
            "Almacén y producción": (0.12, 250, 1.5),
        },
        "unidad": "(fracción, MXN/h, h/sem)",
        "fuente": "Costo hora: sueldo mensual de referencia × 1.35 de carga social / 176 h "
        "(DataMéxico, 2026-T1, como piso: analistas en finanzas 11.3 k MXN/mes). Horas "
        "ahorradas: fracción de las ~7.5 h semanales que un trabajador del conocimiento "
        "dedica a buscar información (McKinsey Global Institute, 2012).",
    },
    "semanas": {
        "valor": 46,
        "unidad": "semanas/año",
        "fuente": "52 menos vacaciones y días feriados.",
    },
    "captura": {
        "valor": 0.5,
        "unidad": "fracción",
        "fuente": "Supuesto conservador: solo la mitad del tiempo liberado se convierte en "
        "trabajo de valor.",
    },
    # --- Capital de trabajo ---
    "reduccion_dso": {
        "valor": 0.5,
        "unidad": "días",
        "fuente": "Supuesto: medio día menos de cartera por validación de crédito al proponer "
        "pedidos y consulta inmediata de cartera vencida.",
    },
    "rampa_dso": {
        "valor": [0.5, 1.0, 1.0],
        "unidad": "fracción por año",
        "fuente": "Ventas y Finanzas entran en el año 1; el efecto completo llega en el año 2.",
    },
    "tasa_financiamiento": {
        "valor": 0.10,
        "unidad": "anual",
        "fuente": "Tasa objetivo de Banxico 6.25 % (nov-2026) + diferencial corporativo "
        "supuesto de 3.75 puntos.",
    },
    # --- Uso y costo de inferencia ---
    "consultas_dia": {"valor": 12, "unidad": "por usuario activo", "fuente": "Supuesto."},
    "dias_laborables": {"valor": 230, "unidad": "días/año", "fuente": "Supuesto."},
    "costo_consulta_usd": {
        "valor": COSTO_CONSULTA_USD,
        "unidad": "USD/consulta",
        "fuente": f"Medido: {FUENTE_COSTO}.",
    },
    # --- Inversión inicial (año 0) ---
    "inversion": {
        "valor": {
            "Equipo de desarrollo (3 personas × 4 meses)": 3 * 4 * 100_000,
            "Integración con el ERP productivo (consultoría SAP)": 600_000,
            "Pruebas de seguridad y red-teaming externo": 250_000,
            "Capacitación y gestión del cambio": 300_000,
            "Gobernanza, aviso de privacidad y revisión legal": 200_000,
        },
        "unidad": "MXN",
        "fuente": "Supuesto: 100 k MXN/mes de costo cargado por persona; cotizaciones típicas "
        "de mercado para consultoría y pruebas de penetración.",
    },
    "contingencia": {"valor": 0.15, "unidad": "fracción", "fuente": "Práctica habitual."},
    # --- Operación anual común a las tres opciones ---
    "operacion": {
        "valor": {
            "Ingeniería de mantenimiento (0.5 FTE)": 0.5 * 12 * 100_000,
            "Responsable de datos y gobernanza (0.2 FTE)": 0.2 * 12 * 80_000,
            "Evaluación continua y red-teaming": 100_000,
        },
        "unidad": "MXN/año",
        "fuente": "Supuesto.",
    },
    "tasa_descuento": {
        "valor": 0.12,
        "unidad": "anual",
        "fuente": "Supuesto de costo de capital (WACC) para una industrial mexicana.",
    },
}

# Opciones de despliegue: costos que cambian entre ellas.
OPCIONES = {
    "Nube": {
        "capex_usd": 0,
        "hosting_usd_mes": 900,  # contenedores, Postgres administrado con pgvector, respaldos
        "fraccion_api": 1.0,  # fracción del costo por consulta medido que se paga a la API
        "energia_kw": 0.0,
        "fte_extra": 0.0,
        "nota": "Sonnet 5.5 y Haiku 5.5 vía API; calidad medida en la evaluación.",
    },
    "Híbrido": {
        "capex_usd": 3_500,  # estación con una GPU de 16 GB para el clasificador y guardrails
        "hosting_usd_mes": 900,
        "fraccion_api": 0.95,  # la clasificación (Haiku) pasa a local; Sonnet sigue en la nube
        "energia_kw": 0.35,
        "fte_extra": 0.1,
        "nota": "Clasificación local, respuesta en la nube con respaldo local.",
    },
    "Local": {
        "capex_usd": 42_000,  # servidor con 2 GPU de 48 GB para un modelo abierto de ~30 B
        "hosting_usd_mes": 400,  # servidores de aplicación en sitio
        "fraccion_api": 0.0,
        "energia_kw": 1.2,
        "fte_extra": 0.25,
        "nota": "Modelo abierto en sitio; calidad por validar con make eval MODEL=local.",
    },
}
TARIFA_KWH = 2.8  # MXN/kWh, supuesto de tarifa industrial
COSTO_FTE = 100_000 * 12  # MXN/año por FTE de ingeniería


# --------------------------------------------------------------------------- #
# Cálculo
# --------------------------------------------------------------------------- #
@dataclass
class Resultado:
    flujos: list[float]  # año 0..N, neto
    beneficios: list[float]
    costos: list[float]
    productividad: list[float]
    capital: list[float]
    api: list[float]
    vpn: float
    roi: float
    payback_meses: float | None
    tco: float


def valor(s: dict, clave: str):
    return s[clave]["valor"]


def consultas_anuales(s: dict, anio: int) -> float:
    activos = valor(s, "usuarios")[anio] * valor(s, "adopcion")
    return activos * valor(s, "consultas_dia") * valor(s, "dias_laborables")


def productividad(s: dict, anio: int) -> float:
    """Horas liberadas × costo hora × captura, por grupo de rol."""
    activos = valor(s, "usuarios")[anio] * valor(s, "adopcion")
    total = 0.0
    for fraccion, costo_hora, horas in valor(s, "grupos").values():
        total += activos * fraccion * horas * costo_hora
    return total * valor(s, "semanas") * valor(s, "captura")


def capital_trabajo(s: dict, anio: int) -> float:
    """Costo financiero evitado por reducir la cartera (DSO). No se cuenta la
    liberación de caja de una sola vez: es la lectura conservadora."""
    liberado = valor(s, "ventas_anuales") / 365 * valor(s, "reduccion_dso")
    return liberado * valor(s, "tasa_financiamiento") * valor(s, "rampa_dso")[anio]


def calcular(s: dict, opcion: str = "Nube") -> Resultado:
    o = OPCIONES[opcion]
    tc = valor(s, "tipo_cambio")
    inversion = sum(valor(s, "inversion").values()) * (1 + valor(s, "contingencia"))
    inversion += o["capex_usd"] * tc
    operacion = sum(valor(s, "operacion").values())
    fijo_anual = (
        operacion
        + o["hosting_usd_mes"] * 12 * tc
        + o["energia_kw"] * 8_760 * TARIFA_KWH
        + o["fte_extra"] * COSTO_FTE
        + o["capex_usd"] * tc * 0.10  # mantenimiento de hardware
    )
    flujos, beneficios, costos, prod, cap, api = (
        [-inversion],
        [0.0],
        [inversion],
        [0.0],
        [0.0],
        [0.0],
    )
    for a in range(ANIOS):
        p, c = productividad(s, a), capital_trabajo(s, a)
        costo_api = (
            consultas_anuales(s, a) * valor(s, "costo_consulta_usd") * o["fraccion_api"] * tc
        )
        b, k = p + c, fijo_anual + costo_api
        flujos.append(b - k)
        beneficios.append(b)
        costos.append(k)
        prod.append(p)
        cap.append(c)
        api.append(costo_api)
    r = valor(s, "tasa_descuento")
    vpn = sum(f / (1 + r) ** t for t, f in enumerate(flujos))
    roi = (sum(beneficios) - sum(costos)) / sum(costos)
    # Payback simple: meses hasta que el flujo acumulado se vuelve positivo.
    acumulado, payback = flujos[0], None
    for t in range(1, len(flujos)):
        if acumulado + flujos[t] >= 0 and flujos[t] > 0:
            payback = (t - 1 + (-acumulado) / flujos[t]) * 12
            break
        acumulado += flujos[t]
    return Resultado(flujos, beneficios, costos, prod, cap, api, vpn, roi, payback, sum(costos))


def con(s: dict, **cambios) -> dict:
    """Copia de los supuestos con algunos valores cambiados."""
    n = copy.deepcopy(s)
    for k, v in cambios.items():
        n[k]["valor"] = v
    return n


ESCENARIOS = {
    "Pesimista": {
        "adopcion": 0.40,
        "captura": 0.35,
        "reduccion_dso": 0.25,
        "costo_consulta_usd": COSTO_CONSULTA_USD * 2,
        "tasa_descuento": 0.15,
    },
    "Base": {},
    "Optimista": {"adopcion": 0.75, "captura": 0.6, "reduccion_dso": 1.0, "tasa_descuento": 0.10},
}

# Sensibilidad de un factor a la vez: (etiqueta, clave, bajo, alto).
SENSIBILIDAD = [
    ("Reducción de DSO (0.25 – 1.0 días)", "reduccion_dso", 0.25, 1.0),
    ("Adopción (40 % – 75 %)", "adopcion", 0.40, 0.75),
    ("Captura del tiempo liberado (35 % – 65 %)", "captura", 0.35, 0.65),
    ("Tasa de financiamiento (8 % – 12 %)", "tasa_financiamiento", 0.08, 0.12),
    ("Tasa de descuento (15 % – 10 %)", "tasa_descuento", 0.15, 0.10),
    (
        "Costo por consulta (×3 – ×0.5)",
        "costo_consulta_usd",
        COSTO_CONSULTA_USD * 3,
        COSTO_CONSULTA_USD * 0.5,
    ),
    (
        "Ventas anuales (−25 % – +25 %)",
        "ventas_anuales",
        1.4e6 * 17_000 * 0.75,
        1.4e6 * 17_000 * 1.25,
    ),
]


def equilibrio(s: dict, clave: str, lo: float, hi: float) -> float | None:
    """Valor de un supuesto con el que el VPN es cero (bisección)."""
    f = lambda x: calcular(con(s, **{clave: x})).vpn  # noqa: E731
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(60):
        m = (lo + hi) / 2
        if f(lo) * f(m) <= 0:
            hi = m
        else:
            lo = m
    return (lo + hi) / 2


def consultas_equilibrio_local(s: dict) -> float:
    """Consultas al día (toda la empresa) en las que local cuesta lo mismo que la nube."""
    tc = valor(s, "tipo_cambio")
    nube, local = OPCIONES["Nube"], OPCIONES["Local"]
    fijo = lambda o: (  # noqa: E731
        o["capex_usd"] * tc / ANIOS
        + o["hosting_usd_mes"] * 12 * tc
        + o["energia_kw"] * 8_760 * TARIFA_KWH
        + o["fte_extra"] * COSTO_FTE
        + o["capex_usd"] * tc * 0.10
    )
    por_consulta = valor(s, "costo_consulta_usd") * tc
    return (fijo(local) - fijo(nube)) / por_consulta / valor(s, "dias_laborables")


# --------------------------------------------------------------------------- #
# Salida
# --------------------------------------------------------------------------- #
def m(x: float) -> str:
    """Millones de pesos con un decimal."""
    return f"{x / 1e6:,.2f}"


def reporte() -> tuple[str, dict]:
    s = SUPUESTOS
    base = calcular(s)
    lineas = ["# Caso de negocio: resultados del modelo", ""]
    lineas += [
        f"Generado por `docs/evidencia2/caso_negocio.py`. Costo por consulta: {FUENTE_COSTO}.",
        "",
    ]

    lineas += ["## Flujo del escenario base (nube, millones de MXN)", ""]
    lineas += ["| Concepto | " + " | ".join(f"Año {t}" for t in range(ANIOS + 1)) + " |"]
    lineas += ["| --- |" + " ---: |" * (ANIOS + 1)]
    for nombre, serie in [
        ("Productividad", base.productividad),
        ("Capital de trabajo", base.capital),
        ("Beneficio total", base.beneficios),
        ("Costo de API", base.api),
        ("Costo total", base.costos),
        ("Flujo neto", base.flujos),
    ]:
        lineas.append(f"| {nombre} | " + " | ".join(m(v) for v in serie) + " |")
    lineas += [""]
    lineas += [
        f"- VPN a {ANIOS} años ({valor(s, 'tasa_descuento'):.0%}): **{m(base.vpn)} M MXN**",
        f"- ROI acumulado: **{base.roi:.0%}**",
        f"- Payback: **{base.payback_meses:.0f} meses**"
        if base.payback_meses
        else "- Payback: no se alcanza",
        "",
    ]

    lineas += ["## TCO a 3 años por opción de despliegue (millones de MXN)", ""]
    lineas += [
        "| Opción | Inversión | Operación 3 años | TCO | VPN | Nota |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    opciones = {}
    for nombre in OPCIONES:
        r = calcular(s, nombre)
        opciones[nombre] = r
        lineas.append(
            f"| {nombre} | {m(r.costos[0])} | {m(sum(r.costos[1:]))} | {m(r.tco)} "
            f"| {m(r.vpn)} | {OPCIONES[nombre]['nota']} |"
        )
    eq = consultas_equilibrio_local(s)
    lineas += [
        "",
        f"Local iguala a la nube a partir de ≈ {eq:,.0f} consultas diarias (hoy: "
        f"{consultas_anuales(s, ANIOS - 1) / valor(s, 'dias_laborables'):,.0f} en el año {ANIOS}).",
        "",
    ]

    lineas += ["## Escenarios (nube)", ""]
    lineas += [
        "| Escenario | VPN (M MXN) | ROI | Payback (meses) |",
        "| --- | ---: | ---: | ---: |",
    ]
    escenarios = {}
    for nombre, cambios in ESCENARIOS.items():
        r = calcular(con(s, **cambios))
        escenarios[nombre] = r
        pb = f"{r.payback_meses:.0f}" if r.payback_meses else "> 36"
        lineas.append(f"| {nombre} | {m(r.vpn)} | {r.roi:.0%} | {pb} |")
    lineas += [""]

    lineas += ["## Sensibilidad del VPN, un factor a la vez (M MXN)", ""]
    lineas += ["| Supuesto | VPN bajo | VPN alto | Rango |", "| --- | ---: | ---: | ---: |"]
    tornado = []
    for etiqueta, clave, lo, hi in SENSIBILIDAD:
        a, b = calcular(con(s, **{clave: lo})).vpn, calcular(con(s, **{clave: hi})).vpn
        tornado.append((etiqueta, a, b))
    tornado.sort(key=lambda x: -abs(x[2] - x[1]))
    for etiqueta, a, b in tornado:
        lineas.append(f"| {etiqueta} | {m(a)} | {m(b)} | {m(abs(b - a))} |")
    lineas += [""]

    dso0 = equilibrio(s, "reduccion_dso", 0.0, 2.0)
    sin_dso = calcular(con(s, reduccion_dso=0.0))
    lineas += ["## Puntos de equilibrio", ""]
    lineas += [
        f"- Reducción de DSO con la que el VPN es cero: **{dso0:.2f} días**"
        if dso0
        else "- DSO: sin equilibrio en 0–2 días",
        f"- Sin efecto en cartera (solo productividad): VPN {m(sin_dso.vpn)} M MXN, "
        f"ROI {sin_dso.roi:.0%}",
        "",
    ]

    lineas += [
        "## Supuestos",
        "",
        "| Supuesto | Valor | Unidad | Fuente |",
        "| --- | --- | --- | --- |",
    ]
    for k, d in s.items():
        v = d["valor"]
        if isinstance(v, dict):
            v = "; ".join(f"{a}: {b}" for a, b in v.items())
        elif isinstance(v, float) and v > 1e6:
            v = f"{v / 1e6:,.0f} M"
        lineas.append(f"| {k} | {v} | {d['unidad']} | {d['fuente']} |")

    datos = {
        "base": base.__dict__,
        "opciones": {k: v.__dict__ for k, v in opciones.items()},
        "escenarios": {k: v.__dict__ for k, v in escenarios.items()},
        "tornado": tornado,
        "dso_equilibrio": dso0,
        "solo_productividad": sin_dso.__dict__,
        "consultas_equilibrio_local": eq,
        "costo_consulta_usd": COSTO_CONSULTA_USD,
        "fuente_costo": FUENTE_COSTO,
    }
    return "\n".join(lineas) + "\n", datos


def graficas(datos: dict, destino: Path) -> None:
    """Gráficas para la presentación ejecutiva (requiere matplotlib)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12})
    azul, gris, rojo = "#1d4ed8", "#94a3b8", "#b91c1c"

    # Flujo acumulado por escenario.
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for nombre, color in [("Pesimista", gris), ("Base", azul), ("Optimista", "#0f766e")]:
        f = datos["escenarios"][nombre]["flujos"]
        acum = [sum(f[: i + 1]) / 1e6 for i in range(len(f))]
        ax.plot(range(len(f)), acum, marker="o", color=color, label=nombre, linewidth=2.2)
    ax.axhline(0, color="#334155", linewidth=0.8)
    ax.set_xticks(range(ANIOS + 1), [f"Año {t}" for t in range(ANIOS + 1)])
    ax.set_ylabel("Flujo acumulado (M MXN)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(destino / "flujo_acumulado.png", dpi=200)
    plt.close(fig)

    # Tornado de sensibilidad.
    base = datos["base"]["vpn"] / 1e6
    t = list(reversed(datos["tornado"]))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for i, (_, a, b) in enumerate(t):
        lo, hi = sorted([a / 1e6, b / 1e6])
        ax.barh(i, hi - lo, left=lo, color=azul if hi > base else gris, height=0.55)
    ax.axvline(base, color="#334155", linewidth=1)
    ax.axvline(0, color=rojo, linewidth=0.8, linestyle="--")
    ax.set_yticks(range(len(t)), [x[0] for x in t], fontsize=10)
    ax.set_xlabel("VPN a 3 años (M MXN)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(destino / "tornado.png", dpi=200)
    plt.close(fig)

    # TCO por opción.
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    nombres = list(datos["opciones"])
    inv = [datos["opciones"][n]["costos"][0] / 1e6 for n in nombres]
    op = [sum(datos["opciones"][n]["costos"][1:]) / 1e6 for n in nombres]
    ax.bar(nombres, inv, color=gris, label="Inversión inicial")
    ax.bar(nombres, op, bottom=inv, color=azul, label="Operación 3 años")
    ax.set_ylabel("M MXN")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(destino / "tco.png", dpi=200)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--graficas", action="store_true", help="Genera PNG (requiere matplotlib).")
    args = p.parse_args()
    texto, datos = reporte()
    (AQUI / "resultados.md").write_text(texto)
    (AQUI / "resultados.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1))
    if args.graficas:
        (AQUI / "graficas").mkdir(exist_ok=True)
        graficas(datos, AQUI / "graficas")
    print(texto)


if __name__ == "__main__":
    main()
