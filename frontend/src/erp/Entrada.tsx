/** Selector de usuario de demo: una tarjeta por cada uno de los 9 roles. */

import { useEffect, useState } from "react";

import { api } from "../api/cliente";
import type { UsuarioDemo } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { AREAS, Aviso, Cargando, DatosSinteticos } from "../ui/comunes";

export function Entrada() {
  const { entrar } = useSesion();
  const [usuarios, setUsuarios] = useState<UsuarioDemo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [entrando, setEntrando] = useState<string | null>(null);

  useEffect(() => {
    api
      .usuariosDemo()
      .then(setUsuarios)
      .catch(() => setError("No se pudo conectar con la API. ¿Está corriendo `make api`?"));
  }, []);

  async function elegir(username: string) {
    setEntrando(username);
    setError(null);
    try {
      await entrar(username);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo entrar.");
      setEntrando(null);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-5xl flex-col gap-6 px-4 py-10">
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <img src="/icono.svg" alt="" className="h-10 w-10" />
          <h1 className="text-2xl font-semibold text-slate-900">Copiloto ERP</h1>
          <DatosSinteticos />
        </div>
        <p className="max-w-2xl text-slate-600">
          Elige con qué usuario entrar. Cada rol ve distintas pantallas, métricas y herramientas
          del copiloto: los permisos se aplican en el servidor, no en esta pantalla.
        </p>
      </header>

      {error && <Aviso tono="error">{error}</Aviso>}
      {!usuarios && !error && <Cargando texto="Cargando usuarios de demo…" />}

      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {usuarios?.map((u) => (
          <li key={u.username}>
            <button
              type="button"
              onClick={() => elegir(u.username)}
              disabled={entrando !== null}
              className="flex h-full w-full flex-col items-start gap-1 rounded-lg border border-slate-200 bg-white p-4 text-left shadow-sm transition hover:border-sky-400 hover:shadow focus-visible:outline-2 focus-visible:outline-sky-600 disabled:opacity-60"
            >
              <span className="text-xs font-medium uppercase tracking-wide text-sky-700">
                {AREAS[u.area] ?? u.area}
              </span>
              <span className="font-semibold text-slate-900">{u.rol_nombre}</span>
              <span className="text-sm text-slate-600">{u.nombre}</span>
              <span className="mt-1 font-mono text-xs text-slate-400">
                {entrando === u.username ? "Entrando…" : u.username}
              </span>
            </button>
          </li>
        ))}
      </ul>

      <footer className="mt-auto text-xs text-slate-500">
        Demo académica (TC3094). Los datos transaccionales son sintéticos y no representan cifras
        de TYASA.
      </footer>
    </main>
  );
}
