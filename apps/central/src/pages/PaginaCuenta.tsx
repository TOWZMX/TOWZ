/* Páginas a las que llegan los enlaces de correo:
   · /restablecer?token=…  → crear o restablecer la contraseña (invitaciones y "olvidé mi contraseña")
   · /confirmar?token=…    → confirmar el correo de una cuenta nueva
   El token viaja solo en la dirección; nunca se guarda. */
import { useEffect, useRef, useState } from "react";
import { Eye, EyeOff, Lock, CheckCircle2, AlertTriangle, Loader2 } from "lucide-react";
import { peticion, ApiError } from "../services/api";

type App = "cliente" | "drive" | "central";
const NOMBRE: Record<App, string> = { cliente: "TOWZ", drive: "TOWZ Drive", central: "TOWZ Central" };

const textoError = (e: unknown): string => {
  if (!(e instanceof ApiError)) return "No se pudo completar la solicitud. Intenta de nuevo.";
  if (e.codigo === "sin_conexion") return "Sin conexión con el servidor. Revisa tu internet.";
  if (e.codigo === "token_vencido") return "El enlace venció. Pide uno nuevo desde «Olvidé mi contraseña».";
  if (e.codigo === "token_invalido") return "El enlace no es válido o ya se usó. Pide uno nuevo desde «Olvidé mi contraseña».";
  const d = e.detalle as { password_nueva?: string[] } | undefined;
  if (d?.password_nueva?.length) return d.password_nueva.join(" ");
  return "No se pudo completar la solicitud. Intenta de nuevo.";
};

function Marco({ app, children }: { app: App; children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-neutral-950 flex items-center justify-center p-6">
      <div className="w-full max-w-sm text-center">
        <img src="/towz-logo.png" alt="TOWZ" className="w-20 mx-auto" />
        <p className="text-orange-500 font-black tracking-[0.3em] text-sm mt-2 mb-8">{NOMBRE[app].replace("TOWZ ", "").toUpperCase() || "TOWZ"}</p>
        {children}
      </div>
    </div>
  );
}

function Volver({ href }: { href: string }) {
  return <a href={href} className="mt-6 inline-flex items-center justify-center h-12 px-8 rounded-xl bg-[#FF6B00] text-neutral-950 font-semibold">Ir a iniciar sesión</a>;
}

