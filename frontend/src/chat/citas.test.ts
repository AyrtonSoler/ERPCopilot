import { describe, expect, it } from "vitest";

import { citaDeHref, citasEn, enlazarCitas } from "./citas";

describe("citas", () => {
  it("convierte citas simples y múltiples en enlaces", () => {
    const t = enlazarCitas("Plazo de 30 días [POL-CRED-01 §3]. Ver también [POL-COB-02 §1; GUIA-CIERRE §12].");
    expect(t).toContain("[POL-CRED-01 §3](#cita:POL-CRED-01%20%C2%A73)");
    expect(t).toContain("[POL-COB-02 §1](#cita:POL-COB-02%20%C2%A71) [GUIA-CIERRE §12](#cita:GUIA-CIERRE%20%C2%A712)");
  });

  it("no toca enlaces Markdown ni corchetes sin §", () => {
    const texto = "Ver [la pantalla](/ventas/pedidos) y [nota]";
    expect(enlazarCitas(texto)).toBe(texto);
  });

  it("normaliza espacios y extrae citas sin repetir", () => {
    expect(citasEn("[POL-CRED-01§3] y [POL-CRED-01 § 3] y [FT-VAR-01 §2]")).toEqual(["POL-CRED-01 §3", "FT-VAR-01 §2"]);
  });

  it("recupera la cita del href y rechaza otros enlaces", () => {
    expect(citaDeHref("#cita:POL-CRED-01%20%C2%A73")).toBe("POL-CRED-01 §3");
    expect(citaDeHref("https://ejemplo.com")).toBeNull();
    expect(citaDeHref(undefined)).toBeNull();
  });
});
