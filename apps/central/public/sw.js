/* =====================================================================================
   SERVICE WORKER MÍNIMO (v13) — TOWZ. SIN dependencias (no se usa vite-plugin-pwa).

   Hoy solo da soporte a las NOTIFICACIONES del sistema:
   - `notificationclick`: enfoca la ventana de la app (o la abre si no hay ninguna).
   - `push`: manejador PREPARADO para el push real. En la demo NO hay servidor
     push: cuando el backend de TOWZ Central exista, la app se suscribirá con
     PushManager.subscribe() y este manejador mostrará los pushes con la app
     completamente cerrada. Mientras tanto, las notificaciones locales las
     dispara src/utils/notificaciones.ts (Notification API directa / showNotification).
===================================================================================== */

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(cs => {
      if (cs.length) return cs[0].focus();
      return self.clients.openWindow("/");
    })
  );
});

/* Push REAL (futuro backend de TOWZ Central): muestra la notificación aunque
   la app esté cerrada */
self.addEventListener("push", e => {
  let titulo = "TOWZ";
  let cuerpo = "Tienes una actualización de tu servicio";
  try {
    const d = e.data ? e.data.json() : null;
    if (d && d.titulo) titulo = d.titulo;
    if (d && d.cuerpo) cuerpo = d.cuerpo;
  } catch { /* payload no JSON: se usa el texto por defecto */ }
  e.waitUntil(self.registration.showNotification(titulo, { body: cuerpo, icon: "/towz-logo-sm.png" }));
});
