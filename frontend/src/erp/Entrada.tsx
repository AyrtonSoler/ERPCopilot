/**
 * Inicio de sesión de la demo. A la izquierda, la marca; a la derecha, un
 * selector de cuentas al estilo de los proveedores de identidad (Microsoft,
 * Google). No hay contraseñas: la API firma la sesión con JWT y aplica los
 * permisos del rol elegido.
 */

import { ChevronRight, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../api/cliente";
import type { UsuarioDemo } from "../api/tipos";
import { useSesion } from "../sesion/Sesion";
import { AREAS, Avatar, Aviso, Cargando, DatosSinteticos, Marca } from "../ui/comunes";

/** Fondo de la marca: rejilla tenue y un brillo naranja, como acero al rojo. */
function FondoMarca() {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
      <div className="absolute -left-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-marca-500/25 blur-3xl" />
      <div className="absolute -bottom-48 right-[-8rem] h-[30rem] w-[30rem] rounded-full bg-marca-700/20 blur-3xl" />
      <div
        className="absolute inset-0 opacity-[0.07]"
        style={{
          backgroundImage:
            "linear-gradient(to right, #fff 1px, transparent 1px), linear-gradient(to bottom, #fff 1px, transparent 1px)",
          backgroundSize: "48px 48px",
          maskImage: "radial-gradient(ellipse at 30% 40%, black 30%, transparent 75%)",
        }}
      />
    </div>
  );
}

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
    <main className="grid min-h-dvh bg-grafito-900 lg:grid-cols-[1.1fr_1fr]">
      <section className="relative flex flex-col justify-between overflow-hidden px-6 py-8 text-white sm:px-10 lg:px-14 lg:py-12">
        <FondoMarca />
        <div className="relative animate-subir">
          <Marca claro />
        </div>
        <div className="relative my-10 max-w-lg lg:my-0">
          <h1 className="animate-subir font-display text-4xl font-semibold leading-[1.05] tracking-tight [animation-delay:80ms] sm:text-5xl lg:text-6xl">
            Pregúntale
            <br />
            a tu ERP.
          </h1>
          <p className="mt-5 max-w-md animate-subir text-base text-slate-300 [animation-delay:160ms] sm:text-lg">
            Ventas, inventario, cobranza y producción en una conversación. Cada cifra sale del ERP y se
            comprueba antes de mostrarse.
          </p>
        </div>
        <div className="relative hidden animate-aparecer text-xs text-acero [animation-delay:300ms] lg:block">
          <DatosSinteticos />
          <span className="ml-2">Entorno de demostración. Las cifras no representan datos de TYASA.</span>
        </div>
      </section>

      <section className="flex flex-col justify-center rounded-t-3xl bg-slate-50 px-4 py-8 sm:px-8 lg:rounded-l-3xl lg:rounded-tr-none lg:px-14">
        <div className="mx-auto w-full max-w-md animate-subir [animation-delay:120ms]">
          <h2 className="text-xl font-semibold text-slate-900">Iniciar sesión</h2>
          <p className="mt-0.5 text-sm text-slate-500">Elige una cuenta de la demostración</p>

          <div className="tarjeta mt-5 p-1.5">
            {error && (
              <div className="px-3 py-2">
                <Aviso tono="error">{error}</Aviso>
              </div>
            )}
            {!usuarios && !error && (
              <div className="px-3 py-3">
                <Cargando />
              </div>
            )}
            <ul className="escalonado flex flex-col">
              {usuarios?.map((u) => (
                <li key={u.username}>
                  <button
                    type="button"
                    onClick={() => elegir(u.username)}
                    disabled={entrando !== null}
                    className="group flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-marca-600 disabled:opacity-60"
                  >
                    <Avatar nombre={u.nombre} area={u.area} grande />
                    <span className="min-w-0 flex-1 leading-tight">
                      <span className="block truncate text-sm font-medium text-slate-900">{u.nombre}</span>
                      <span className="block truncate text-xs text-slate-500">
                        {u.rol_nombre} · {AREAS[u.area] ?? u.area}
                      </span>
                    </span>
                    {entrando === u.username ? (
                      <Loader2 className="h-4 w-4 animate-spin text-marca-600" aria-label="Entrando" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-marca-600" aria-hidden />
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <p className="mt-4 flex items-center justify-center gap-2 text-center text-xs text-slate-500 lg:hidden">
            <DatosSinteticos /> No representan datos de TYASA.
          </p>
        </div>
      </section>
    </main>
  );
}
