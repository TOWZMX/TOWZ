/* ================= TOWZ CENTRAL v2.0.0 — shell (ZERO-MOCK) =================
   Barra de menú SUPERIOR: 1) Mapa TOWZ  2) Órdenes  3) Agenda
   4) Panel de Control (solo superusuario).
   A la derecha: botón de perfil con menú flotante.
   ============================================================================= */

import { useEffect, useState } from "react";
import { Map, ClipboardList, BookUser, ShieldCheck, ChevronDown, LogOut, UserRound, Activity, Wallet, Banknote, FileWarning, FileSearch } from "lucide-react";
import Login from "../central/Login";
import MapaTowz from "../central/MapaTowz";
import Ordenes from "../central/Ordenes";
import Agenda from "../central/Agenda";
import PanelControl from "../central/PanelControl";
import Perfil from "../central/Perfil";
import Efectivo from "../central/Efectivo";
import Pagos from "../central/Pagos";
import Documentos from "../central/Documentos";
import Portal from "../central/Portal";
import { apiCentral, hayApi, EVENTO_SESION_EXPIRADA } from "../services/api";
import MonitorTowz from "../central/MonitorTowz";
import { cerrarSesion, guardarUi, leerInternos, leerSesion, leerUi, tocarSesion, type Sesion } from "../central/datos";
import { emitirEvento, escucharEventos, type EventoBus } from "../utils/syncLog";
import { iniciarNotificaciones, notificar } from "../utils/notificaciones";

/* Toasts abajo-derecha */
type Toast = { id: string; texto: string; tono: "ok" | "warn" | "info" };
function toastDeEvento(e: EventoBus): Toast | null {
  const d = e.datos as Record<string, string | undefined>;
  switch (e.tipo) {
    case "disponible": return { id: e.ts, texto: `${d.chofer} (${d.unidad}) está DISPONIBLE`, tono: "ok" };
    case "no_disponible": return { id: e.ts, texto: `${d.chofer} (${d.unidad}) ya NO está disponible`, tono: "warn" };
    case "parada_inicio_combustible": return { id: e.ts, texto: `${d.chofer} se detiene a CARGAR COMBUSTIBLE (${d.tipo})`, tono: "info" };
    case "parada_inicio_tecnica": return { id: e.ts, texto: `Parada TÉCNICA de ${d.chofer}: ${d.motivo}`, tono: "info" };
    case "alerta_falla": return { id: e.ts, texto: `ALERTA DE FALLA: ${d.chofer} (${d.unidad}) — ${d.descripcion}`, tono: "warn" };
    case "reemplazo_unidad": return { id: e.ts, texto: `Unidad reemplazada en ${d.folio}: ${d.unidadAnterior} → ${d.unidadNueva} (${d.choferNuevo})`, tono: "ok" };
    case "servicio_central": return { id: e.ts, texto: `Servicio ${d.folio} creado por Central → ${d.chofer}`, tono: "ok" };
    default: return null;
  }
}

const MODULOS = [
  { id: "mapa", nombre: "Mapa TOWZ", icono: Map },
  { id: "ordenes", nombre: "Órdenes", icono: ClipboardList },
  { id: "agenda", nombre: "Agenda", icono: BookUser },
  { id: "efectivo", nombre: "Efectivo", icono: Wallet, soloServidor: true },
  { id: "pagos", nombre: "Pagos", icono: Banknote, soloServidor: true },
  { id: "documentos", nombre: "Documentos", icono: FileWarning, soloServidor: true },
  { id: "portal", nombre: "Servicios", icono: FileSearch, soloVisor: true },
  { id: "monitor", nombre: "Monitor TOWZ", icono: Activity, soloMonitor: true },
  { id: "panel", nombre: "Panel De Control", icono: ShieldCheck, soloSuper: true },
] as const;
type ModuloId = typeof MODULOS[number]["id"];

