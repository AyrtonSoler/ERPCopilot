/**
 * Cliente HTTP de la API. Todo pasa por /api (proxy de Vite en desarrollo,
 * nginx en Docker), con el token de sesión en `Authorization`.
 */

import type {
  Inicio,
  PantallaMenu,
  PerfilUsuario,
  ResultadoPantalla,
  Sesion,
  Transaccion,
  UsuarioDemo,
} from "./tipos";

/** Aviso entre el copiloto y el inicio: el tablero personal cambió. */
export const EVENTO_TABLERO = "acerta:tablero";
export const avisarTablero = () => window.dispatchEvent(new Event(EVENTO_TABLERO));
/** Pide al copiloto que envíe una pregunta (p. ej. desde una sugerencia del inicio). */
export const EVENTO_PREGUNTAR = "acerta:preguntar";

export const BASE = "/api";

/** Error de la API con el código HTTP y el `detail` de FastAPI. */
export class ErrorApi extends Error {
  readonly estado: number;
  readonly detalle: unknown;

  constructor(estado: number, detalle: unknown) {
    super(mensajeDe(detalle, estado));
    this.estado = estado;
    this.detalle = detalle;
  }
}

/** Texto para el usuario a partir del `detail` (cadena, {mensaje} o lista de errores). */
export function mensajeDe(detalle: unknown, estado = 0): string {
  if (typeof detalle === "string") return detalle;
  if (detalle && typeof detalle === "object" && "mensaje" in detalle) {
    return String((detalle as { mensaje: unknown }).mensaje);
  }
  if (Array.isArray(detalle) && detalle.length) return "Algún dato no es válido.";
  if (estado === 401) return "Tu sesión venció. Vuelve a entrar.";
  return "No se pudo completar la operación. Intenta de nuevo.";
}

let token: string | null = null;
let alExpirar: () => void = () => {};

export function fijarToken(t: string | null): void {
  token = t;
}

/** Qué hacer cuando la API responde 401 (la sesión venció o cambió). */
export function alExpirarSesion(fn: () => void): void {
  alExpirar = fn;
}

export function cabeceras(extra: Record<string, string> = {}): Record<string, string> {
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

async function pedir<T>(ruta: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(BASE + ruta, {
    ...init,
    headers: cabeceras({ "Content-Type": "application/json" }),
  });
  if (r.status === 401 && token) alExpirar();
  if (r.status === 204) return undefined as T;
  if (!r.ok) {
    let detalle: unknown = null;
    try {
      detalle = (await r.json()).detail;
    } catch {
      /* respuesta sin JSON */
    }
    throw new ErrorApi(r.status, detalle);
  }
  return (await r.json()) as T;
}

const enviar = (cuerpo?: unknown): RequestInit => ({
  method: "POST",
  body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
});

export const api = {
  usuariosDemo: () => pedir<UsuarioDemo[]>("/auth/usuarios-demo"),
  login: (username: string) => pedir<Sesion>("/auth/demo-login", enviar({ username })),
  yo: () => pedir<PerfilUsuario>("/auth/yo"),
  pantallas: () => pedir<PantallaMenu[]>("/erp/pantallas"),
  inicio: () => pedir<Inicio>("/erp/inicio"),
  pantalla: (clave: string, filtros: Record<string, string>, pagina: number, porPagina = 50) => {
    const q = new URLSearchParams({ ...filtros, pagina: String(pagina), por_pagina: String(porPagina) });
    return pedir<ResultadoPantalla>(`/erp/${encodeURIComponent(clave)}?${q}`);
  },
  transacciones: (estatus?: string) =>
    pedir<Transaccion[]>(`/transacciones?limite=50${estatus ? `&estatus=${estatus}` : ""}`),
  aprobar: (id: string) => pedir<Transaccion>(`/transacciones/${id}/aprobar`, enviar()),
  rechazar: (id: string, motivo?: string) =>
    pedir<Transaccion>(`/transacciones/${id}/rechazar`, enviar({ motivo })),
  fijarEnInicio: (titulo: string, consulta: Record<string, unknown>, visual = "auto") =>
    pedir<{ id: string }>("/erp/tablero", enviar({ titulo, consulta, visual })),
  quitarDeInicio: (id: string) =>
    pedir<void>(`/erp/tablero/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
