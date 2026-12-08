/* ================= PERFIL DE USUARIO — TOWZ CENTRAL (v2) =================
   Ventana del menú de perfil (esquina superior derecha). Nombre y nombre de
   usuario: SOLO LECTURA (los asignan superusuario/administradores). Editables:
   foto, teléfono, correo y contraseña (con generador seguro: 10+ caracteres,
   especial, número y mayúscula). Incluye "Dejar sugerencia" → buzón del Panel. */

import { useRef, useState } from "react";
import { Camera, KeyRound, RefreshCcw, Send, UserRound } from "lucide-react";
import { agregarSugerencia, generarPasswordSegura, guardarSesion, validarPasswordSegura, type Sesion } from "./datos";
import { comprimirImagenCuadrada } from "../utils/chatComun";
import { emitirEvento } from "../utils/syncLog";

const LLAVE_PERFILES = "towz_central_perfiles";
type PerfilExtra = { foto?: string; telefono?: string; usuario?: string };
function leerExtra(correo: string): PerfilExtra {
  try { return (JSON.parse(localStorage.getItem(LLAVE_PERFILES) || "{}"))[correo] ?? {}; } catch { return {}; }
}
function guardarExtra(correo: string, e: PerfilExtra) {
  try { const t = JSON.parse(localStorage.getItem(LLAVE_PERFILES) || "{}"); t[correo] = e; localStorage.setItem(LLAVE_PERFILES, JSON.stringify(t)); } catch { /* lleno */ }
}

