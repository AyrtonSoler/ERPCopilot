/**
 * Piezas de interfaz compartidas: avisos, insignias, avatar, botones y el
 * marcador de datos sintéticos. El estilo sigue a los ERP web conocidos (SAP
 * Fiori, Dynamics 365, Odoo): neutro, denso y con un solo color de acento.
 */

import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import type { ReactNode } from "react";

import { iniciales } from "./formato";

/** Clases de botón reutilizadas en toda la app. */
export const BOTON = {
  primario:
    "inline-flex items-center justify-center gap-1.5 rounded-md bg-blue-700 px-3 py-1.5 text-sm font-medium text-white shadow-sm hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:opacity-50",
  secundario:
    "inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:opacity-50",
  fantasma:
    "inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-blue-600",
  icono:
    "inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-blue-600",
};

export const CAMPO =
  "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 shadow-sm placeholder:text-slate-400 focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20";

/** Marca obligatoria: los datos del ERP son sintéticos (regla 9 de CLAUDE.md). */
export function DatosSinteticos() {
  return (
    <span
      className="inline-flex items-center rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-800"
      title="Los clientes, pedidos y cifras son sintéticos. No representan datos de TYASA."
    >
      Datos sintéticos
    </span>
  );
}

type Tono = "neutro" | "info" | "exito" | "alerta" | "error";

const TONOS: Record<Tono, string> = {
  neutro: "bg-slate-100 text-slate-700 ring-slate-200",
  info: "bg-blue-50 text-blue-800 ring-blue-200",
  exito: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  alerta: "bg-amber-50 text-amber-800 ring-amber-200",
  error: "bg-red-50 text-red-700 ring-red-200",
};

/** Insignia de estado (Pendiente, Aprobada, Vencida...). */
export function Insignia({ tono = "neutro", children }: { tono?: Tono; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONOS[tono]}`}
    >
      {children}
    </span>
  );
}

const ICONOS_AVISO = { info: Info, alerta: AlertTriangle, error: XCircle, ok: CheckCircle2 };

export function Aviso({
  tono = "info",
  children,
}: {
  tono?: "info" | "alerta" | "error" | "ok";
  children: ReactNode;
}) {
  const estilos = {
    info: "border-slate-200 bg-slate-50 text-slate-700",
    alerta: "border-amber-200 bg-amber-50 text-amber-900",
    error: "border-red-200 bg-red-50 text-red-800",
    ok: "border-emerald-200 bg-emerald-50 text-emerald-800",
  }[tono];
  const Icono = ICONOS_AVISO[tono];
  return (
    <div
      role={tono === "error" ? "alert" : "status"}
      className={`flex items-start gap-2 rounded-md border px-3 py-2 text-sm ${estilos}`}
    >
      <Icono className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500" role="status">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
      {texto}
    </div>
  );
}

/** Color estable por área para avatares e iconos. */
const COLOR_AREA: Record<string, string> = {
  direccion_general: "bg-slate-700",
  ventas: "bg-blue-700",
  operaciones: "bg-teal-700",
  finanzas: "bg-emerald-700",
  produccion: "bg-orange-700",
  compras: "bg-violet-700",
};

export function Avatar({ nombre, area, grande = false }: { nombre: string; area?: string; grande?: boolean }) {
  return (
    <span
      aria-hidden
      className={`inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-white ${
        COLOR_AREA[area ?? ""] ?? "bg-slate-600"
      } ${grande ? "h-10 w-10 text-sm" : "h-8 w-8 text-xs"}`}
    >
      {iniciales(nombre)}
    </span>
  );
}

/** Encabezado de página: título, subtítulo opcional y acciones a la derecha. */
export function EncabezadoPagina({
  titulo,
  subtitulo,
  acciones,
}: {
  titulo: string;
  subtitulo?: ReactNode;
  acciones?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{titulo}</h1>
        {subtitulo && <p className="mt-0.5 text-sm text-slate-500">{subtitulo}</p>}
      </div>
      {acciones && <div className="flex items-center gap-2">{acciones}</div>}
    </header>
  );
}

const NIVELES: Record<string, string> = {
  T: "Completo",
  A: "Solo agregados",
  P: "Su alcance",
  L: "Lectura limitada",
};

export const nombreNivel = (n: string) => NIVELES[n] ?? n;

export const AREAS: Record<string, string> = {
  general: "General",
  direccion_general: "Dirección general",
  ventas: "Ventas",
  operaciones: "Operaciones",
  finanzas: "Finanzas",
  produccion: "Producción",
  compras: "Compras",
};