export default function PaginaCuenta({ modo, app, inicio = "/" }: { modo: "restablecer" | "confirmar"; app: App; inicio?: string }) {
  const token = new URLSearchParams(window.location.search).get("token") ?? "";
  const [password, setPassword] = useState("");
  const [repetir, setRepetir] = useState("");
  const [ver, setVer] = useState(false);
  const [estado, setEstado] = useState<"formulario" | "enviando" | "listo" | "error">(
    !token ? "error" : modo === "confirmar" ? "enviando" : "formulario");
  const [error, setError] = useState(token ? "" : "Este enlace está incompleto. Pide uno nuevo desde la pantalla de inicio de sesión.");
  const yaConfirmo = useRef(false);

  useEffect(() => {
    if (modo !== "confirmar" || !token || yaConfirmo.current) return;
    yaConfirmo.current = true; // el enlace es de un solo uso: no se envía dos veces
    peticion("/auth/confirmar-correo/", { cuerpo: { token }, auth: false })
      .then(() => setEstado("listo"))
      .catch(e => { setEstado("error"); setError(textoError(e)); });
  }, [modo, token]);

  const coincide = password === repetir;
  const listo = password.length >= 8 && coincide;
  const enviar = async () => {
    if (!listo) return;
    setEstado("enviando"); setError("");
    try {
      await peticion("/auth/restablecer-password/", { cuerpo: { token, password_nueva: password }, auth: false });
      setEstado("listo");
    } catch (e) { setError(textoError(e)); setEstado(e instanceof ApiError && (e.codigo === "token_vencido" || e.codigo === "token_invalido") ? "error" : "formulario"); }
  };

  if (modo === "confirmar") {
    return (
      <Marco app={app}>
        {estado === "enviando" && <><Loader2 className="w-8 h-8 text-orange-500 animate-spin mx-auto" /><p className="text-neutral-400 text-sm mt-4">Confirmando tu correo…</p></>}
        {estado === "listo" && <><CheckCircle2 className="w-12 h-12 text-green-500 mx-auto" /><p className="text-white font-semibold text-lg mt-4">Correo confirmado</p><p className="text-neutral-400 text-sm mt-1">Ya puedes iniciar sesión.</p><Volver href={inicio} /></>}
        {estado === "error" && <><AlertTriangle className="w-12 h-12 text-amber-500 mx-auto" /><p className="text-white font-semibold text-lg mt-4">No se pudo confirmar</p><p className="text-neutral-400 text-sm mt-1">{error}</p><Volver href={inicio} /></>}
      </Marco>
    );
  }

  return (
    <Marco app={app}>
      {estado === "listo" ? (
        <><CheckCircle2 className="w-12 h-12 text-green-500 mx-auto" /><p className="text-white font-semibold text-lg mt-4">Contraseña guardada</p><p className="text-neutral-400 text-sm mt-1">Ya puedes iniciar sesión con tu nueva contraseña.</p><Volver href={inicio} /></>
      ) : estado === "error" ? (
        <><AlertTriangle className="w-12 h-12 text-amber-500 mx-auto" /><p className="text-white font-semibold text-lg mt-4">Enlace no disponible</p><p className="text-neutral-400 text-sm mt-1">{error}</p><Volver href={inicio} /></>
      ) : (
        <>
          <p className="text-white font-semibold text-lg">Crea tu contraseña</p>
          <p className="text-neutral-400 text-xs mt-1 mb-6">Mínimo 8 caracteres. Evita contraseñas comunes o parecidas a tu correo.</p>
          <div className="space-y-3 text-left">
            <div className="relative">
              <Lock className="w-4 h-4 text-white/30 absolute left-4 top-1/2 -translate-y-1/2" />
              <input type={ver ? "text" : "password"} value={password} onChange={e => { setPassword(e.target.value); setError(""); }}
                placeholder="Contraseña nueva" autoComplete="new-password"
                className="w-full h-14 rounded-xl bg-white/[.07] border border-white/10 pl-11 pr-11 text-white text-sm placeholder:text-white/25 outline-none focus:border-[#FF6B00]/60" />
              <button type="button" onMouseDown={e => e.preventDefault()} onClick={() => setVer(v => !v)} title={ver ? "Ocultar contraseña" : "Ver contraseña"}
                className="absolute right-3 top-1/2 -translate-y-1/2 w-7 h-7 flex items-center justify-center text-white/40">
                {ver ? <EyeOff className="w-[18px] h-[18px]" /> : <Eye className="w-[18px] h-[18px]" />}
              </button>
            </div>
            <div className="relative">
              <Lock className="w-4 h-4 text-white/30 absolute left-4 top-1/2 -translate-y-1/2" />
              <input type={ver ? "text" : "password"} value={repetir} onChange={e => { setRepetir(e.target.value); setError(""); }}
                onKeyDown={e => { if (e.key === "Enter") void enviar(); }}
                placeholder="Repite la contraseña" autoComplete="new-password"
                className="w-full h-14 rounded-xl bg-white/[.07] border border-white/10 pl-11 pr-4 text-white text-sm placeholder:text-white/25 outline-none focus:border-[#FF6B00]/60" />
            </div>
            {repetir.length > 0 && !coincide && <p className="text-amber-400 text-xs ml-1">Las contraseñas no coinciden.</p>}
            {error && <p className="text-amber-400 text-xs leading-snug ml-1">{error}</p>}
            <button disabled={!listo || estado === "enviando"} onClick={() => void enviar()}
              className="w-full h-14 rounded-xl bg-[#FF6B00] text-neutral-950 font-semibold shadow-lg shadow-orange-500/25 disabled:opacity-40 flex items-center justify-center">
              {estado === "enviando" ? <Loader2 className="w-5 h-5 animate-spin" /> : "Guardar contraseña"}
            </button>
          </div>
        </>
      )}
    </Marco>
  );
}
