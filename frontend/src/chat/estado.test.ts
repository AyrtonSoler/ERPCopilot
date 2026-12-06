import { describe, expect, it } from "vitest";

import type { EventoChat, EventoTabla, EventoVerificacion } from "../api/tipos";
import { aplicarEvento, cerrarTurno, enCurso, nuevoTurno } from "./estado";

const aplicar = (eventos: EventoChat[]) => eventos.reduce(aplicarEvento, nuevoTurno("t1", "pregunta"));

const verificacion: EventoVerificacion = {
  tipo: "verificacion",
  estado: "verificada",
  cifras_revisadas: 2,
  cifras_sin_respaldo: [],
  citas_revisadas: 0,
  citas_invalidas: [],
  parrafos_sin_cita: 0,
  afirmaciones_sin_respaldo: 0,
  revision_citas: "",
  regenerada: false,
};

const tabla: EventoTabla = {
  tipo: "tabla",
  id: "tu_1",
  titulo: "Ventas netas por mes",
  columnas: [],
  filas: [],
  periodo: "este año",
  fecha_corte: "2026-11-30",
  advertencias: [],
  truncado: false,
  sql: "SELECT 1",
  parametros: [],
};

describe("aplicarEvento", () => {
  it("el texto es provisional hasta la verificación", () => {
    const t = aplicar([
      { tipo: "token", texto: "Las ventas " },
      { tipo: "token", texto: "fueron 10." },
    ]);
    expect(t.texto).toBe("Las ventas fueron 10.");
    expect(t.provisional).toBe(true);
    const v = aplicarEvento(t, verificacion);
    expect(v.provisional).toBe(false);
    expect(v.verificacion?.estado).toBe("verificada");
  });

  it("el reemplazo sustituye todo lo transmitido", () => {
    const t = aplicar([
      { tipo: "token", texto: "Cifra inventada: 999" },
      { tipo: "reemplazo", texto: "No pude confirmar esa cifra." },
    ]);
    expect(t.texto).toBe("No pude confirmar esa cifra.");
    expect(t.corregido).toBe(true);
  });

  it("la gráfica se une a la tabla con el mismo id", () => {
    const t = aplicar([
      { ...tabla },
      { tipo: "grafica", id: "tu_1", opcion: { series: [] } },
      { tipo: "grafica", id: "otra", opcion: { x: 1 } },
    ]);
    expect(t.bloques).toHaveLength(1);
    expect(t.bloques[0]).toMatchObject({ tipo: "tabla", grafica: { series: [] } });
  });

  it("sigue el progreso de las herramientas", () => {
    const t = aplicar([
      { tipo: "herramienta", fase: "inicio", id: "a", nombre: "consultar_metrica" },
      { tipo: "herramienta", fase: "inicio", id: "b", nombre: "buscar_cliente" },
      { tipo: "herramienta", fase: "fin", id: "a", nombre: "consultar_metrica", ok: true },
      { tipo: "herramienta", fase: "fin", id: "b", nombre: "buscar_cliente", ok: false, mensaje: "no existe" },
    ]);
    expect(t.herramientas.map((h) => h.estado)).toEqual(["ok", "error"]);
    expect(t.herramientas[1].mensaje).toBe("no existe");
  });

  it("indexa las fuentes por cita", () => {
    const t = aplicar([
      {
        tipo: "fuentes",
        id: "x",
        fragmentos: [
          { cita: "POL-CRED-01 §3", documento: "POL-CRED-01", titulo: "Crédito", seccion: "Plazos", origen: "sintetico", texto: "30 días", sospechoso: false },
        ],
      },
    ]);
    expect(t.fuentes["POL-CRED-01 §3"].texto).toBe("30 días");
  });

  it("fin cierra el turno, usa la respuesta final y conserva el error", () => {
    const t = aplicar([
      { tipo: "herramienta", fase: "inicio", id: "a", nombre: "consultar_metrica" },
      { tipo: "token", texto: "parcial" },
      { tipo: "error", mensaje: "El modelo no respondió" },
      {
        tipo: "fin",
        conversacion_id: "c1",
        respuesta: "Texto final",
        pregunta: "analitica",
        pasos: 1,
        latencia_ms: 1200,
        uso: { llamadas_llm: 1, tokens_entrada: 10, tokens_salida: 5, tokens_cache_lectura: 0, tokens_cache_escritura: 0, costo_usd: 0.001, modelos: [] },
        verificacion: {},
        guardrails: [],
        datos_sinteticos: true,
      },
    ]);
    expect(enCurso(t)).toBe(false);
    expect(t.texto).toBe("Texto final");
    expect(t.error).toBe("El modelo no respondió");
    expect(t.herramientas[0].estado).toBe("error");
  });

  it("acumula avisos de guardrails y bloques en orden", () => {
    const t = aplicar([
      { tipo: "guardrail", etapa: "entrada", reglas: ["inyeccion"], accion: "bloqueo", detalle: "x" },
      { tipo: "enlace", titulo: "Pedidos", pantalla: "pedidos", filtros: { cliente: "C1" }, ruta: "/ventas/pedidos?cliente=C1" },
      { tipo: "aclaracion", mensaje: "¿Cuál?", candidatos: ["A", "B"] },
    ]);
    expect(t.guardrails).toHaveLength(1);
    expect(t.bloques.map((b) => b.tipo)).toEqual(["enlace", "aclaracion"]);
  });
});

describe("cerrarTurno", () => {
  it("cierra un turno cortado sin fin y no toca uno terminado", () => {
    const t = cerrarTurno(aplicar([{ tipo: "herramienta", fase: "inicio", id: "a", nombre: "x" }]));
    expect(enCurso(t)).toBe(false);
    expect(t.error).toBe("La respuesta quedó incompleta.");
    expect(t.herramientas[0].estado).toBe("error");
    expect(cerrarTurno(t, "otro")).toBe(t);
  });
});

describe("tablero personal", () => {
  it("el aviso de gráfica agregada queda como bloque del turno", () => {
    const t = aplicar([{ tipo: "tablero", accion: "agregado", id_widget: "w1", titulo: "Ventas por CEDIS" }]);
    expect(t.bloques).toEqual([
      { tipo: "tablero", tablero: { tipo: "tablero", accion: "agregado", id_widget: "w1", titulo: "Ventas por CEDIS" } },
    ]);
  });
});
