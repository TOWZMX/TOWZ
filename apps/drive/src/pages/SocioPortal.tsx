import { useState, useEffect, useCallback, useMemo, type JSX } from "react";
import type { Usuario, UnidadFlotilla, Organizacion } from "../types/towzSchema";
import { db } from "../services/towzStorage";
import { formatTituloTowz } from "../utils/formato";
import MapaFlotilla from "../components/socio/MapaFlotilla";
import UnidadesOperadores from "../components/socio/UnidadesOperadores";
import Finanzas from "../components/socio/Finanzas";
import PerfilContratos from "../components/socio/PerfilContratos";
import AvisosDocumentos from "../components/socio/AvisosDocumentos";
import {
  Map,
  Truck,
  BarChart3,
  UserCircle,
  LogOut,
  ChevronDown,
} from "lucide-react";

type TabId = "mapa" | "unidades" | "finanzas" | "perfil";

interface SocioPortalProps {
  usuario: Usuario;
  onCerrarSesion: () => void;
  onModoOperador: () => void;
  /* El portal notifica cambios del propio usuario (foto de perfil) para que el
     avatar del header se actualice al instante */
  onUsuarioActualizado: (u: Usuario) => void;
}

const TABS: { id: TabId; label: string; icon: React.ReactNode }[] = [
  { id: "mapa", label: "mapa de mi flotilla", icon: <Map className="size-4" /> },
  { id: "unidades", label: "unidades y operadores", icon: <Truck className="size-4" /> },
  { id: "finanzas", label: "operaciones y finanzas", icon: <BarChart3 className="size-4" /> },
  { id: "perfil", label: "perfil y contratos", icon: <UserCircle className="size-4" /> },
];

