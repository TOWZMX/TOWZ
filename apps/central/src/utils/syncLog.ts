/* =====================================================================================
   BUS DE EVENTOS COMPARTIDO + LOG — TOWZ (v9)

   ██████████████████████████████████████████████████████████████████████████████████
   █  PROVISORIO DE DEMO — esto se REEMPLAZARÁ por el backend de TOWZ Central        █
   █  (doc 04 del traspaso, sección "Evento cancelacion + log compartido").          █
   █  Mientras tanto, sincroniza las 3 apps (Drive / cliente / Central) abiertas     █
   █  en el MISMO navegador mediante localStorage.                                   █
   ██████████████████████████████████████████████████████████████████████████████████

   - `towz_bus_eventos`: arreglo JSON de eventos { tipo, app, datos, ts }.
     Quien emite hace append; las otras apps lo leen con polling (2 s) y con el
     evento `storage` (otra pestaña) — más un CustomEvent para la pestaña actual.
   - `towz_log`: bitácora legible (append de líneas de texto), para soporte.
===================================================================================== */

export type EventoBus = {
  tipo: string;            // p.ej. "cancelacion"
  app: "drive" | "cliente" | "central"; // quién lo emite
  datos: Record<string, unknown>;       // p.ej. { folio, razon, texto, fase, reglaCobro }
  ts: string;              // ISO
};

const LLAVE_BUS = "towz_bus_eventos";
const LLAVE_LOG = "towz_log";
const EVENTO_LOCAL = "towz_bus"; // CustomEvent para la pestaña actual
const MAX_EVENTOS = 200;         // recorte defensivo del arreglo
const MAX_LOG_LINEAS = 500;

function leerBus(): EventoBus[] {
  try {
    const v = JSON.parse(localStorage.getItem(LLAVE_BUS) || "[]");
    return Array.isArray(v) ? v : [];
  } catch { return []; }
}

/* Línea legible para la bitácora `towz_log` */
function lineaLog(ev: EventoBus): string {
  const d = ev.datos ?? {};
  const detalle = Object.entries(d).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" ");
  return `[${ev.ts}] ${ev.app.toUpperCase()} · ${ev.tipo}${detalle ? ` · ${detalle}` : ""}`;
}

/* Emite un evento al bus compartido (append al arreglo + línea al log + CustomEvent
   para la pestaña actual). MOCK: en producción es una petición al servidor TOWZ Central */
export function emitirEvento(tipo: string, app: EventoBus["app"], datos: Record<string, unknown> = {}): EventoBus {
  const ev: EventoBus = { tipo, app, datos, ts: new Date().toISOString() };
  try {
    const bus = leerBus();
    bus.push(ev);
    localStorage.setItem(LLAVE_BUS, JSON.stringify(bus.slice(-MAX_EVENTOS)));
  } catch { /* almacenamiento lleno */ }
  try {
    const log = localStorage.getItem(LLAVE_LOG) || "";
    const lineas = (log ? log.split("\n") : []).concat(lineaLog(ev)).slice(-MAX_LOG_LINEAS);
    localStorage.setItem(LLAVE_LOG, lineas.join("\n"));
  } catch { /* almacenamiento lleno */ }
  try { window.dispatchEvent(new CustomEvent(EVENTO_LOCAL, { detail: ev })); } catch { /* sin window */ }
  return ev;
}

/* Lee todo el log compartido (para diagnóstico / futuro panel de Central) */
export function leerLog(): string {
  try { return localStorage.getItem(LLAVE_LOG) || ""; } catch { return ""; }
}

/* Suscripción a eventos del bus. Escucha:
   - CustomEvent de ESTA pestaña (inmediato),
   - evento `storage` de OTRAS pestañas del mismo navegador,
   - polling cada 2 s (respaldo: Safari/iOS no siempre dispara `storage`).
   Devuelve la función para cancelar la suscripción. */
export function escucharEventos(
  tipo: string,
  miApp: EventoBus["app"],
  onEvento: (ev: EventoBus) => void,
): () => void {
  const vistos = new Set<string>(); // ts+app+tipo como id aproximado
  // Cursor: ignora el historial previo a la suscripción (solo eventos NUEVOS)
  try { leerBus().forEach(e => vistos.add(`${e.ts}|${e.app}|${e.tipo}|${JSON.stringify(e.datos)}`)); } catch { /* sin bus */ }
  const revisar = (ev: EventoBus) => {
    if (ev.tipo !== tipo || ev.app === miApp) return; // solo de las OTRAS apps
    const id = `${ev.ts}|${ev.app}|${ev.tipo}|${JSON.stringify(ev.datos)}`;
    if (vistos.has(id)) return;
    vistos.add(id);
    onEvento(ev);
  };
  const onLocal = (e: Event) => revisar((e as CustomEvent<EventoBus>).detail);
  const onStorage = (e: StorageEvent) => {
    if (e.key !== LLAVE_BUS) return;
    leerBus().forEach(revisar);
  };
  const polling = setInterval(() => { leerBus().forEach(revisar); }, 2000);
  window.addEventListener(EVENTO_LOCAL, onLocal);
  window.addEventListener("storage", onStorage);
  return () => {
    clearInterval(polling);
    window.removeEventListener(EVENTO_LOCAL, onLocal);
    window.removeEventListener("storage", onStorage);
  };
}