export default function Perfil({ sesion, onActualizar, onCerrar }: { sesion: Sesion; onActualizar: (s: Sesion) => void; onCerrar: () => void }) {
  const extra = leerExtra(sesion.correo);
  const [foto, setFoto] = useState(extra.foto ?? "");
  const [telefono, setTelefono] = useState(extra.telefono ?? "");
  const [correo, setCorreo] = useState(sesion.correo);
  const [pass, setPass] = useState("");
  const [sugerencia, setSugerencia] = useState("");
  const [aviso, setAviso] = useState("");
  const archivoRef = useRef<HTMLInputElement>(null);
  const usuario = extra.usuario ?? sesion.correo.split("@")[0]; // asignado, solo lectura
  const val = validarPasswordSegura(pass);

  const alElegirFoto = async (f: File | null) => {
    if (!f) return;
    const cuadrada = await comprimirImagenCuadrada(f, 600); // perfil: 600px basta
    setFoto(cuadrada); guardarExtra(sesion.correo, { ...leerExtra(sesion.correo), foto: cuadrada, telefono, usuario });
    emitirEvento("perfil_foto", "central", { de: sesion.correo });
  };

  const guardar = () => {
    if (pass && !val.ok) { setAviso("La contraseña no cumple los requisitos de seguridad."); return; }
    guardarExtra(sesion.correo, { foto, telefono, usuario });
    const nueva: Sesion = { ...sesion, correo: correo.trim().toLowerCase() || sesion.correo };
    guardarSesion(nueva); onActualizar(nueva);
    emitirEvento(pass ? "perfil_actualizado_password" : "perfil_actualizado", "central", { de: sesion.correo });
    setAviso("Perfil actualizado."); setPass("");
  };

  const enviarSugerencia = () => {
    const t = sugerencia.trim(); if (!t) return;
    agregarSugerencia({ de: sesion.correo, texto: t, ts: new Date().toISOString() });
    emitirEvento("sugerencia", "central", { de: sesion.correo });
    setSugerencia(""); setAviso("Sugerencia enviada al buzón del superusuario. ¡Gracias!");
  };

  return (
    <div className="fixed inset-0 z-[1100] bg-neutral-950/60 backdrop-blur-sm flex items-start justify-center pt-16" onClick={onCerrar}>
      <div className="w-full max-w-md bg-neutral-900 border border-neutral-700 rounded-2xl shadow-2xl p-5 space-y-4 max-h-[80vh] overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="flex items-center gap-3">
          <button onClick={() => archivoRef.current?.click()} title="Cambiar foto de perfil"
            className="relative w-16 h-16 rounded-full bg-neutral-800 border border-orange-900/60 overflow-hidden shrink-0 active:scale-95 transition">
            {foto ? <img src={foto} alt="Perfil" className="w-full h-full object-cover" /> : <UserRound className="w-8 h-8 text-neutral-500 absolute inset-0 m-auto" />}
            <span className="absolute bottom-0 inset-x-0 bg-neutral-950/70 py-0.5 flex justify-center"><Camera className="w-3 h-3 text-orange-400" /></span>
          </button>
          <input ref={archivoRef} type="file" accept="image/*" className="hidden" onChange={e => alElegirFoto(e.target.files?.[0] ?? null)} />
          <div className="min-w-0">
            <p className="text-white font-bold truncate">{sesion.nombre}</p>
            <p className="text-orange-400 text-xs capitalize">{sesion.rol}</p>
            <p className="text-neutral-500 text-[11px]">Usuario: <span className="text-neutral-300">{usuario}</span> <span className="text-neutral-600">(asignado)</span></p>
          </div>
        </div>

        <label className="block"><span className="text-neutral-400 text-xs font-semibold">Nombre completo</span>
          <input value={sesion.nombre} disabled className="mt-1 w-full h-11 rounded-xl bg-neutral-800/50 border border-neutral-800 px-3 text-neutral-500 text-sm" />
          <span className="text-neutral-600 text-[10px]">Lo asignan el superusuario o un administrador.</span></label>
        <label className="block"><span className="text-neutral-400 text-xs font-semibold">Teléfono de contacto</span>
          <input value={telefono} onChange={e => setTelefono(e.target.value)} placeholder="81 1234 5678"
            className="mt-1 w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm focus:outline-none focus:border-orange-600" /></label>
        <label className="block"><span className="text-neutral-400 text-xs font-semibold">Correo electrónico</span>
          <input type="email" value={correo} onChange={e => setCorreo(e.target.value)}
            className="mt-1 w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm focus:outline-none focus:border-orange-600" /></label>

        <div>
          <span className="text-neutral-400 text-xs font-semibold flex items-center gap-1.5"><KeyRound className="w-3.5 h-3.5" /> Cambiar contraseña</span>
          <div className="mt-1 flex gap-2">
            <input type="text" value={pass} onChange={e => setPass(e.target.value)} placeholder="Nueva contraseña"
              className="flex-1 h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm focus:outline-none focus:border-orange-600" />
            <button onClick={() => setPass(generarPasswordSegura())} title="Generar contraseña segura"
              className="h-11 px-3 rounded-xl bg-neutral-800 border border-orange-900/50 text-orange-300 text-xs flex items-center gap-1.5 active:scale-95 transition">
              <RefreshCcw className="w-3.5 h-3.5" /> Generar
            </button>
          </div>
          {pass && (
            <div className="mt-2 grid grid-cols-2 gap-1">
              {val.reglas.map(r => <p key={r.texto} className={`text-[10px] ${r.cumple ? "text-green-400" : "text-neutral-500"}`}>{r.cumple ? "✓" : "○"} {r.texto}</p>)}
            </div>
          )}
        </div>

        <div>
          <span className="text-neutral-400 text-xs font-semibold">Dejar una sugerencia <span className="text-neutral-600 font-normal">(solo la ve el superusuario)</span></span>
          <div className="mt-1 flex gap-2">
            <input value={sugerencia} onChange={e => setSugerencia(e.target.value)} placeholder="Escribe tu sugerencia…"
              className="flex-1 h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm focus:outline-none focus:border-orange-600" />
            <button onClick={enviarSugerencia} className="h-11 px-3 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Send className="w-3.5 h-3.5" /></button>
          </div>
        </div>

        {aviso && <p className="text-amber-300 text-xs bg-amber-500/10 border border-amber-500/40 rounded-xl px-3 py-2">{aviso}</p>}
        <button onClick={guardar} className="w-full h-11 rounded-xl bg-orange-600 text-white text-sm font-bold active:scale-[0.98] transition">Guardar cambios</button>
      </div>
    </div>
  );
}
