import { describe, expect, it } from "vitest";

import { formatoCelda, formatoFecha, formatoMetrica, iniciales, periodoCorto, variacion } from "./formato";

// Intl usa espacios no separables; se normalizan para comparar.
const n = (s: string) => s.replace(/\s/g, " ");

describe("formato", () => {
  it("formatea cada unidad de métrica", () => {
    expect(n(formatoMetrica(1234567.4, "MXN"))).toBe("$1,234,567");
    expect(formatoMetrica(12500000, "MXN", true)).toBe("$12.5 M");
    expect(formatoMetrica(1000400000, "MXN", true)).toBe("$1,000.4 M");
    expect(n(formatoMetrica(15234.56, "t"))).toBe("15,234.6 t");
    expect(n(formatoMetrica(0.183, "fraccion"))).toMatch(/^18\.3 ?%$/);
    expect(formatoMetrica(42, "dias")).toBe("42 días");
    expect(formatoMetrica(7, "conteo")).toBe("7");
    expect(formatoMetrica(null, "MXN")).toBe("—");
  });

  it("formatea celdas y fechas sin desfase de zona", () => {
    expect(formatoCelda(true, "booleano")).toBe("Sí");
    expect(formatoCelda(null, "texto")).toBe("—");
    expect(formatoFecha("2026-11-30")).toMatch(/30 nov.? 2026/);
  });

  it("calcula la variación contra el periodo anterior", () => {
    expect(variacion(110, 100)).toBeCloseTo(0.1);
    expect(variacion(90, -100)).toBeCloseTo(1.9);
    expect(variacion(1, 0)).toBeNull();
    expect(variacion(null, 5)).toBeNull();
  });
});

describe("periodoCorto", () => {
  it("abrevia meses, trimestres y el acumulado", () => {
    expect(periodoCorto("este mes (2026-11-01 a 2026-11-30)")).toBe("nov 2026");
    expect(periodoCorto("este trimestre (2026-10-01 a 2026-12-31)")).toBe("oct – dic 2026");
    expect(periodoCorto("todo el historial")).toBe("Acumulado");
    expect(periodoCorto("últimos 90 días (2026-09-02 a 2026-11-30)")).toBe("2 sep – 30 nov 2026");
    expect(periodoCorto("algo raro")).toBe("algo raro");
  });
  it("toma las iniciales de nombre y apellido", () => {
    expect(iniciales("Ricardo Méndez Ortiz")).toBe("RM");
  });
});
