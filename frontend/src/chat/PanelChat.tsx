/**
 * Panel lateral del copiloto. Envía cada mensaje a `POST /chat` y va armando
 * el turno con los eventos SSE conforme llegan (ver ./estado.ts):
 * texto provisional → verificación, tablas y gráficas con "ver consulta",
 * enlaces profundos, tarjetas de transacción, citas, avisos de guardrails y
 * botones de aclaración.
 */

import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { Link } from "react-router";

import { ErrorApi } from "../api/cliente";
import { conversar } from "../api/sse";
import type { EventoGuardrail, EventoVerificacion } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { DatosSinteticos } from "../ui/comunes";
import { NOMBRES_HERRAMIENTA, aplicarEvento, cerrarTurno, enCurso, nuevoTurno } from "./estado";
import type { Bloque, Turno } from "./estado";
import { TablaChat } from "./TablaChat";
import { TarjetaTransaccion } from "./TarjetaTransaccion";
import { TextoRespuesta } from "./TextoRespuesta";

/** Preguntas sugeridas por usuario de demo (lo que cada rol suele preguntar). */
const SUGERENCIAS: Record<string, string[]> = {
  ceo: [
    "¿Cómo vamos este mes?",
    "Ventas netas vs presupuesto por mes este año",
    "Toneladas vendidas por línea este trimestre vs el anterior",
  ],
  cfo: [
    "¿Cómo vamos este mes?",
    "Margen por línea de producto este trimestre",
    "Toneladas de varilla por planta, este trimestre vs el anterior",
    "¿Qué dice la política de crédito sobre clientes con saldo vencido?",
  ],
  coo: [
    "¿Cómo vamos este mes?",
    "Días de cobertura por CEDIS",
    "¿Qué productos están bajos de inventario en Mérida?",
  ],
  "gerente.comercial": [
    "Top 10 clientes por ventas este año",
    "Pedidos atrasados por CEDIS",
    "Precio promedio por tonelada por línea este trimestre",
  ],
  vendedor: [
    "¿Qué pedidos de mis clientes están atrasados?",
    "Ventas de mis clientes por mes este año",
    "¿Cuál es el margen de mis clientes?",
  ],
  "jefe.almacen": [
    "Existencias de mi CEDIS por línea",
    "¿Qué productos tienen menos de 15 días de cobertura?",
    "Abre el inventario de Silao con baja cobertura",
  ],
  "analista.finanzas": [
    "Cartera vencida por cliente",
    "Días de cartera por mes este año",
    "¿Qué dice la política de cobranza sobre facturas con más de 90 días?",
  ],
  "jefe.produccion": [
    "Cumplimiento del plan por línea de producción este mes",
    "Horas de paro por línea este trimestre",
    "Toneladas producidas por semana este mes",
  ],
  comprador: [
    "Gasto en compras por categoría este año",
    "Órdenes de compra abiertas por proveedor",
    "¿Qué dice la política de compras sobre cotizaciones?",
  ],
};

