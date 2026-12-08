/* ============================================================================
   PRIMER LOGIN GATE — bloqueo obligatorio de primer inicio (decisión de
   producto 2026-12-08, igual que en la app Cliente):
   1) Si el usuario viene con requiere_cambio_password (alta o reset hecho por
      TOWZ Central) → DEBE definir una contraseña nueva.
   2) Si no tiene fotografía → DEBE subirla (socio, operador — sí o sí).
   No hay "después" ni "omitir": hasta completar ambos pasos no entra a la app.
   El superusuario de verificación queda exento (se filtra antes de montar).
   ========================================================================== */

import { useState } from "react";
import type { Usuario } from "../types/towzSchema";
import { auth, db } from "../services/towzStorage";
import { seleccionarFoto } from "../utils/foto";
import { KeyRound, Camera, ShieldCheck, Eye, EyeOff } from "lucide-react";

interface PrimerLoginGateProps {
  usuario: Usuario;
  passwordInicial?: string; // la que acaba de usar en el login (si entró con contraseña)
  onListo: (usuarioActualizado: Usuario) => void;
}

export default function PrimerLoginGate({ usuario, passwordInicial, onListo }: PrimerLoginGateProps) {
  const necesitaPassword = !!usuario.requiere_cambio_password;
  const [paso, setPaso] = useState<"password" | "foto">(necesitaPassword ? "password" : "foto");
  const [actual, setActual] = useState(passwordInicial ?? "");
  const [nueva, setNueva] = useState("");
  const [confirmar, setConfirmar] = useState("");
  const [ver, setVer] = useState(false);
  const [error, setError] = useState("");
  const [trabajando, setTrabajando] = useState(false);
  const [foto, setFoto] = useState<string | null>(null);

  const cambiarPassword = async () => {
    setError("");
    if (!actual) { setError("Ingresa tu contraseña actual."); return; }
    if (nueva.length < 8) { setError("La nueva contraseña debe tener al menos 8 caracteres."); return; }
    if (nueva !== confirmar) { setError("Las contraseñas no coinciden."); return; }
    setTrabajando(true);
    try {
      await auth.cambiarPassword(usuario.correo, actual, nueva);
      const actualizado: Usuario = { ...usuario, requiere_cambio_password: false };
      await db.usuarios.guardar(actualizado);
      if (actualizado.avatar_url) onListo(actualizado);
      else setPaso("foto");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo actualizar la contraseña.");
    } finally {
      setTrabajando(false);
    }
  };

  const guardarFoto = async () => {
    if (!foto) return;
    setTrabajando(true);
    try {
      const actualizado: Usuario = { ...usuario, requiere_cambio_password: false, avatar_url: foto };
      await db.usuarios.guardar(actualizado);
      onListo(actualizado);
    } finally {
      setTrabajando(false);
    }
  };

  return (
    <div className="min-h-[100dvh] bg-neutral-950 text-white flex items-center justify-center p-5">
      <div className="w-full max-w-md rounded-3xl bg-neutral-900 border border-neutral-800 p-6 space-y-5 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="size-11 rounded-2xl bg-[#FF6B00]/15 flex items-center justify-center">
            <ShieldCheck className="size-5 text-[#FF6B00]" />
          </div>
          <div>
            <h1 className="font-black text-lg leading-tight">
              {paso === "password" ? "Define tu contraseña" : "Agrega tu fotografía"}
            </h1>
            <p className="text-neutral-400 text-xs">
              {paso === "password"
                ? "Tu cuenta fue dada de alta por TOWZ Central — por seguridad debes cambiar la contraseña inicial antes de continuar."
                : "Tu fotografía es obligatoria en TOWZ — la verán tu flotilla y TOWZ Central."}
            </p>
          </div>
        </div>

        {paso === "password" ? (
          <div className="space-y-3">
            {!passwordInicial && (
              <div className="space-y-1">
                <label className="text-neutral-400 text-xs">Contraseña actual</label>
                <input
                  type="password" value={actual} onChange={(e) => { setActual(e.target.value); setError(""); }}
                  className="w-full h-12 rounded-xl bg-neutral-800 border border-neutral-700 px-4 text-white outline-none focus:border-[#FF6B00]"
                  placeholder="La que usaste para entrar" autoComplete="current-password"
                />
              </div>
            )}
            <div className="space-y-1">
              <label className="text-neutral-400 text-xs">Nueva contraseña</label>
              <div className="relative">
                <input
                  type={ver ? "text" : "password"} value={nueva} onChange={(e) => { setNueva(e.target.value); setError(""); }}
                  className="w-full h-12 rounded-xl bg-neutral-800 border border-neutral-700 px-4 pr-12 text-white outline-none focus:border-[#FF6B00]"
                  placeholder="Mínimo 8 caracteres" autoComplete="new-password"
                />
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => setVer((v) => !v)}
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-neutral-500">
                  {ver ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-neutral-400 text-xs">Confirmar nueva contraseña</label>
              <input
                type={ver ? "text" : "password"} value={confirmar} onChange={(e) => { setConfirmar(e.target.value); setError(""); }}
                className="w-full h-12 rounded-xl bg-neutral-800 border border-neutral-700 px-4 text-white outline-none focus:border-[#FF6B00]"
                placeholder="Repite la nueva contraseña" autoComplete="new-password"
                onKeyDown={(e) => { if (e.key === "Enter") void cambiarPassword(); }}
              />
            </div>
            {error && <p className="text-red-400 text-xs">{error}</p>}
            <button
              onClick={() => void cambiarPassword()} disabled={trabajando}
              className="w-full h-12 rounded-xl bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 transition disabled:opacity-50 flex items-center justify-center gap-2"
            >
              <KeyRound className="size-4" />
              {trabajando ? "Guardando…" : "Guardar contraseña"}
            </button>
          </div>
        ) : (
          <div className="space-y-4">
            <button
              onClick={() => void seleccionarFoto(480).then((f) => f && setFoto(f))}
              className={`mx-auto block size-36 rounded-full overflow-hidden border-2 transition ${
                foto ? "border-[#FF6B00]" : "border-dashed border-amber-500/60 bg-amber-500/5"
              }`}
            >
              {foto ? (
                <img src={foto} alt="Tu fotografía" className="size-full object-cover" />
              ) : (
                <span className="size-full flex flex-col items-center justify-center gap-1 text-amber-400">
                  <Camera className="size-7" />
                  <span className="text-[10px] font-semibold px-3 text-center">Toca para elegir tu foto</span>
                </span>
              )}
            </button>
            <button
              onClick={() => void guardarFoto()} disabled={!foto || trabajando}
              className="w-full h-12 rounded-xl bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 transition disabled:opacity-40"
            >
              {trabajando ? "Guardando…" : foto ? "Continuar a TOWZ Drive" : "Sube tu fotografía para continuar"}
            </button>
          </div>
        )}

        <p className="text-neutral-600 text-[10px] text-center">
          {usuario.nombre_pila} {usuario.apellidos} · {usuario.correo}
        </p>
      </div>
    </div>
  );
}
