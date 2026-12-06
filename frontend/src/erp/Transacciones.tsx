/**
 * Transacciones del usuario (`GET /transacciones`): las pendientes se pueden
 * aprobar o rechazar aquí también, con la misma tarjeta del chat. Solo se ven
 * las propias (RLS en la base y filtro en la API).
 */

import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../api/cliente";
import type { Transaccion } from "../api/tipos";
import { TarjetaTransaccion } from "../chat/TarjetaTransaccion";
import { Aviso, BOTON, Cargando, EncabezadoPagina } from "../ui/comunes";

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

  const fecha = (iso: string) =>
    new Date(iso).toLocaleString("es-MX", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  return (
    <div className="flex flex-col gap-4">
      <EncabezadoPagina
        titulo="Transacciones"
        subtitulo="Pedidos, pagos y transferencias propuestos desde el copiloto"
        acciones={
          <button type="button" onClick={() => setRecargas((n) => n + 1)} className={BOTON.secundario}>
            <RefreshCw className="h-4 w-4" aria-hidden />
            Actualizar
          </button>
        }
      />
      <div className="inline-flex w-fit rounded-md border border-slate-200 bg-white p-0.5" role="tablist" aria-label="Estatus">
        {FILTROS.map((f) => (
          <button
            key={f.valor}
            type="button"
            role="tab"
            aria-selected={estatus === f.valor}
            onClick={() => setEstatus(f.valor)}
            className={`rounded px-3 py-1 text-sm transition-colors ${
              estatus === f.valor ? "bg-slate-900 font-medium text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {f.etiqueta}
          </button>
        ))}
      </div>
      {error && <Aviso tono="error">{error}</Aviso>}
      {!lista && !error && <Cargando />}
      {lista?.length === 0 && (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white px-4 py-12 text-center">
          <p className="text-sm font-medium text-slate-900">Sin transacciones</p>
          <p className="mt-1 text-sm text-slate-500">
            {estatus === "pendiente" ? "No tienes transacciones pendientes de aprobación." : "No hay transacciones con este estatus."}
          </p>
        </div>
      )}
      <ul className="grid gap-4 xl:grid-cols-2">
        {lista?.map((t) => (
          <li key={t.id} className="flex flex-col gap-1">
            <TarjetaTransaccion datos={{ ...t, tipo: t.tipo }} />
            <p className="px-1 text-xs text-slate-500">
              Creada {fecha(t.creada_en)}
              {t.estatus === "pendiente" && <> · vence {fecha(t.expira_en)}</>}
              {t.motivo && <> · {t.motivo}</>}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
