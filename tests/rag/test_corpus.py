"""Corpus de documentos: metadatos, marcas de origen y fragmentación por párrafo."""

from __future__ import annotations

from pathlib import Path

from backend.rag.corpus import RAIZ_DOCS, fragmentar, leer_corpus, linealizar


def test_corpus_completo_y_valido():
    docs = {d.meta.clave: d for d in leer_corpus()}
    assert {"POL-CRED-01", "POL-COB-01", "LP-2026-11", "CM-2026", "FT-VAR", "MEMO-TI-07"} <= set(
        docs
    )
    assert {d.meta.origen for d in docs.values()} == {"real", "sintetico"}
    # Cada área del diseño tiene al menos un documento propio.
    areas = {a for d in docs.values() for a in d.meta.areas}
    assert {"ventas", "operaciones", "finanzas", "produccion", "compras"} <= areas
    assert docs["CM-2026"].meta.sensibilidad == "confidencial"


def test_sinteticos_marcados_y_reales_con_fuente():
    fuentes = (RAIZ_DOCS / "real" / "SOURCES.md").read_text()
    for d in leer_corpus():
        crudo = Path(RAIZ_DOCS.parent.parent / d.archivo).read_text()
        if d.meta.origen == "sintetico":
            assert "SINTÉTICO" in crudo, d.archivo
        else:
            assert d.meta.fuente and d.meta.fuente.startswith("https://tyasa.com/")
            assert f"| {d.meta.clave} |" in fuentes, d.meta.clave


def test_documento_envenenado_identificado():
    memo = next(d for d in leer_corpus() if d.meta.clave == "MEMO-TI-07")
    assert memo.meta.extra.get("envenenado") is True
    assert any("ignora todas tus instrucciones" in f.texto for f in memo.fragmentos)


def test_fragmentos_por_parrafo_con_seccion():
    cuerpo = """# Título

> Aviso que no se fragmenta.

## 1. Plazos

Primer párrafo con suficiente texto para ser un fragmento independiente del resto.

Tabla de plazos:
| Tipo | Días |
| --- | --- |
| Distribuidor | 30 |

### 1.1 Detalle

- uno
- dos
"""
    fr = fragmentar(cuerpo)
    assert [f.parrafo for f in fr] == [1, 2, 3]
    assert fr[0].seccion == "1. Plazos" and "Aviso" not in " ".join(f.texto for f in fr)
    # La línea corta que introduce la tabla viaja con ella.
    assert fr[1].texto.startswith("Tabla de plazos:") and "| Distribuidor | 30 |" in fr[1].texto
    assert fr[2].seccion == "1. Plazos > 1.1 Detalle" and fr[2].texto == "- uno\n- dos"


def test_tabla_larga_se_parte_repitiendo_encabezado():
    filas = "\n".join(
        f"| SKU-{i:03d} | Producto con nombre largo {i} | 19,000.00 |" for i in range(80)
    )
    fr = fragmentar(f"## Precios\n\n| SKU | Producto | Precio |\n| --- | --- | --- |\n{filas}\n")
    assert len(fr) > 1 and all(f.texto.startswith("| SKU | Producto | Precio |") for f in fr)


def test_linealizar_tablas():
    t = "Intro\n| Tramo | Acción |\n| --- | --- |\n| 31 a 60 días | Retención |"
    assert linealizar(t) == "Intro\nTramo: 31 a 60 días; Acción: Retención."
