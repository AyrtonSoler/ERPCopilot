/**
 * Panel lateral del copiloto. Envía cada mensaje a `POST /chat` y va armando
 * el turno con los eventos SSE conforme llegan (ver ./estado.ts):
 * texto provisional → verificación, tablas y gráficas con "ver consulta",
 * enlaces profundos, tarjetas de transacción, citas, avisos de guardrails y
 * botones de aclaración.
 */

import {
  AlertTriangle,
  ArrowUp,
  ChevronRight,
  ExternalLink,
  Info,
  LayoutGrid,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  SquarePen,
  Square,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { Link, useNavigate } from "react-router";

import { avisarTablero, ErrorApi, EVENTO_PREGUNTAR } from "../api/cliente";
import { conversar } from "../api/sse";
import type { EventoGuardrail, EventoVerificacion } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { AvatarVera, BOTON } from "../ui/comunes";
import { NOMBRES_HERRAMIENTA, aplicarEvento, cerrarTurno, enCurso, nuevoTurno } from "./estado";
import type { Bloque, Turno } from "./estado";
import { TablaChat } from "./TablaChat";
import { TarjetaTransaccion } from "./TarjetaTransaccion";
import { TextoRespuesta } from "./TextoRespuesta";

/** Preguntas sugeridas por usuario de demo (lo que cada rol suele consultar). */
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
    "Cartera vencida de mis clientes",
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
  verificada: { texto: "Verificado", clase: "text-emerald-700" },
  corregida: { texto: "Corregido", clase: "text-marca-700" },
  abstencion: { texto: "Sin respaldo suficiente", clase: "text-amber-700" },
  sin_contenido: null,
  no_aplica: null,
};

