/**
 * Inicio por rol. Los indicadores los decide el servidor (`GET /erp/inicio`):
 * un vendedor ve su cartera, el COO ve operación, etc. Debajo va "Tu tablero":
 * las gráficas que el usuario le pidió a Vera ("agrega a mi inicio las
 * ventas por CEDIS") o fijó desde una respuesta. Cuando el copiloto agrega o
 * quita una, el inicio se recarga solo (evento EVENTO_TABLERO).
 *
 * Si el rol aprueba transacciones, al final aparecen las pendientes.
 */

import { ArrowDownRight, ArrowRight, ArrowUpRight, LayoutGrid, Minus, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { api, EVENTO_TABLERO, EVENTO_PREGUNTAR } from "../api/cliente";
import type { Inicio as DatosInicio, Tarjeta, Tendencia, Transaccion, WidgetInicio } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { Aviso, Insignia } from "../ui/comunes";
import { formatoFecha, formatoMetrica, formatoPorcentaje, mesCorto, periodoCorto, variacion } from "../ui/formato";

// ECharts se carga aparte, igual que en el chat, para no pesar en la primera carga.
const Grafica = lazy(() => import("../chat/Grafica"));

// Métricas en las que subir es malo (para el color de la variación).
const MENOS_ES_MEJOR = new Set([
  "cartera_vencida",
  "dias_cartera",
  "pedidos_atrasados",
  "horas_paro",
  "gasto_compras",
]);

/** Cuenta de 0 al valor al aparecer (desaceleración cúbica). */
function useContador(valor: number | null, ms = 900): number | null {
  const [actual, setActual] = useState<number | null>(valor === null ? null : 0);
  useEffect(() => {
    if (valor === null) return;
    const duracion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? 0 : ms;
    let cuadro = 0;
    const inicio = performance.now();
    const paso = (t: number) => {
      const x = duracion ? Math.min((t - inicio) / duracion, 1) : 1;
      setActual(valor * (1 - Math.pow(1 - x, 3)));
      if (x < 1) cuadro = requestAnimationFrame(paso);
    };
    cuadro = requestAnimationFrame(paso);
    return () => cancelAnimationFrame(cuadro);
  }, [valor, ms]);
  return actual;
}

/** Minigráfica de los últimos meses: se traza al aparecer. */
function Minigrafica({ serie, color }: { serie: (number | null)[]; color: string }) {
  const valores = serie.filter((v): v is number => v !== null);
  if (valores.length < 2) return null;
  const min = Math.min(...valores);
  const max = Math.max(...valores);
  const rango = max - min || 1;
  // Coordenadas en un lienzo de 300×40 (proporción parecida a la tarjeta, así el
  // trazo casi no se deforma al estirarse).
  const puntos = serie
    .map((v, i) => (v === null ? null : [(i / (serie.length - 1)) * 300, 36 - ((v - min) / rango) * 30]))
    .filter((p): p is number[] => p !== null);
  const linea = puntos.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const area = `${linea} L300,40 L0,40 Z`;
  const id = `g${color.slice(1)}`;
  return (
    <svg viewBox="0 0 300 40" preserveAspectRatio="none" className="h-10 w-full" aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.22" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${id})`} className="animate-aparecer [animation-delay:400ms]" />
      <path
        d={linea}
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
        pathLength={1}
        className="trazo"
      />
    </svg>
  );
}

function TarjetaMetrica({ t }: { t: Tarjeta }) {
  const v = variacion(t.valor, t.anterior);
  const bueno = v === null ? null : MENOS_ES_MEJOR.has(t.metrica) ? v < 0 : v > 0;
  const Flecha = v === null || v === 0 ? Minus : v > 0 ? ArrowUpRight : ArrowDownRight;
  const contado = useContador(t.valor);
  return (
    <article className="tarjeta flex flex-col overflow-hidden">
      <div className="flex flex-col px-4 pt-4">
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-sm font-medium text-slate-600">{t.titulo}</h3>
          <span className="text-xs text-slate-400">{periodoCorto(t.periodo)}</span>
        </div>
        <p className="mt-1.5 font-display text-[1.75rem] font-semibold leading-tight tracking-tight text-slate-900 tabular-nums">
          {formatoMetrica(contado, t.unidad, true)}
        </p>
        <div className="mt-1.5 flex min-h-5 items-center gap-2 text-xs">
          {v !== null && (
            <>
              <span
                className={`inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-medium tabular-nums ${
                  bueno ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"
                }`}
              >
                <Flecha className="h-3 w-3" aria-hidden />
                {formatoPorcentaje(Math.abs(v))}
              </span>
              <span className="truncate text-slate-500">
                vs. {periodoCorto(t.periodo_anterior)} ({formatoMetrica(t.anterior, t.unidad, true)})
              </span>
            </>
          )}
          {t.alcance_aplicado && v === null && <span className="text-slate-500">{t.alcance_aplicado}</span>}
        </div>
      </div>
      <div className="mt-auto px-1 pt-2">
        {t.serie && t.serie.length > 1 ? (
          <Minigrafica serie={t.serie} color={bueno === false ? "#dc2626" : "#f26b1d"} />
        ) : (
          <div className="h-3" />
        )}
      </div>
    </article>
  );
}

/** Área de los últimos 12 meses de la métrica principal del rol. */
function TendenciaMensual({ t }: { t: Tendencia }) {
  const opcion = {
    visual: "area",
    xAxis: { type: "category", data: t.puntos.map((p) => mesCorto(p.mes)) },
    yAxis: [{ type: "value", name: t.unidad ?? "" }],
    series: [{ type: "line", name: t.titulo, data: t.puntos.map((p) => p.valor) }],
  };
  return (
    <section className="tarjeta">
      <header className="flex items-baseline justify-between gap-2 px-5 pb-1 pt-4">
        <h2 className="text-base font-semibold text-slate-900">{t.titulo} por mes</h2>
        <span className="text-xs text-slate-500">
          Últimos 12 meses{t.alcance_aplicado ? ` · ${t.alcance_aplicado}` : ""}
        </span>
      </header>
      <div className="px-3 pb-2">
        <Suspense fallback={<div className="h-72" />}>
          <Grafica opcion={opcion} alto="h-72" />
        </Suspense>
      </div>
    </section>
  );
}

function MiniTabla({ w }: { w: WidgetInicio }) {
  const t = w.tabla!;
  return (
    <div className="overflow-x-auto px-1">
      <table className="min-w-full text-xs">
        <thead>
          <tr className="border-b border-slate-200 text-left text-slate-500">
            {t.columnas.map((c) => (
              <th key={c.nombre} className={`px-2 py-1.5 font-medium ${c.tipo === "metrica" ? "text-right" : ""}`}>
                {c.etiqueta}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {t.filas.slice(0, 8).map((f, i) => (
            <tr key={i} className="border-b border-slate-100 last:border-0">
              {t.columnas.map((c) => (
                <td key={c.nombre} className={`px-2 py-1.5 text-slate-800 ${c.tipo === "metrica" ? "text-right tabular-nums" : ""}`}>
                  {c.tipo === "metrica" ? formatoMetrica(f[c.nombre], c.unidad) : String(f[c.nombre] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TarjetaWidget({ w, alQuitar }: { w: WidgetInicio; alQuitar: (id: string) => void }) {
  return (
    <section className="tarjeta group flex flex-col animate-subir">
      <header className="flex items-start justify-between gap-2 px-5 pb-1 pt-4">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold text-slate-900">{w.titulo}</h3>
          {w.tabla && (
            <p className="truncate text-xs text-slate-500">
              {periodoCorto(w.tabla.periodo)}
              {w.tabla.alcance_aplicado ? ` · ${w.tabla.alcance_aplicado}` : ""}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => alQuitar(w.id)}
          aria-label={`Quitar ${w.titulo} del inicio`}
          title="Quitar del inicio"
          className="rounded-md p-1 text-slate-300 opacity-100 transition hover:bg-slate-100 hover:text-slate-700 sm:opacity-0 sm:group-hover:opacity-100"
        >
          <X className="h-4 w-4" />
        </button>
      </header>
      <div className="flex-1 px-3 pb-3">
        {w.error ? (
          <p className="px-2 py-6 text-center text-sm text-slate-500">{w.error}</p>
        ) : w.opcion ? (
          <Suspense fallback={<div className="h-64" />}>
            <Grafica opcion={w.opcion} />
          </Suspense>
        ) : w.tabla ? (
          <MiniTabla w={w} />
        ) : null}
      </div>
    </section>
  );
}

const IDEAS: Record<string, string> = {
  ventas: "Agrega a mi inicio las ventas por CEDIS de este año",
  finanzas: "Agrega a mi inicio la cartera vencida por antigüedad",
  operaciones: "Agrega a mi inicio los días de cobertura por CEDIS",
  produccion: "Agrega a mi inicio el cumplimiento del plan por línea",
  compras: "Agrega a mi inicio el gasto por categoría este año",
  direccion_general: "Agrega a mi inicio las ventas por línea de producto este año",
};

function TuTablero({ widgets, area, alQuitar }: { widgets: WidgetInicio[]; area: string; alQuitar: (id: string) => void }) {
  const idea = IDEAS[area] ?? IDEAS.ventas;
  return (
    <section className="flex flex-col gap-3" aria-label="Tu tablero">
      <div className="flex items-end justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Tu tablero</h2>
          <p className="text-sm text-slate-500">Las gráficas que agregues desde el chat. Se recalculan cada vez que entras.</p>
        </div>
      </div>
      {widgets.length === 0 ? (
        <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed border-slate-300 bg-white/60 px-5 py-6 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-marca-50 text-marca-600">
              <LayoutGrid className="h-5 w-5" aria-hidden />
            </span>
            <p className="text-sm text-slate-600">
              Aún no agregas gráficas. Pídele a Vera, por ejemplo:
              <span className="mt-0.5 block font-medium text-slate-900">«{idea}»</span>
            </p>
          </div>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent(EVENTO_PREGUNTAR, { detail: idea }))}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-grafito-900 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-grafito-800"
          >
            Pedírsela <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        </div>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {widgets.map((w) => (
            <TarjetaWidget key={w.id} w={w} alQuitar={alQuitar} />
          ))}
        </div>
      )}
    </section>
  );
}

function Esqueleto() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-hidden>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="tarjeta h-[9.5rem] animate-pulse" />
      ))}
    </div>
  );
}

const TIPOS: Record<string, string> = {
  crear_pedido: "Pedido",
  registrar_pago: "Pago",
  transferir_inventario: "Transferencia",
};

function Pendientes() {
  const [lista, setLista] = useState<Transaccion[] | null>(null);
  useEffect(() => {
    api
      .transacciones("pendiente")
      .then(setLista)
      .catch(() => setLista([]));
  }, []);
  if (!lista) return null;
  return (
    <section className="tarjeta">
      <header className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
        <h2 className="text-base font-semibold text-slate-900">Pendientes de aprobación</h2>
        <Link to="/transacciones" className="inline-flex items-center gap-1 text-sm text-marca-700 hover:underline">
          Ver todas <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </header>
      {lista.length === 0 ? (
        <p className="px-5 py-6 text-center text-sm text-slate-500">No hay transacciones pendientes.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {lista.slice(0, 5).map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <Insignia>{TIPOS[t.tipo] ?? t.tipo}</Insignia>
                <span className="truncate text-slate-800">{t.resumen}</span>
              </span>
              <span className="shrink-0 text-xs text-slate-500">
                Vence {new Date(t.expira_en).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function saludo(): string {
  const h = new Date().getHours();
  return h < 12 ? "Buenos días" : h < 19 ? "Buenas tardes" : "Buenas noches";
}

export function Inicio() {
  const { usuario } = useSesion();
  const [datos, setDatos] = useState<DatosInicio | null>(null);
  const [error, setError] = useState<string | null>(null);
  const vivo = useRef(true);

  const cargar = useCallback(() => {
    api
      .inicio()
      .then((d) => vivo.current && setDatos(d))
      .catch((e) => vivo.current && setError(e.message));
  }, []);

  useEffect(() => {
    vivo.current = true;
    cargar();
    window.addEventListener(EVENTO_TABLERO, cargar);
    return () => {
      vivo.current = false;
      window.removeEventListener(EVENTO_TABLERO, cargar);
    };
  }, [cargar]);

  async function quitar(id: string) {
    setDatos((d) => d && { ...d, widgets: d.widgets?.filter((w) => w.id !== id) });
    try {
      await api.quitarDeInicio(id);
    } catch {
      cargar();
    }
  }

  if (!usuario) return null;
  const transacciona = Object.values(usuario.accesos).some((a) => a.transaccion);

  return (
    <div className="flex flex-col gap-7">
      <header className="flex flex-wrap items-end justify-between gap-3 animate-subir">
        <div className="min-w-0">
          <p className="text-sm font-medium text-marca-700">{usuario.rol_nombre}</p>
          <h1 className="mt-0.5 text-[1.75rem] font-semibold leading-tight tracking-tight text-slate-900">
            {saludo()}, {usuario.nombre.split(" ")[0]}
          </h1>
          {datos && <p className="mt-0.5 text-sm text-slate-500">Datos al {formatoFecha(datos.fecha_corte)}</p>}
        </div>
      </header>

      {error && <Aviso tono="error">{error}</Aviso>}
      {!datos && !error && <Esqueleto />}
      {datos && datos.tarjetas.length === 0 && <Aviso>Tu rol no tiene indicadores en el inicio.</Aviso>}
      {datos && datos.tarjetas.length > 0 && (
        <section className="escalonado grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Indicadores">
          {datos.tarjetas.map((t) => (
            <TarjetaMetrica key={t.metrica} t={t} />
          ))}
        </section>
      )}

      {datos?.tendencia && (
        <div className="animate-subir [animation-delay:200ms]">
          <TendenciaMensual t={datos.tendencia} />
        </div>
      )}

      {datos && <TuTablero widgets={datos.widgets ?? []} area={usuario.area} alQuitar={quitar} />}

      {transacciona && <Pendientes />}
    </div>
  );
}
