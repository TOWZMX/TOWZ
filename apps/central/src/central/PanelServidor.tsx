/* ================= PANEL DE CONTROL · USUARIOS Y LOGS (conectados al servidor) =================
   Usuarios internos de Central (superusuario, administrador, servicio al cliente, consultor) y la bitácora de auditoría. */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, Plus, Search, X } from "lucide-react";
import { ApiError, apiCentral, type LogApi, type SugerenciaApi_, type UsuarioStaffApi } from "../services/api";
import { Caja, Toggle } from "./PanelUi";

const ROLES: [string, string][] = [
  ["superusuario", "Superusuario"], ["admin", "Administrador"], ["servicio_cliente", "Servicio al cliente"], ["consultor", "Consultor"],
];
const NOMBRE_ROL = Object.fromEntries(ROLES);
const MENSAJES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.", sin_permiso: "No tienes permiso para cambiar a este usuario.",
  no_puedes_cambiar_tu_propio_rol_o_estado: "No puedes cambiar tu propio rol ni desactivar tu propia cuenta.",
};
function mensaje(e: unknown): string {
  if (!(e instanceof ApiError)) return "No se pudo completar.";
  const d = e.detalle as Record<string, unknown> | null;
  const campo = d && typeof d === "object" ? Object.values(d).flat().find(x => typeof x === "string") : undefined;
  if (e.status === 403 && !MENSAJES[e.codigo]) return "Solo un administrador puede hacer esto.";
  return MENSAJES[e.codigo] ?? (typeof campo === "string" ? campo : `No se pudo completar (${e.codigo}).`);
}

/* ================= USUARIOS ================= */
type Modal = { modo: "agregar" | "editar"; u?: UsuarioStaffApi } | null;

