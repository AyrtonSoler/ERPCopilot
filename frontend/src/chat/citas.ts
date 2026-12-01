/**
 * Citas a documentos. El modelo cita como `[POL-CRED-01 §3]`, o varias juntas
 * `[POL-CRED-01 §3; POL-COB-02 §1]` (mismas expresiones que
 * backend/copilot/verifier.py). Antes de pasar el texto a Markdown, cada cita se
 * convierte en un enlace `#cita:<clave §n>` que el componente `Cita` dibuja
 * con el texto del fragmento (evento `fuentes`).
 */

const GRUPO = /\[([^[\]]*?§[^[\]]*?)\](?!\()/g;
const REF = /([A-Z][A-Z0-9-]+)\s*§\s*(\d+)/g;

export const PREFIJO_CITA = "#cita:";

/** Normaliza una referencia: "POL-CRED-01 §3". */
export const claveCita = (clave: string, parrafo: string | number) => `${clave} §${parrafo}`;

/** Referencias que aparecen en un texto, sin repetir. */
export function citasEn(texto: string): string[] {
  const vistas = new Set<string>();
  for (const grupo of texto.matchAll(GRUPO)) {
    for (const r of grupo[1].matchAll(REF)) vistas.add(claveCita(r[1], r[2]));
  }
  return [...vistas];
}

/** Reemplaza cada cita por enlaces Markdown que luego dibuja `Cita`. */
export function enlazarCitas(texto: string): string {
  return texto.replace(GRUPO, (original, interior: string) => {
    const refs = [...interior.matchAll(REF)].map((r) => claveCita(r[1], r[2]));
    if (!refs.length) return original;
    return refs.map((c) => `[${c}](${PREFIJO_CITA}${encodeURIComponent(c)})`).join(" ");
  });
}

/** Referencia de un href producido por `enlazarCitas`, o null si es otro enlace. */
export function citaDeHref(href: string | undefined): string | null {
  if (!href?.startsWith(PREFIJO_CITA)) return null;
  try {
    return decodeURIComponent(href.slice(PREFIJO_CITA.length));
  } catch {
    return null;
  }
}
