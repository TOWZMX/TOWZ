/* GPS en segundo plano para la app instalada (Android).
   - Dentro de la app (Capacitor) usa un servicio en primer plano con notificación fija: Android deja de entregar
     ubicación a las apps con la pantalla apagada, salvo que haya esa notificación.
   - En el navegador (web, demo) NO se usa: Home.tsx sigue con navigator.geolocation como siempre.
   - No pide ACCESS_BACKGROUND_LOCATION: el servicio se arranca con la app abierta y sigue vivo con ella en segundo plano. */
import { Capacitor, registerPlugin } from "@capacitor/core";
import type { BackgroundGeolocationPlugin } from "@capacitor-community/background-geolocation";

const BackgroundGeolocation = registerPlugin<BackgroundGeolocationPlugin>("BackgroundGeolocation");

export const esNativo = Capacitor.isNativePlatform();

export type FixGps = { lat: number; lng: number; velocidadKmh: number | null };

/** Empieza a escuchar el GPS. `segundoPlano` mantiene la notificación y las actualizaciones con la pantalla apagada.
    Devuelve la función que lo detiene. */
export function iniciarGpsNativo(opciones: { segundoPlano: boolean }, alPosicion: (f: FixGps) => void, alError?: (codigo: string) => void): () => void {
  let id: string | null = null;
  let detenido = false;
  BackgroundGeolocation.addWatcher(
    {
      ...(opciones.segundoPlano ? { backgroundTitle: "TOWZ Drive en servicio", backgroundMessage: "Compartiendo tu ubicación mientras estás disponible o en un servicio." } : {}),
      requestPermissions: true,
      stale: false,
      distanceFilter: 15, // metros: sin esto el teléfono manda una posición por segundo y gasta batería
    },
    (p, e) => {
      if (e) {
        if (e.code === "NOT_AUTHORIZED") {
          alError?.("sin_permiso");
          void BackgroundGeolocation.openSettings().catch(() => { /* sin ajustes que abrir */ });
        } else alError?.(e.code ?? "error");
        return;
      }
      if (!p || p.simulated) return;
      alPosicion({ lat: p.latitude, lng: p.longitude, velocidadKmh: p.speed != null && !Number.isNaN(p.speed) ? Math.max(0, p.speed * 3.6) : null });
    },
  ).then(nuevo => {
    if (detenido) void BackgroundGeolocation.removeWatcher({ id: nuevo }); else id = nuevo;
  }).catch(() => alError?.("no_disponible"));
  return () => {
    detenido = true;
    if (id) { void BackgroundGeolocation.removeWatcher({ id }).catch(() => { /* ya detenido */ }); id = null; }
  };
}
