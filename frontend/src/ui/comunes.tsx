/**
 * Piezas de interfaz compartidas: logotipo, avisos, insignias, avatar, botones
 * y el marcador de datos sintéticos. El estilo sigue a los ERP web conocidos
 * (SAP Fiori, Dynamics 365, Odoo): neutro, denso y con un solo color de acento,
 * el naranja de Acerta.
 */

import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import { useId, type ReactNode } from "react";

import { iniciales } from "./formato";

/** Ids únicos para los degradados de cada SVG (varios logos conviven en la página). */
function useIdSvg() {
  return useId().replace(/:/g, "");
}

/**
 * Símbolo de Acerta: una «A» de acero pulido con un lingote al rojo vivo en
 * lugar del travesaño, sobre una placa de grafito. `fondo={false}` omite la
 * placa para usarlo sobre superficies oscuras.
 */
export function Logo({ className = "h-7 w-7", fondo = true }: { className?: string; fondo?: boolean }) {
  const id = useIdSvg();
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <defs>
        <linearGradient id={`${id}p`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2a2e37" />
          <stop offset="1" stopColor="#0f1115" />
        </linearGradient>
        <linearGradient id={`${id}a`} x1="0.15" y1="0" x2="0.85" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.55" stopColor="#d9dde4" />
          <stop offset="1" stopColor="#8f98a8" />
        </linearGradient>
        <radialGradient id={`${id}l`} cx="0.4" cy="0.35" r="0.75">
          <stop offset="0" stopColor="#ffc285" />
          <stop offset="0.5" stopColor="#f26b1d" />
          <stop offset="1" stopColor="#b6410b" />
        </radialGradient>
        <radialGradient id={`${id}b`}>
          <stop offset="0" stopColor="#f26b1d" stopOpacity="0.55" />
          <stop offset="1" stopColor="#f26b1d" stopOpacity="0" />
        </radialGradient>
      </defs>
      {fondo && (
        <>
          <rect width="64" height="64" rx="15" fill={`url(#${id}p)`} />
          <rect x="0.75" y="0.75" width="62.5" height="62.5" rx="14.25" fill="none" stroke="#fff" strokeOpacity="0.08" strokeWidth="1.5" />
        </>
      )}
      <circle cx="32" cy="39" r="13" fill={`url(#${id}b)`} />
      <path d="M12 51 28 13h8l16 38h-8L32 22.5 20 51z" fill={`url(#${id}a)`} />
      <rect x="27" y="34" width="10" height="10" rx="2.2" transform="rotate(45 32 39)" fill={`url(#${id}l)`} />
    </svg>
  );
}

/**
 * Avatar de Vera, la asistente: esfera naranja con una «V» que también es una
 * palomita de verificado, y un destello. Se distingue del símbolo de Acerta
 * (el producto) para que la asistente tenga identidad propia.
 */
export function AvatarVera({ className = "h-7 w-7" }: { className?: string }) {
  const id = useIdSvg();
  return (
    <svg viewBox="0 0 64 64" className={`shrink-0 drop-shadow-sm ${className}`} aria-hidden>
      <defs>
        <radialGradient id={`${id}e`} cx="0.32" cy="0.26" r="0.9">
          <stop offset="0" stopColor="#ffb67a" />
          <stop offset="0.5" stopColor="#f26b1d" />
          <stop offset="1" stopColor="#9c3608" />
        </radialGradient>
      </defs>
      <circle cx="32" cy="32" r="32" fill={`url(#${id}e)`} />
      <circle cx="32" cy="32" r="31" fill="none" stroke="#fff" strokeOpacity="0.28" strokeWidth="2" />
      <path d="M18.5 25.5 29 45.5 41.5 21.5" fill="none" stroke="#fff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M50.5 8.5q.9 4.6 5.5 5.5-4.6.9-5.5 5.5-.9-4.6-5.5-5.5 4.6-.9 5.5-5.5z" fill="#fff" />
    </svg>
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
