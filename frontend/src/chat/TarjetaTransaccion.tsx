/**
 * Tarjeta de una transacción propuesta por el copiloto. Muestra exactamente lo
 * que se va a escribir y qué validaciones pasaron; nada se ejecuta hasta el
 * clic en "Aprobar" (regla 6). El servidor vuelve a validar al aprobar y puede
 * rechazarla aunque aquí se viera ejecutable (409 / 403).
 */

import { CheckCircle2, XCircle } from "lucide-react";
import { useState } from "react";

import { ErrorApi, api } from "../api/cliente";
import type { EstatusTransaccion, Transaccion, Validacion } from "../api/tipos";
import { Aviso, BOTON, CAMPO, Insignia } from "../ui/comunes";
import { formatoCelda } from "../ui/formato";

export interface DatosTarjeta {
  id: string;
  tipo: string;
  resumen: string;
  detalle: Record<string, unknown>;
  validaciones: Validacion[];
  ejecutable: boolean;
  mensaje: string;
  estatus?: EstatusTransaccion;
  resultado?: Record<string, unknown> | null;
  expira_en?: string;
}

const TITULOS: Record<string, string> = {
  crear_pedido: "Crear pedido",
  registrar_pago: "Registrar pago",
  transferir_inventario: "Transferir inventario",
};

const ESTATUS: Record<EstatusTransaccion, { texto: string; tono: "info" | "exito" | "neutro" | "alerta" | "error" }> = {
  pendiente: { texto: "Pendiente de aprobación", tono: "info" },
  aprobada: { texto: "Aprobada", tono: "exito" },
  rechazada: { texto: "Rechazada", tono: "neutro" },
  expirada: { texto: "Expirada", tono: "alerta" },
  fallida: { texto: "No se ejecutó", tono: "error" },
};

const MONEDA = new Set(["subtotal", "iva", "total", "monto", "saldo_despues", "precio_t", "importe"]);

/** Valor del detalle: montos como moneda, toneladas con unidad, lo demás tal cual. */
function valorDetalle(k: string, v: unknown): string {
  if (typeof v === "number") {
    if (MONEDA.has(k)) return formatoCelda(v, "moneda");
    if (k === "toneladas") return `${formatoCelda(v, "numero")} t`;
  }
  return formatoCelda(v, typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v) ? "fecha" : "texto");
}

