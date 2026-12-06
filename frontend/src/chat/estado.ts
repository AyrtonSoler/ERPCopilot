/**
 * Estado de la conversación a partir de los eventos SSE. Es una función pura
 * (`aplicarEvento`) para poder probarla sin red ni navegador.
 *
 * Reglas del contrato (docs/api.md):
 * - el texto de `token` es provisional hasta `verificacion`;
 * - `reemplazo.texto` sustituye todo lo transmitido (corrección o abstención);
 * - `grafica` comparte `id` con la `tabla` que dibuja;
 * - `error` puede llegar en cualquier momento y siempre le sigue `fin`.
 */

import type {
  EventoAclaracion,
  EventoChat,
  EventoEnlace,
  EventoFin,
  EventoGuardrail,
  EventoRuta,
  EventoTabla,
  EventoTablero,
  EventoTransaccion,
  EventoVerificacion,
  FragmentoFuente,
} from "../api/tipos";

export interface PasoHerramienta {
  id: string;
  nombre: string;
  estado: "corriendo" | "ok" | "error";
  mensaje?: string | null;
}

export type Bloque =
  | { tipo: "tabla"; tabla: EventoTabla; grafica: Record<string, unknown> | null }
  | { tipo: "enlace"; enlace: EventoEnlace }
  | { tipo: "transaccion"; transaccion: EventoTransaccion }
  | { tipo: "aclaracion"; aclaracion: EventoAclaracion }
  | { tipo: "tablero"; tablero: EventoTablero };

export interface Turno {
  id: string;
  pregunta: string;
  texto: string;
  /** El texto aún no pasa el verificador. */
  provisional: boolean;
  corregido: boolean;
  ruta: EventoRuta | null;
  herramientas: PasoHerramienta[];
  bloques: Bloque[];
  fuentes: Record<string, FragmentoFuente>;
  guardrails: EventoGuardrail[];
  verificacion: EventoVerificacion | null;
  error: string | null;
  fin: EventoFin | null;
  /** Ya no llegarán más eventos (por `fin`, error de red o cancelación). */
  terminado: boolean;
}

export function nuevoTurno(id: string, pregunta: string): Turno {
  return {
    id,
    pregunta,
    texto: "",
    provisional: true,
    corregido: false,
    ruta: null,
    herramientas: [],
    bloques: [],
    fuentes: {},
    guardrails: [],
    verificacion: null,
    error: null,
    fin: null,
    terminado: false,
  };
}

/** Nombres legibles de las herramientas para la línea de progreso. */
export const NOMBRES_HERRAMIENTA: Record<string, string> = {
  consultar_metrica: "Consultando métricas",
  describir_catalogo: "Revisando el catálogo",
  navegar_a: "Preparando enlace",
  buscar_documentos: "Buscando en documentos",
  buscar_cliente: "Buscando cliente",
  buscar_producto: "Buscando producto",
  buscar_cedis: "Buscando CEDIS",
  buscar_proveedor: "Buscando proveedor",
  ver_pedido: "Leyendo pedido",
  ver_existencias: "Revisando existencias",
  ver_cuenta_cliente: "Revisando cuenta del cliente",
  ver_factura: "Leyendo factura",
  ver_orden_produccion: "Leyendo orden de producción",
  ver_linea: "Revisando línea",
  ver_orden_compra: "Leyendo orden de compra",
  crear_pedido: "Preparando pedido",
  registrar_pago: "Preparando pago",
  transferir_inventario: "Preparando transferencia",
  agregar_al_tablero: "Agregando a tu inicio",
  quitar_del_tablero: "Quitando de tu inicio",
};

export function aplicarEvento(t: Turno, e: EventoChat): Turno {
  switch (e.tipo) {
    case "ruta":
      return { ...t, ruta: e };
    case "herramienta": {
      if (e.fase === "inicio") {
        return {
          ...t,
          herramientas: [...t.herramientas, { id: e.id, nombre: e.nombre, estado: "corriendo" }],
        };
      }
      return {
        ...t,
        herramientas: t.herramientas.map((h) =>
          h.id === e.id ? { ...h, estado: e.ok ? "ok" : "error", mensaje: e.mensaje } : h,
        ),
      };
    }
    case "tabla":
      return { ...t, bloques: [...t.bloques, { tipo: "tabla", tabla: e, grafica: null }] };
    case "grafica":
      return {
        ...t,
        bloques: t.bloques.map((b) =>
          b.tipo === "tabla" && b.tabla.id === e.id ? { ...b, grafica: e.opcion } : b,
        ),
      };
    case "enlace":
      return { ...t, bloques: [...t.bloques, { tipo: "enlace", enlace: e }] };
    case "transaccion":
      return { ...t, bloques: [...t.bloques, { tipo: "transaccion", transaccion: e }] };
    case "aclaracion":
      return { ...t, bloques: [...t.bloques, { tipo: "aclaracion", aclaracion: e }] };
    case "tablero":
      return { ...t, bloques: [...t.bloques, { tipo: "tablero", tablero: e }] };
    case "fuentes": {
      const fuentes = { ...t.fuentes };
      for (const f of e.fragmentos) fuentes[f.cita] = f;
      return { ...t, fuentes };
    }
    case "token":
      return { ...t, texto: t.texto + e.texto };
    case "reemplazo":
      return { ...t, texto: e.texto, corregido: true };
    case "guardrail":
      return { ...t, guardrails: [...t.guardrails, e] };
    case "verificacion":
      return { ...t, verificacion: e, provisional: false };
    case "error":
      return { ...t, error: e.mensaje };
    case "fin":
      return {
        ...t,
        fin: e,
        terminado: true,
        provisional: false,
        // `respuesta` es el texto final tal como quedó en la bitácora.
        texto: e.respuesta || t.texto,
        herramientas: t.herramientas.map((h) =>
          h.estado === "corriendo" ? { ...h, estado: "error" } : h,
        ),
      };
    default:
      return t;
  }
}

/** El turno sigue esperando eventos. */
export const enCurso = (t: Turno) => !t.terminado;

/** Cierra un turno cuyo flujo se cortó sin `fin` (red, cancelación). */
export function cerrarTurno(t: Turno, error?: string): Turno {
  if (t.terminado) return t;
  return {
    ...t,
    terminado: true,
    provisional: false,
    error: error ?? t.error ?? "La respuesta quedó incompleta.",
    herramientas: t.herramientas.map((h) => (h.estado === "corriendo" ? { ...h, estado: "error" } : h)),
  };
}
