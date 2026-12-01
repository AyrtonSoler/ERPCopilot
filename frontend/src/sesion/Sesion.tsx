/**
 * Sesión de demo: el usuario elige una de las 9 cuentas y la API devuelve un
 * token firmado. La identidad la pone siempre el servidor (a partir del token);
 * el front solo guarda el token para mandarlo en cada llamada.
 *
 * Se guarda en sessionStorage (no localStorage) para que cerrar la pestaña
 * cierre la sesión y dos pestañas puedan usar roles distintos en la demo.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { alExpirarSesion, api, fijarToken } from "../api/cliente";
import type { PantallaMenu, PerfilUsuario, Sesion } from "../api/tipos";

const CLAVE = "copiloto.sesion";

interface SesionGuardada {
  token: string;
  expira: number;
  usuario: PerfilUsuario;
}

interface ValorSesion {
  usuario: PerfilUsuario | null;
  menu: PantallaMenu[];
  entrar: (username: string) => Promise<void>;
  salir: () => void;
}

const Contexto = createContext<ValorSesion | null>(null);

function leerGuardada(): SesionGuardada | null {
  try {
    const s = JSON.parse(sessionStorage.getItem(CLAVE) ?? "null") as SesionGuardada | null;
    if (s && s.expira > Date.now()) {
      fijarToken(s.token);
      return s;
    }
  } catch {
    /* valor corrupto: se ignora */
  }
  sessionStorage.removeItem(CLAVE);
  return null;
}

export function ProveedorSesion({ children }: { children: ReactNode }) {
  const [sesion, setSesion] = useState<SesionGuardada | null>(leerGuardada);
  // El menú se guarda junto con el usuario al que pertenece, para no mostrar
  // por un instante las pantallas del rol anterior al cambiar de usuario.
  const [menuDe, setMenuDe] = useState<{ username: string; menu: PantallaMenu[] } | null>(null);

  const salir = useCallback(() => {
    fijarToken(null);
    sessionStorage.removeItem(CLAVE);
    setSesion(null);
  }, []);

  const entrar = useCallback(async (username: string) => {
    const s: Sesion = await api.login(username);
    fijarToken(s.token);
    const guardada = { token: s.token, expira: Date.now() + s.expira_en_s * 1000, usuario: s.usuario };
    sessionStorage.setItem(CLAVE, JSON.stringify(guardada));
    setSesion(guardada);
  }, []);

  useEffect(() => alExpirarSesion(salir), [salir]);

  // El menú depende del rol: se vuelve a pedir al cambiar de usuario.
  const username = sesion?.usuario.username;
  useEffect(() => {
    if (!username) return;
    let vigente = true;
    api
      .pantallas()
      .then((menu) => vigente && setMenuDe({ username, menu }))
      .catch(() => vigente && setMenuDe({ username, menu: [] }));
    return () => {
      vigente = false;
    };
  }, [username]);

  const menu = useMemo(
    () => (menuDe && menuDe.username === username ? menuDe.menu : []),
    [menuDe, username],
  );
  const valor = useMemo(
    () => ({ usuario: sesion?.usuario ?? null, menu, entrar, salir }),
    [sesion, menu, entrar, salir],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useSesion(): ValorSesion {
  const v = useContext(Contexto);
  if (!v) throw new Error("useSesion fuera de ProveedorSesion");
  return v;
}
