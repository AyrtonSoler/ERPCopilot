/**
 * Inicio de sesión de la demo: un selector de cuentas al estilo de los
 * proveedores de identidad (Microsoft, Google). No hay contraseñas; la API
 * firma la sesión con JWT y aplica los permisos del rol elegido.
 */

import { ChevronRight, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../api/cliente";
import type { UsuarioDemo } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { AREAS, Avatar, Aviso, Cargando, DatosSinteticos } from "../ui/comunes";

export function Entrada() {
  const { entrar } = useSesion();
  const [usuarios, setUsuarios] = useState<UsuarioDemo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [entrando, setEntrando] = useState<string | null>(null);

  useEffect(() => {
    api
      .usuariosDemo()
      .then(setUsuarios)
      .catch(() => setError("No se pudo conectar con el servidor."));
  }, []);

  async function elegir(username: string) {
    setEntrando(username);
    setError(null);
    try {
      await entrar(username);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo iniciar sesión.");
      setEntrando(null);
    }
  }

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-slate-100 px-4 py-10">
      <div className="w-full max-w-md overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 px-6 pb-5 pt-6">
          <div className="flex items-center gap-2.5">
            <img src="/icono.svg" alt="" className="h-8 w-8" />
            <span className="text-base font-semibold text-slate-900">Copiloto ERP</span>
          </div>
          <h1 className="mt-5 text-lg font-semibold text-slate-900">Iniciar sesión</h1>
          <p className="mt-0.5 text-sm text-slate-500">Selecciona una cuenta</p>
        </div>

        <div className="px-2 py-2">
          {error && (
            <div className="px-4 py-2">
              <Aviso tono="error">{error}</Aviso>
            </div>
          )}
          {!usuarios && !error && (
            <div className="px-4 py-3">
              <Cargando />
            </div>
          )}
          <ul className="flex flex-col">
            {usuarios?.map((u) => (
              <li key={u.username}>
                <button
                  type="button"
                  onClick={() => elegir(u.username)}
                  disabled={entrando !== null}
                  className="group flex w-full items-center gap-3 rounded-lg px-4 py-2.5 text-left transition-colors hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-blue-600 disabled:opacity-60"
                >
                  <Avatar nombre={u.nombre} area={u.area} grande />
                  <span className="min-w-0 flex-1 leading-tight">
                    <span className="block truncate text-sm font-medium text-slate-900">{u.nombre}</span>
                    <span className="block truncate text-xs text-slate-500">
                      {u.rol_nombre} · {AREAS[u.area] ?? u.area}
                    </span>
                  </span>
                  {entrando === u.username ? (
                    <Loader2 className="h-4 w-4 animate-spin text-slate-400" aria-label="Entrando" />
                  ) : (
                    <ChevronRight className="h-4 w-4 text-slate-300 group-hover:text-slate-500" aria-hidden />
                  )}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <footer className="mt-6 flex flex-col items-center gap-1.5 text-center text-xs text-slate-500">
        <DatosSinteticos />
        <span>Entorno de demostración. Las cifras no representan datos de TYASA.</span>
      </footer>
    </main>
  );
}