function InsigniaVerificacion({ v }: { v: EventoVerificacion }) {
  const base = VERIFICACION[v.estado];
  if (!base) return null;
  const partes = [
    v.cifras_revisadas ? `${v.cifras_revisadas} cifra${v.cifras_revisadas === 1 ? "" : "s"}` : null,
    v.citas_revisadas ? `${v.citas_revisadas} cita${v.citas_revisadas === 1 ? "" : "s"}` : null,
  ].filter(Boolean);
  const Icono = v.estado === "abstencion" ? AlertTriangle : ShieldCheck;
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium ${base.clase}`}
      title={
        v.cifras_sin_respaldo.length
          ? `Sin respaldo: ${v.cifras_sin_respaldo.join(", ")}`
          : "Cifras comparadas con los datos consultados."
      }
    >
      <Icono className="h-3.5 w-3.5" aria-hidden />
      {base.texto}
      {partes.length > 0 && <span className="font-normal text-slate-500">· {partes.join(", ")}</span>}
    </span>
  );
}

const ACCIONES: Record<EventoGuardrail["accion"], string> = {
  bloqueo: "Solicitud bloqueada",
  redaccion: "Datos personales ocultos",
  aviso: "Aviso",
};

function AvisoGuardrail({ g }: { g: EventoGuardrail }) {
  const bloqueo = g.accion === "bloqueo";
  return (
    <p
      className={`flex items-start gap-1.5 rounded-md px-2.5 py-1.5 text-xs ${
        bloqueo ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-900"
      }`}
      role="status"
    >
      <ShieldAlert className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>
        <span className="font-medium">{ACCIONES[g.accion]}.</span> {g.detalle}
      </span>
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
          className="group flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm hover:border-marca-300 hover:bg-marca-50/40"
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <ExternalLink className="h-4 w-4 shrink-0 text-marca-700" aria-hidden />
            <span className="min-w-0">
              <span className="block font-medium text-slate-900">{b.enlace.titulo}</span>
              {Object.keys(b.enlace.filtros).length > 0 && (
                <span className="block truncate text-xs text-slate-500">
                  {(b.enlace.etiquetas?.length ? b.enlace.etiquetas : Object.values(b.enlace.filtros)).join(" · ")}
                </span>
              )}
            </span>
          </span>
          <ChevronRight className="h-4 w-4 shrink-0 text-slate-400 group-hover:text-marca-700" aria-hidden />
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
    case "tablero":
      return b.tablero.accion === "agregado" ? (
        <Link
          to="/inicio"
          onClick={alNavegar}
          className="group flex items-center justify-between gap-3 rounded-lg border border-marca-200 bg-marca-50/60 px-3 py-2.5 text-sm hover:bg-marca-50"
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-marca-500 text-white">
              <LayoutGrid className="h-4 w-4" aria-hidden />
            </span>
            <span className="min-w-0">
              <span className="block font-medium text-slate-900">Agregada a tu inicio</span>
              <span className="block truncate text-xs text-slate-600">{b.tablero.titulo}</span>
            </span>
          </span>
          <span className="inline-flex shrink-0 items-center gap-0.5 text-xs font-medium text-marca-700">
            Ver inicio <ChevronRight className="h-3.5 w-3.5" aria-hidden />
          </span>
        </Link>
      ) : (
        <p className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
          <LayoutGrid className="h-4 w-4 text-slate-400" aria-hidden />
          Se quitó «{b.tablero.titulo}» de tu inicio.
        </p>
      );
    case "aclaracion":
      return (
        <div className="flex flex-col gap-2 text-sm">
          <p className="text-slate-800">{b.aclaracion.mensaje}</p>
          <div className="flex flex-wrap gap-1.5">
            {b.aclaracion.candidatos.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => enviar(c)}
                className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-700 hover:border-marca-400 hover:text-marca-800"
              >
                {c}
              </button>
            ))}
          </div>
        </div>
      );
  }
}

const TIPOS_PREGUNTA: Record<string, string> = {
  informativa: "Documentos",
  analitica: "Análisis",
  navegacional: "Navegación",
  transaccional: "Transacción",
  plan: "Varios pasos",
  conversacional: "Conversación",
  fuera_de_tema: "Fuera de alcance",
};

/** Detalle técnico del turno (herramientas, tiempo, tokens y costo), plegado. */
function DetalleTurno({ t }: { t: Turno }) {
  const [abierto, setAbierto] = useState(false);
  if (!t.fin) return null;
  return (
    <div className="text-xs text-slate-500">
      <button
        type="button"
        onClick={() => setAbierto(!abierto)}
        aria-expanded={abierto}
        className="inline-flex items-center gap-1 hover:text-slate-800"
      >
        <Info className="h-3.5 w-3.5" aria-hidden />
        {(t.fin.latencia_ms / 1000).toFixed(1)} s
      </button>
      {abierto && (
        <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-md bg-slate-50 px-2.5 py-2">
          {t.ruta && (
            <>
              <dt>Tipo</dt>
              <dd className="text-slate-700">{TIPOS_PREGUNTA[t.ruta.pregunta] ?? t.ruta.pregunta}</dd>
            </>
          )}
          {t.herramientas.length > 0 && (
            <>
              <dt>Consultas</dt>
              <dd className="text-slate-700">
                {t.herramientas.map((h) => `${h.nombre}${h.estado === "error" ? " (falló)" : ""}`).join(", ")}
              </dd>
            </>
          )}
          <dt>Modelo</dt>
          <dd className="text-slate-700">{t.fin.uso.modelos.join(", ") || "—"}</dd>
          <dt>Tokens</dt>
          <dd className="tabular-nums text-slate-700">
            {t.fin.uso.tokens_entrada.toLocaleString("es-MX")} entrada · {t.fin.uso.tokens_salida.toLocaleString("es-MX")} salida
          </dd>
          <dt>Costo</dt>
          <dd className="tabular-nums text-slate-700">US$ {t.fin.uso.costo_usd.toFixed(4)}</dd>
        </dl>
      )}
    </div>
  );
}

function VistaTurno({ t, enviar, alNavegar }: { t: Turno; enviar: (t: string) => void; alNavegar?: () => void }) {
  const corriendo = t.herramientas.filter((h) => h.estado === "corriendo");
  return (
    <li className="flex flex-col gap-3">
      <p className="ml-auto max-w-[85%] animate-subir whitespace-pre-wrap rounded-2xl rounded-br-md bg-grafito-900 px-3.5 py-2 text-sm text-white">
        {t.pregunta}
      </p>
      <div className="flex flex-col gap-2.5 animate-aparecer">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
          <AvatarVera className="h-5 w-5" />
          Vera
        </p>
        {t.guardrails.map((g, i) => (
          <AvisoGuardrail key={i} g={g} />
        ))}
        {t.bloques.map((b, i) => (
          <VistaBloque key={i} b={b} enviar={enviar} alNavegar={alNavegar} />
        ))}
        {t.texto && (
          <div className={`text-sm text-slate-800 ${t.provisional ? "opacity-60" : ""}`}>
            <TextoRespuesta texto={t.texto} fuentes={t.fuentes} citasInvalidas={t.verificacion?.citas_invalidas} />
          </div>
        )}
        {enCurso(t) && (
          <p className="flex items-center gap-2 text-xs text-slate-500" aria-live="polite">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
            {corriendo.length
              ? NOMBRES_HERRAMIENTA[corriendo[corriendo.length - 1].nombre] ?? corriendo[corriendo.length - 1].nombre
              : t.texto
                ? "Verificando cifras"
                : "Analizando"}
          </p>
        )}
        {t.error && (
          <p role="alert" className="flex items-start gap-1.5 rounded-md bg-red-50 px-2.5 py-1.5 text-xs text-red-800">
            <AlertTriangle className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />
            {t.error}
          </p>
        )}
        {(t.verificacion || t.fin) && (
          <div className="flex flex-wrap items-start gap-x-4 gap-y-1">
            {t.verificacion && <InsigniaVerificacion v={t.verificacion} />}
            <DetalleTurno t={t} />
          </div>
        )}
      </div>
    </li>
  );
}

export function PanelChat({ alCerrar, alNavegar }: { alCerrar?: () => void; alNavegar?: () => void }) {
  const { usuario } = useSesion();
  const navegar = useNavigate();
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

  // Preguntas que llegan desde fuera del panel (sugerencias del inicio).
  const enviarRef = useRef<(t: string) => void>(() => {});
  useEffect(() => {
    const oir = (e: Event) => enviarRef.current(String((e as CustomEvent).detail ?? ""));
    window.addEventListener(EVENTO_PREGUNTAR, oir);
    return () => window.removeEventListener(EVENTO_PREGUNTAR, oir);
  }, []);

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
          // El inicio se recarga solo cuando el copiloto cambia el tablero.
          if (e.tipo === "tablero") avisarTablero();
          // «Abre el inventario de Silao…»: la pantalla se abre sola junto al chat.
          // La ruta la arma el servidor con una pantalla y filtros validados.
          if (e.tipo === "enlace") navegar(e.ruta);
        },
        control.signal,
      );
    } catch (e) {
      const cancelado = e instanceof DOMException && e.name === "AbortError";
      const error = cancelado
        ? "Respuesta detenida."
        : e instanceof ErrorApi
          ? e.message
          : "Se perdió la conexión con el servidor.";
      actualizar((t) => cerrarTurno(t, error));
    } finally {
      // Si el flujo se cortó sin `fin`, el turno se cierra para no quedar "pensando".
      actualizar((t) => cerrarTurno(t));
      setOcupado(false);
      cancelar.current = null;
    }
  }

  useEffect(() => {
    enviarRef.current = enviar;
  });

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
    <section className="flex h-full min-h-0 flex-col bg-white" aria-label="Copiloto">
      <header className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-slate-200 px-4">
        <h2 className="flex items-center gap-2.5">
          <AvatarVera className="h-8 w-8" />
          <span className="leading-tight">
            <span className="block font-display text-base font-semibold tracking-[-0.01em] text-slate-900">Vera</span>
            <span className="block text-[11px] font-normal text-slate-500">Asistente</span>
          </span>
        </h2>
        <div className="flex items-center gap-0.5">
          {turnos.length > 0 && (
            <button type="button" onClick={nueva} className={BOTON.icono} aria-label="Nueva conversación" title="Nueva conversación">
              <SquarePen className="h-4 w-4" />
            </button>
          )}
          {alCerrar && (
            <button type="button" onClick={alCerrar} aria-label="Cerrar copiloto" title="Cerrar" className={BOTON.icono}>
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {turnos.length === 0 ? (
          <div className="escalonado flex flex-col gap-6 pt-6">
            <div>
              <AvatarVera className="h-11 w-11" />
              <p className="mt-4 font-display text-xl font-semibold tracking-tight text-slate-900">
                Hola, {usuario?.nombre.split(" ")[0]}.
              </p>
            </div>
            <div className="flex flex-col gap-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">Sugerencias</p>
              <ul className="flex flex-col gap-1.5">
                {sugerencias.map((s) => (
                  <li key={s}>
                    <button
                      type="button"
                      onClick={() => enviar(s)}
                      className="group flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-left text-sm text-slate-700 shadow-sm transition hover:-translate-y-px hover:border-marca-300 hover:text-slate-900"
                    >
                      {s}
                      <ArrowUp className="h-3.5 w-3.5 shrink-0 rotate-45 text-slate-300 transition group-hover:text-marca-600" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ) : (
          <ol className="flex flex-col gap-6">
            {turnos.map((t) => (
              <VistaTurno key={t.id} t={t} enviar={enviar} alNavegar={alNavegar} />
            ))}
          </ol>
        )}
        <div ref={fondo} />
      </div>

      <form onSubmit={alEnviar} className="shrink-0 border-t border-slate-200 p-3">
        <div className="flex items-end gap-2 rounded-xl border border-slate-300 bg-white px-3 py-2.5 shadow-sm transition focus-within:border-marca-500 focus-within:ring-4 focus-within:ring-marca-500/15">
          <textarea
            value={entrada}
            onChange={(e) => setEntrada(e.target.value)}
            onKeyDown={alTeclear}
            rows={1}
            maxLength={8000}
            placeholder="Escríbele a Vera"
            aria-label="Mensaje para Vera"
            className="max-h-40 min-h-[1.5rem] flex-1 resize-none bg-transparent py-0.5 text-sm text-slate-900 [field-sizing:content] placeholder:text-slate-400 focus:outline-none"
          />
          {ocupado ? (
            <button
              type="button"
              onClick={() => cancelar.current?.abort()}
              aria-label="Detener"
              title="Detener"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-white hover:bg-slate-700"
            >
              <Square className="h-3 w-3 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!entrada.trim()}
              aria-label="Enviar"
              title="Enviar"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-marca-600 text-white transition hover:bg-marca-700 disabled:bg-slate-200 disabled:text-slate-400"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