export default function Home() {
  const [sesion, setSesion] = useState<Sesion | null>(() => leerSesion());
  const [modulo, setModuloState] = useState<ModuloId>(() => (leerUi().modulo as ModuloId) || "mapa");
  const setModulo = (m: ModuloId) => { setModuloState(m); guardarUi({ modulo: m }); };
  const [menuPerfil, setMenuPerfil] = useState(false);
  const [viendoPerfil, setViendoPerfil] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [foto, setFoto] = useState("");
  const [internos, setInternos] = useState<Awaited<ReturnType<typeof leerInternos>>>([]);

  /* Carga foto de perfil */
  useEffect(() => {
    if (!sesion) return;
    try { const p = JSON.parse(localStorage.getItem("towz_central_perfiles") || "{}")[sesion.correo]; setFoto(p?.foto ?? ""); } catch { /* sin foto */ }
  }, [sesion, viendoPerfil]);

  /* Carga internos para privilegios de monitor */
  useEffect(() => {
    if (!sesion) return;
    leerInternos().then(setInternos).catch(() => setInternos([]));
  }, [sesion]);

  /* Bus compartido: toasts + notificaciones */
  useEffect(() => {
    if (!sesion) return;
    iniciarNotificaciones();
    const TIPOS = ["disponible", "no_disponible", "parada_inicio_combustible", "parada_inicio_tecnica", "alerta_falla", "reemplazo_unidad", "servicio_central"];
    const desubs = TIPOS.map(tipo => escucharEventos(tipo, "cliente", ev => {
      const t = toastDeEvento(ev);
      if (t) {
        setToasts(ts => [...ts.slice(-3), t]);
        notificar("TOWZ Central", t.texto);
        setTimeout(() => setToasts(ts => ts.filter(x => x.id !== t.id)), 6000);
      }
    }));
    return () => desubs.forEach(d => d());
  }, [sesion]);

  /* Sesión vencida en el servidor (refresco caducado): vuelve al acceso */
  useEffect(() => {
    const salir = () => { cerrarSesion(); setSesion(null); };
    window.addEventListener(EVENTO_SESION_EXPIRADA, salir);
    return () => window.removeEventListener(EVENTO_SESION_EXPIRADA, salir);
  }, []);
  /* Toca sesión en cada interacción */
  useEffect(() => {
    const tocar = () => tocarSesion();
    window.addEventListener("pointerdown", tocar);
    return () => window.removeEventListener("pointerdown", tocar);
  }, []);

  if (!sesion) return <Login onEntrar={s => { setSesion(s); emitirEvento("login", "central", { correo: s.correo, rol: s.rol }); }} />;
  const esSuper = sesion.rol === "superusuario";
  const usuarioInterno = internos.find(u => u.correo === sesion.correo);
  const puedeMonitor = esSuper || !!usuarioInterno?.monitor;

  return (
    <div className="h-screen bg-neutral-950 text-white flex flex-col overflow-hidden">
      {/* Barra de menú superior */}
      <header className="h-[68px] shrink-0 bg-neutral-900/75 backdrop-blur-md border-b border-neutral-800/70 flex items-center gap-2.5 px-6 z-[700]">
        <div className="flex items-center gap-2.5 mr-3">
          <img src="/towz-logo-sm.png" alt="TOWZ" className="w-9 h-9 object-contain drop-shadow-[0_4px_14px_rgba(255,107,0,0.35)]" />
          <p className="text-orange-500 text-xs font-black tracking-[0.3em]">CENTRAL</p>
        </div>
        {MODULOS.filter(m =>
          (sesion.visor ? "soloVisor" in m : !("soloVisor" in m)) &&
          (!("soloServidor" in m && m.soloServidor) || (hayApi && (m.id === "documentos" || sesion.rol !== "soporte"))) &&
          (!("soloSuper" in m && m.soloSuper) || esSuper) &&
          (!("soloMonitor" in m && m.soloMonitor) || puedeMonitor)
        ).map(m => (
          <button key={m.id} onClick={() => setModulo(m.id)}
            className={`h-11 px-5 rounded-2xl text-[13px] font-bold flex items-center gap-2 active:scale-95 transition ${modulo === m.id ? "bg-orange-600 text-white shadow-lg shadow-orange-600/25" : "text-neutral-400 hover:bg-neutral-800/70 hover:text-neutral-200"}`}>
            <m.icono className="w-4 h-4" /> {m.nombre}
          </button>
        ))}
        <div className="flex-1" />
        {/* Botón de PERFIL */}
        <div className="relative">
          <button onClick={() => setMenuPerfil(v => !v)}
            className="flex items-center gap-2 h-11 pl-1.5 pr-2.5 rounded-xl bg-neutral-800 border border-neutral-700 hover:border-orange-600 active:scale-95 transition">
            {foto
              ? <img src={foto} alt="" className="w-8 h-8 rounded-lg object-cover" />
              : <div className="w-8 h-8 rounded-lg bg-orange-600/20 flex items-center justify-center"><UserRound className="w-4 h-4 text-orange-400" /></div>}
            <div className="text-left leading-tight hidden sm:block">
              <p className="text-xs font-semibold text-white">{sesion.nombre}</p>
              <p className="text-[10px] text-orange-400 capitalize">{sesion.visor ? `Portal ${sesion.visor}` : sesion.rol}</p>
            </div>
            <ChevronDown className="w-3.5 h-3.5 text-neutral-500" />
          </button>
          {menuPerfil && (
            <>
              <div className="fixed inset-0 z-[710]" onClick={() => setMenuPerfil(false)} />
              <div className="absolute right-0 top-full mt-2 w-56 bg-neutral-900 border border-neutral-700 rounded-2xl shadow-2xl p-2 z-[720]">
                <p className="px-3 py-2 text-xs text-neutral-500">{sesion.correo}</p>
                <button onClick={() => { setViendoPerfil(true); setMenuPerfil(false); }}
                  className="w-full text-left px-3 py-2.5 rounded-xl text-sm text-neutral-200 hover:bg-neutral-800 active:scale-[0.98] transition">Perfil</button>
                <button onClick={() => { cerrarSesion(); if (hayApi) void apiCentral.logout(); emitirEvento("logout", "central", { correo: sesion.correo }); setSesion(null); }}
                  className="w-full text-left px-3 py-2.5 rounded-xl text-sm text-red-400 hover:bg-red-500/10 flex items-center gap-2 active:scale-[0.98] transition">
                  <LogOut className="w-4 h-4" /> Cerrar sesión</button>
              </div>
            </>
          )}
        </div>
      </header>

      {/* Contenido del módulo */}
      <main className="flex-1 min-h-0 relative">
        {sesion.visor && <Portal />}
        {!sesion.visor && modulo === "mapa" && <MapaTowz yo={sesion.correo} />}
        {!sesion.visor && modulo === "ordenes" && <Ordenes />}
        {!sesion.visor && modulo === "efectivo" && hayApi && <Efectivo />}
        {!sesion.visor && modulo === "pagos" && hayApi && <Pagos />}
        {!sesion.visor && modulo === "documentos" && hayApi && <Documentos />}
        {!sesion.visor && modulo === "agenda" && <Agenda rol={sesion.rol} yo={sesion.correo} />}
        {!sesion.visor && modulo === "monitor" && puedeMonitor && <MonitorTowz key="monitor" />}
        {!sesion.visor && modulo === "panel" && esSuper && <PanelControl yo={sesion.correo} />}
      </main>

      {/* Ventana flotante de perfil */}
      {viendoPerfil && <Perfil sesion={sesion} onActualizar={s => setSesion(s)} onCerrar={() => setViendoPerfil(false)} />}

      {/* Toasts abajo-derecha */}
      <div className="fixed bottom-5 right-5 z-[800] space-y-2 w-80">
        {toasts.map(t => (
          <div key={t.id} className={`rounded-2xl border px-4 py-3 text-xs shadow-2xl backdrop-blur-sm ${
            t.tono === "warn" ? "bg-red-950/90 border-red-700 text-red-200" : t.tono === "ok" ? "bg-green-950/90 border-green-700 text-green-200" : "bg-neutral-900/90 border-neutral-700 text-neutral-200"}`}>
            {t.texto}
          </div>
        ))}
      </div>
    </div>
  );
}
