/* Cola sin conexión — parte que habla con el servidor y con el almacenamiento del teléfono.
   La lógica (orden, duplicados, antigüedad) vive en colaOffline.ts y tiene pruebas en tests/.
   - Los cambios de estatus del viaje que fallan por falta de red se guardan y se reenvían en orden.
   - Los pings de ubicación que no salen se guardan (hasta 300) y se reenvían en un solo lote con su hora original.
   - Aceptar, completar, cancelar y soltar NUNCA se guardan: dependen de que el servidor decida en el momento. */
import { apiDrive, ApiError } from "./api";
import {
  AVANCES_EN_COLA, clasificarError, colaVacia, encolarAvance, encolarPing, hayAvancesDe, hayPendientes, podar, procesarAvances,
  type Avance, type Cola, type Ping,
} from "./colaOffline";

const K_COLA = "towz_cola_offline";
export const EVENTO_COLA = "towz:cola"; // detail: { pendientes: number }

const leer = (): Cola => {
  try {
    const j = JSON.parse(localStorage.getItem(K_COLA) ?? "null") as Cola | null;
    if (j && Array.isArray(j.avances) && j.pings && typeof j.pings === "object") return j;
  } catch { /* vacía o dañada */ }
  return colaVacia();
};
const guardar = (c: Cola) => {
  try {
    if (hayPendientes(c)) localStorage.setItem(K_COLA, JSON.stringify(c)); else localStorage.removeItem(K_COLA);
  } catch { /* sin almacenamiento: se pierde la cola, no se rompe la app */ }
  try { window.dispatchEvent(new CustomEvent(EVENTO_COLA, { detail: { pendientes: contar(c) } })); } catch { /* */ }
};
const contar = (c: Cola) => c.avances.length + Object.values(c.pings).reduce((n, l) => n + l.length, 0);

export const pendientes = () => contar(leer());
export const olvidarCola = () => { try { localStorage.removeItem(K_COLA); } catch { /* */ } };

/** ¿Este fallo se arregla esperando a tener red? (401 no: significa que la sesión se cerró y la cola no debe salir de otra sesión) */
const sinRed = (e: unknown) => {
  const x = e instanceof ApiError ? e : { status: 0, codigo: "sin_conexion" };
  return x.status !== 401 && clasificarError(x) === "reintentar";
};

let vaciando: Promise<void> | null = null;

/** Reenvía lo pendiente: primero los cambios de estatus, en orden; luego los pings por unidad */
export function vaciarCola(): Promise<void> {
  if (vaciando) return vaciando;
  vaciando = (async () => {
    let c = podar(leer(), Date.now());
    if (!hayPendientes(c)) { guardar(c); return; }
    const r = await procesarAvances(c.avances, a => apiDrive.avanzar(a.orden, a.estatus, a.lat, a.lng));
    c = { ...c, avances: r.restantes };
    guardar(c);
    for (const [unidad, lista] of Object.entries(c.pings)) {
      if (!lista.length) continue;
      try {
        await apiDrive.ubicaciones(unidad, lista);
        const { [unidad]: _enviados, ...resto } = leer().pings; void _enviados;
        c = { ...leer(), pings: resto };
        guardar(c);
      } catch (e) {
        if (sinRed(e)) break; // se intenta de nuevo cuando vuelva la red
        const { [unidad]: _descartados, ...resto } = leer().pings; void _descartados; // el servidor nunca los va a aceptar
        guardar({ ...leer(), pings: resto });
      }
    }
  })().finally(() => { vaciando = null; });
  return vaciando;
}

/** Cambio de estatus del viaje. Sin red se guarda y la app sigue; si ya hay cambios guardados de esa orden, se agrega a la cola para no saltarse pasos */
export async function avanzarConCola(orden: string, estatus: string, lat?: number, lng?: number): Promise<void> {
  const encolable = (AVANCES_EN_COLA as readonly string[]).includes(estatus);
  if (!encolable) {
    // Completar necesita que todo lo anterior ya esté en el servidor
    if (hayAvancesDe(leer(), orden)) {
      await vaciarCola();
      if (hayAvancesDe(leer(), orden)) throw new Error("Aún hay pasos del viaje sin enviar. Conéctate a internet para concluir.");
    }
    await apiDrive.avanzar(orden, estatus, lat, lng);
    return;
  }
  const nuevo: Avance = { id: `${orden}:${estatus}:${Date.now()}`, orden, estatus, lat, lng, ts: Date.now() };
  if (hayAvancesDe(leer(), orden)) {
    guardar(encolarAvance(leer(), nuevo));
    void vaciarCola();
    return;
  }
  try {
    await apiDrive.avanzar(orden, estatus, lat, lng);
  } catch (e) {
    if (!sinRed(e)) throw e;
    guardar(encolarAvance(leer(), nuevo));
  }
}

/** Ping de ubicación: sale al momento; si no se puede, se guarda con su hora */
export async function enviarPing(unidad: string, lat: number, lng: number, velocidadKmh?: number): Promise<void> {
  const ping: Ping = { lat, lng, ts: new Date().toISOString(), ...(velocidadKmh != null ? { velocidad_kmh: velocidadKmh } : {}) };
  const c = leer();
  if ((c.pings[unidad]?.length ?? 0) > 0 || hayPendientes(c)) {
    guardar(encolarPing(c, unidad, ping));
    void vaciarCola();
    return;
  }
  try {
    await apiDrive.ubicaciones(unidad, [ping]);
  } catch (e) {
    if (sinRed(e)) guardar(encolarPing(leer(), unidad, ping));
  }
}

/** Arranca los disparadores del reenvío. Se llama una vez desde main.tsx */
export function iniciarColaOffline() {
  const intentar = () => { if (pendientes() > 0) void vaciarCola(); };
  window.addEventListener("online", intentar);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) intentar(); });
  setInterval(intentar, 15000);
  intentar();
}
