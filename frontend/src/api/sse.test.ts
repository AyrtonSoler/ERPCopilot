import { afterEach, describe, expect, it, vi } from "vitest";

import { analizarSSE, conversar } from "./sse";
import type { EventoChat } from "./tipos";

describe("analizarSSE", () => {
  it("separa eventos completos y conserva el fragmento a medias", () => {
    const { eventos, resto } = analizarSSE(
      'event: ruta\ndata: {"pregunta":"analitica","especialista":"analista","razon":"x"}\n\n' +
        'event: token\ndata: {"texto":"Hola"}\n\nevent: tok',
    );
    expect(eventos.map((e) => e.tipo)).toEqual(["ruta", "token"]);
    expect(eventos[1]).toEqual({ tipo: "token", texto: "Hola" });
    expect(resto).toBe("event: tok");
  });

  it("acepta CRLF, ignora bloques sin evento y JSON roto", () => {
    const { eventos } = analizarSSE(
      ': comentario\r\n\r\nevent: token\r\ndata: {"texto":"a"}\r\n\r\nevent: token\ndata: {roto\n\n',
    );
    expect(eventos).toEqual([{ tipo: "token", texto: "a" }]);
  });

  it("el tipo del evento manda sobre un campo `tipo` en los datos", () => {
    const { eventos } = analizarSSE('event: error\ndata: {"tipo":"fin","mensaje":"x"}\n\n');
    expect(eventos[0].tipo).toBe("error");
  });
});

describe("conversar", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lee el cuerpo por pedazos aunque un evento llegue partido", async () => {
    const partes = ['event: token\ndata: {"tex', 'to":"Ho"}\n\nevent: token\ndata: {"texto":"la"}\n', "\n"];
    const cuerpo = new ReadableStream({
      start(c) {
        const enc = new TextEncoder();
        partes.forEach((p) => c.enqueue(enc.encode(p)));
        c.close();
      },
    });
    const fetchFalso = vi.fn().mockResolvedValue(new Response(cuerpo, { status: 200 }));
    vi.stubGlobal("fetch", fetchFalso);
    const recibidos: EventoChat[] = [];
    await conversar("hola", "c1", (e) => recibidos.push(e));
    expect(recibidos).toEqual([
      { tipo: "token", texto: "Ho" },
      { tipo: "token", texto: "la" },
    ]);
    const [url, init] = fetchFalso.mock.calls[0];
    expect(url).toBe("/api/chat");
    expect(JSON.parse(init.body)).toEqual({ mensaje: "hola", conversacion_id: "c1" });
  });

  it("lanza ErrorApi con el detalle si la API rechaza", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Sesión inválida" }), { status: 401 })),
    );
    await expect(conversar("x", null, () => {})).rejects.toMatchObject({ estado: 401, message: "Sesión inválida" });
  });
});
