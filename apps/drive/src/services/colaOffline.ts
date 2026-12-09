/* Cola sin conexión — LÓGICA PURA (sin red, sin almacenamiento, sin imports).
   Si el servidor no responde, los cambios de estatus del viaje y los pings de ubicación se
   guardan y se reenvían EN ORDEN cuando vuelve la conexión, sin duplicar nunca una transición:
   el servidor rechaza una transición repetida con `transicion_invalida` y eso significa
   "ya estaba aplicada", así que se da por buena y se sigue con la siguiente.
   El envío real y el almacenamiento están en colaEnvio.ts; las pruebas en tests/colaOffline.test.mts */

export type Avance = { id: string; orden: string; estatus: string; lat?: number; lng?: number; ts: number };
export type Ping = { lat: number; lng: number; velocidad_kmh?: number; ts: string };
export type Cola = { usuario: string; avances: Avance[]; pings: Record<string, Ping[]> };

/** El servidor acepta hasta 500 pings por lote; se guardan menos para dejar margen */
export const MAX_PINGS = 300;
/** Un cambio de estatus de hace más de 12 h ya no tiene sentido aplicarlo */
export const MAX_EDAD_AVANCE_MS = 12 * 3600 * 1000;
/** Un ping de hace más de 6 h ya no sirve para rastrear */
export const MAX_EDAD_PING_MS = 6 * 3600 * 1000;
/** Estatus que se pueden guardar sin conexión. "completada" no: necesita la evidencia ya subida;
    aceptar tampoco: es una carrera entre unidades y debe resolverla el servidor al momento */
export const AVANCES_EN_COLA = ["maniobra", "en_traslado", "descenso"] as const;

export type Veredicto = "reintentar" | "aplicada" | "descartar";
export type ErrorEnvio = { status?: number; codigo?: string };

export const colaVacia = (usuario = ""): Cola => ({ usuario, avances: [], pings: {} });

/** ¿Este error se arregla esperando (sin red, servidor caído, saturado)? ¿o la transición ya estaba aplicada? ¿o nunca va a funcionar? */
export function clasificarError(e: ErrorEnvio | null | undefined): Veredicto {
  const status = e?.status ?? 0, codigo = e?.codigo ?? "";
  if (codigo === "transicion_invalida") return "aplicada";
  if (status === 0 || codigo === "sin_conexion" || status === 408 || status === 429 || status >= 500) return "reintentar";
  if (status === 401) return "reintentar"; // sesión vencida: espera a que el conductor vuelva a entrar
  return "descartar";
}

export const hayAvancesDe = (c: Cola, orden: string) => c.avances.some(a => a.orden === orden);
export const hayPendientes = (c: Cola) => c.avances.length > 0 || Object.values(c.pings).some(p => p.length > 0);

export function encolarAvance(c: Cola, a: Avance): Cola {
  return { ...c, avances: [...c.avances, a] };
}

export function encolarPing(c: Cola, unidad: string, p: Ping): Cola {
  const lista = [...(c.pings[unidad] ?? []), p].slice(-MAX_PINGS);
  return { ...c, pings: { ...c.pings, [unidad]: lista } };
}

/** Quita lo demasiado viejo */
export function podar(c: Cola, ahora: number): Cola {
  const pings: Record<string, Ping[]> = {};
  for (const [u, lista] of Object.entries(c.pings)) {
    const vivos = lista.filter(p => ahora - Date.parse(p.ts) <= MAX_EDAD_PING_MS);
    if (vivos.length) pings[u] = vivos;
  }
  return { ...c, avances: c.avances.filter(a => ahora - a.ts <= MAX_EDAD_AVANCE_MS), pings };
}

export type ResultadoAvances = { restantes: Avance[]; aplicados: Avance[]; descartados: { avance: Avance; motivo: string }[] };

/** Envía los cambios de estatus uno por uno y en orden. Se detiene en el primer error que se arregla esperando
    (así nunca se salta una transición); lo que el servidor ya tenía aplicado o nunca va a aceptar se retira. */
export async function procesarAvances(
  avances: Avance[],
  enviar: (a: Avance) => Promise<unknown>,
  ahora: number = Date.now(),
): Promise<ResultadoAvances> {
  const r: ResultadoAvances = { restantes: [], aplicados: [], descartados: [] };
  for (let i = 0; i < avances.length; i++) {
    const a = avances[i];
    if (ahora - a.ts > MAX_EDAD_AVANCE_MS) { r.descartados.push({ avance: a, motivo: "vencido" }); continue; }
    try {
      await enviar(a);
      r.aplicados.push(a);
    } catch (e) {
      const v = clasificarError(e as ErrorEnvio);
      if (v === "aplicada") r.aplicados.push(a);
      else if (v === "descartar") r.descartados.push({ avance: a, motivo: (e as ErrorEnvio)?.codigo ?? "rechazado" });
      else { r.restantes = avances.slice(i); return r; }
    }
  }
  return r;
}