/** Etiquetas de los campos del detalle; el resto se arma de la clave ("fecha_entrega" → "Fecha entrega"). */
const ETIQUETAS: Record<string, string> = {
  cedis: "CEDIS",
  cedis_origen: "CEDIS origen",
  cedis_destino: "CEDIS destino",
  iva: "IVA",
  sku: "SKU",
  rfc: "RFC",
  precio_t: "Precio/t",
  fecha_entrega: "Entrega",
};
const etiqueta = (k: string) => ETIQUETAS[k] ?? k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Detalle({ detalle }: { detalle: Record<string, unknown> }) {
  const simples = Object.entries(detalle).filter(([, v]) => !Array.isArray(v));
  const listas = Object.entries(detalle).filter(([, v]) => Array.isArray(v)) as [
    string,
    Record<string, unknown>[],
  ][];
  return (
    <div className="flex flex-col gap-2">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
        {simples.map(([k, v]) => (
          <div key={k} className="min-w-0">
            <dt className="text-xs text-slate-500">{etiqueta(k)}</dt>
            <dd className="truncate text-slate-900 tabular-nums">{valorDetalle(k, v)}</dd>
          </div>
        ))}
      </dl>
      {listas.map(([k, filas]) => {
        const cols = Object.keys(filas[0] ?? {});
        return (
          <div key={k} className="overflow-x-auto">
            <table className="min-w-full text-xs">
              <caption className="pb-1 text-left text-xs text-slate-500">{etiqueta(k)}</caption>
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  {cols.map((c) => (
                    <th key={c} className="px-1.5 py-1 font-medium">
                      {etiqueta(c)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filas.map((f, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    {cols.map((c) => (
                      <td key={c} className="px-1.5 py-1 tabular-nums">
                        {valorDetalle(c, f[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

/** Mensaje y estado a partir de un error de aprobar/rechazar. */
export function interpretarError(e: unknown): { mensaje: string; estatus?: EstatusTransaccion } {
  if (e instanceof ErrorApi) {
    const d = e.detalle as { codigo?: string; transaccion?: Transaccion } | null;
    if (e.estado === 409 && d?.transaccion) return { mensaje: e.message, estatus: d.transaccion.estatus };
    if (e.estado === 404) return { mensaje: "La transacción no existe o no es tuya." };
    if (e.estado === 403) return { mensaje: e.message || "Tu rol ya no tiene permiso para esta transacción." };
    return { mensaje: e.message };
  }
  return { mensaje: "No se pudo contactar a la API." };
}

export function TarjetaTransaccion({ datos }: { datos: DatosTarjeta }) {
  const [estatus, setEstatus] = useState<EstatusTransaccion>(datos.estatus ?? "pendiente");
  const [resultado, setResultado] = useState(datos.resultado ?? null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [rechazando, setRechazando] = useState(false);
  const [motivo, setMotivo] = useState("");

  async function resolver(accion: "aprobar" | "rechazar") {
    setEnviando(true);
    setError(null);
    try {
      const t = accion === "aprobar" ? await api.aprobar(datos.id) : await api.rechazar(datos.id, motivo || undefined);
      setEstatus(t.estatus);
      setResultado(t.resultado);
      setMensaje(t.mensaje);
      setRechazando(false);
    } catch (e) {
      const r = interpretarError(e);
      setError(r.mensaje);
      if (r.estatus) setEstatus(r.estatus);
    } finally {
      setEnviando(false);
    }
  }

  const pendiente = estatus === "pendiente";
  const fallidas = datos.validaciones.filter((v) => !v.ok);

  return (
    <article
      className="flex flex-col overflow-hidden rounded-lg border border-slate-200 bg-white"
      aria-label={`Transacción: ${datos.resumen}`}
    >
      <header className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <div className="min-w-0">
          <p className="text-xs text-slate-500">{TITULOS[datos.tipo] ?? datos.tipo}</p>
          <h3 className="text-sm font-semibold text-slate-900">{datos.resumen}</h3>
        </div>
        <Insignia tono={ESTATUS[estatus].tono}>{ESTATUS[estatus].texto}</Insignia>
      </header>

      <div className="flex flex-col gap-3 px-4 py-3">
        <Detalle detalle={datos.detalle} />

        <ul className="flex flex-col gap-1 border-t border-slate-100 pt-3 text-xs" aria-label="Validaciones">
          {datos.validaciones.map((v) => (
            <li key={v.regla} className="flex items-start gap-1.5 text-slate-700">
              {v.ok ? (
                <CheckCircle2 className="mt-px h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden />
              ) : (
                <XCircle className="mt-px h-3.5 w-3.5 shrink-0 text-red-600" aria-hidden />
              )}
              <span>{v.detalle}</span>
              <span className="sr-only">{v.ok ? " (cumple)" : " (no cumple)"}</span>
            </li>
          ))}
        </ul>

        {pendiente && !datos.ejecutable && (
          <Aviso tono="alerta">
            No se puede aprobar: {fallidas.length} validación{fallidas.length === 1 ? "" : "es"} no
            se cumple{fallidas.length === 1 ? "" : "n"}.
          </Aviso>
        )}
        {error && <Aviso tono="error">{error}</Aviso>}
        {mensaje && !error && <Aviso tono={estatus === "aprobada" ? "ok" : "info"}>{mensaje}</Aviso>}
        {resultado && estatus === "aprobada" && (
          <p className="text-xs text-slate-600">
            {Object.entries(resultado)
              .filter(([k]) => !k.endsWith("_id"))
              .map(([k, v]) => `${etiqueta(k)}: ${valorDetalle(k, v)}`)
              .join(" · ")}
          </p>
        )}
      </div>

      {pendiente && datos.ejecutable && !rechazando && (
        <footer className="flex justify-end gap-2 border-t border-slate-100 bg-slate-50 px-4 py-2.5">
          <button type="button" disabled={enviando} onClick={() => setRechazando(true)} className={BOTON.secundario}>
            Rechazar
          </button>
          <button type="button" disabled={enviando} onClick={() => resolver("aprobar")} className={BOTON.primario}>
            {enviando ? "Aprobando…" : "Aprobar"}
          </button>
        </footer>
      )}
      {pendiente && rechazando && (
        <form
          className="flex flex-wrap gap-2 border-t border-slate-100 bg-slate-50 px-4 py-2.5"
          onSubmit={(e) => {
            e.preventDefault();
            resolver("rechazar");
          }}
        >
          <input
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            placeholder="Motivo (opcional)"
            maxLength={500}
            aria-label="Motivo del rechazo"
            className={`${CAMPO} min-w-0 flex-1`}
          />
          <button type="button" onClick={() => setRechazando(false)} className={BOTON.fantasma}>
            Cancelar
          </button>
          <button type="submit" disabled={enviando} className={BOTON.primario}>
            Confirmar rechazo
          </button>
        </form>
      )}
    </article>
  );
}
