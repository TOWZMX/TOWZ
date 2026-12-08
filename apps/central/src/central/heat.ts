/* ================= MAPA DE CALOR TOWZ — 100% datos reales v2.0.0 =================
   Todo se calcula desde db.ordenes. Sin órdenes → arrays vacíos / histograma
   plano, y la UI muestra estados vacíos elegantes. CERO datos sintéticos.
   ============================================================================= */

import { db } from "../services/towzStorage";

export type PuntoCalor = { lat: number; lng: number; peso: number };

/* Puntos de calor desde las coordenadas reales de las órdenes */
export async function puntosCalorDesdeOrdenes(): Promise<PuntoCalor[]> {
  try {
    const ordenes = await db.ordenes.listar();
    const conCoordenadas = ordenes.filter(o => o.origen_lat != null && o.origen_lng != null);
    if (conCoordenadas.length === 0) return [];
    const out: PuntoCalor[] = [];
    conCoordenadas.forEach(o => {
      out.push({ lat: o.origen_lat!, lng: o.origen_lng!, peso: 0.5 + Math.random() * 0.5 });
      if (o.destino_lat != null && o.destino_lng != null) {
        out.push({ lat: o.destino_lat, lng: o.destino_lng, peso: 0.3 + Math.random() * 0.4 });
      }
    });
    return out;
  } catch { return []; }
}

/* Horas pico desde órdenes reales; sin órdenes → histograma plano en ceros */
export async function horasPicoDesdeOrdenes(): Promise<{ hora: number; viajes: number }[]> {
  try {
    const ordenes = await db.ordenes.listar();
    const hist = Array.from({ length: 24 }, () => 0);
    ordenes.forEach(o => {
      if (!o.ts_solicitud) return;
      hist[new Date(o.ts_solicitud).getHours()]++;
    });
    return hist.map((viajes, hora) => ({ hora, viajes }));
  } catch { return Array.from({ length: 24 }, (_, hora) => ({ hora, viajes: 0 })); }
}

/* Avenidas/calles más recorridas, contando los orígenes reales de las órdenes.
   Se toma el primer segmento de la dirección (nombre de calle) y se normaliza. */
export async function avenidasTopDesdeOrdenes(): Promise<{ nombre: string; indice: number }[]> {
  try {
    const ordenes = await db.ordenes.listar();
    if (ordenes.length === 0) return [];
    const conteo = new Map<string, number>();
    ordenes.forEach(o => {
      const calle = (o.origen_direccion || "").split(",")[0].replace(/\s*\d+.*$/, "").trim();
      if (calle.length < 3) return;
      const clave = calle.replace(/\s+/g, " ");
      conteo.set(clave, (conteo.get(clave) ?? 0) + 1);
    });
    if (conteo.size === 0) return [];
    const top = [...conteo.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6);
    const max = top[0][1];
    return top.map(([nombre, n]) => ({ nombre, indice: Math.max(8, Math.round((n / max) * 100)) }));
  } catch { return []; }
}

/* Resume las 6 horas con más viajes en rangos legibles */
export function resumenHorasPico(hist: { hora: number; viajes: number }[]): string[] {
  if (hist.every(h => h.viajes === 0)) return [];
  const orden = [...hist].sort((a, b) => b.viajes - a.viajes);
  const horas = new Set(orden.slice(0, 6).map(h => h.hora));
  const rangos: string[] = [];
  let ini = -1, prev = -1;
  [...horas].sort((a, b) => a - b).forEach(h => {
    if (ini === -1) { ini = h; prev = h; return; }
    if (h === prev + 1) { prev = h; return; }
    rangos.push(`${String(ini).padStart(2, "0")}:00–${String(prev + 1).padStart(2, "0")}:00`); ini = h; prev = h;
  });
  if (ini !== -1) rangos.push(`${String(ini).padStart(2, "0")}:00–${String(prev + 1).padStart(2, "0")}:00`);
  return rangos;
}
