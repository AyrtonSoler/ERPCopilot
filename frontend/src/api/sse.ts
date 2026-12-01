/**
 * Chat en streaming. `POST /chat` responde Server-Sent Events; como es POST con
 * cuerpo y cabecera de sesión, no sirve `EventSource`: se lee el cuerpo con
 * `fetch` y se interpreta el formato a mano.
 *
 * Formato (backend/app/routes/chat.py): por evento, `event: <tipo>`,
 * `data: <json>` y una línea en blanco.
 */

import { BASE, ErrorApi, cabeceras } from "./cliente";
import type { EventoChat } from "./tipos";

/**
 * Separa los eventos completos de `buffer` y regresa lo que sobra (un evento a
 * medias que se completa con el siguiente fragmento de la red).
 */
export function analizarSSE(buffer: string): { eventos: EventoChat[]; resto: string } {
  const normalizado = buffer.replace(/\r\n/g, "\n");
  const bloques = normalizado.split("\n\n");
  const resto = bloques.pop() ?? "";
  const eventos: EventoChat[] = [];
  for (const bloque of bloques) {
    let tipo: string | null = null;
    const datos: string[] = [];
    for (const linea of bloque.split("\n")) {
      if (linea.startsWith("event:")) tipo = linea.slice(6).trim();
      else if (linea.startsWith("data:")) datos.push(linea.slice(5).replace(/^ /, ""));
    }
    if (!tipo) continue;
    try {
      const cuerpo = datos.length ? JSON.parse(datos.join("\n")) : {};
      eventos.push({ ...cuerpo, tipo } as EventoChat);
    } catch {
      // Un evento ilegible no debe tumbar la conversación.
    }
  }
  return { eventos, resto };
}

/** Envía un mensaje y llama `alEvento` con cada evento conforme llega. */
export async function conversar(
  mensaje: string,
  conversacionId: string | null,
  alEvento: (e: EventoChat) => void,
  senal?: AbortSignal,
): Promise<void> {
  const r = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers: cabeceras({ "Content-Type": "application/json", Accept: "text/event-stream" }),
    body: JSON.stringify({ mensaje, conversacion_id: conversacionId }),
    signal: senal,
  });
  if (!r.ok || !r.body) {
    let detalle: unknown = null;
    try {
      detalle = (await r.json()).detail;
    } catch {
      /* sin cuerpo */
    }
    throw new ErrorApi(r.status, detalle);
  }
  const lector = r.body.getReader();
  const decodificador = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) break;
    buffer += decodificador.decode(value, { stream: true });
    const { eventos, resto } = analizarSSE(buffer);
    buffer = resto;
    eventos.forEach(alEvento);
  }
  const { eventos } = analizarSSE(buffer + "\n\n");
  eventos.forEach(alEvento);
}
