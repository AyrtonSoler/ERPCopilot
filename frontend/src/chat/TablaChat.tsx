/**
 * Resultado de `consultar_metrica` en el chat: tabla, gráfica (si el servidor
 * mandó una), el botón "ver consulta" con el SQL parametrizado que la produjo y
 * "Fijar en inicio", que guarda la consulta (no los datos) en el tablero del
 * usuario.
 */

import { BarChart3, Check, Code2, Pin, Table2 } from "lucide-react";
import { Suspense, lazy, useState } from "react";

import { api, avisarTablero } from "../api/cliente";
import type { EventoTabla } from "../api/tipos";
import { formatoFecha, formatoMetrica, periodoCorto } from "../ui/formato";

// ECharts pesa: se carga solo cuando hay una gráfica que mostrar.
const Grafica = lazy(() => import("./Grafica"));

const MAX_FILAS_VISIBLES = 12;

export function TablaChat({ tabla, grafica }: { tabla: EventoTabla; grafica: Record<string, unknown> | null }) {
  const [vista, setVista] = useState<"grafica" | "tabla">(grafica ? "grafica" : "tabla");
  const [verConsulta, setVerConsulta] = useState(false);
  const [todas, setTodas] = useState(false);
  const [fijado, setFijado] = useState<"no" | "fijando" | "si" | "error">("no");
  const filas = todas ? tabla.filas : tabla.filas.slice(0, MAX_FILAS_VISIBLES);

  async function fijar() {
    if (!tabla.consulta || fijado === "fijando" || fijado === "si") return;
    setFijado("fijando");
    try {
      const visual = vista === "tabla" ? "tabla" : String(grafica?.visual ?? "auto");
      await api.fijarEnInicio(tabla.titulo, tabla.consulta, visual);
      setFijado("si");
      avisarTablero();
    } catch {
      setFijado("error");
    }
  }

  return (
    <figure className="tarjeta flex animate-subir flex-col overflow-hidden">
      <figcaption className="flex items-start justify-between gap-2 border-b border-slate-100 px-3 py-2">
        <span className="min-w-0">
          <span className="block text-sm font-medium text-slate-900">{tabla.titulo}</span>
          <span className="block text-xs text-slate-500">
            {periodoCorto(tabla.periodo)} · datos al {formatoFecha(tabla.fecha_corte)}
            {tabla.alcance_aplicado && <> · {tabla.alcance_aplicado}</>}
          </span>
        </span>
        {grafica && (
          <span className="inline-flex shrink-0 rounded-md border border-slate-200 p-0.5" role="tablist" aria-label="Vista">
            {(["grafica", "tabla"] as const).map((v) => {
              const Icono = v === "grafica" ? BarChart3 : Table2;
              return (
                <button
                  key={v}
                  type="button"
                  role="tab"
                  aria-selected={vista === v}
                  aria-label={v === "grafica" ? "Gráfica" : "Tabla"}
                  title={v === "grafica" ? "Gráfica" : "Tabla"}
                  onClick={() => setVista(v)}
                  className={`rounded p-1 ${vista === v ? "bg-slate-100 text-slate-900" : "text-slate-400 hover:text-slate-700"}`}
                >
                  <Icono className="h-3.5 w-3.5" />
                </button>
              );
            })}
          </span>
        )}
      </figcaption>
      {tabla.advertencias.map((a) => (
        <p key={a} className="border-b border-amber-100 bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
          {a}
        </p>
      ))}

      <div className="px-3 py-2">
        {grafica && vista === "grafica" ? (
          <Suspense fallback={<div className="h-64" />}>
            <Grafica opcion={grafica} />
          </Suspense>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  {tabla.columnas.map((c) => (
                    <th key={c.nombre} scope="col" className={`whitespace-nowrap px-2 py-1.5 font-medium ${c.tipo === "metrica" ? "text-right" : ""}`}>
                      {c.etiqueta}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filas.map((f, i) => (
                  <tr key={i} className="border-b border-slate-100 last:border-0">
                    {tabla.columnas.map((c) => (
                      <td key={c.nombre} className={`px-2 py-1.5 text-slate-800 ${c.tipo === "metrica" ? "text-right tabular-nums" : ""}`}>
                        {c.tipo === "metrica" ? formatoMetrica(f[c.nombre], c.unidad) : String(f[c.nombre] ?? "—")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            {tabla.filas.length > MAX_FILAS_VISIBLES && (
              <button type="button" onClick={() => setTodas(!todas)} className="mt-1.5 text-xs text-marca-700 hover:underline">
                {todas ? "Ver menos" : `Ver las ${tabla.filas.length} filas`}
              </button>
            )}
            {tabla.truncado && <p className="mt-1 text-xs text-amber-800">Resultado truncado por el límite de filas.</p>}
          </div>
        )}
      </div>

      <div className="border-t border-slate-100 px-3 py-1.5">
        <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setVerConsulta(!verConsulta)}
          aria-expanded={verConsulta}
          className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-900"
        >
          <Code2 className="h-3.5 w-3.5" aria-hidden />
          {verConsulta ? "Ocultar consulta" : "Ver consulta"}
        </button>
        {tabla.consulta && (
          <button
            type="button"
            onClick={fijar}
            disabled={fijado === "fijando" || fijado === "si"}
            className={`inline-flex items-center gap-1 text-xs font-medium ${
              fijado === "si" ? "text-emerald-700" : fijado === "error" ? "text-red-700" : "text-marca-700 hover:text-marca-800"
            }`}
          >
            {fijado === "si" ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Pin className="h-3.5 w-3.5" aria-hidden />}
            {fijado === "si" ? "En tu inicio" : fijado === "error" ? "No se pudo fijar" : "Fijar en inicio"}
          </button>
        )}
        </div>
        {verConsulta && (
          <div className="mt-1.5 flex flex-col gap-1 pb-1.5">
            <pre className="max-h-64 overflow-auto rounded-md bg-slate-900 p-2.5 text-[11px] leading-snug text-slate-100">
              {tabla.sql}
            </pre>
            {tabla.parametros.length > 0 && (
              <pre className="overflow-auto rounded-md bg-slate-100 p-2 text-[11px] text-slate-700">
                Parámetros: {JSON.stringify(tabla.parametros)}
              </pre>
            )}
          </div>
        )}
      </div>
    </figure>
  );
}
