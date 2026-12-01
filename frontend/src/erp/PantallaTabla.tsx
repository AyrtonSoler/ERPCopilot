/**
 * Pantalla genérica de tabla con filtros, reutilizada para Pedidos, Clientes,
 * Inventario, Cuentas por cobrar, Órdenes de producción y Órdenes de compra.
 *
 * Los filtros viven en la URL (`/ventas/pedidos?cliente=C0001&atrasados=si`):
 * así un enlace profundo del copiloto abre la pantalla ya filtrada, y la URL se
 * puede copiar o recargar. Qué filtros hay y cómo se dibujan lo dice el
 * servidor en `GET /erp/pantallas`.
 */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useSearchParams } from "react-router";

import { ErrorApi, api } from "../api/cliente";
import type { FiltroPantalla, PantallaMenu, ResultadoPantalla } from "../api/tipos";
import { Aviso, Cargando, DatosSinteticos } from "../ui/comunes";
import { esNumerica, formatoCelda } from "../ui/formato";

const POR_PAGINA = 50;

/** Filtros de la URL que la pantalla reconoce (el resto se ignora). */
export function filtrosDeUrl(params: URLSearchParams, pantalla: PantallaMenu): Record<string, string> {
  const validos = new Set(pantalla.filtros.map((f) => f.nombre));
  const salida: Record<string, string> = {};
  params.forEach((v, k) => {
    if (validos.has(k) && v.trim()) salida[k] = v.trim();
  });
  return salida;
}

function CampoFiltro({
  f,
  valor,
  cambiar,
}: {
  f: FiltroPantalla;
  valor: string;
  cambiar: (v: string) => void;
}) {
  const id = `filtro-${f.nombre}`;
  const base =
    "w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm focus:border-sky-500 focus:outline-none";
  if (f.tipo === "si") {
    return (
      <label htmlFor={id} className="flex items-center gap-2 self-end py-1.5 text-sm text-slate-700">
        <input
          id={id}
          type="checkbox"
          checked={valor === "si"}
          onChange={(e) => cambiar(e.target.checked ? "si" : "")}
          className="h-4 w-4 accent-sky-700"
        />
        {f.etiqueta}
      </label>
    );
  }
  return (
    <label htmlFor={id} className="flex flex-col gap-1 text-xs font-medium text-slate-600">
      {f.etiqueta}
      {f.tipo === "opciones" ? (
        <select id={id} value={valor} onChange={(e) => cambiar(e.target.value)} className={base}>
          <option value="">Todos</option>
          {f.opciones.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.etiqueta}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          type={f.tipo === "fecha" ? "date" : "search"}
          value={valor}
          placeholder={f.ayuda}
          maxLength={100}
          onChange={(e) => cambiar(e.target.value)}
          className={base}
        />
      )}
    </label>
  );
}