const VERIFICACION: Record<string, { texto: string; clase: string } | null> = {
  verificada: { texto: "Cifras verificadas", clase: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  corregida: { texto: "Corregida por el verificador", clase: "bg-sky-50 text-sky-800 ring-sky-200" },
  abstencion: { texto: "Sin respaldo suficiente: el copiloto se abstuvo", clase: "bg-amber-50 text-amber-900 ring-amber-200" },
  sin_contenido: null,
  no_aplica: null,
};

function InsigniaVerificacion({ v }: { v: EventoVerificacion }) {
  const base = VERIFICACION[v.estado];
  if (!base) return null;
  // "Cifras verificadas" solo si hubo cifras; una respuesta de documentos verifica citas.
  const estilo =
    v.estado === "verificada" && !v.cifras_revisadas
      ? { ...base, texto: v.citas_revisadas ? "Citas verificadas" : "Verificada" }
      : base;
  const partes = [
    v.cifras_revisadas ? `${v.cifras_revisadas} cifra${v.cifras_revisadas === 1 ? "" : "s"} revisada${v.cifras_revisadas === 1 ? "" : "s"}` : null,
    v.citas_revisadas ? `${v.citas_revisadas} cita${v.citas_revisadas === 1 ? "" : "s"}` : null,
  ].filter(Boolean);
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${estilo.clase}`}
      title={
        v.cifras_sin_respaldo.length
          ? `Sin respaldo: ${v.cifras_sin_respaldo.join(", ")}`
          : "Cada cifra se comparó con los resultados de las herramientas de este turno."
      }
    >
      {v.estado === "verificada" ? "✓" : "!"} {estilo.texto}
      {partes.length > 0 && <span className="font-normal opacity-80">· {partes.join(", ")}</span>}
    </span>
  );
}

const ACCIONES: Record<EventoGuardrail["accion"], string> = {
  bloqueo: "Solicitud bloqueada",
  redaccion: "Datos ocultados",
  aviso: "Aviso de seguridad",
};

function AvisoGuardrail({ g }: { g: EventoGuardrail }) {
  const tono = g.accion === "bloqueo" ? "border-red-200 bg-red-50 text-red-800" : "border-amber-200 bg-amber-50 text-amber-900";
  return (
    <p className={`rounded-md border px-2 py-1 text-xs ${tono}`} role="status">
      <span className="font-semibold">{ACCIONES[g.accion]}</span> ({g.etapa}): {g.detalle}
    </p>
  );
}

function VistaBloque({ b, enviar, alNavegar }: { b: Bloque; enviar: (t: string) => void; alNavegar?: () => void }) {
  switch (b.tipo) {
    case "tabla":
      return <TablaChat tabla={b.tabla} grafica={b.grafica} />;
    case "enlace":
      return (
        <Link
          to={b.enlace.ruta}
          onClick={alNavegar}
          className="flex items-center justify-between gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900 hover:bg-sky-100"
        >
          <span>
            <span className="block text-xs text-sky-700">Abrir pantalla</span>
            {b.enlace.titulo}
            {Object.keys(b.enlace.filtros).length > 0 && (
              <span className="block text-xs text-sky-700">
                {Object.entries(b.enlace.filtros)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ")}
              </span>
            )}
          </span>
          <span aria-hidden>→</span>
        </Link>
      );
    case "transaccion": {
      const t = b.transaccion;
      return (
        <TarjetaTransaccion
          datos={{
            id: t.id,
            tipo: t.tipo_transaccion,
            resumen: t.resumen,
            detalle: t.detalle,
            validaciones: t.validaciones,
            ejecutable: t.ejecutable,
            mensaje: t.mensaje,
          }}
        />
      );
    }
    case "aclaracion":
      return (
        <div className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-2 text-sm">
          <p className="text-slate-700">{b.aclaracion.mensaje}</p>
          <div className="flex flex-wrap gap-1">
            {b.aclaracion.candidatos.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => enviar(c)}
                className="rounded-full border border-sky-300 px-2 py-0.5 text-xs text-sky-800 hover:bg-sky-50"
              >
                {c}
              </button>
            ))}
          </div>
        </div>
      );
  }
}

function VistaTurno({ t, enviar, alNavegar }: { t: Turno; enviar: (t: string) => void; alNavegar?: () => void }) {
  const corriendo = t.herramientas.filter((h) => h.estado === "corriendo");
  return (
    <li className="flex flex-col gap-2">
      <p className="ml-auto max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-slate-800 px-3 py-2 text-sm text-white">
        {t.pregunta}
      </p>
      <div className="flex flex-col gap-2">
        {t.guardrails.map((g, i) => (
          <AvisoGuardrail key={i} g={g} />
        ))}
        {t.bloques.map((b, i) => (
          <VistaBloque key={i} b={b} enviar={enviar} alNavegar={alNavegar} />
        ))}
        {t.texto && (
          <div className={t.provisional ? "opacity-70" : ""}>
            <TextoRespuesta texto={t.texto} fuentes={t.fuentes} citasInvalidas={t.verificacion?.citas_invalidas} />
          </div>
        )}
        {enCurso(t) && (
          <p className="flex items-center gap-2 text-xs text-slate-500" aria-live="polite">
            <span className="h-2 w-2 animate-pulse rounded-full bg-sky-600" />
            {corriendo.length
              ? NOMBRES_HERRAMIENTA[corriendo[corriendo.length - 1].nombre] ?? corriendo[corriendo.length - 1].nombre
              : t.texto
                ? "Verificando cifras…"
                : t.ruta
                  ? `Especialista: ${t.ruta.especialista}`
                  : "Pensando…"}
          </p>
        )}
        {t.error && (
          <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-2 py-1 text-xs text-red-800">
            {t.error}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {t.verificacion && <InsigniaVerificacion v={t.verificacion} />}
          {t.fin && (
            <details className="text-[11px] text-slate-500">
              <summary className="cursor-pointer select-none">Detalles del turno</summary>
              <ul className="mt-1 space-y-0.5">
                {t.ruta && (
                  <li>
                    Tipo: {t.ruta.pregunta} · especialista: {t.ruta.especialista}
                  </li>
                )}
                {t.herramientas.length > 0 && (
                  <li>
                    Herramientas:{" "}
                    {t.herramientas.map((h) => `${h.nombre}${h.estado === "error" ? " (falló)" : ""}`).join(", ")}
                  </li>
                )}
                <li>
                  {(t.fin.latencia_ms / 1000).toFixed(1)} s · {t.fin.uso.llamadas_llm} llamadas al modelo ·{" "}
                  {t.fin.uso.tokens_entrada.toLocaleString("es-MX")} tokens entrada /{" "}
                  {t.fin.uso.tokens_salida.toLocaleString("es-MX")} salida · US$
                  {t.fin.uso.costo_usd.toFixed(4)}
                </li>
                {t.fin.uso.modelos.length > 0 && <li>Modelos: {t.fin.uso.modelos.join(", ")}</li>}
              </ul>
            </details>
          )}
        </div>
      </div>
    </li>
  );
}

export function PanelChat({ alCerrar, alNavegar }: { alCerrar?: () => void; alNavegar?: () => void }) {
  const { usuario } = useSesion();
  const [turnos, setTurnos] = useState<Turno[]>([]);
  const [conversacionId, setConversacionId] = useState<string | null>(null);
  const [entrada, setEntrada] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const cancelar = useRef<AbortController | null>(null);
  const fondo = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fondo.current?.scrollIntoView({ block: "end" });
  }, [turnos]);

  useEffect(() => () => cancelar.current?.abort(), []);

  async function enviar(texto: string) {
    const mensaje = texto.trim();
    if (!mensaje || ocupado) return;
    const id = crypto.randomUUID();
    const actualizar = (f: (t: Turno) => Turno) =>
      setTurnos((ts) => ts.map((t) => (t.id === id ? f(t) : t)));
    setTurnos((ts) => [...ts, nuevoTurno(id, mensaje)]);
    setEntrada("");
    setOcupado(true);
    const control = new AbortController();
    cancelar.current = control;
    try {
      await conversar(
        mensaje,
        conversacionId,
        (e) => {
          actualizar((t) => aplicarEvento(t, e));
          if (e.tipo === "fin") setConversacionId(e.conversacion_id);
        },
        control.signal,
      );
    } catch (e) {
      const cancelado = e instanceof DOMException && e.name === "AbortError";
      const error = cancelado
        ? "Cancelaste la respuesta."
        : e instanceof ErrorApi
          ? e.message
          : "Se perdió la conexión con el copiloto.";
      actualizar((t) => cerrarTurno(t, error));
    } finally {
      // Si el flujo se cortó sin `fin`, el turno se cierra para no quedar "pensando".
      actualizar((t) => cerrarTurno(t));
      setOcupado(false);
      cancelar.current = null;
    }
  }

  function nueva() {
    cancelar.current?.abort();
    setTurnos([]);
    setConversacionId(null);
  }

  function alEnviar(e: FormEvent) {
    e.preventDefault();
    enviar(entrada);
  }

  function alTeclear(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      enviar(entrada);
    }
  }

  const sugerencias = SUGERENCIAS[usuario?.username ?? ""] ?? ["¿Cómo vamos este mes?"];

  return (
    <section className="flex h-full min-h-0 flex-col bg-slate-50" aria-label="Copiloto">
      <header className="flex items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 py-2">
        <div className="flex items-center gap-2">
          <h2 className="font-semibold text-slate-900">Copiloto</h2>
          <DatosSinteticos compacto />
        </div>
        <div className="flex items-center gap-1">
          {turnos.length > 0 && (
            <button type="button" onClick={nueva} className="rounded px-2 py-1 text-xs text-slate-600 hover:bg-slate-100">
              Nueva conversación
            </button>
          )}
          {alCerrar && (
            <button
              type="button"
              onClick={alCerrar}
              aria-label="Cerrar copiloto"
              className="rounded px-2 lg:hidden py-1 text-lg leading-none text-slate-600 hover:bg-slate-100"
            >
              ×
            </button>
          )}
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {turnos.length === 0 ? (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-slate-600">
              Pregunta por métricas, documentos o pide abrir una pantalla. Las transacciones se
              proponen y solo se ejecutan si las apruebas.
            </p>
            <ul className="flex flex-col gap-1.5">
              {sugerencias.map((s) => (
                <li key={s}>
                  <button
                    type="button"
                    onClick={() => enviar(s)}
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-700 hover:border-sky-400"
                  >
                    {s}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <ol className="flex flex-col gap-5">
            {turnos.map((t) => (
              <VistaTurno key={t.id} t={t} enviar={enviar} alNavegar={alNavegar} />
            ))}
          </ol>
        )}
        <div ref={fondo} />
      </div>

      <form onSubmit={alEnviar} className="flex items-end gap-2 border-t border-slate-200 bg-white p-2">
        <textarea
          value={entrada}
          onChange={(e) => setEntrada(e.target.value)}
          onKeyDown={alTeclear}
          rows={2}
          maxLength={8000}
          placeholder="Escribe tu pregunta…"
          aria-label="Mensaje para el copiloto"
          className="min-h-[2.5rem] flex-1 resize-none rounded-md border border-slate-300 px-2 py-1.5 text-sm focus:border-sky-500 focus:outline-none"
        />
        {ocupado ? (
          <button
            type="button"
            onClick={() => cancelar.current?.abort()}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            Detener
          </button>
        ) : (
          <button
            type="submit"
            disabled={!entrada.trim()}
            className="rounded-md bg-sky-700 px-3 py-2 text-sm font-medium text-white hover:bg-sky-800 disabled:opacity-40"
          >
            Enviar
          </button>
        )}
      </form>
    </section>
  );
}
