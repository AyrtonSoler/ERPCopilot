/**
 * Resultado de `consultar_metrica` en el chat: tabla, gráfica (si el servidor
 * mandó una) y el botón "ver consulta" con el SQL parametrizado que la produjo.
 */

import { Suspense, lazy, useState } from "react";

import type { EventoTabla } from "../api/tipos";
import { formatoMetrica } from "../ui/formato";

// ECharts pesa: se carga solo cuando hay una gráfica que mostrar.
const Grafica = lazy(() => import("./Grafica"));

const MAX_FILAS_VISIBLES = 12;

export function TablaChat({ tabla, grafica }: { tabla: EventoTabla; grafica: Record<string, unknown> | null }) {
  const [vista, setVista] = useState<"grafica" | "tabla">(grafica ? "grafica" : "tabla");
  const [verConsulta, setVerConsulta] = useState(false);
  const [todas, setTodas] = useState(false);
  const filas = todas ? tabla.filas : tabla.filas.slice(0, MAX_FILAS_VISIBLES);

  return (
    <figure className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-3">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-slate-900">{tabla.titulo}</span>
        <span className="text-xs text-slate-500">
          {tabla.periodo} · corte {tabla.fecha_corte}
        </span>
      </figcaption>
      {tabla.alcance_aplicado && <p className="text-xs text-sky-700">Alcance: {tabla.alcance_aplicado}</p>}
      {tabla.advertencias.map((a) => (
        <p key={a} className="text-xs text-amber-800">
          {a}
        </p>
      ))}

      {grafica && (
        <div className="flex gap-1 text-xs" role="tablist" aria-label="Vista">
          {(["grafica", "tabla"] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={vista === v}
              onClick={() => setVista(v)}
              className={`rounded px-2 py-0.5 ${vista === v ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-700"}`}
            >
              {v === "grafica" ? "Gráfica" : "Tabla"}
            </button>
          ))}
        </div>
      )}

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
                  <th key={c.nombre} scope="col" className={`px-2 py-1 font-medium ${c.tipo === "metrica" ? "text-right" : ""}`}>
                    {c.etiqueta}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filas.map((f, i) => (
                <tr key={i} className="border-b border-slate-100 last:border-0">
                  {tabla.columnas.map((c) => (
                    <td key={c.nombre} className={`px-2 py-1 ${c.tipo === "metrica" ? "text-right tabular-nums" : ""}`}>
                      {c.tipo === "metrica" ? formatoMetrica(f[c.nombre], c.unidad) : String(f[c.nombre] ?? "—")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {tabla.filas.length > MAX_FILAS_VISIBLES && (
            <button type="button" onClick={() => setTodas(!todas)} className="mt-1 text-xs text-sky-700 hover:underline">
              {todas ? "Ver menos" : `Ver las ${tabla.filas.length} filas`}
            </button>
          )}
          {tabla.truncado && <p className="mt-1 text-xs text-amber-800">Resultado truncado por el límite de filas.</p>}
        </div>
      )}

      <div>
        <button
          type="button"
          onClick={() => setVerConsulta(!verConsulta)}
          aria-expanded={verConsulta}
          className="text-xs font-medium text-sky-700 hover:underline"
        >
          {verConsulta ? "Ocultar consulta" : "Ver consulta"}
        </button>
        {verConsulta && (
          <div className="mt-1 flex flex-col gap-1">
            <p className="text-xs text-slate-500">
              SQL generado por la capa semántica (el modelo no escribe SQL); los valores van como parámetros.
            </p>
            <pre className="max-h-64 overflow-auto rounded bg-slate-900 p-2 text-[11px] leading-snug text-slate-100">
              {tabla.sql}
            </pre>
            {tabla.parametros.length > 0 && (
              <pre className="overflow-auto rounded bg-slate-100 p-2 text-[11px] text-slate-700">
                parámetros: {JSON.stringify(tabla.parametros)}
              </pre>
            )}
          </div>
        )}
      </div>
    </figure>
  );
}
