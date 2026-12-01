/**
 * Transacciones del usuario (`GET /transacciones`): las pendientes se pueden
 * aprobar o rechazar aquí también, con la misma tarjeta del chat. Solo se ven
 * las propias (RLS en la base y filtro en la API).
 */

import { useEffect, useState } from "react";

import { api } from "../api/cliente";
import type { Transaccion } from "../api/tipos";
import { TarjetaTransaccion } from "../chat/TarjetaTransaccion";
import { Aviso, Cargando, DatosSinteticos } from "../ui/comunes";

const FILTROS = [
  { valor: "", etiqueta: "Todas" },
  { valor: "pendiente", etiqueta: "Pendientes" },
  { valor: "aprobada", etiqueta: "Aprobadas" },
  { valor: "rechazada", etiqueta: "Rechazadas" },
  { valor: "expirada", etiqueta: "Expiradas" },
];

export function Transacciones() {
  const [estatus, setEstatus] = useState("pendiente");
  const [recargas, setRecargas] = useState(0);
  const consulta = `${estatus}#${recargas}`;
  const [resultado, setResultado] = useState<{
    consulta: string;
    lista: Transaccion[] | null;
    error: string | null;
  } | null>(null);

  useEffect(() => {
    let vigente = true;
    api
      .transacciones(estatus || undefined)
      .then((lista) => vigente && setResultado({ consulta, lista, error: null }))
      .catch((e) => vigente && setResultado({ consulta, lista: null, error: e.message }));
    return () => {
      vigente = false;
    };
  }, [estatus, consulta]);

  const vigente = resultado?.consulta === consulta;
  const lista = vigente ? resultado.lista : null;
  const error = vigente ? resultado.error : null;

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold text-slate-900">Mis transacciones</h1>
        <DatosSinteticos />
      </header>
      <div className="flex flex-wrap gap-1" role="tablist" aria-label="Estatus">
        {FILTROS.map((f) => (
          <button
            key={f.valor}
            type="button"
            role="tab"
            aria-selected={estatus === f.valor}
            onClick={() => setEstatus(f.valor)}
            className={`rounded-full px-3 py-1 text-sm ${
              estatus === f.valor ? "bg-slate-800 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200"
            }`}
          >
            {f.etiqueta}
          </button>
        ))}
        <button type="button" onClick={() => setRecargas((n) => n + 1)} className="ml-auto px-2 text-sm text-sky-700 hover:underline">
          Actualizar
        </button>
      </div>
      {error && <Aviso tono="error">{error}</Aviso>}
      {!lista && !error && <Cargando />}
      {lista?.length === 0 && (
        <Aviso>No hay transacciones con ese estatus. Pídele una al copiloto (p. ej. un pedido o un pago).</Aviso>
      )}
      <ul className="grid gap-3 xl:grid-cols-2">
        {lista?.map((t) => (
          <li key={t.id}>
            <TarjetaTransaccion datos={{ ...t, tipo: t.tipo }} />
            <p className="mt-1 text-xs text-slate-500">
              Creada {new Date(t.creada_en).toLocaleString("es-MX")}
              {t.estatus === "pendiente" && <> · expira {new Date(t.expira_en).toLocaleTimeString("es-MX")}</>}
              {t.motivo && <> · motivo: {t.motivo}</>}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
