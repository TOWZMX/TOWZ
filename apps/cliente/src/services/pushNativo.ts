/* Registro de notificaciones push (app instalada).
   Es INERTE (no hace nada) salvo que se cumplan las tres a la vez:
     1. corre dentro de la app instalada (Capacitor), no en el navegador;
     2. la app se compiló con VITE_PUSH_NATIVO=true, que solo se pone cuando ya existe android/app/google-services.json
        (sin Firebase, register() falla en Android);
     3. hay una sesión iniciada.
   Manda el token del teléfono a POST /api/dispositivos/ y lo da de baja al cerrar sesión. Todos los errores se tragan:
   un push que no se registra nunca debe romper la app. */
import { Capacitor } from "@capacitor/core";
import { PushNotifications } from "@capacitor/push-notifications";
import { peticion, tokens } from "./api";

const APP = "cliente" as const;
const K_TOKEN = "towz_push_token";
const activo = () => Capacitor.isNativePlatform() && (import.meta.env.VITE_PUSH_NATIVO as string | undefined) === "true" && Capacitor.isPluginAvailable("PushNotifications");

const guardado = () => { try { return localStorage.getItem(K_TOKEN); } catch { return null; } };
const recordar = (t: string | null) => { try { if (t) localStorage.setItem(K_TOKEN, t); else localStorage.removeItem(K_TOKEN); } catch { /* */ } };

let escuchando = false;

/** Pide permiso, obtiene el token del teléfono y lo manda al servidor */
export async function registrarPush(): Promise<void> {
  if (!activo() || !tokens.hay) return;
  try {
    if (!escuchando) {
      escuchando = true;
      await PushNotifications.addListener("registration", async ({ value }) => {
        try {
          await peticion("/dispositivos/", { cuerpo: { token: value, plataforma: "android", app: APP } });
          recordar(value);
        } catch { /* sin red o sin sesión: se reintenta en la próxima apertura */ }
      });
      await PushNotifications.addListener("registrationError", () => { /* sin Firebase o sin Google Play Services */ });
    }
    let permiso = await PushNotifications.checkPermissions();
    if (permiso.receive === "prompt" || permiso.receive === "prompt-with-rationale") permiso = await PushNotifications.requestPermissions();
    if (permiso.receive !== "granted") return;
    await PushNotifications.register();
  } catch { /* no disponible: la app sigue sin push */ }
}

/** Quita este teléfono del servidor. Se llama ANTES de borrar la sesión */
export async function darDeBajaPush(): Promise<void> {
  const t = guardado();
  if (!t) return;
  try { await peticion("/dispositivos/baja/", { cuerpo: { token: t } }); } catch { /* ya no existía o sin red */ }
  recordar(null);
}

/** Se llama una vez desde main.tsx: registra al abrir la app con sesión y cada vez que alguien inicia sesión */
export function iniciarPush() {
  if (!activo()) return;
  window.addEventListener("towz:sesion-iniciada", () => { void registrarPush(); });
  void registrarPush();
}
