/**
 * Estructura de la app, al estilo de los ERP web (Dynamics 365, Odoo, SAP
 * Fiori): barra lateral con las pantallas del rol agrupadas por área, barra
 * superior con la ruta, el botón del copiloto y el menú de usuario, y el
 * copiloto como panel lateral derecho.
 *
 * Responsivo: en pantallas grandes el copiloto es una columna a la derecha y
 * la barra lateral está fija; en móvil ambos se abren como paneles completos.
 */

import {
  Boxes,
  ChevronDown,
  ClipboardList,
  Factory,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu as IconoMenu,
  Receipt,
  ShoppingBag,
  Users,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router";

import { api, EVENTO_PREGUNTAR } from "./api/cliente";
import type { PantallaMenu, UsuarioDemo } from "./api/tipos";
import { PanelChat } from "./chat/PanelChat";
import { Entrada } from "./erp/Entrada";
import { Inicio } from "./erp/Inicio";
import { PantallaTabla } from "./erp/PantallaTabla";
import { Transacciones } from "./erp/Transacciones";
import { ProveedorSesion, useSesion } from "./sesion/Sesion";
import { AREAS, Avatar, AvatarVera, BOTON, DatosSinteticos, Marca, nombreNivel } from "./ui/comunes";

const ICONOS: Record<string, LucideIcon> = {
  inicio: LayoutDashboard,
  pedidos: ClipboardList,
  clientes: Users,
  inventario: Boxes,
  cuentas_por_cobrar: Receipt,
  ordenes_produccion: Factory,
  ordenes_compra: ShoppingBag,
};

/** Pantallas del menú agrupadas por área, en el orden en que llegan. */
function agrupar(menu: PantallaMenu[]): [string, PantallaMenu[]][] {
  const grupos = new Map<string, PantallaMenu[]>();
  for (const p of menu) {
    if (p.clave === "inicio") continue;
    grupos.set(p.area, [...(grupos.get(p.area) ?? []), p]);
  }
  return [...grupos.entries()];
}

function claseEnlace({ isActive }: { isActive: boolean }) {
  return `relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm transition-colors ${
    isActive
      ? "bg-white/10 font-medium text-white before:absolute before:inset-y-1.5 before:-left-3 before:w-[3px] before:rounded-r before:bg-marca-500"
      : "text-slate-300 hover:bg-white/5 hover:text-white"
  }`;
}

function BarraLateral({ alElegir }: { alElegir?: () => void }) {
  const { menu, usuario } = useSesion();
  const transacciona = Object.values(usuario?.accesos ?? {}).some((a) => a.transaccion);
  return (
    <nav aria-label="Navegación principal" className="flex flex-col gap-5">
      <ul className="flex flex-col gap-0.5">
        <li>
          <NavLink to="/inicio" className={claseEnlace} onClick={alElegir}>
            <LayoutDashboard className="h-4 w-4 shrink-0" aria-hidden />
            Inicio
          </NavLink>
        </li>
        {transacciona && (
          <li>
            <NavLink to="/transacciones" className={claseEnlace} onClick={alElegir}>
              <ListChecks className="h-4 w-4 shrink-0" aria-hidden />
              Transacciones
            </NavLink>
          </li>
        )}
      </ul>
      {agrupar(menu).map(([area, pantallas]) => (
        <div key={area} className="flex flex-col gap-1">
          <p className="px-2.5 text-[11px] font-semibold uppercase tracking-wider text-acero">
            {AREAS[area] ?? area}
          </p>
          <ul className="flex flex-col gap-0.5">
            {pantallas.map((p) => {
              const Icono = ICONOS[p.clave] ?? ClipboardList;
              return (
                <li key={p.clave}>
                  <NavLink to={p.ruta} className={claseEnlace} onClick={alElegir}>
                    <Icono className="h-4 w-4 shrink-0" aria-hidden />
                    {p.titulo}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function MarcaLateral() {
  return (
    <div className="flex flex-col leading-tight">
      <Marca claro />
      <p className="mt-0.5 pl-[2.375rem] text-[11px] text-acero">ERP TYASA · demo</p>
    </div>
  );
}

/** Menú de usuario: permisos del rol, cambio de usuario y salida. */
function MenuUsuario() {
  const { usuario, entrar, salir } = useSesion();
  const [abierto, setAbierto] = useState(false);
  const [usuarios, setUsuarios] = useState<UsuarioDemo[]>([]);
  const caja = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.usuariosDemo().then(setUsuarios).catch(() => setUsuarios([]));
  }, []);

  useEffect(() => {
    if (!abierto) return;
    const cerrar = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !caja.current?.contains(e.target as Node)) {
        setAbierto(false);
      }
    };
    document.addEventListener("mousedown", cerrar);
    document.addEventListener("keydown", cerrar);
    return () => {
      document.removeEventListener("mousedown", cerrar);
      document.removeEventListener("keydown", cerrar);
    };
  }, [abierto]);

  if (!usuario) return null;
  return (
    <div className="relative" ref={caja}>
      <button
        type="button"
        onClick={() => setAbierto(!abierto)}
        aria-expanded={abierto}
        aria-haspopup="menu"
        className="flex items-center gap-2 rounded-md py-1 pl-1 pr-2 hover:bg-slate-100"
      >
        <Avatar nombre={usuario.nombre} area={usuario.area} />
        <span className="hidden text-left leading-tight md:block">
          <span className="block text-sm font-medium text-slate-900">{usuario.nombre}</span>
          <span className="block text-xs text-slate-500">{usuario.rol_nombre}</span>
        </span>
        <ChevronDown className="h-4 w-4 text-slate-400" aria-hidden />
      </button>

      {abierto && (
        <div
          role="menu"
          className="absolute right-0 z-50 mt-1 w-80 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-lg"
        >
          <div className="flex items-center gap-3 border-b border-slate-100 p-3">
            <Avatar nombre={usuario.nombre} area={usuario.area} grande />
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-slate-900">{usuario.nombre}</p>
              <p className="truncate text-xs text-slate-500">{usuario.rol_nombre}</p>
            </div>
          </div>

          <div className="border-b border-slate-100 px-3 py-2">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Permisos</p>
            <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-xs">
              {Object.entries(usuario.accesos).map(([area, a]) => (
                <div key={area} className="contents">
                  <dt className="text-slate-600">{AREAS[area] ?? area}</dt>
                  <dd className="text-right text-slate-900">
                    {nombreNivel(a.nivel)}
                    {a.transaccion && <span className="text-slate-500"> · escritura</span>}
                  </dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="max-h-64 overflow-y-auto border-b border-slate-100 py-1">
            <p className="px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Cambiar de usuario
            </p>
            {usuarios
              .filter((u) => u.username !== usuario.username)
              .map((u) => (
                <button
                  key={u.username}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAbierto(false);
                    entrar(u.username).catch(() => salir());
                  }}
                  className="flex w-full items-center gap-2.5 px-3 py-1.5 text-left hover:bg-slate-50"
                >
                  <Avatar nombre={u.nombre} area={u.area} />
                  <span className="min-w-0 leading-tight">
                    <span className="block truncate text-sm text-slate-900">{u.nombre}</span>
                    <span className="block truncate text-xs text-slate-500">{u.rol_nombre}</span>
                  </span>
                </button>
              ))}
          </div>

          <button
            type="button"
            role="menuitem"
            onClick={salir}
            className="flex w-full items-center gap-2 px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            <LogOut className="h-4 w-4" aria-hidden />
            Cerrar sesión
          </button>
        </div>
      )}
    </div>
  );
}

/** Título de la pantalla actual para la barra superior ("Ventas / Pedidos"). */
function RutaActual() {
  const { pathname } = useLocation();
  const { menu } = useSesion();
  const p = menu.find((m) => m.ruta === pathname);
  const titulo = pathname === "/transacciones" ? "Transacciones" : (p?.titulo ?? "");
  const area = p && p.area !== "general" ? AREAS[p.area] : null;
  return (
    <p className="min-w-0 truncate text-sm text-slate-500">
      {area && <span>{area} / </span>}
      <span className="font-medium text-slate-900">{titulo}</span>
    </p>
  );
}

/** Ruta que no está en el menú del rol: puede ser un enlace viejo o ajeno. */
function NoDisponible() {
  return (
    <div className="mx-auto mt-16 max-w-sm text-center">
      <p className="text-base font-medium text-slate-900">No tienes acceso a esta página</p>
      <p className="mt-1 text-sm text-slate-500">Tu rol no incluye esta pantalla.</p>
      <NavLink to="/inicio" className={`${BOTON.secundario} mt-4`}>
        Ir al inicio
      </NavLink>
    </div>
  );
}

function Aplicacion() {
  const { usuario, menu } = useSesion();
  const [chatMovil, setChatMovil] = useState(false);
  const [chatVisible, setChatVisible] = useState(true);
  const [menuMovil, setMenuMovil] = useState(false);

  // Una sugerencia del inicio abre el copiloto (el panel envía la pregunta).
  useEffect(() => {
    const abrir = () =>
      window.matchMedia("(min-width: 1024px)").matches ? setChatVisible(true) : setChatMovil(true);
    window.addEventListener(EVENTO_PREGUNTAR, abrir);
    return () => window.removeEventListener(EVENTO_PREGUNTAR, abrir);
  }, []);

  if (!usuario) return <Entrada />;

  const pantallas = menu.filter((p) => p.clave !== "inicio");

  return (
    <div className="flex h-dvh">
      {/* Barra lateral: fija en escritorio, panel deslizable en móvil. */}
      <aside
        className={`${
          menuMovil ? "fixed inset-y-0 left-0 z-50 flex shadow-xl" : "hidden"
        } w-60 shrink-0 flex-col bg-grafito-900 lg:static lg:flex lg:shadow-none`}
      >
        <div className="flex h-16 items-center justify-between px-4">
          <MarcaLateral />
          <button
            type="button"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-300 hover:bg-white/10 hover:text-white lg:hidden"
            onClick={() => setMenuMovil(false)}
            aria-label="Cerrar menú"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-3">
          <BarraLateral alElegir={() => setMenuMovil(false)} />
        </div>
        <div className="border-t border-white/10 px-4 py-3">
          <DatosSinteticos />
          <p className="mt-1 text-[11px] leading-snug text-acero">No representan cifras de TYASA.</p>
        </div>
      </aside>
      {menuMovil && (
        <div className="fixed inset-0 z-40 bg-slate-900/30 lg:hidden" onClick={() => setMenuMovil(false)} aria-hidden />
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* z-30: el encabezado crea su propio contexto de apilamiento (backdrop-blur);
            sin él, el menú de usuario quedaba debajo de las tarjetas animadas. */}
        <header className="relative z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-3 backdrop-blur lg:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <button type="button" className={`${BOTON.icono} lg:hidden`} onClick={() => setMenuMovil(true)} aria-label="Abrir menú">
              <IconoMenu className="h-5 w-5" />
            </button>
            <RutaActual />
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => (window.matchMedia("(min-width: 1024px)").matches ? setChatVisible(!chatVisible) : setChatMovil(true))}
              aria-pressed={chatVisible}
              className={`inline-flex items-center gap-2 rounded-full py-1.5 pl-1.5 pr-3.5 text-sm font-medium shadow-sm transition-colors ${
                chatVisible
                  ? "bg-grafito-900 text-white hover:bg-grafito-800"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <AvatarVera className="h-6 w-6" />
              <span>
                <span className="hidden sm:inline">Pregúntale a </span>Vera
              </span>
            </button>
            <MenuUsuario />
          </div>
        </header>

        <div className="flex min-h-0 flex-1">
          <main className="min-h-0 min-w-0 flex-1 overflow-y-auto">
            <div className="mx-auto max-w-[96rem] p-4 lg:p-8">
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
            </div>
          </main>

          {/* Una sola instancia del copiloto (la conversación no se pierde al
              ocultarlo): columna derecha en escritorio, pantalla completa en móvil. */}
          <div
            role={chatMovil ? "dialog" : undefined}
            aria-modal={chatMovil || undefined}
            aria-label={chatMovil ? "Copiloto" : undefined}
            className={[
              chatMovil ? "fixed inset-0 z-50" : "hidden",
              "lg:static lg:z-auto lg:w-[26rem] lg:shrink-0 lg:border-l lg:border-slate-200 lg:shadow-[-8px_0_24px_-16px_rgb(15_23_42/0.15)] xl:w-[30rem]",
              chatVisible ? "lg:block" : "lg:hidden",
            ].join(" ")}
          >
            <PanelChat
              alCerrar={() => (chatMovil ? setChatMovil(false) : setChatVisible(false))}
              alNavegar={() => setChatMovil(false)}
            />
          </div>
        </div>
      </div>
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
