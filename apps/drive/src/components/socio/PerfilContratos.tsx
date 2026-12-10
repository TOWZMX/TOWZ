import { hayApi } from "../../services/api";
import { useState, useCallback } from "react";
import type { Usuario, Organizacion } from "../../types/towzSchema";
import { auth, db } from "../../services/towzStorage";
import { formatTituloTowz } from "../../utils/formato";
import { bancoDeClabe } from "../../utils/bancos";
import { seleccionarFoto } from "../../utils/foto";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  FileText,
  Download,
  KeyRound,
  Building2,
  ShieldCheck,
  Eye,
  EyeOff,
  RefreshCw,
  Landmark,
  Camera,
} from "lucide-react";

interface PerfilContratosProps {
  usuario: Usuario;
  organizacion: Organizacion | null;
  /* Notifica al portal (y a Home) el usuario actualizado — p.ej. al subir la
     fotografía, para que el avatar del dropdown del header cambie al instante */
  onUsuarioActualizado?: (u: Usuario) => void;
  /* TEMA oscuro FIJO (v23d): se retiró el toggle claro/oscuro del portal */
}

function generarPasswordSeguro(): string {
  const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*";
  const buf = new Uint32Array(16);
  crypto.getRandomValues(buf);
  return Array.from(buf, (n) => chars.charAt(n % chars.length)).join("");
}

