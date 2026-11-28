"""Catálogo fijo del ERP simulado: plantas, CEDIS, líneas y productos.

Los **nombres de producto, líneas y CEDIS** se basan en información pública de TYASA
(ver docs/ERPCopilot_DesignDocument.md, sección "Empresa y áreas"). Los precios base,
razones de costo, capacidades y popularidades son **supuestos sintéticos** para la demo
y no representan cifras de TYASA.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Planta:
    clave: str
    nombre: str
    estado: str
    tipo: str


@dataclass(frozen=True)
class Cedis:
    clave: str
    nombre: str
    estado: str
    # Estados atendidos por el CEDIS (se usan para ubicar a los clientes).
    estados_atendidos: tuple[str, ...]
    # Peso relativo de clientes asignados a este CEDIS.
    peso_clientes: float


@dataclass(frozen=True)
class LineaProducto:
    clave: str
    nombre: str
    # Razón costo/precio de lista típica de la línea (supuesto sintético).
    razon_costo: float


@dataclass(frozen=True)
class LineaProduccion:
    clave: str
    nombre: str
    planta: str
    capacidad_t_semana: int


@dataclass(frozen=True)
class Producto:
    sku: str
    nombre: str
    linea: str
    # Precio de lista inicial en MXN por tonelada (dic 2024, sintético).
    precio_base_t: float
    # Popularidad relativa dentro de su línea.
    popularidad: float
    linea_produccion: str


PLANTAS: tuple[Planta, ...] = (
    Planta("P1", "Planta Ixtaczoquitlán - Acería y Largos", "Veracruz", "aceria_laminacion"),
    Planta("P2", "Planta Ixtaczoquitlán - Planos y Recubiertos", "Veracruz", "laminacion_planos"),
    Planta("P3", "Planta de Alambres y Derivados", "Veracruz", "trefilado"),
)

CEDIS: tuple[Cedis, ...] = (
    Cedis(
        "SIL",
        "CEDIS Silao",
        "Guanajuato",
        ("Guanajuato", "Querétaro", "Jalisco", "Aguascalientes", "San Luis Potosí"),
        0.30,
    ),
    Cedis("MER", "CEDIS Mérida", "Yucatán", ("Yucatán", "Quintana Roo", "Campeche"), 0.20),
    Cedis("ARR", "CEDIS Arriaga", "Chiapas", ("Chiapas", "Oaxaca", "Tabasco"), 0.15),
    Cedis(
        "IXT",
        "CEDIS Ixtaczoquitlán",
        "Veracruz",
        ("Veracruz", "Puebla", "Ciudad de México", "Estado de México", "Tlaxcala"),
        0.35,
    ),
)

LINEAS_PRODUCTO: tuple[LineaProducto, ...] = (
    LineaProducto("CON", "Aceros para la construcción", 0.84),
    LineaProducto("PLA", "Aceros planos", 0.86),
    LineaProducto("REC", "Aceros recubiertos", 0.80),
    LineaProducto("ESP", "Aceros especiales (SBQ)", 0.76),
)

LINEAS_PRODUCCION: tuple[LineaProduccion, ...] = (
    LineaProduccion("EAF", "Acería de horno de arco eléctrico", "P1", 14000),
    LineaProduccion("LB1", "Laminador de barras 1", "P1", 4200),
    LineaProduccion("LB2", "Laminador de barras 2", "P1", 3800),
    LineaProduccion("LAL", "Laminador de alambrón", "P1", 2200),
    LineaProduccion("SBQ", "Tren de barras SBQ", "P1", 1500),
    LineaProduccion("LPC", "Laminador de planos en caliente", "P2", 4800),
    LineaProduccion("GAL", "Línea de galvanizado", "P2", 2200),
    LineaProduccion("PIN", "Línea de pintado", "P2", 700),
    LineaProduccion("TRE", "Trefilado", "P3", 1800),
    LineaProduccion("ELE", "Electrosoldado", "P3", 1400),
    LineaProduccion("CLA", "Línea de clavo", "P3", 600),
)

PRODUCTOS: tuple[Producto, ...] = (
    # --- Aceros para la construcción ---
    Producto("VAR-516", 'Varilla corrugada 5/16" G42', "CON", 17800, 3, "LB1"),
    Producto("VAR-038", 'Varilla corrugada 3/8" G42', "CON", 17600, 10, "LB1"),
    Producto("VAR-012", 'Varilla corrugada 1/2" G42', "CON", 17400, 9, "LB1"),
    Producto("VAR-058", 'Varilla corrugada 5/8" G42', "CON", 17400, 5, "LB2"),
    Producto("VAR-034", 'Varilla corrugada 3/4" G42', "CON", 17500, 4, "LB2"),
    Producto("VAR-100", 'Varilla corrugada 1" G42', "CON", 17700, 2, "LB2"),
    Producto("VAR-114", 'Varilla corrugada 1 1/4" G42', "CON", 17900, 1, "LB2"),
    Producto("ALB-014", 'Alambrón 1/4"', "CON", 18200, 4, "LAL"),
    Producto("ALB-732", 'Alambrón 7/32"', "CON", 18400, 2, "LAL"),
    Producto("MAL-610", "Malla electrosoldada 6x6-10/10", "CON", 24500, 4, "ELE"),
    Producto("MAL-666", "Malla electrosoldada 6x6-6/6", "CON", 23800, 2, "ELE"),
    Producto("ARM-154", "Armadura electrosoldada 15-15-4", "CON", 25500, 3, "ELE"),
    Producto("ARM-204", "Armadura electrosoldada 15-20-4", "CON", 25200, 2, "ELE"),
    Producto("ARE-016", "Alambre recocido cal. 16", "CON", 26500, 3, "TRE"),
    Producto("ARE-018", "Alambre recocido cal. 18", "CON", 27200, 2, "TRE"),
    Producto("CLA-200", 'Clavo estándar 2"', "CON", 28500, 2, "CLA"),
    Producto("CLA-250", 'Clavo estándar 2 1/2"', "CON", 28200, 2, "CLA"),
    Producto("CLA-300", 'Clavo estándar 3"', "CON", 27900, 2, "CLA"),
    Producto("CLA-400", 'Clavo estándar 4"', "CON", 27600, 1, "CLA"),
    Producto("PAL-130", "Palanquilla 130x130 mm", "CON", 13200, 2, "EAF"),
    # --- Aceros planos ---
    Producto("LRC-010", "Lámina rolada en caliente cal. 10", "PLA", 18600, 3, "LPC"),
    Producto("LRC-012", "Lámina rolada en caliente cal. 12", "PLA", 18800, 3, "LPC"),
    Producto("LRC-014", "Lámina rolada en caliente cal. 14", "PLA", 19100, 2, "LPC"),
    Producto("PLA-316", 'Placa rolada en caliente 3/16"', "PLA", 19000, 2, "LPC"),
    Producto("PLA-014", 'Placa rolada en caliente 1/4"', "PLA", 19200, 2, "LPC"),
    Producto("PLA-038", 'Placa rolada en caliente 3/8"', "PLA", 19500, 1, "LPC"),
    Producto("RRC-ROL", "Rollo rolado en caliente", "PLA", 18200, 3, "LPC"),
    # --- Aceros recubiertos ---
    Producto("LGA-022", "Lámina galvanizada cal. 22", "REC", 25500, 2, "GAL"),
    Producto("LGA-024", "Lámina galvanizada cal. 24", "REC", 25800, 3, "GAL"),
    Producto("LGA-026", "Lámina galvanizada cal. 26", "REC", 26200, 3, "GAL"),
    Producto("LPP-026", "Lámina prepintada cal. 26", "REC", 29500, 2, "PIN"),
    Producto("LAC-101", "Lámina acanalada galvanizada R-101", "REC", 27000, 3, "GAL"),
    Producto("AGA-125", "Alambre galvanizado cal. 12.5", "REC", 28400, 2, "TRE"),
    Producto("AGA-014", "Alambre galvanizado cal. 14", "REC", 28900, 1, "TRE"),
    Producto("APU-125", "Alambre de púas cal. 12.5", "REC", 30500, 2, "TRE"),
    # --- Aceros especiales ---
    Producto("SBQ-1045-12", 'Barra redonda SBQ 1045 1/2"', "ESP", 24500, 2, "SBQ"),
    Producto("SBQ-1045-100", 'Barra redonda SBQ 1045 1"', "ESP", 25000, 2, "SBQ"),
    Producto("SBQ-1045-200", 'Barra redonda SBQ 1045 2"', "ESP", 25800, 1, "SBQ"),
    Producto("SBQ-4140-150", 'Barra redonda SBQ 4140 1 1/2"', "ESP", 31500, 1, "SBQ"),
    Producto("SBQ-1018-100", 'Barra redonda SBQ 1018 1"', "ESP", 24000, 1, "SBQ"),
)

# Prefijos de SKU de productos "de mostrador" (ferretería) y de uso industrial.
PREFIJOS_FERRETERIA = ("ARE", "CLA", "AGA", "APU", "LAC", "MAL", "VAR-516", "VAR-038")
PREFIJOS_SOLO_INDUSTRIAL = ("PAL", "SBQ", "PLA", "RRC")
# Productos de bajo volumen por pedido (se venden en pocas toneladas).
PREFIJOS_VOLUMEN_BAJO = ("ARE", "CLA", "AGA", "APU")

# Productos largos que consumen palanquilla de la acería.
PREFIJOS_LARGOS = ("VAR", "ALB", "SBQ", "PAL")
