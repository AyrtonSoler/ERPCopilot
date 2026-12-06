import { describe, expect, it } from "vitest";

import { opcionEstilizada, PALETA } from "./Grafica";

type Dict = Record<string, unknown>;

describe("opcionEstilizada", () => {
  it("la dona muestra el total al centro y no pagina la leyenda", () => {
    const o = opcionEstilizada({
      visual: "dona",
      unidad: "t",
      series: [{ type: "pie", data: [{ name: "A", value: 2 }, { name: "B", value: 3 }] }],
    });
    const grupo = (o.graphic as Dict[])[0] as { children: { style: { text: string } }[] };
    expect(grupo.children[0].style.text).toBe("5 t");
    expect((o.legend as Dict).type).toBe("plain");
    expect((o.series as Dict[])[0].radius).toEqual(["48%", "70%"]);
  });

  it("las barras horizontales ponen la categoría en Y y etiquetan cada barra", () => {
    const o = opcionEstilizada({
      visual: "barras_horizontales",
      xAxis: [{ type: "value", name: "MXN" }],
      yAxis: { type: "category", data: ["Cliente A", "Cliente B"], inverse: true },
      series: [{ type: "bar", name: "Ventas", data: [2, 1], yAxisIndex: 0 }],
    });
    expect((o.yAxis as Dict).type).toBe("category");
    expect(((o.series as Dict[])[0].label as Dict).show).toBe(true);
    expect((o.xAxis as Dict[])[0].name).toBe("");
  });

  it("el área lleva degradado y los meses se abrevian", () => {
    const o = opcionEstilizada({
      visual: "area",
      xAxis: { type: "category", data: ["2026-10", "2026-11"] },
      yAxis: [{ type: "value", name: "MXN" }],
      series: [{ type: "line", name: "Ventas", data: [1, 2] }],
    });
    expect((o.xAxis as Dict).data).toEqual(["oct 26", "nov 26"]);
    expect((o.series as Dict[])[0].areaStyle).toBeTruthy();
    expect(o.color).toBe(PALETA);
  });

  it("deja espacio a la leyenda cuando hay muchas series", () => {
    const serie = (n: string) => ({ type: "bar", name: n, data: [1], stack: "total" });
    const o = opcionEstilizada({
      visual: "barras_apiladas",
      xAxis: { type: "category", data: ["2026-11"] },
      yAxis: [{ type: "value", name: "t" }],
      series: ["A", "B", "C", "D"].map(serie),
    });
    expect((o.grid as Dict).bottom).toBe(58);
  });
});
