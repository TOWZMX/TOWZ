/* =====================================================================================
   NOTIFICACIONES DEL DISPOSITIVO (v13) — utilidad COMPARTIDA e IDÉNTICA en
   TOWZ Drive y TOWZ Cliente (lista también para TOWZ Central).

   Criterio del usuario: notificar SOLO si la app está en SEGUNDO PLANO o
   "cerrada". Si el documento está visible (`document.visibilityState ===
   "visible"`) `notificar()` NO hace nada (en primer plano ya están los beeps
   y la UI).

   █  LÍMITE DE LA FASE 0: con la app REALMENTE cerrada no hay proceso que pueda
   █  despertarla — eso requiere Web Push (servidor push + backend de TOWZ
   █  Central). Aquí se registra un SERVICE WORKER MÍNIMO (public/sw.js, SIN
   █  dependencias) que ya atiende `notificationclick` (enfoca la ventana) y
   █  deja preparado el manejador `push`: cuando el backend exista, solo hay
   █  que suscribirse (PushManager.subscribe) y Central enviará los pushes.
===================================================================================== */

const ICONO = "/towz-logo-sm.png";

/* Registra el service worker mínimo (public/sw.js). Si el navegador no lo
   soporta o el archivo no está servido, todo sigue funcionando sin él. */
export async function registrarServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  try {
    if (!("serviceWorker" in navigator)) return null;
    return await navigator.serviceWorker.register("/sw.js");
  } catch {
    return null; // sin SW: las notificaciones directas siguen disponibles
  }
}

/* Pide el permiso de notificaciones. NO intrusivo: solo se llama tras un gesto
   del usuario o en el primer evento relevante; si el permiso está denegado,
   TODO sigue funcionando igual (solo que sin notificaciones del sistema). */
export function pedirPermisoNotificaciones(): void {
  try {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    if (Notification.permission === "default") void Notification.requestPermission().catch(() => { /* denegado/ignorado */ });
  } catch { /* API no disponible */ }
}

/* Arranque discreto: registra el SW y pide el permiso UNA sola vez en el
   PRIMER gesto del usuario (pointerdown). Llamar una vez al montar la app. */
export function iniciarNotificaciones(): void {
  void registrarServiceWorker();
  const alPrimerGesto = () => {
    pedirPermisoNotificaciones();
    document.removeEventListener("pointerdown", alPrimerGesto);
  };
  try { document.addEventListener("pointerdown", alPrimerGesto); } catch { /* sin DOM */ }
}

/* Dispara una notificación del sistema SOLO si la app está en segundo plano
   (documento NO visible). En primer plano no hace nada (criterio del usuario).
   Al hacer clic en la notificación se ENFOCA la ventana de la app. */
export async function notificar(titulo: string, cuerpo: string): Promise<void> {
  try {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    if (Notification.permission !== "granted") return;
    if (document.visibilityState === "visible") return; // app al frente: no notificar
    const opciones: NotificationOptions = { body: cuerpo, icon: ICONO, tag: `towz-${Date.now()}` };
    // Preferir el SW (funciona aunque la pestaña esté en segundo plano estricto);
    // si no hay SW registrado, Notification directa con clic → enfocar ventana
    const reg = await navigator.serviceWorker?.getRegistration().catch(() => null);
    if (reg?.showNotification) {
      await reg.showNotification(titulo, opciones);
    } else {
      const n = new Notification(titulo, opciones);
      n.onclick = () => { try { window.focus(); } catch { /* sandbox */ } n.close(); };
    }
  } catch { /* notificaciones no disponibles: la app sigue igual */ }
}
