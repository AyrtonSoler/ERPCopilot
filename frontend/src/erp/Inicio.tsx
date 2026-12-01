/**
 * Dashboard de inicio. Las tarjetas las decide el servidor según el rol
 * (`GET /erp/inicio`): un vendedor ve su cartera, el COO ve operación, etc.
 */

import { useEffect, useState } from "react";
import { Link } from "react-router";

import { api } from "../api/cliente";
import type { Inicio as DatosInicio, Tarjeta } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { AREAS, Aviso, Cargando, DatosSinteticos, nombreNivel } from "../ui/comunes";
import { formatoFecha, formatoMetrica, formatoPorcentaje, variacion } from "../ui/formato";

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
  return (
    <article className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-medium text-slate-600">{t.titulo}</h3>
      <p className="text-2xl font-semibold tabular-nums text-slate-900">
        {formatoMetrica(t.valor, t.unidad, true)}
      </p>
      <p className="text-xs text-slate-500">{t.periodo}</p>
      {v !== null && (
        <p className={`text-xs font-medium ${bueno ? "text-emerald-700" : "text-red-700"}`}>
          {v > 0 ? "▲" : v < 0 ? "▼" : "■"} {formatoPorcentaje(Math.abs(v))} vs {t.periodo_anterior}
          <span className="font-normal text-slate-500">
            {" "}
            ({formatoMetrica(t.anterior, t.unidad, true)})
          </span>
        </p>
      )}
      {t.alcance_aplicado && (
        <p className="text-xs text-sky-700">Alcance: {t.alcance_aplicado}</p>
      )}
    </article>
  );
}

export function Inicio() {
  const { usuario, menu } = useSesion();
  const [datos, setDatos] = useState<DatosInicio | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .inicio()
      .then(setDatos)
      .catch((e) => setError(e.message));
  }, []);

  if (!usuario) return null;
  const pantallas = menu.filter((p) => p.clave !== "inicio");

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Hola, {usuario.nombre.split(" ")[0]}</h1>
          <p className="text-sm text-slate-600">
            {usuario.rol_nombre}
            {datos && <> · Corte al {formatoFecha(datos.fecha_corte)}</>}
          </p>
        </div>
        <DatosSinteticos />
      </header>

      {error && <Aviso tono="error">{error}</Aviso>}
      {!datos && !error && <Cargando />}
      {datos && datos.tarjetas.length === 0 && (
        <Aviso>Tu rol no tiene indicadores en el inicio. Pregunta al copiloto.</Aviso>
      )}
      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label="Indicadores">
        {datos?.tarjetas.map((t) => <TarjetaMetrica key={t.metrica} t={t} />)}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Pantallas</h2>
          {pantallas.length === 0 && (
            <p className="text-sm text-slate-600">
              Tu rol consulta solo información agregada: usa el copiloto para preguntar.
            </p>
          )}
          <ul className="grid gap-2 sm:grid-cols-2">
            {pantallas.map((p) => (
              <li key={p.clave}>
                <Link
                  to={p.ruta}
                  className="block rounded-md border border-slate-200 bg-white px-3 py-2 text-sm hover:border-sky-400"
                >
                  <span className="block text-xs text-slate-500">{AREAS[p.area] ?? p.area}</span>
                  {p.titulo}
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Tus accesos</h2>
          <ul className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white text-sm">
            {Object.entries(usuario.accesos).map(([area, a]) => (
              <li key={area} className="flex items-center justify-between gap-2 px-3 py-2">
                <span>{AREAS[area] ?? area}</span>
                <span className="text-slate-600">
                  {nombreNivel(a.nivel)}
                  {a.transaccion && <span className="ml-2 text-emerald-700">· transacciones</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
