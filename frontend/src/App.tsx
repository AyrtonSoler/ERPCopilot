/**
 * Estructura de la app: barra superior (usuario y cambio de rol), menú de
 * pantallas que devuelve la API según el rol, contenido y panel del copiloto.
 *
 * Responsivo: en pantallas grandes el copiloto es una columna a la derecha; en
 * móvil se abre a pantalla completa con el botón flotante.
 */

import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router";

import { api } from "./api/cliente";
import type { UsuarioDemo } from "./api/tipos";
import { PanelChat } from "./chat/PanelChat";
import { Entrada } from "./erp/Entrada";
import { Inicio } from "./erp/Inicio";
import { PantallaTabla } from "./erp/PantallaTabla";
import { Transacciones } from "./erp/Transacciones";
import { ProveedorSesion, useSesion } from "./sesion/Sesion";
import { AREAS, Aviso, DatosSinteticos } from "./ui/comunes";

function CambioUsuario() {
  const { usuario, entrar, salir } = useSesion();
  const [usuarios, setUsuarios] = useState<UsuarioDemo[]>([]);
  useEffect(() => {
    api.usuariosDemo().then(setUsuarios).catch(() => setUsuarios([]));
  }, []);
  if (!usuario) return null;
  return (
    <div className="flex items-center gap-2">
      <label className="sr-only" htmlFor="cambio-usuario">
        Cambiar de usuario
      </label>
      <select
        id="cambio-usuario"
        value={usuario.username}
        onChange={(e) => entrar(e.target.value).catch(() => salir())}
        className="max-w-[11rem] rounded-md border border-slate-600 bg-slate-800 px-2 py-1 text-sm text-white sm:max-w-none"
        title="Cambiar de usuario de demo"
      >
        {usuarios.length === 0 && <option value={usuario.username}>{usuario.rol_nombre}</option>}
        {usuarios.map((u) => (
          <option key={u.username} value={u.username}>
            {u.rol_nombre} — {u.nombre}
          </option>
        ))}
      </select>
      <button type="button" onClick={salir} className="rounded px-2 py-1 text-sm text-slate-300 hover:bg-slate-800">
        Salir
      </button>
    </div>
  );
}

function Menu({ alElegir }: { alElegir?: () => void }) {
  const { menu, usuario } = useSesion();
  const transacciona = Object.values(usuario?.accesos ?? {}).some((a) => a.transaccion);
  const clase = ({ isActive }: { isActive: boolean }) =>
    `block whitespace-nowrap rounded-md px-3 py-1.5 text-sm ${
      isActive ? "bg-sky-100 font-medium text-sky-900" : "text-slate-700 hover:bg-slate-100"
    }`;
  return (
    <nav aria-label="Pantallas del ERP">
      <ul className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
        {menu.map((p) => (
          <li key={p.clave}>
            <NavLink to={p.ruta} className={clase} onClick={alElegir}>
              {p.clave !== "inicio" && (
                <span className="mr-1 hidden text-xs text-slate-400 lg:inline">{AREAS[p.area] ?? p.area} ·</span>
              )}
              {p.titulo}
            </NavLink>
          </li>
        ))}
        {transacciona && (
          <li>
            <NavLink to="/transacciones" className={clase} onClick={alElegir}>
              Mis transacciones
            </NavLink>
          </li>
        )}
      </ul>
    </nav>
  );
}

/** Ruta que no está en el menú del rol: puede ser un enlace viejo o ajeno. */
function NoDisponible() {
  const { pathname } = useLocation();
  return (
    <Aviso tono="alerta">
      La pantalla <code>{pathname}</code> no está disponible para tu rol.
    </Aviso>
  );
}

function Aplicacion() {
  const { usuario, menu } = useSesion();
  const [chatMovil, setChatMovil] = useState(false);
  const [chatVisible, setChatVisible] = useState(true);

  if (!usuario) return <Entrada />;

  const pantallas = menu.filter((p) => p.clave !== "inicio");

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center justify-between gap-2 bg-slate-900 px-3 py-2 text-white">
        <div className="flex min-w-0 items-center gap-2">
          <img src="/icono.svg" alt="" className="h-7 w-7" />
          <span className="truncate font-semibold">Copiloto ERP</span>
          <span className="hidden text-xs text-slate-400 sm:inline">demo TC3094</span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setChatVisible(!chatVisible)}
            className="hidden rounded px-2 py-1 text-sm text-slate-300 hover:bg-slate-800 lg:block"
            aria-pressed={chatVisible}
          >
            {chatVisible ? "Ocultar copiloto" : "Mostrar copiloto"}
          </button>
          <CambioUsuario />
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-56 shrink-0 flex-col gap-4 border-r border-slate-200 bg-white p-3 lg:flex">
          <Menu />
          <div className="mt-auto flex flex-col gap-1 text-xs text-slate-500">
            <DatosSinteticos />
            <span>No representan cifras de TYASA.</span>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <div className="border-b border-slate-200 bg-white px-2 py-1 lg:hidden">
            <Menu />
          </div>
          <main className="min-h-0 flex-1 overflow-y-auto p-4 pb-24 lg:pb-4">
            <Routes>
              <Route path="/" element={<Navigate to="/inicio" replace />} />
              <Route path="/inicio" element={<Inicio />} />
              {pantallas.map((p) => (
                <Route key={p.clave} path={p.ruta} element={<PantallaTabla key={p.clave} pantalla={p} />} />
              ))}
              <Route path="/transacciones" element={<Transacciones />} />
              {/* Mientras llega el menú no se marca nada como "no disponible". */}
              <Route path="*" element={menu.length ? <NoDisponible /> : null} />
            </Routes>
          </main>
        </div>

        {/* Una sola instancia del copiloto (la conversación no se pierde al
            ocultarlo): columna derecha en escritorio, pantalla completa en móvil. */}
        <div
          role={chatMovil ? "dialog" : undefined}
          aria-modal={chatMovil || undefined}
          className={[
            chatMovil ? "fixed inset-0 z-40" : "hidden",
            "lg:static lg:z-auto lg:w-[26rem] lg:shrink-0 lg:border-l lg:border-slate-200 xl:w-[30rem]",
            chatVisible ? "lg:block" : "lg:hidden",
          ].join(" ")}
        >
          <PanelChat alCerrar={() => setChatMovil(false)} alNavegar={() => setChatMovil(false)} />
        </div>
      </div>

      {/* En móvil el copiloto se abre con un botón flotante. */}
      <button
        type="button"
        onClick={() => setChatMovil(true)}
        className="fixed bottom-4 right-4 z-30 rounded-full bg-sky-700 px-4 py-3 text-sm font-medium text-white shadow-lg lg:hidden"
        style={{ marginBottom: "env(safe-area-inset-bottom)" }}
      >
        Copiloto
      </button>
    </div>
  );
}

export default function App() {
  return (
    <ProveedorSesion>
      <BrowserRouter>
        <AplicacionPorUsuario />
      </BrowserRouter>
    </ProveedorSesion>
  );
}

/** Al cambiar de usuario se reinicia todo (incluida la conversación del copiloto). */
function AplicacionPorUsuario() {
  const { usuario } = useSesion();
  return <Aplicacion key={usuario?.username ?? "anonimo"} />;
}
