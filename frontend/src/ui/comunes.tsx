/** Piezas de interfaz compartidas. */

import type { ReactNode } from "react";

/** Etiqueta obligatoria: los datos del ERP son sintéticos (regla 9 de CLAUDE.md). */
export function DatosSinteticos({ compacto = false }: { compacto?: boolean }) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800"
      title="Las cifras, clientes y pedidos son sintéticos: no representan datos de TYASA."
    >
      <span aria-hidden>◆</span>
      {compacto ? "Sintéticos" : "Datos sintéticos"}
    </span>
  );
}

export function Aviso({
  tono = "info",
  children,
}: {
  tono?: "info" | "alerta" | "error" | "ok";
  children: ReactNode;
}) {
  const estilos = {
    info: "border-slate-200 bg-slate-50 text-slate-700",
    alerta: "border-amber-300 bg-amber-50 text-amber-900",
    error: "border-red-300 bg-red-50 text-red-800",
    ok: "border-emerald-300 bg-emerald-50 text-emerald-800",
  }[tono];
  return (
    <div role={tono === "error" ? "alert" : "status"} className={`rounded-md border px-3 py-2 text-sm ${estilos}`}>
      {children}
    </div>
  );
}

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500" role="status">
      <span className="h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-slate-600" />
      {texto}
    </div>
  );
}

const NIVELES: Record<string, string> = {
  T: "Total",
  A: "Agregados",
  P: "Su alcance",
  L: "Limitada",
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