export default function PerfilContratos({
  usuario,
  organizacion,
  onUsuarioActualizado,
}: PerfilContratosProps): React.JSX.Element {
  const [pwdActual, setPwdActual] = useState("");
  const [pwdNueva, setPwdNueva] = useState("");
  const [pwdConfirmar, setPwdConfirmar] = useState("");
  const [mostrarPwd, setMostrarPwd] = useState(false);
  const [mensaje, setMensaje] = useState<string | null>(null);
  /* Foto del socio (OBLIGATORIA en el ecosistema): si falta se destaca en ámbar */
  const [avatarUrl, setAvatarUrl] = useState(usuario.avatar_url ?? "");

  const subirFotoSocio = useCallback(async () => {
    if (hayApi) return; // la foto del perfil se cambia desde Central
    const dataUrl = await seleccionarFoto(480);
    if (!dataUrl) return;
    const actualizado = { ...usuario, avatar_url: dataUrl };
    await db.usuarios.guardar(actualizado);
    setAvatarUrl(dataUrl);
    onUsuarioActualizado?.(actualizado); // el avatar del header cambia al instante
  }, [usuario, onUsuarioActualizado]);

  const cambiarPassword = useCallback(() => {
    if (pwdNueva.length < 8) {
      setMensaje("La contraseña debe tener al menos 8 caracteres.");
      return;
    }
    if (pwdNueva !== pwdConfirmar) {
      setMensaje("Las contraseñas no coinciden.");
      return;
    }
    /* ZERO-MOCK: nunca se guarda texto plano — auth.cambiarPassword verifica la
       actual y re-almacena solo el hash (SHA-256 + sal), o llama al backend */
    void auth.cambiarPassword(usuario.correo, pwdActual, pwdNueva)
      .then(() => {
        setMensaje("Contraseña actualizada correctamente.");
        setPwdActual("");
        setPwdNueva("");
        setPwdConfirmar("");
      })
      .catch((e: unknown) => setMensaje(e instanceof Error ? e.message : "No se pudo actualizar la contraseña."));
  }, [pwdActual, pwdNueva, pwdConfirmar, usuario.correo]);

  return (
    <div className="flex flex-col gap-3 px-5 pb-5 pt-5 max-w-5xl mx-auto">
      <h2 className="text-xl font-bold text-white">
        {formatTituloTowz("perfil y contratos")}
      </h2>

      {/* Datos Fiscales */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-white">
            <Building2 className="size-5 text-[#FF6B00]" />
            {formatTituloTowz("datos fiscales de la organización")}
          </CardTitle>
          <CardDescription className="text-neutral-400">
            Información registrada en TOWZ Central
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {organizacion ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <Label className="text-neutral-500 text-xs">{formatTituloTowz("razón social")}</Label>
                <p className="text-white font-medium">{organizacion.razon_social}</p>
              </div>
              <div>
                <Label className="text-neutral-500 text-xs">{formatTituloTowz("nombre comercial")}</Label>
                <p className="text-white font-medium">{organizacion.nombre_comercial}</p>
              </div>
              <div>
                <Label className="text-neutral-500 text-xs">RFC</Label>
                <p className="text-white font-mono text-sm">{organizacion.rfc}</p>
              </div>
              <div>
                <Label className="text-neutral-500 text-xs">{formatTituloTowz("clabe receptora")}</Label>
                <p className="text-white font-mono text-sm">
                  {organizacion.clabe_interbancaria ?? "—"}
                </p>
              </div>
              <div>
                <Label className="text-neutral-500 text-xs">{formatTituloTowz("banco receptor")}</Label>
                <p className="text-white font-medium flex items-center gap-2">
                  <Landmark className="size-4 text-[#FF6B00]" />
                  {bancoDeClabe(organizacion.clabe_interbancaria) ?? "—"}
                </p>
              </div>
              {organizacion.csf_url && (
                <div className="md:col-span-2">
                  <a
                    href={organizacion.csf_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 text-[#FF6B00] hover:underline text-sm"
                  >
                    <FileText className="size-4" />
                    {formatTituloTowz("ver constancia de situación fiscal")}
                  </a>
                </div>
              )}
            </div>
          ) : (
            <p className="text-neutral-400 text-sm">
              {formatTituloTowz("no se encontró información fiscal de la organización.")}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Contrato Vigente */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-white">
            <ShieldCheck className="size-5 text-[#FF6B00]" />
            {formatTituloTowz("contrato vigente")}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {organizacion?.contrato_url ? (
            <a
              href={organizacion.contrato_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 text-[#FF6B00] hover:underline"
            >
              <Download className="size-4" />
              {formatTituloTowz("descargar contrato")}
            </a>
          ) : (
            <p className="text-neutral-400 text-sm">
              {formatTituloTowz("contrato disponible próximamente.")}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Cambio de Contraseña */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-white">
            <KeyRound className="size-5 text-[#FF6B00]" />
            {formatTituloTowz("cambiar contraseña")}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-2">
            <Label className="text-neutral-400 text-sm">
              {formatTituloTowz("contraseña actual")}
            </Label>
            <div className="relative">
              <Input
                type={mostrarPwd ? "text" : "password"}
                value={pwdActual}
                onChange={(e) => setPwdActual(e.target.value)}
                className="bg-neutral-950 border-neutral-800 text-white pr-10"
                placeholder="••••••••"
              />
            </div>
          </div>
          <div className="space-y-2">
            <Label className="text-neutral-400 text-sm">
              {formatTituloTowz("nueva contraseña")}
            </Label>
            <div className="relative">
              <Input
                type={mostrarPwd ? "text" : "password"}
                value={pwdNueva}
                onChange={(e) => setPwdNueva(e.target.value)}
                className="bg-neutral-950 border-neutral-800 text-white pr-10"
                placeholder="Mínimo 8 caracteres"
              />
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setMostrarPwd((v) => !v)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-neutral-500 hover:text-neutral-300"
              >
                {mostrarPwd ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
          </div>
          <div className="space-y-2">
            <Label className="text-neutral-400 text-sm">
              {formatTituloTowz("confirmar nueva contraseña")}
            </Label>
            <Input
              type={mostrarPwd ? "text" : "password"}
              value={pwdConfirmar}
              onChange={(e) => setPwdConfirmar(e.target.value)}
              className="bg-neutral-950 border-neutral-800 text-white"
              placeholder="Repite la nueva contraseña"
            />
          </div>
          <div className="flex gap-2">
            <Button
              onClick={cambiarPassword}
              className="bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 rounded-xl h-12 flex-1"
            >
              {formatTituloTowz("actualizar contraseña")}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setPwdNueva(generarPasswordSeguro())}
              className="border-neutral-800 text-neutral-300 hover:bg-neutral-800 rounded-xl h-12 px-3"
            >
              <RefreshCw className="size-4 mr-1" />
              {formatTituloTowz("generar")}
            </Button>
          </div>
          {mensaje && (
            <p className={`text-sm ${mensaje.includes("actualizada correctamente") ? "text-green-400" : "text-red-400"}`}>
              {mensaje}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Datos de contacto del socio (solo lectura) */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="text-white">{formatTituloTowz("mi cuenta")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <div className="flex items-center gap-3 pb-2">
            <button
              onClick={() => void subirFotoSocio()}
              title={avatarUrl ? "Cambiar fotografía" : "Fotografía OBLIGATORIA — toca para subirla"}
              className={`relative size-14 rounded-full overflow-hidden flex items-center justify-center font-bold text-lg transition border-2 ${
                avatarUrl
                  ? "border-neutral-700"
                  : "bg-[#FF6B00]/20 text-[#FF6B00] border-amber-500/60 border-dashed"
              }`}
            >
              {avatarUrl ? (
                <img src={avatarUrl} alt={usuario.nombre_pila} className="size-full object-cover" />
              ) : (
                usuario.nombre_pila.charAt(0)
              )}
              <span className="absolute bottom-0 inset-x-0 bg-black/55 flex items-center justify-center py-0.5">
                <Camera className="size-3 text-white" />
              </span>
            </button>
            <div>
              <p className="text-white font-medium">{usuario.nombre_pila} {usuario.apellidos}</p>
              {!avatarUrl ? (
                <p className="text-amber-400 text-xs">{formatTituloTowz("fotografía obligatoria pendiente")}</p>
              ) : (
                <p className="text-neutral-500 text-xs">{formatTituloTowz("toca la foto para cambiarla")}</p>
              )}
            </div>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral-500">{formatTituloTowz("nombre")}</span>
            <span className="text-white">{usuario.nombre_pila} {usuario.apellidos}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral-500">{formatTituloTowz("correo")}</span>
            <span className="text-white">{usuario.correo}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral-500">{formatTituloTowz("teléfono")}</span>
            <span className="text-white">{usuario.telefono}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral-500">{formatTituloTowz("rol")}</span>
            <span className="text-white capitalize">{usuario.rol.replace(/_/g, " ")}</span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