export default function SocioPortal({
  usuario,
  onCerrarSesion,
  onModoOperador,
  onUsuarioActualizado,
}: SocioPortalProps): JSX.Element {
  const [tabActiva, setTabActiva] = useState<TabId>("mapa");
  const [menuPerfilAbierto, setMenuPerfilAbierto] = useState(false);
  const [logoOk, setLogoOk] = useState(true);
  const [organizacion, setOrganizacion] = useState<Organizacion | null>(null);
  const [unidades, setUnidades] = useState<UnidadFlotilla[]>([]);
  const [operadores, setOperadores] = useState<Usuario[]>([]);
  const [cargando, setCargando] = useState(true);
  /* TEMA: oscuro FIJO — la variante clara no funcionaba y se retiró por
     decisión del producto (v23d). No hay toggle en ninguna parte del portal. */

  /* Cargar datos */
  const cargarDatos = useCallback(async () => {
    if (!usuario.organizacion_id) {
      setCargando(false);
      return;
    }
    setCargando(true);
    try {
      const [org, uns, ops] = await Promise.all([
        db.catalogos.organizaciones.obtener(usuario.organizacion_id),
        db.unidades.listarPorOrganizacion(usuario.organizacion_id),
        db.usuarios.listarPorOrganizacion(usuario.organizacion_id),
      ]);
      setOrganizacion(org ?? null);
      setUnidades(uns);
      setOperadores(ops);
    } catch {
      setOrganizacion(null);
      setUnidades([]);
      setOperadores([]);
    } finally {
      setCargando(false);
    }
  }, [usuario.organizacion_id]);

  useEffect(() => {
    cargarDatos();
  }, [cargarDatos]);

  const operadoresChild = useMemo(
    () => operadores.filter((u) => u.rol === "operador"),
    [operadores]
  );

  /* Cerrar menú de perfil al hacer click fuera */
  useEffect(() => {
    if (!menuPerfilAbierto) return;
    const handler = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      if (!target.closest("[data-menu-perfil]")) setMenuPerfilAbierto(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [menuPerfilAbierto]);

  const contenido = useMemo(() => {
    switch (tabActiva) {
      case "mapa":
        return (
          <MapaFlotilla
            usuario={usuario}
            unidades={unidades}
            operadores={operadoresChild}
          />
        );
      case "unidades":
        return (
          <UnidadesOperadores
            usuario={usuario}
            unidades={unidades}
            operadores={operadoresChild}
            organizacion={organizacion}
            onActualizarUnidades={cargarDatos}
            onActualizarOperadores={cargarDatos}
            onModoOperador={onModoOperador}
          />
        );
      case "finanzas":
        return (
          <Finanzas
            unidades={unidades}
            operadores={operadoresChild}
            organizacion={organizacion}
          />
        );
      case "perfil":
        return (
          <PerfilContratos
            usuario={usuario}
            organizacion={organizacion}
            onUsuarioActualizado={onUsuarioActualizado}
          />
        );
      default:
        return null;
    }
  }, [tabActiva, usuario, unidades, operadoresChild, organizacion, cargarDatos, onModoOperador, onUsuarioActualizado]);

  return (
    <div className="h-[100dvh] flex flex-col bg-[#0a0a0a] text-white overflow-hidden">
      {/* ===== HEADER ===== — z-[1100]: Leaflet pinta sus paneles hasta
          z-1000 y TAPABA el dropdown del usuario en la pestaña del mapa
          (clics caían en el mapa). El header siempre por encima */}
      <header className="shrink-0 h-16 border-b border-neutral-800 bg-neutral-900/95 flex items-center justify-between px-5 z-[1100]">
        {/* Logo + Nombre — "DRIVE" SIEMPRE visible (imagen o texto) */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            {logoOk && (
              <img
                src="/towz-logo.png"
                alt="TOWZ"
                className="h-8 w-auto object-contain"
                onError={() => setLogoOk(false)}
              />
            )}
            {!logoOk && (
              <span className="font-black text-lg tracking-tight text-white">TOWZ</span>
            )}
            <span className="font-black text-lg tracking-tight text-[#FF6B00]">DRIVE</span>
          </div>
          {organizacion && (
            <span className="hidden md:inline text-neutral-400 text-sm border-l border-neutral-700 pl-3 ml-1 truncate max-w-[300px]">
              {organizacion.nombre_comercial}
            </span>
          )}
        </div>

        {/* Tabs en desktop */}
        <nav className="hidden md:flex items-center gap-1">
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTabActiva(t.id)}
              className={`flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm font-medium transition ${
                tabActiva === t.id
                  ? "bg-[#FF6B00] text-neutral-950"
                  : "text-neutral-400 hover:text-white hover:bg-neutral-800"
              }`}
            >
              {t.icon}
              {formatTituloTowz(t.label)}
            </button>
          ))}
        </nav>

        {/* Menú de perfil */}
        <div className="relative" data-menu-perfil>
          <button
            onClick={() => setMenuPerfilAbierto((v) => !v)}
            className="flex items-center gap-2 px-3 py-2 rounded-xl hover:bg-neutral-800 transition text-sm"
          >
            <div className="size-8 rounded-full bg-[#FF6B00]/20 flex items-center justify-center text-[#FF6B00] font-bold text-sm overflow-hidden">
              {usuario.avatar_url ? (
                <img src={usuario.avatar_url} alt={usuario.nombre_pila} className="size-full object-cover" />
              ) : (
                usuario.nombre_pila.charAt(0)
              )}
            </div>
            <span className="hidden sm:inline text-neutral-300">{usuario.nombre_pila}</span>
            <ChevronDown className="size-4 text-neutral-500" />
          </button>

          {menuPerfilAbierto && (
            <div className="absolute right-0 top-full mt-2 w-56 rounded-2xl bg-neutral-900 border border-neutral-800 shadow-2xl overflow-hidden z-[1101]">
              <div className="p-3 border-b border-neutral-800">
                <p className="text-white font-medium text-sm">{usuario.nombre_pila} {usuario.apellidos}</p>
                <p className="text-neutral-500 text-xs">{usuario.correo}</p>
              </div>
              <div className="p-2 space-y-1">
                <button
                  onClick={() => {
                    setTabActiva("perfil");
                    setMenuPerfilAbierto(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-sm text-neutral-300 hover:bg-neutral-800 hover:text-white transition"
                >
                  <UserCircle className="size-4" />
                  {formatTituloTowz("perfil y contratos")}
                </button>
                {/* Cambio de interfaz socio → conductor (MODO B): el socio opera
                    su propia unidad; el regreso se hace desde el perfil del
                    conductor ("Volver al Portal de Socio") */}
                {usuario.es_operador_activo && (
                  <button
                    onClick={() => {
                      setMenuPerfilAbierto(false);
                      onModoOperador();
                    }}
                    className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-sm text-[#FF6B00] hover:bg-[#FF6B00]/10 transition font-medium"
                  >
                    <Truck className="size-4" />
                    {formatTituloTowz("cambiar a conductor")}
                  </button>
                )}
                <div className="border-t border-neutral-800 my-1" />
                <button
                  onClick={() => {
                    setMenuPerfilAbierto(false);
                    onCerrarSesion();
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-sm text-red-400 hover:bg-red-500/10 transition"
                >
                  <LogOut className="size-4" />
                  {formatTituloTowz("cerrar sesión")}
                </button>
              </div>
            </div>
          )}
        </div>
      </header>
      <AvisosDocumentos />

      {/* ===== CONTENIDO ===== */}
      <main className="flex-1 overflow-hidden relative">
        {cargando ? (
          <div className="h-full flex items-center justify-center">
            <div className="text-center space-y-3">
              <div className="size-10 border-2 border-neutral-700 border-t-[#FF6B00] rounded-full animate-spin mx-auto" />
              <p className="text-neutral-400 text-sm">{formatTituloTowz("cargando portal del socio...")}</p>
            </div>
          </div>
        ) : tabActiva === "mapa" ? (
          /* El mapa necesita altura completa SIN scroll (Leaflet lo maneja) */
          <div className="h-full animate-in fade-in duration-300">
            {contenido}
          </div>
        ) : (
          /* FIX v23d: las pestañas de contenido (Unidades, Finanzas, Perfil)
             SCROLLEAN — antes el main overflow-hidden las cortaba sin poder
             navegar hacia abajo */
          <div className="h-full overflow-y-auto animate-in fade-in duration-300">
            {contenido}
          </div>
        )}
      </main>

      {/* ===== BARRA INFERIOR MÓVIL ===== (z-[1100]: misma razón que el header — Leaflet) */}
      <nav className="md:hidden shrink-0 h-16 border-t border-neutral-800 bg-neutral-900/95 flex items-center justify-around z-[1100]">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTabActiva(t.id)}
            className={`flex flex-col items-center gap-0.5 px-2 py-1 rounded-lg transition ${
              tabActiva === t.id ? "text-[#FF6B00]" : "text-neutral-500"
            }`}
          >
            {t.icon}
            <span className="text-[10px] font-medium leading-tight">{formatTituloTowz(t.label)}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}
