/**
 * Piezas de interfaz compartidas: logotipo, avisos, insignias, avatar, botones
 * y el marcador de datos sintéticos. El estilo sigue a los ERP web conocidos
 * (SAP Fiori, Dynamics 365, Odoo): neutro, denso y con un solo color de acento,
 * el naranja de Acerta.
 */

import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import type { ReactNode } from "react";

import { iniciales } from "./formato";

/** Símbolo de Acerta: un lingote (rombo) con la marca de verificado. */
export function Logo({ className = "h-7 w-7", fondo = true }: { className?: string; fondo?: boolean }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      {fondo && <rect width="64" height="64" rx="15" fill="#14161b" />}
      <rect x="17" y="17" width="30" height="30" rx="6" transform="rotate(45 32 32)" fill="#f26b1d" />
      <path
        d="M23.5 32.5l5.5 5.5 11.5-12"
        fill="none"
        stroke="#fff"
        strokeWidth="4.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/**
 * Avatar de Vera, la asistente: un círculo naranja con una «V» blanca. Es
 * distinto del símbolo de Acerta (el producto) para que la asistente tenga
 * identidad propia dentro de la app.
 */
export function AvatarVera({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-marca-400 to-marca-700 shadow-sm ring-1 ring-inset ring-white/25 ${className}`}
      aria-hidden
    >
      <svg viewBox="0 0 32 32" className="h-[62%] w-[62%]">
        <path d="M8.5 9.5 16 23l7.5-13.5" fill="none" stroke="#fff" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

/** Logotipo completo: símbolo y nombre. `claro` es para fondos oscuros. */
export function Marca({ claro = false, grande = false }: { claro?: boolean; grande?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <Logo className={grande ? "h-10 w-10" : "h-7 w-7"} fondo={!claro} />
      <span
        className={`font-display font-semibold tracking-[-0.02em] ${grande ? "text-3xl" : "text-lg"} ${
          claro ? "text-white" : "text-grafito-900"
        }`}
      >
        acerta
      </span>
    </span>
  );
}

/** Clases de botón reutilizadas en toda la app. */
export const BOTON = {
  primario:
    "inline-flex items-center justify-center gap-1.5 rounded-md bg-marca-700 px-3 py-1.5 text-sm font-medium text-white shadow-sm hover:bg-marca-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-marca-600 disabled:cursor-not-allowed disabled:opacity-50",
  secundario:
    "inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-marca-600 disabled:cursor-not-allowed disabled:opacity-50",
  fantasma:
    "inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-marca-600",
  icono:
    "inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-marca-600",
};

export const CAMPO =
  "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 shadow-sm placeholder:text-slate-400 focus:border-marca-600 focus:outline-none focus:ring-2 focus:ring-marca-600/20";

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
  info: "bg-marca-50 text-marca-800 ring-marca-200",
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
  ventas: "bg-sky-700",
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
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{titulo}</h1>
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
