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

import { ChevronLeft, ChevronRight, Info, Search } from "lucide-react";

import { ErrorApi, api } from "../api/cliente";
import type { FiltroPantalla, PantallaMenu, ResultadoPantalla } from "../api/tipos";
import { Aviso, BOTON, CAMPO, Cargando, EncabezadoPagina, Insignia } from "../ui/comunes";
import { decimalesColumna, esNumerica, formatoCelda } from "../ui/formato";

const POR_PAGINA = 50;

/** Tono de la insignia de estatus (pedidos, órdenes de producción y de compra). */
const TONO_ESTATUS: Record<string, "info" | "exito" | "neutro" | "alerta"> = {
  abierto: "info",
  abierta: "info",
  programada: "info",
  en_proceso: "alerta",
  surtido_parcial: "alerta",
  parcial: "alerta",
  entregado: "exito",
  completada: "exito",
  recibida: "exito",
  cancelado: "neutro",
  cancelada: "neutro",
};

const textoEstatus = (v: string) => (v.charAt(0).toUpperCase() + v.slice(1)).replace(/_/g, " ");

/** Columnas de texto que guardan una clave (p. ej. "distribuidor") y se muestran con mayúscula inicial. */
const CLAVES_LEGIBLES = new Set(["tipo", "categoria"]);

/**
 * Columnas numéricas que señalan un riesgo: el valor se resalta cuando cruza el
 * umbral. El color no es la única señal, la cifra sigue a la vista.
 */