export function TabUsuariosApi({ yo }: { yo: string }) {
  const [usuarios, setUsuarios] = useState<UsuarioStaffApi[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const [modal, setModal] = useState<Modal>(null);
  const [f, setF] = useState({ nombre_pila: "", apellidos: "", correo: "", telefono: "", rol: "servicio_cliente", monitor: false, activo: true });
  const [guardando, setGuardando] = useState(false);

  const cargar = useCallback(() => apiCentral.usuariosStaff().then(u => { setUsuarios(u); setError(""); }).catch(e => setError(mensaje(e))), []);
  useEffect(() => { void cargar(); }, [cargar]);

  const abrir = (modo: "agregar" | "editar", u?: UsuarioStaffApi) => {
    setError(""); setAviso("");
    setF({ nombre_pila: u?.nombre_pila ?? "", apellidos: u?.apellidos ?? "", correo: u?.correo ?? "", telefono: u?.telefono ?? "", rol: u?.rol ?? "servicio_cliente", monitor: !!u?.acceso_portal_viewer, activo: u?.activo ?? true });
    setModal({ modo, u });
  };
  const guardar = async () => {
    if (!modal) return;
    setGuardando(true); setError("");
    try {
      if (modal.modo === "agregar") {
        const r = await apiCentral.crearUsuario({ correo: f.correo.trim(), nombre_pila: f.nombre_pila.trim(), apellidos: f.apellidos.trim(), telefono: f.telefono.trim(), rol: f.rol, acceso_portal_viewer: f.monitor });
        setAviso(r.invitacion_enviada
          ? `Cuenta creada. Se envió una invitación a ${r.correo} para que cree su contraseña.`
          : `Cuenta creada para ${r.correo}, pero el correo del sistema todavía no está configurado: no se envió la invitación y esa persona aún no puede entrar.`);
      } else if (modal.u) {
        await apiCentral.actualizarUsuario(modal.u.id, { nombre_pila: f.nombre_pila.trim(), apellidos: f.apellidos.trim(), telefono: f.telefono.trim(), rol: f.rol, acceso_portal_viewer: f.monitor, activo: f.activo });
        setAviso("Cambios guardados.");
      }
      setModal(null); await cargar();
    } catch (e) { setError(mensaje(e)); } finally { setGuardando(false); }
  };
  const enviarEnlace = async (u: UsuarioStaffApi) => {
    setError(""); setAviso("");
    try { await apiCentral.enlacePassword(u.correo); setAviso(`Se pidió el enlace para crear contraseña de ${u.correo}. Solo llega si el correo del sistema está configurado.`); }
    catch (e) { setError(mensaje(e)); }
  };

  const filtrados = useMemo(() => (usuarios ?? []).filter(u => !q.trim() || (`${u.nombre_pila} ${u.apellidos} ${u.correo}`).toLowerCase().includes(q.toLowerCase())), [usuarios, q]);
  const campo = "mt-1 w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600";
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <div className="relative flex-1 min-w-52">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Buscar usuario por nombre o correo…" className="w-full h-10 rounded-xl bg-neutral-900 border border-neutral-800 pl-9 pr-3 text-sm text-white focus:outline-none focus:border-orange-600" />
        </div>
        <button onClick={() => abrir("agregar")} className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Plus className="w-4 h-4" /> Agregar usuario</button>
      </div>
      {aviso && <p className={`text-xs ${aviso.includes("no se envió") ? "text-amber-300" : "text-green-400"}`}>{aviso}</p>}
      {error && !modal && <p className="text-red-400 text-sm">{error}</p>}
      {usuarios === null && !error && <p className="text-neutral-500 text-sm">Cargando usuarios…</p>}
      {usuarios && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-neutral-500 text-[11px] border-b border-neutral-800">
              {["Nombre", "Correo", "Teléfono", "Rol", "Estado", "Acciones"].map(h => <th key={h} className="px-4 py-3 font-medium">{h}</th>)}
            </tr></thead>
            <tbody>
              {filtrados.map(u => (
                <tr key={u.id} className="border-b border-neutral-800/60 hover:bg-neutral-800/40">
                  <td className="px-4 py-2.5 text-neutral-200 text-xs font-semibold">{`${u.nombre_pila} ${u.apellidos}`.trim()}{u.correo === yo ? " (tú)" : ""}</td>
                  <td className="px-4 py-2.5 text-neutral-400 text-xs">{u.correo}</td>
                  <td className="px-4 py-2.5 text-neutral-400 text-xs">{u.telefono || "—"}</td>
                  <td className="px-4 py-2.5"><span className={`text-[10px] px-2 py-1 rounded-full border font-semibold ${u.rol === "admin" || u.rol === "superusuario" ? "bg-orange-500/20 text-orange-300 border-orange-500/40" : "bg-neutral-800 text-neutral-300 border-neutral-700"}`}>{NOMBRE_ROL[u.rol] ?? u.rol}</span></td>
                  <td className="px-4 py-2.5"><span className={`flex items-center gap-1.5 text-[11px] ${u.activo ? "text-green-300" : "text-neutral-500"}`}><span className={`w-2 h-2 rounded-full ${u.activo ? "bg-green-400" : "bg-neutral-600"}`} />{u.activo ? "Activo" : "Desactivado"}</span></td>
                  <td className="px-4 py-2.5">
                    <div className="flex gap-1.5">
                      <button onClick={() => abrir("editar", u)} className="h-8 px-2.5 rounded-lg bg-neutral-800 border border-neutral-700 text-neutral-300 text-[11px] active:scale-95 transition">Editar</button>
                      <button onClick={() => enviarEnlace(u)} className="h-8 px-2.5 rounded-lg bg-neutral-800 border border-amber-700/50 text-amber-300 text-[11px] active:scale-95 transition">Enlace de contraseña</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {filtrados.length === 0 && <p className="p-6 text-center text-neutral-500 text-sm">Ningún usuario coincide con la búsqueda.</p>}
        </div>
      )}
      {modal && (
        <div className="fixed inset-0 z-[900] flex items-center justify-center bg-black/60" onClick={() => setModal(null)}>
          <div className="w-[420px] max-w-[92vw] max-h-[86vh] overflow-y-auto bg-neutral-900 border border-neutral-700 rounded-2xl shadow-2xl p-5 space-y-3" onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <p className="text-white font-bold">{modal.modo === "agregar" ? "Agregar usuario" : "Editar usuario"}</p>
              <button onClick={() => setModal(null)} className="active:scale-95 transition"><X className="w-4 h-4 text-neutral-500" /></button>
            </div>
            {error && <p className="text-red-400 text-xs">{error}</p>}
            <label className="block"><span className="text-neutral-400 text-xs">Nombre</span><input value={f.nombre_pila} onChange={e => setF({ ...f, nombre_pila: e.target.value })} className={campo} /></label>
            <label className="block"><span className="text-neutral-400 text-xs">Apellidos</span><input value={f.apellidos} onChange={e => setF({ ...f, apellidos: e.target.value })} className={campo} /></label>
            <label className="block"><span className="text-neutral-400 text-xs">Correo electrónico</span><input value={f.correo} onChange={e => setF({ ...f, correo: e.target.value })} disabled={modal.modo === "editar"} className={`${campo} disabled:opacity-60`} /></label>
            <label className="block"><span className="text-neutral-400 text-xs">Teléfono</span><input value={f.telefono} onChange={e => setF({ ...f, telefono: e.target.value })} className={campo} /></label>
            <label className="block"><span className="text-neutral-400 text-xs">Rol</span>
              <select value={f.rol} onChange={e => setF({ ...f, rol: e.target.value })} className={campo}>{ROLES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <div className="flex items-center gap-3">
              <Toggle on={f.monitor} onClick={() => setF({ ...f, monitor: !f.monitor })} />
              <div><p className="text-neutral-200 text-xs font-semibold">Acceso al Monitor TOWZ</p><p className="text-neutral-500 text-[10px]">Puede ver el mapa de control en vivo.</p></div>
            </div>
            {modal.modo === "editar" && (
              <div className="flex items-center gap-3">
                <Toggle on={f.activo} onClick={() => setF({ ...f, activo: !f.activo })} />
                <div><p className="text-neutral-200 text-xs font-semibold">Cuenta activa</p><p className="text-neutral-500 text-[10px]">Si la desactivas, esa persona ya no puede entrar.</p></div>
              </div>
            )}
            {modal.modo === "agregar" && <p className="text-neutral-500 text-[11px]">No se escribe contraseña: la persona recibe un correo para crear la suya.</p>}
            <button onClick={guardar} disabled={guardando || !f.nombre_pila.trim() || !f.correo.trim()} className="w-full h-11 rounded-xl bg-orange-600 disabled:bg-neutral-800 disabled:text-neutral-600 text-white text-sm font-bold active:scale-95 transition">
              {guardando ? "Guardando…" : modal.modo === "agregar" ? "Guardar usuario" : "Guardar cambios"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ================= LOGS ================= */
const linea = (l: LogApi) => {
  const d = Object.keys(l.detalle ?? {}).length ? ` ${JSON.stringify(l.detalle)}` : "";
  const cuando = new Date(l.ts).toLocaleString("es-MX", { dateStyle: "short", timeStyle: "medium" });
  return `${cuando} · ${l.usuario || "sistema"}${l.rol ? ` (${l.rol})` : ""} · ${l.app} · ${l.accion}${l.folio ? ` · ${l.folio}` : ""}${l.placa ? ` · ${l.placa}` : ""}${d}`;
};

export function TabLogsApi() {
  const [q, setQ] = useState("");
  const [buscar, setBuscar] = useState("");
  const [logs, setLogs] = useState<LogApi[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { const t = setTimeout(() => setBuscar(q.trim()), 400); return () => clearTimeout(t); }, [q]);
  const cargar = useCallback(() => apiCentral.logs(buscar).then(l => { setLogs(l); setError(""); }).catch(e => setError(mensaje(e))), [buscar]);
  useEffect(() => { void cargar(); }, [cargar]);
  const texto = (logs ?? []).map(linea).join("\n");
  const exportar = () => {
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([texto], { type: "text/plain;charset=utf-8" })); a.download = "towz_logs.txt"; a.click(); URL.revokeObjectURL(a.href);
  };
  return (
    <Caja titulo="Logs Del Sistema" desc="Bitácora de auditoría: cambios de tarifas y condiciones, pagos, usuarios, reembolsos. Lo más reciente primero; no se puede borrar ni editar.">
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Filtrar por acción, usuario o folio…" className="w-full h-10 rounded-xl bg-neutral-800 border border-neutral-700 pl-9 pr-3 text-sm text-white focus:outline-none focus:border-orange-600" />
        </div>
        <button onClick={cargar} className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold active:scale-95 transition">Actualizar</button>
        <button onClick={exportar} disabled={!texto} className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition disabled:opacity-50"><Download className="w-4 h-4" /> Exportar</button>
      </div>
      {error && <p className="text-red-400 text-sm">{error}</p>}
      <pre className="bg-neutral-950 border border-neutral-800 rounded-xl p-3 text-[10px] text-neutral-400 max-h-[50vh] overflow-y-auto whitespace-pre-wrap">{logs === null ? "Cargando…" : texto || "Sin eventos registrados."}</pre>
      {logs && logs.length >= 400 && <p className="text-neutral-600 text-[10px]">Se muestran los 400 más recientes; usa el filtro para encontrar otros.</p>}
    </Caja>
  );
}

/* ================= BUZÓN DE SUGERENCIAS ================= */
export function TabBuzonApi() {
  const [datos, setDatos] = useState<SugerenciaApi_ | null>(null);
  const [soloNuevas, setSoloNuevas] = useState(false);
  const [error, setError] = useState("");
  const cargar = useCallback(() => apiCentral.sugerencias(soloNuevas ? false : undefined).then(d => { setDatos(d); setError(""); })
    .catch(e => setError(e instanceof ApiError && e.status === 403 ? "Solo el superusuario puede leer el buzón." : mensaje(e))), [soloNuevas]);
  useEffect(() => { void cargar(); }, [cargar]);
  const marcar = (id: string) => apiCentral.sugerenciaLeida(id).then(cargar).catch(e => setError(mensaje(e)));
  return (
    <Caja titulo="Buzón De Sugerencias" desc="Lo que los usuarios dejan desde su menú de perfil. Solo lo lee el superusuario.">
      <div className="flex items-center gap-3">
        <button onClick={() => setSoloNuevas(v => !v)} className={`h-9 px-3.5 rounded-xl text-xs font-bold border active:scale-95 transition ${soloNuevas ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-800 border-neutral-700 text-neutral-300"}`}>Solo sin leer</button>
        <button onClick={cargar} className="h-9 px-3.5 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold active:scale-95 transition">Actualizar</button>
        {datos && <span className="text-neutral-500 text-xs">{datos.no_leidas} sin leer</span>}
      </div>
      {error && <p className="text-red-400 text-sm">{error}</p>}
      {datos && datos.resultados.length === 0 && (
        <div className="text-center py-6">
          <p className="text-neutral-400 text-sm font-semibold">Buzón vacío</p>
          <p className="text-neutral-600 text-xs mt-1">Los usuarios pueden enviar sugerencias desde su perfil.</p>
        </div>
      )}
      <div className="space-y-2 max-h-[60vh] overflow-y-auto">
        {(datos?.resultados ?? []).map(s => (
          <div key={s.id} className={`border rounded-xl px-3 py-2.5 ${s.leida ? "bg-neutral-900 border-neutral-800" : "bg-neutral-800/60 border-orange-600/40"}`}>
            <p className="text-neutral-200 text-xs whitespace-pre-wrap">{s.texto}</p>
            <div className="flex items-center justify-between gap-2 mt-1.5">
              <p className="text-neutral-600 text-[10px]">{s.usuario.nombre || s.usuario.correo} · {s.usuario.correo} · {new Date(s.creado_en).toLocaleString("es-MX")}</p>
              {s.leida
                ? <span className="text-neutral-600 text-[10px]">Leída</span>
                : <button onClick={() => void marcar(s.id)} className="text-orange-400 text-[11px] font-bold active:scale-95">Marcar como leída</button>}
            </div>
          </div>
        ))}
      </div>
    </Caja>
  );
}
