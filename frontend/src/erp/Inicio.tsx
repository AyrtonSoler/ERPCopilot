/**
 * Inicio por rol. Los indicadores los decide el servidor (`GET /erp/inicio`):
 * un vendedor ve su cartera, el COO ve operación, etc. Si el rol aprueba
 * transacciones, debajo aparecen las que esperan su aprobación.
 */

import { ArrowDownRight, ArrowRight, ArrowUpRight, Minus } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Link } from "react-router";

import { api } from "../api/cliente";
import type { Inicio as DatosInicio, Tarjeta, Tendencia, Transaccion } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { Aviso, EncabezadoPagina, Insignia } from "../ui/comunes";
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

function TarjetaMetrica({ t }: { t: Tarjeta }) {
  const v = variacion(t.valor, t.anterior);
  const bueno = v === null ? null : MENOS_ES_MEJOR.has(t.metrica) ? v < 0 : v > 0;
  const Flecha = v === null || v === 0 ? Minus : v > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <article className="flex flex-col rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-sm text-slate-600">{t.titulo}</h3>
        <span className="text-xs text-slate-400">{periodoCorto(t.periodo)}</span>
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight text-slate-900">
        {formatoMetrica(t.valor, t.unidad, true)}
      </p>
      <div className="mt-2 flex min-h-5 items-center gap-2 text-xs">
        {v !== null && (
          <>
            <span
              className={`inline-flex items-center gap-0.5 rounded px-1 py-0.5 font-medium tabular-nums ${
                bueno ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"
              }`}
            >
              <Flecha className="h-3 w-3" aria-hidden />
              {formatoPorcentaje(Math.abs(v))}
            </span>
            <span className="text-slate-500">
              vs. {periodoCorto(t.periodo_anterior)} ({formatoMetrica(t.anterior, t.unidad, true)})
            </span>
          </>
        )}
        {t.alcance_aplicado && v === null && <span className="text-slate-500">{t.alcance_aplicado}</span>}
      </div>
    </article>
  );
}

/** Barras de los últimos 12 meses de la métrica principal del rol. */
function TendenciaMensual({ t }: { t: Tendencia }) {
  const opcion = {
    xAxis: { type: "category", data: t.puntos.map((p) => mesCorto(p.mes)) },
    yAxis: { type: "value", name: t.unidad ?? "" },
    grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
    legend: { show: false },
    series: [{ type: "bar", name: t.titulo, data: t.puntos.map((p) => p.valor) }],
  };
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <header className="flex items-baseline justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-900">{t.titulo} por mes</h2>
        <span className="text-xs text-slate-500">
          Últimos 12 meses{t.alcance_aplicado ? ` · ${t.alcance_aplicado}` : ""}
        </span>
      </header>
      <div className="px-2 pb-1">
        <Suspense fallback={<div className="h-64" />}>
          <Grafica opcion={opcion} />
        </Suspense>
      </div>
    </section>
  );
}

function Esqueleto() {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-hidden>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="h-[7.5rem] animate-pulse rounded-lg border border-slate-200 bg-white" />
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
    <section className="rounded-lg border border-slate-200 bg-white">
      <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-900">Pendientes de aprobación</h2>
        <Link to="/transacciones" className="inline-flex items-center gap-1 text-sm text-blue-700 hover:underline">
          Ver todas <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </header>
      {lista.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-slate-500">No hay transacciones pendientes.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {lista.slice(0, 5).map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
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

export function Inicio() {
  const { usuario } = useSesion();
  const [datos, setDatos] = useState<DatosInicio | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .inicio()
      .then(setDatos)
      .catch((e) => setError(e.message));
  }, []);

  if (!usuario) return null;
  const transacciona = Object.values(usuario.accesos).some((a) => a.transaccion);

  return (
    <div className="flex flex-col gap-6">
      <EncabezadoPagina
        titulo="Inicio"
        subtitulo={
          <>
            {usuario.rol_nombre}
            {datos && <> · Datos al {formatoFecha(datos.fecha_corte)}</>}
          </>
        }
      />

      {error && <Aviso tono="error">{error}</Aviso>}
      {!datos && !error && <Esqueleto />}
      {datos && datos.tarjetas.length === 0 && <Aviso>Tu rol no tiene indicadores en el inicio.</Aviso>}
      {datos && datos.tarjetas.length > 0 && (
        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label="Indicadores">
          {datos.tarjetas.map((t) => (
            <TarjetaMetrica key={t.metrica} t={t} />
          ))}
        </section>
      )}

      {datos?.tendencia && <TendenciaMensual t={datos.tendencia} />}

      {transacciona && <Pendientes />}
    </div>
  );
}