const RESALTE: Partial<Record<string, (v: number) => string | null>> = {
  dias_cobertura: (v) => (v < 15 ? "font-medium text-amber-700" : null),
  dias_vencida: (v) => (v > 0 ? "font-medium text-red-700" : null),
  dias_atraso: (v) => (v > 0 ? "font-medium text-red-700" : null),
};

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
  if (f.tipo === "si") {
    return (
      <label
        htmlFor={id}
        className="flex h-[34px] cursor-pointer items-center gap-2 self-end rounded-md border border-slate-300 bg-white px-2.5 text-sm text-slate-700 shadow-sm hover:bg-slate-50"
      >
        <input
          id={id}
          type="checkbox"
          checked={valor === "si"}
          onChange={(e) => cambiar(e.target.checked ? "si" : "")}
          className="h-4 w-4 accent-blue-700"
        />
        {f.etiqueta}
      </label>
    );
  }
  return (
    <label
      htmlFor={id}
      className={`flex flex-col gap-1 text-xs font-medium text-slate-600 ${f.tipo === "texto" ? "min-w-[15rem]" : "min-w-[10rem]"}`}
    >
      {f.etiqueta}
      {f.tipo === "opciones" ? (
        <select id={id} value={valor} onChange={(e) => cambiar(e.target.value)} className={CAMPO}>
          <option value="">Todos</option>
          {f.opciones.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.etiqueta}
            </option>
          ))}
        </select>
      ) : (
        <span className="relative">
          {f.tipo !== "fecha" && (
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
          )}
          <input
            id={id}
            type={f.tipo === "fecha" ? "date" : "search"}
            value={valor}
            placeholder={f.ayuda}
            maxLength={100}
            onChange={(e) => cambiar(e.target.value)}
            className={`${CAMPO} ${f.tipo !== "fecha" ? "pl-8" : ""}`}
          />
        </span>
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

  const desde = datos ? (pagina - 1) * datos.por_pagina + 1 : 0;
  const hasta = datos ? Math.min(datos.total, pagina * datos.por_pagina) : 0;
  const entero = (n: number) => n.toLocaleString("es-MX");

  // Si la pantalla tiene estatus, las banderas (p. ej. "Atrasado") se muestran
  // como insignia junto al estatus en lugar de ocupar una columna propia.
  const conEstatus = datos?.columnas.some((c) => c.nombre === "estatus") ?? false;
  const banderas = conEstatus ? (datos?.columnas.filter((c) => c.tipo === "booleano") ?? []) : [];
  const columnas = datos?.columnas.filter((c) => !banderas.includes(c)) ?? [];

  // Decimales por columna numérica, calculados sobre la página visible.
  const decimales: Record<string, 0 | 1> = {};
  for (const c of columnas) {
    if (c.tipo === "numero") decimales[c.nombre] = decimalesColumna(datos!.filas.map((f) => f[c.nombre]));
  }
  const resalte = (columna: string, valor: unknown) => {
    const regla = RESALTE[columna];
    return regla && valor !== null && valor !== undefined && valor !== "" ? regla(Number(valor)) : null;
  };
  const ocultas = datos ? (datos.etiquetas_ocultas ?? datos.campos_ocultos) : [];

  return (
    <div className="flex flex-col gap-4">
      <EncabezadoPagina
        titulo={pantalla.titulo}
        subtitulo={datos ? `${entero(datos.total)} registros${hayFiltros ? " con los filtros aplicados" : ""}` : undefined}
      />

      {pantalla.filtros.length > 0 && (
        <form onSubmit={aplicar} className="flex flex-wrap items-end gap-3" aria-label="Filtros">
          {pantalla.filtros.map((f) => (
            <CampoFiltro
              key={f.nombre}
              f={f}
              valor={borrador[f.nombre] ?? ""}
              cambiar={(v) => setBorrador((b) => ({ ...b, [f.nombre]: v }))}
            />
          ))}
          <div className="flex items-end gap-1">
            <button type="submit" className={BOTON.primario}>
              Aplicar
            </button>
            {hayFiltros && (
              <button type="button" onClick={() => setParams(new URLSearchParams())} className={BOTON.fantasma}>
                Limpiar
              </button>
            )}
          </div>
        </form>
      )}

      {datos && (datos.alcance_aplicado || datos.campos_ocultos.length > 0) && (
        <p className="flex items-center gap-1.5 text-xs text-slate-500">
          <Info className="h-3.5 w-3.5" aria-hidden />
          {datos.alcance_aplicado && <span>Mostrando {datos.alcance_aplicado}.</span>}
          {ocultas.length > 0 && <span>Columnas no disponibles para tu rol: {ocultas.join(", ")}.</span>}
        </p>
      )}
      {error && <Aviso tono="error">{error}</Aviso>}
      {cargando && !datos && <Cargando />}

      {datos && (
        <section
          className={`overflow-hidden rounded-lg border border-slate-200 bg-white transition-opacity ${cargando ? "opacity-60" : ""}`}
          aria-live="polite"
        >
          <div className="max-h-[calc(100dvh-17rem)] overflow-auto">
            <table className="min-w-full text-[13px]">
              <thead className="sticky top-0 z-10 bg-slate-50 text-left text-xs text-slate-500 shadow-[inset_0_-1px_0_#e2e8f0]">
                <tr>
                  {columnas.map((c) => (
                    <th
                      key={c.nombre}
                      scope="col"
                      className={`whitespace-nowrap px-3 py-2.5 font-medium ${esNumerica(c.tipo) ? "text-right" : ""}`}
                    >
                      {c.etiqueta}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {datos.filas.length === 0 && (
                  <tr>
                    <td colSpan={columnas.length} className="px-3 py-12 text-center text-sm text-slate-500">
                      No hay registros que coincidan con los filtros.
                    </td>
                  </tr>
                )}
                {datos.filas.map((f, i) => (
                  <tr key={i} className="hover:bg-slate-50">
                    {columnas.map((c) => (
                      <td
                        key={c.nombre}
                        title={c.tipo === "texto" && typeof f[c.nombre] === "string" ? (f[c.nombre] as string) : undefined}
                        className={`whitespace-nowrap px-3 py-2 ${
                          esNumerica(c.tipo)
                            ? `text-right tabular-nums ${resalte(c.nombre, f[c.nombre]) ?? "text-slate-800"}`
                            : c.tipo === "texto" && c.nombre !== "estatus"
                              ? "max-w-[16rem] truncate text-slate-800"
                              : "text-slate-800"
                        }`}
                      >
                        {c.nombre === "estatus" && typeof f[c.nombre] === "string" ? (
                          <span className="flex items-center gap-1">
                            <Insignia tono={TONO_ESTATUS[f[c.nombre] as string] ?? "neutro"}>
                              {textoEstatus(f[c.nombre] as string)}
                            </Insignia>
                            {banderas
                              .filter((b) => f[b.nombre])
                              .map((b) => (
                                <Insignia key={b.nombre} tono="error">
                                  {b.etiqueta}
                                </Insignia>
                              ))}
                          </span>
                        ) : CLAVES_LEGIBLES.has(c.nombre) && typeof f[c.nombre] === "string" ? (
                          textoEstatus(f[c.nombre] as string)
                        ) : c.tipo === "booleano" ? (
                          f[c.nombre] ? (
                            <Insignia tono="error">{c.etiqueta}</Insignia>
                          ) : null
                        ) : (
                          formatoCelda(f[c.nombre], c.tipo, decimales[c.nombre])
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {datos.total > 0 && (
            <nav
              className="flex items-center justify-between gap-2 border-t border-slate-200 px-3 py-2 text-sm text-slate-600"
              aria-label="Paginación"
            >
              <span className="tabular-nums">
                {entero(desde)}–{entero(hasta)} de {entero(datos.total)}
              </span>
              <span className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={pagina <= 1}
                  onClick={() => irAPagina(pagina - 1)}
                  className={`${BOTON.icono} disabled:opacity-30`}
                  aria-label="Página anterior"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="px-1 tabular-nums">
                  {pagina} / {paginas}
                </span>
                <button
                  type="button"
                  disabled={pagina >= paginas}
                  onClick={() => irAPagina(pagina + 1)}
                  className={`${BOTON.icono} disabled:opacity-30`}
                  aria-label="Página siguiente"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </span>
            </nav>
          )}
        </section>
      )}
    </div>
  );
}