export function PantallaTabla({ pantalla }: { pantalla: PantallaMenu }) {
  const [params, setParams] = useSearchParams();
  const filtros = filtrosDeUrl(params, pantalla);
  const pagina = Math.max(1, Number(params.get("pagina")) || 1);
  const clave = JSON.stringify(filtros);

  // Borrador del formulario; se reinicia cuando la URL cambia (p. ej. un
  // enlace del chat), ajustando el estado durante el render como recomienda React.
  const [borrador, setBorrador] = useState<Record<string, string>>(filtros);
  const [claveBorrador, setClaveBorrador] = useState(clave);
  if (claveBorrador !== clave) {
    setClaveBorrador(clave);
    setBorrador(filtros);
  }

  // Cada resultado se etiqueta con la consulta que lo produjo: mientras no
  // coincida con la actual, se está cargando (y se muestra el anterior atenuado).
  const consulta = `${pantalla.clave}?${clave}#${pagina}`;
  const [resultado, setResultado] = useState<{
    consulta: string;
    datos: ResultadoPantalla | null;
    error: string | null;
  } | null>(null);

  useEffect(() => {
    let vigente = true;
    api
      .pantalla(pantalla.clave, JSON.parse(clave) as Record<string, string>, pagina, POR_PAGINA)
      .then((d) => vigente && setResultado({ consulta, datos: d, error: null }))
      .catch((e) => {
        if (vigente) {
          const error = e instanceof ErrorApi ? e.message : "No se pudo cargar la pantalla.";
          setResultado({ consulta, datos: null, error });
        }
      });
    return () => {
      vigente = false;
    };
  }, [pantalla.clave, clave, pagina, consulta]);

  const cargando = resultado?.consulta !== consulta;
  const datos = resultado?.datos ?? null;
  const error = cargando ? null : (resultado?.error ?? null);

  function aplicar(e?: FormEvent) {
    e?.preventDefault();
    const nuevos = new URLSearchParams();
    for (const [k, v] of Object.entries(borrador)) if (v.trim()) nuevos.set(k, v.trim());
    setParams(nuevos);
  }

  function irAPagina(p: number) {
    const nuevos = new URLSearchParams(params);
    nuevos.set("pagina", String(p));
    setParams(nuevos);
  }

  const paginas = datos ? Math.max(1, Math.ceil(datos.total / datos.por_pagina)) : 1;
  const hayFiltros = Object.keys(filtros).length > 0;

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold text-slate-900">{pantalla.titulo}</h1>
        <DatosSinteticos />
      </header>

      {pantalla.filtros.length > 0 && (
        <form
          onSubmit={aplicar}
          className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-white p-3 sm:grid-cols-3 lg:grid-cols-4"
          aria-label="Filtros"
        >
          {pantalla.filtros.map((f) => (
            <CampoFiltro
              key={f.nombre}
              f={f}
              valor={borrador[f.nombre] ?? ""}
              cambiar={(v) => setBorrador((b) => ({ ...b, [f.nombre]: v }))}
            />
          ))}
          <div className="col-span-2 flex items-end gap-2 sm:col-span-1">
            <button
              type="submit"
              className="rounded-md bg-sky-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-800"
            >
              Filtrar
            </button>
            {hayFiltros && (
              <button
                type="button"
                onClick={() => setParams(new URLSearchParams())}
                className="rounded-md px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
              >
                Limpiar
              </button>
            )}
          </div>
        </form>
      )}

      {datos?.alcance_aplicado && (
        <Aviso>Solo ves registros de tu alcance: {datos.alcance_aplicado}.</Aviso>
      )}
      {datos && datos.campos_ocultos.length > 0 && (
        <Aviso tono="alerta">
          Columnas ocultas por tu nivel de acceso: {datos.campos_ocultos.join(", ")}.
        </Aviso>
      )}
      {error && <Aviso tono="error">{error}</Aviso>}
      {cargando && !datos && <Cargando />}

      {datos && (
        <section className={`flex flex-col gap-2 ${cargando ? "opacity-60" : ""}`}>
          <p className="text-sm text-slate-600" aria-live="polite">
            {datos.total.toLocaleString("es-MX")} registros
            {hayFiltros && " con los filtros aplicados"}
          </p>
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="min-w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  {datos.columnas.map((c) => (
                    <th
                      key={c.nombre}
                      scope="col"
                      className={`whitespace-nowrap px-3 py-2 font-medium ${esNumerica(c.tipo) ? "text-right" : ""}`}
                    >
                      {c.etiqueta}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {datos.filas.length === 0 && (
                  <tr>
                    <td colSpan={datos.columnas.length} className="px-3 py-6 text-center text-slate-500">
                      Sin registros.
                    </td>
                  </tr>
                )}
                {datos.filas.map((f, i) => (
                  <tr key={i} className="hover:bg-slate-50">
                    {datos.columnas.map((c) => (
                      <td
                        key={c.nombre}
                        className={`whitespace-nowrap px-3 py-1.5 ${esNumerica(c.tipo) ? "text-right tabular-nums" : ""} ${
                          c.tipo === "booleano" && f[c.nombre] ? "font-medium text-red-700" : ""
                        }`}
                      >
                        {formatoCelda(f[c.nombre], c.tipo)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {paginas > 1 && (
            <nav className="flex items-center justify-end gap-2 text-sm" aria-label="Paginación">
              <button
                type="button"
                disabled={pagina <= 1}
                onClick={() => irAPagina(pagina - 1)}
                className="rounded-md border border-slate-300 px-2 py-1 disabled:opacity-40"
              >
                Anterior
              </button>
              <span className="text-slate-600">
                Página {pagina} de {paginas}
              </span>
              <button
                type="button"
                disabled={pagina >= paginas}
                onClick={() => irAPagina(pagina + 1)}
                className="rounded-md border border-slate-300 px-2 py-1 disabled:opacity-40"
              >
                Siguiente
              </button>
            </nav>
          )}
        </section>
      )}
    </div>
  );
}
