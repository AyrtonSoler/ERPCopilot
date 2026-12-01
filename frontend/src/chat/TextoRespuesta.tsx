/**
 * Texto de la respuesta en Markdown con citas interactivas.
 *
 * Seguridad: react-markdown no interpreta HTML crudo (no se usa rehype-raw),
 * así que ni la respuesta ni los fragmentos de documentos (datos no confiables)
 * pueden inyectar marcado. Los enlaces externos se abren aparte sin `opener`.
 */

import { useState } from "react";
import Markdown from "react-markdown";
import type { Components } from "react-markdown";
import { Link } from "react-router";
import remarkGfm from "remark-gfm";

import type { FragmentoFuente } from "../api/tipos";
import { citaDeHref, enlazarCitas } from "./citas";

function Cita({
  cita,
  sinRespaldo,
  abierta,
  alternar,
}: {
  cita: string;
  sinRespaldo: boolean;
  abierta: boolean;
  alternar: () => void;
}) {
  return (
    <button
      type="button"
      onClick={alternar}
      aria-expanded={abierta}
      className={`mx-0.5 rounded px-1 align-baseline font-mono text-[11px] ${
        sinRespaldo
          ? "bg-red-50 text-red-700 ring-1 ring-red-200"
          : `text-sky-800 ring-1 ring-sky-200 hover:bg-sky-100 ${abierta ? "bg-sky-100" : "bg-sky-50"}`
      }`}
      title={sinRespaldo ? "Cita no encontrada entre las fuentes de este turno" : "Ver el fragmento citado"}
    >
      {cita}
    </button>
  );
}

/** El fragmento es dato no confiable: se dibuja su Markdown, pero sus enlaces
 *  quedan como texto (no se puede navegar desde un documento recuperado). */
const SIN_ENLACES: Components = {
  a: ({ children }) => <span className="underline decoration-dotted">{children}</span>,
  img: ({ alt }) => <span>[imagen: {alt}]</span>,
};

/** Ficha con el fragmento citado; se dibuja debajo del texto (no flota, para
 *  que no la recorte el panel con scroll). */
function FichaFuente({ cita, fragmento, cerrar }: { cita: string; fragmento?: FragmentoFuente; cerrar: () => void }) {
  return (
    <aside
      role="note"
      aria-label={`Fuente ${cita}`}
      className="mt-2 rounded-md border border-slate-200 bg-white p-2 text-xs text-slate-700 shadow-sm"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <span className="font-mono text-[11px] text-slate-500">{cita}</span>
          {fragmento && <p className="font-semibold text-slate-900">{fragmento.titulo}</p>}
          {fragmento && <p className="text-slate-500">{fragmento.seccion}</p>}
        </div>
        <div className="flex items-center gap-1">
          {fragmento && (
            <span
              className={`rounded px-1 text-[10px] ${
                fragmento.origen === "real" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
              }`}
            >
              {fragmento.origen === "real" ? "Documento público" : "Sintético"}
            </span>
          )}
          <button type="button" onClick={cerrar} aria-label="Cerrar fuente" className="px-1 text-slate-400 hover:text-slate-700">
            ×
          </button>
        </div>
      </div>
      {fragmento ? (
        <>
          {fragmento.sospechoso && (
            <p className="mt-1 rounded bg-red-50 px-1 text-red-700">
              Este fragmento contiene instrucciones; se trató como dato, no como orden.
            </p>
          )}
          <div className="respuesta mt-1 max-h-56 overflow-y-auto text-xs">
            <Markdown remarkPlugins={[remarkGfm]} components={SIN_ENLACES}>
              {fragmento.texto}
            </Markdown>
          </div>
        </>
      ) : (
        <p className="mt-1">El verificador no encontró esta cita entre los documentos consultados en este turno.</p>
      )}
    </aside>
  );
}

export function TextoRespuesta({
  texto,
  fuentes,
  citasInvalidas = [],
}: {
  texto: string;
  fuentes: Record<string, FragmentoFuente>;
  citasInvalidas?: string[];
}) {
  const [abierta, setAbierta] = useState<string | null>(null);
  const componentes: Components = {
    a({ href, children }) {
      const cita = citaDeHref(href);
      if (cita) {
        return (
          <Cita
            cita={cita}
            sinRespaldo={citasInvalidas.includes(cita) || !fuentes[cita]}
            abierta={abierta === cita}
            alternar={() => setAbierta(abierta === cita ? null : cita)}
          />
        );
      }
      if (href?.startsWith("/")) {
        return (
          <Link to={href} className="text-sky-700 underline">
            {children}
          </Link>
        );
      }
      return (
        <a href={href} target="_blank" rel="noopener noreferrer" className="text-sky-700 underline">
          {children}
        </a>
      );
    },
    table({ children }) {
      return (
        <div className="overflow-x-auto">
          <table>{children}</table>
        </div>
      );
    },
  };
  return (
    <div className="respuesta text-sm leading-relaxed text-slate-800">
      <Markdown remarkPlugins={[remarkGfm]} components={componentes}>
        {enlazarCitas(texto)}
      </Markdown>
      {abierta && <FichaFuente cita={abierta} fragmento={fuentes[abierta]} cerrar={() => setAbierta(null)} />}
    </div>
  );
}
