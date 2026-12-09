/* ================= LOGIN — TOWZ CENTRAL v2.0.0 (ZERO-MOCK) =================
   Login contra db.usuarios (adapter IndexedDB). Sin mocks.
   ============================================================================= */

import { apiCentral, ApiError, hayApi } from "../services/api";
import { useState } from "react";
import { Eye, EyeOff, Lock, Mail } from "lucide-react";
import { db } from "../services/towzStorage";
import { guardarSesion, LLAVE_RECORDAR, type Sesion } from "./datos";

export default function Login({ onEntrar }: { onEntrar: (s: Sesion) => void }) {
  const [correo, setCorreo] = useState(() => localStorage.getItem(LLAVE_RECORDAR) ?? "");
  const [password, setPassword] = useState("");
  const [ver, setVer] = useState(false);
  const [recordar, setRecordar] = useState(true);
  const [noCerrar, setNoCerrar] = useState(false);
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(false);

  const restablecer = async () => {
    setCargando(true);
    setError("");
    try {
      localStorage.clear();
      sessionStorage.clear();
      await new Promise<void>((resolve) => {
        const req = indexedDB.deleteDatabase("TOWZ_ECOSYSTEM_DB");
        req.onsuccess = () => resolve();
        req.onerror = () => resolve();
        req.onblocked = () => resolve();
      });
    } finally {
      window.location.reload();
    }
  };

  const [avisoOlvido, setAvisoOlvido] = useState(false);
  const olvide = async () => {
    const c = correo.trim().toLowerCase();
    if (!/^\S+@\S+\.\S+$/.test(c)) { setError("Escribe tu correo arriba y vuelve a tocar «¿Olvidaste tu contraseña?»."); return; }
    setCargando(true); setError(""); setAvisoOlvido(false);
    try { await apiCentral.enlacePassword(c); setAvisoOlvido(true); }
    catch { setError("No se pudo enviar el enlace. Revisa tu conexión e intenta de nuevo."); }
    finally { setCargando(false); }
  };

  const entrar = async () => {
    setError("");
    setCargando(true);
    const c = correo.trim().toLowerCase();
    const p = password.trim(); // evita rechazos por espacios invisibles al copiar/pegar
    try {
      if (hayApi) {
        // Con servidor: la cuenta y la contraseña las valida el backend
        try {
          const u = await apiCentral.login(c, p);
          if (recordar) localStorage.setItem(LLAVE_RECORDAR, c); else localStorage.removeItem(LLAVE_RECORDAR);
          const s: Sesion = {
            correo: u.correo, nombre: `${u.nombre_pila} ${u.apellidos}`.trim(),
            rol: u.rol === "superusuario" ? "superusuario" : u.rol === "admin" ? "administrador" : "soporte",
            ultActividad: Date.now(), persistir: noCerrar,
            visor: u.rol === "viewer_gobierno" ? "gobierno" : u.rol === "viewer_empresa" ? "empresa" : undefined,
          };
          guardarSesion(s);
          onEntrar(s);
        } catch (e) {
          const cod = e instanceof ApiError ? e.codigo : "";
          setError(cod === "credenciales_invalidas" ? "Correo o contraseña incorrectos."
            : cod === "app_no_permitida" || cod === "sin_acceso_app" ? "Esta cuenta no tiene acceso a TOWZ Central."
            : cod === "sin_conexion" ? "Sin conexión con el servidor. Revisa tu internet."
            : "No se pudo iniciar sesión.");
        }
        return;
      }
      let usuarios = await db.usuarios.listar();
      if (usuarios.length === 0) {
        /* La semilla corre al cargar el módulo, pero si el usuario fue más rápido
           que IndexedDB (o el seed quedó a medias), la forzamos aquí y reintentamos. */
        await db.init().catch(() => { /* silencio: el reintento de abajo decide */ });
        usuarios = await db.usuarios.listar();
      }
      const u = usuarios.find(x => x.correo.toLowerCase() === c && x.activo);
      if (!u) {
        setError(usuarios.length === 0
          ? "Este navegador aún no tiene cuentas registradas. Toca «Restablecer Acceso» para inicializar la base."
          : "No existe ninguna cuenta activa con ese correo en este navegador.");
        return;
      }
      if (u.password_hash === p) {
        if (recordar) localStorage.setItem(LLAVE_RECORDAR, c); else localStorage.removeItem(LLAVE_RECORDAR);
        const s: Sesion = {
          correo: u.correo,
          nombre: `${u.nombre_pila} ${u.apellidos}`.trim(),
          rol: u.rol === "superusuario" ? "superusuario" : u.rol === "admin" ? "administrador" : "soporte",
          ultActividad: Date.now(),
          persistir: noCerrar,
        };
        guardarSesion(s);
        onEntrar(s);
        return;
      }
      setError("La cuenta existe, pero la contraseña no coincide. Revísala o toca «Restablecer Acceso» para sincronizarla con el servidor.");
    } catch {
      setError("No se pudo conectar a la base de datos local. Intenta recargar la página.");
    } finally {
      setCargando(false);
    }
  };

  return (
    <div className="min-h-screen bg-neutral-950 flex">
      {/* Mitad izquierda — gráfico de marca */}
      <div className="hidden lg:flex w-1/2 relative overflow-hidden items-center justify-center bg-neutral-950">
        <svg className="absolute inset-0 w-full h-full" preserveAspectRatio="xMidYMid slice" viewBox="0 0 800 900">
          <defs>
            <radialGradient id="halo" cx="50%" cy="42%" r="65%">
              <stop offset="0%" stopColor="#FF6B00" stopOpacity="0.14" />
              <stop offset="60%" stopColor="#FF6B00" stopOpacity="0.04" />
              <stop offset="100%" stopColor="#FF6B00" stopOpacity="0" />
            </radialGradient>
            <linearGradient id="ruta" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#FF6B00" stopOpacity="0.9" />
              <stop offset="100%" stopColor="#FFB37A" stopOpacity="0.35" />
            </linearGradient>
          </defs>
          <rect width="800" height="900" fill="url(#halo)" />
          {Array.from({ length: 12 }).map((_, i) => (
            <line key={`v${i}`} x1={i * 72} y1="0" x2={i * 72 - 120} y2="900" stroke="#262626" strokeWidth="1" />
          ))}
          {Array.from({ length: 14 }).map((_, i) => (
            <line key={`h${i}`} x1="0" y1={i * 68} x2="800" y2={i * 68 - 60} stroke="#262626" strokeWidth="1" />
          ))}
          <path d="M 90 760 C 220 640, 180 520, 330 470 S 520 380, 560 240 S 690 140, 730 90"
            fill="none" stroke="url(#ruta)" strokeWidth="5" strokeLinecap="round" strokeDasharray="14 12" />
          <circle cx="90" cy="760" r="10" fill="#22c55e" />
          <circle cx="90" cy="760" r="18" fill="none" stroke="#22c55e" strokeOpacity="0.4" strokeWidth="2" />
          <circle cx="730" cy="90" r="10" fill="#ef4444" />
          <circle cx="730" cy="90" r="18" fill="none" stroke="#ef4444" strokeOpacity="0.4" strokeWidth="2" />
          <circle cx="330" cy="470" r="6" fill="#FF6B00" />
          <circle cx="560" cy="240" r="6" fill="#FF6B00" />
        </svg>
        <div className="relative z-10 flex flex-col items-center px-12">
          <img src="/towz-logo-lg.png" alt="TOWZ" className="w-72 xl:w-96 drop-shadow-[0_18px_50px_rgba(255,107,0,0.28)]" />
          <p className="text-3xl xl:text-4xl font-black text-orange-500 tracking-[0.35em] mt-6">CENTRAL</p>
          <p className="text-neutral-500 text-sm mt-4 text-center max-w-xs leading-relaxed">
            Centro de operación TOWZ — mapa en vivo, órdenes, agenda y control total de la plataforma.
          </p>
        </div>
      </div>

      {/* Mitad derecha — inicio de sesión */}
      <div className="flex-1 flex items-center justify-center p-8 lg:border-l lg:border-neutral-900">
        <div className="w-full max-w-sm">
          <div className="lg:hidden text-center mb-8">
            <img src="/towz-logo.png" alt="TOWZ" className="w-20 mx-auto" />
            <p className="text-xl font-black text-orange-500 tracking-[0.3em] mt-2">CENTRAL</p>
          </div>
          <p className="text-white text-2xl font-bold tracking-tight">Iniciar Sesión</p>
          <p className="text-neutral-500 text-sm mt-1 mb-8">Bienvenido de vuelta. Accede con tu cuenta de operación.</p>
          <div className="space-y-5">
            <label className="block">
              <span className="text-neutral-400 text-xs font-semibold">Correo Electrónico</span>
              <div className="mt-1.5 flex items-center gap-2.5 h-13 py-3.5 rounded-2xl bg-neutral-900 border border-neutral-800 px-4 focus-within:border-orange-600 transition">
                <Mail className="w-4 h-4 text-neutral-500 shrink-0" />
                <input type="email" value={correo} onChange={e => setCorreo(e.target.value)} placeholder="tucorreo@towz.mx"
                  className="flex-1 bg-transparent text-white text-sm placeholder:text-neutral-600 focus:outline-none" />
              </div>
            </label>
            <label className="block">
              <span className="text-neutral-400 text-xs font-semibold">Contraseña</span>
              <div className="mt-1.5 flex items-center gap-2.5 h-13 py-3.5 rounded-2xl bg-neutral-900 border border-neutral-800 px-4 focus-within:border-orange-600 transition">
                <Lock className="w-4 h-4 text-neutral-500 shrink-0" />
                <input type={ver ? "text" : "password"} value={password} onChange={e => setPassword(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter") entrar(); }} placeholder="••••••••"
                  className="flex-1 bg-transparent text-white text-sm placeholder:text-neutral-600 focus:outline-none" />
                <button onClick={() => setVer(v => !v)} title={ver ? "Ocultar contraseña" : "Mostrar contraseña"} className="shrink-0 active:scale-95 transition">
                  {ver ? <EyeOff className="w-4 h-4 text-neutral-400" /> : <Eye className="w-4 h-4 text-neutral-400" />}
                </button>
              </div>
            </label>
            <div className="flex items-center justify-between text-xs pt-1">
              <label className="flex items-center gap-2 text-neutral-400 cursor-pointer select-none">
                <input type="checkbox" checked={recordar} onChange={e => setRecordar(e.target.checked)} className="accent-orange-600 w-4 h-4" />
                Recordar Usuario
              </label>
              <label className="flex items-center gap-2 text-neutral-400 cursor-pointer select-none" title="Si no se marca, la sesión se cierra tras 7 días de inactividad">
                <input type="checkbox" checked={noCerrar} onChange={e => setNoCerrar(e.target.checked)} className="accent-orange-600 w-4 h-4" />
                No Cerrar Sesión
              </label>
            </div>
            {error && <p className="text-red-400 text-xs bg-red-500/10 border border-red-500/30 rounded-xl px-3 py-2">{error}</p>}
            {avisoOlvido && !error && <p className="text-green-400 text-xs bg-green-500/10 border border-green-500/30 rounded-xl px-3 py-2">Si la cuenta existe, te enviamos un enlace para crear una contraseña nueva. Revisa tu correo.</p>}
            {hayApi && (
              <button type="button" onClick={olvide} disabled={cargando}
                className="text-neutral-400 hover:text-orange-400 text-xs underline underline-offset-2 transition disabled:opacity-40">¿Olvidaste tu contraseña?</button>
            )}
            <button onClick={entrar} disabled={cargando}
              className="w-full h-13 py-3.5 rounded-2xl bg-orange-600 hover:bg-orange-500 disabled:bg-neutral-800 disabled:text-neutral-500 text-white font-bold text-sm shadow-lg shadow-orange-600/25 active:scale-[0.98] transition">
              {cargando ? "Verificando…" : "Iniciar Sesión"}
            </button>
            <p className="text-neutral-600 text-[10px] text-center pt-2">Sin marcar "No Cerrar Sesión", la sesión expira tras 7 días de inactividad (solo la sesión, tu cuenta permanece).</p>
            <button onClick={restablecer} disabled={cargando}
              className="w-full text-neutral-500 hover:text-orange-400 text-[10px] text-center underline underline-offset-2 transition disabled:opacity-40">
              Restablecer Acceso (limpia datos locales de versiones anteriores)
            </button>
            <p className="text-neutral-700 text-[9px] text-center font-mono">TOWZ Central v2.1.3 · SCHEMA 2.0.0 · build 2026-12-08</p>
          </div>
        </div>
      </div>
    </div>
  );
}
