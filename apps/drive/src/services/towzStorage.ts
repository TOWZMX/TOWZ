/* ============================================================================
   towzStorage.ts — Motor de Base de Datos Homologada (TOWZ_ECOSYSTEM_DB v2.0)
   Contrato compartido de las 3 apps (Cliente / Drive / Central).

   Capa 1 · localStorage (< 100 KB): towz_schema_version, towz_session,
             tema visual y lectura de towz_central_cfg (config de Central).
   Capa 2 · IndexedDB("TOWZ_ECOSYSTEM_DB", 2): las 12 tablas relacionales
             (Object Stores con índices) — fotos comprimidas y auditoría.
   Capa 3 · BroadcastChannel("towz_realtime"): mensajería < 1 ms entre
             pestañas/apps con respaldo en evento `storage` (Safari/iOS).
   Capa 4 · TowzDataAdapter: métodos async estandarizados
             (db.ordenes.*, db.unidades.*, db.usuarios.*, db.maniobras.*,
             db.chat.*, db.logs.*) listos para conectarse 1:1 a
             PostgreSQL / Supabase con Row Level Security (RLS).

   ZERO-MOCK: este módulo NO genera ni siembra datos ficticios. Si no hay
   backend configurado (VITE_TOWZ_API_URL), opera en modo local/offline
   contra IndexedDB y las consultas devuelven lo que realmente exista
   (posiblemente vacío).
   ========================================================================== */

import { SCHEMA_VERSION } from "../types/towzSchema";
import { apiDrive, hayApi, ApiError, esDocumentosVencidos } from "./api";
import { avanzarConCola, enviarPing } from "./colaEnvio";
import type { UsuarioApi, UnidadApi, OrdenOperadorApi } from "./api";
import type {
  Organizacion, Usuario, UnidadFlotilla, Orden, ManiobraEvidencia,
  VehiculoMaestro, UnidadTarifa, ConceptoAuxilioVial, DiaFestivo,
  ChatMensaje, FacturaCfdi, AuditoriaLog,
} from "../types/towzSchema";

/* ---------- URL del backend (Amazon) ---------- */
export const API_URL: string = (import.meta.env.VITE_TOWZ_API_URL as string | undefined) ?? "";
export const hayBackend = API_URL.length > 0;


/* ============================================================================
   BACKEND TOWZ (Django) — con VITE_API_URL fijada, el operador trabaja contra
   el servidor: login, unidades, ofertas, estatus, ubicación y evidencia.
   Sin ella, la app sigue en modo local (IndexedDB) como antes.
   ========================================================================== */
const ofertasConocidas = new Map<string, { unidad: string }>(); // orden → unidad con la que se acepta
const ordenesRechazadas = new Set<string>();                     // ofertas que el conductor rechazó (esta sesión)
const evidenciaEnCurso = new Map<string, Promise<void>>();       // orden → subida de fotos en curso
let ultimaPosicion: { lat: number; lng: number } | null = null;

function usuarioDesdeApi(u: UsuarioApi): Usuario {
  return {
    id: u.id, organizacion_id: u.organizacion ?? undefined, rol: u.rol as Usuario["rol"],
    nombre_pila: u.nombre_pila, apellidos: u.apellidos, correo: u.correo, telefono: u.telefono,
    avatar_url: u.avatar_url || undefined, requiere_cambio_password: u.requiere_cambio_password,
    permiso_facturacion: u.permiso_facturacion, acceso_app_cliente: false, acceso_portal_viewer: false,
    es_operador_activo: u.es_operador_activo, licencia_numero: u.licencia_numero || undefined,
    licencia_vigencia: u.licencia_vigencia ?? undefined, activo: true,
  };
}
function unidadDesdeApi(u: UnidadApi, usuarioId: string, organizacionId?: string): UnidadFlotilla {
  return {
    id: u.id, organizacion_id: organizacionId ?? "", operador_actual_id: usuarioId, numero_economico: u.numero_economico,
    tipo_unidad_clave: u.tipo_unidad, marca_modelo_anio: u.marca_modelo_anio, placas: u.placas, foto_url: u.foto_url || undefined,
    estatus_operativo: u.estatus_operativo as UnidadFlotilla["estatus_operativo"],
    lat: u.lat ? Number(u.lat) : undefined, lng: u.lng ? Number(u.lng) : undefined,
    velocidad_kmh: u.velocidad_kmh ?? undefined, ultimo_ping_ts: u.ultimo_ping_ts ?? undefined,
    documentos: u.documentos ?? [], bloqueada_por_documentos: u.bloqueada_por_documentos ?? false,
  };
}
/** Una oferta del servidor llega a la máquina de pasos como orden "asignada" (nombre que ya entiende Drive) */
function ordenDesdeOferta(o: OrdenOperadorApi): Orden {
  if (o.unidad) ofertasConocidas.set(o.id, { unidad: o.unidad });
  return {
    id: o.id, folio_global: o.folio_global ?? undefined, canal_origen: "app_cliente", categoria_servicio: "traslado",
    cliente_id: "", operador_id: undefined, unidad_id: o.unidad, estatus: "asignada",
    tipo_unidad_clave: o.tipo_unidad,
    origen_direccion: o.origen_direccion, origen_lat: Number(o.origen_lat), origen_lng: Number(o.origen_lng),
    destino_direccion: o.destino_direccion, destino_lat: Number(o.destino_lat), destino_lng: Number(o.destino_lng),
    foto_contexto_cliente_url: o.foto_contexto_cliente_url || undefined,
    total_final: Number(o.total_final), payout_operador_monto: (o.payout_operador_monto ?? o.payout_operador_estimado) != null ? Number(o.payout_operador_monto ?? o.payout_operador_estimado) : undefined,
    cliente_info: o.cliente_info,
  } as unknown as Orden;
}
function mensajeApi(e: unknown): string {
  if (e instanceof ApiError) {
    const m: Record<string, string> = {
      credenciales_invalidas: "Correo o contraseña incorrectos.",
      app_no_permitida: "Esta cuenta no tiene acceso a TOWZ Drive.",
      correo_no_verificado: "Confirma tu correo antes de iniciar sesión.",
      sin_conexion: "Sin conexión con el servidor. Revisa tu internet.",
      api_no_configurada: "La app no está conectada al servidor.",
    };
    return m[e.codigo] ?? `No fue posible iniciar sesión (${e.codigo}).`;
  }
  return e instanceof Error ? e.message : "No fue posible iniciar sesión";
}

/* ============================================================================
   CAPA 1 — localStorage (< 100 KB)
   ========================================================================== */
const LS = {
  schema: "towz_schema_version",
  sesion: "towz_session",
  tema: "towz_tema",
  centralCfg: "towz_central_cfg",
} as const;

export interface SesionTowz {
  usuario_id: string;
  correo: string;
  rol: string;
  organizacion_id?: string;
  nombre_pila: string;
  ts: string;
}

export function leerSesion(): SesionTowz | null {
  try {
    const cruda = localStorage.getItem(LS.sesion);
    return cruda ? (JSON.parse(cruda) as SesionTowz) : null;
  } catch { return null; }
}
export function guardarSesion(s: SesionTowz | null): void {
  if (s) localStorage.setItem(LS.sesion, JSON.stringify(s));
  else localStorage.removeItem(LS.sesion);
}

/** Configuración maestra publicada por TOWZ Central (lectura local). */
export function leerCentralCfg<T = Record<string, unknown>>(): T | null {
  try {
    const cruda = localStorage.getItem(LS.centralCfg);
    return cruda ? (JSON.parse(cruda) as T) : null;
  } catch { return null; }
}

/* ============================================================================
   CAPA 2 — IndexedDB("TOWZ_ECOSYSTEM_DB", 2) — 12 tablas
   ========================================================================== */
const DB_NAME = "TOWZ_ECOSYSTEM_DB";
const DB_VERSION = 2;

/** Definición de Object Stores: [nombre, keyPath, índices [nombre, keyPath, unique]] */
const STORES: Array<[string, string, Array<[string, string, boolean]>]> = [
  ["organizaciones", "id", [["tipo_entidad", "tipo_entidad", false]]],
  ["usuarios", "id", [["correo", "correo", true], ["organizacion_id", "organizacion_id", false], ["parent_socio_id", "parent_socio_id", false], ["rol", "rol", false]]],
  ["unidades_flotilla", "id", [["organizacion_id", "organizacion_id", false], ["operador_actual_id", "operador_actual_id", false], ["estatus_operativo", "estatus_operativo", false], ["placas", "placas", true]]],
  ["ordenes", "id", [["folio_global", "folio_global", false], ["cliente_id", "cliente_id", false], ["operador_id", "operador_id", false], ["unidad_id", "unidad_id", false], ["estatus", "estatus", false], ["ts_solicitud", "ts_solicitud", false]]],
  ["maniobras_evidencia", "orden_id", []],
  ["vehiculos_maestro", "id", [["segmento", "segmento", false], ["marca", "marca", false]]],
  ["catalogo_unidades_tarifas", "clave", [["activo", "activo", false]]],
  ["conceptos_auxilio_vial", "id", [["activo", "activo", false]]],
  ["dias_festivos", "id", [["fecha", "fecha", true]]],
  ["chat_mensajes", "id", [["par_id", "par_id", false], ["orden_id", "orden_id", false], ["ts", "ts", false]]],
  ["facturas_cfdi", "id", [["orden_id", "orden_id", false], ["mes_fiscal", "mes_fiscal", false]]],
  ["auditoria_log", "id", [["usuario_id", "usuario_id", false], ["app_origen", "app_origen", false], ["ts", "ts", false]]],
];

let dbPromesa: Promise<IDBDatabase> | null = null;

function abrirDB(): Promise<IDBDatabase> {
  if (dbPromesa) return dbPromesa;
  dbPromesa = new Promise((resolver, rechazar) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      for (const [nombre, keyPath, indices] of STORES) {
        let store: IDBObjectStore;
        if (!db.objectStoreNames.contains(nombre)) {
          store = db.createObjectStore(nombre, { keyPath });
        } else {
          store = req.transaction!.objectStore(nombre);
        }
        for (const [idx, camino, unico] of indices) {
          if (!store.indexNames.contains(idx)) store.createIndex(idx, camino, { unique: unico });
        }
      }
    };
    req.onsuccess = () => resolver(req.result);
    req.onerror = () => rechazar(req.error);
  });
  return dbPromesa;
}

type Modo = "readonly" | "readwrite";

async function conStore<T>(store: string, modo: Modo, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await abrirDB();
  return new Promise((resolver, rechazar) => {
    const tx = db.transaction(store, modo);
    const req = fn(tx.objectStore(store));
    req.onsuccess = () => resolver(req.result);
    req.onerror = () => rechazar(req.error);
  });
}

function uuid(): string {
  return crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
}

/* ============================================================================
   CAPA 3 — BroadcastChannel("towz_realtime") + respaldo storage (Safari/iOS)
   ========================================================================== */
export interface MensajeRealtime {
  tipo: string;               // ej. "unidad_ping", "orden_actualizada", "chat"
  payload: unknown;
  origen: "cliente" | "drive" | "central";
  ts: string;
}

type Oyente = (msg: MensajeRealtime) => void;

let canal: BroadcastChannel | null = null;
const oyentes = new Set<Oyente>();
const LS_BUS = "towz_realtime_fallback";

function asegurarCanal(): void {
  if (canal || typeof BroadcastChannel === "undefined") return;
  canal = new BroadcastChannel("towz_realtime");
  canal.onmessage = (ev) => emitirLocal(ev.data as MensajeRealtime);
}
function emitirLocal(msg: MensajeRealtime): void {
  oyentes.forEach((fn) => { try { fn(msg); } catch { /* oyente aislado */ } });
}
if (typeof window !== "undefined") {
  window.addEventListener("storage", (ev) => {
    if (ev.key !== LS_BUS || !ev.newValue) return;
    try { emitirLocal(JSON.parse(ev.newValue) as MensajeRealtime); } catch { /* ignorar */ }
  });
}

export const realtime = {
  suscribir(fn: Oyente): () => void {
    asegurarCanal();
    oyentes.add(fn);
    return () => { oyentes.delete(fn); };
  },
  publicar(msg: MensajeRealtime): void {
    asegurarCanal();
    if (canal) canal.postMessage(msg);
    // Respaldo Safari/iOS (el evento storage NO dispara en la pestaña emisora)
    try { localStorage.setItem(LS_BUS, JSON.stringify(msg)); } catch { /* cuota */ }
  },
};

/* ============================================================================
   CAPA 4 — TowzDataAdapter
   Remote-first: si VITE_TOWZ_API_URL está configurada, habla con el backend
   (PostgreSQL/Supabase vía API). Si no, opera 100% local contra IndexedDB
   (modo offline). Misma firma en ambos casos.
   ========================================================================== */
async function api<T>(ruta: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_URL}${ruta}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!resp.ok) throw new Error(`API ${resp.status}: ${ruta}`);
  return resp.json() as Promise<T>;
}

function crudLocal<T extends object>(store: string) {
  return {
    async listar(): Promise<T[]> {
      return conStore<T[]>(store, "readonly", (s) => s.getAll() as IDBRequest<T[]>);
    },
    async porIndice<K extends IDBValidKey>(indice: string, valor: K): Promise<T[]> {
      return conStore<T[]>(store, "readonly", (s) => s.index(indice).getAll(valor) as IDBRequest<T[]>);
    },
    async obtener(clave: string): Promise<T | undefined> {
      return conStore<T | undefined>(store, "readonly", (s) => s.get(clave) as IDBRequest<T | undefined>);
    },
    async guardar(fila: T): Promise<T> {
      await conStore(store, "readwrite", (s) => s.put(fila));
      return fila;
    },
    async eliminar(clave: string): Promise<void> {
      await conStore(store, "readwrite", (s) => s.delete(clave));
    },
  };
}

/* ---------- Fachada db.* ---------- */
const usuariosLocal = crudLocal<Usuario>("usuarios");
const unidadesLocal = crudLocal<UnidadFlotilla>("unidades_flotilla");
const ordenesLocal = crudLocal<Orden>("ordenes");
const maniobrasLocal = crudLocal<ManiobraEvidencia>("maniobras_evidencia");
const chatLocal = crudLocal<ChatMensaje>("chat_mensajes");
const logsLocal = crudLocal<AuditoriaLog>("auditoria_log");

export const db = {
  usuarios: {
    async obtener(id: string): Promise<Usuario | undefined> {
      if (hayBackend) return api<Usuario | undefined>(`/usuarios/${id}`);
      return usuariosLocal.obtener(id);
    },
    async porCorreo(correo: string): Promise<Usuario | undefined> {
      if (hayBackend) return api<Usuario | undefined>(`/usuarios/por-correo?correo=${encodeURIComponent(correo)}`);
      const lista = await usuariosLocal.porIndice("correo", correo.trim().toLowerCase());
      return lista[0];
    },
    async listarPorOrganizacion(organizacionId: string): Promise<Usuario[]> {
      if (hayApi) return (await apiDrive.socioOperadores()) as Usuario[];
      if (hayBackend) return api<Usuario[]>(`/usuarios?organizacion_id=${organizacionId}`);
      return usuariosLocal.porIndice("organizacion_id", organizacionId);
    },
    async guardar(u: Usuario): Promise<Usuario> {
      if (hayBackend) return api<Usuario>("/usuarios", { method: "PUT", body: JSON.stringify(u) });
      return usuariosLocal.guardar({ ...u, correo: u.correo.trim().toLowerCase() });
    },
  },

  unidades: {
    async listarPorOrganizacion(organizacionId: string): Promise<UnidadFlotilla[]> {
      if (hayApi) return (await apiDrive.socioUnidades()) as UnidadFlotilla[];
      if (hayBackend) return api<UnidadFlotilla[]>(`/unidades?organizacion_id=${organizacionId}`);
      return unidadesLocal.porIndice("organizacion_id", organizacionId);
    },
    async listarPorOperador(operadorId: string): Promise<UnidadFlotilla[]> {
      if (hayApi) return (await apiDrive.misUnidades()).map((u) => unidadDesdeApi(u, operadorId));
      if (hayBackend) return api<UnidadFlotilla[]>(`/unidades?operador_actual_id=${operadorId}`);
      return unidadesLocal.porIndice("operador_actual_id", operadorId);
    },
    async guardar(u: UnidadFlotilla): Promise<UnidadFlotilla> {
      if (hayBackend) return api<UnidadFlotilla>("/unidades", { method: "PUT", body: JSON.stringify(u) });
      return unidadesLocal.guardar(u);
    },
    async actualizarEstatus(id: string, estatus: UnidadFlotilla["estatus_operativo"], extra?: Partial<UnidadFlotilla>): Promise<void> {
      if (hayApi) {
        // Los estatus en_ruta_* y en_maniobra los pone el servidor al avanzar la orden; aquí solo los que decide el conductor
        if (["disponible", "desconectado", "pausa_combustible", "pausa_tecnica", "falla"].includes(estatus)) {
          try { await apiDrive.estatusUnidad(id, estatus); }
          catch (e) { if (esDocumentosVencidos(e)) throw e; /* la orden activa puede impedirlo; el servidor manda */ }
        }
        return;
      }
      if (hayBackend) { await api(`/unidades/${id}/estatus`, { method: "PATCH", body: JSON.stringify({ estatus_operativo: estatus, ...extra }) }); return; }
      const unidad = await unidadesLocal.obtener(id);
      if (unidad) await unidadesLocal.guardar({ ...unidad, estatus_operativo: estatus, ...extra });
    },
    async ping(id: string, lat: number, lng: number, velocidadKmh?: number): Promise<void> {
      const extra = { lat, lng, velocidad_kmh: velocidadKmh, ultimo_ping_ts: new Date().toISOString() };
      if (hayApi) { ultimaPosicion = { lat, lng }; await enviarPing(id, lat, lng, velocidadKmh); return; }
      if (hayBackend) { await api(`/unidades/${id}/ping`, { method: "POST", body: JSON.stringify(extra) }); }
      const unidad = await unidadesLocal.obtener(id);
      if (unidad) await unidadesLocal.guardar({ ...unidad, ...extra });
      realtime.publicar({ tipo: "unidad_ping", payload: { id, ...extra }, origen: "drive", ts: extra.ultimo_ping_ts });
    },
  },

  ordenes: {
    async listarPorOperador(operadorId: string): Promise<Orden[]> {
      if (hayApi) {
        const ofertas = await apiDrive.ofertas();
        return ofertas.filter((o) => !ordenesRechazadas.has(o.id)).map(ordenDesdeOferta);
      }
      if (hayBackend) return api<Orden[]>(`/ordenes?operador_id=${operadorId}`);
      return ordenesLocal.porIndice("operador_id", operadorId);
    },
    /** El servicio que este operador tiene a medias (aceptado y sin concluir), con su estatus real; sirve para retomarlo al reabrir la app */
    async activaDeOperador(): Promise<Orden | undefined> {
      if (!hayApi) return undefined;
      const o = (await apiDrive.ordenes()).find(x => ["asignada", "en_origen", "maniobra", "en_traslado", "descenso"].includes(x.estatus));
      return o ? ({ ...ordenDesdeOferta(o), estatus: o.estatus } as Orden) : undefined;
    },
    async listarPorUnidades(unidadIds: string[]): Promise<Orden[]> {
      if (hayApi) return (await apiDrive.socioOrdenes(unidadIds)) as Orden[];
      if (hayBackend) return api<Orden[]>(`/ordenes?unidad_ids=${unidadIds.join(",")}`);
      const todas = await ordenesLocal.listar();
      return todas.filter((o) => o.unidad_id && unidadIds.includes(o.unidad_id));
    },
    async obtener(id: string): Promise<Orden | undefined> {
      if (hayBackend) return api<Orden | undefined>(`/ordenes/${id}`);
      return ordenesLocal.obtener(id);
    },
    async guardar(orden: Orden): Promise<Orden> {
      if (hayBackend) return api<Orden>("/ordenes", { method: "PUT", body: JSON.stringify(orden) });
      const guardada = await ordenesLocal.guardar(orden);
      realtime.publicar({ tipo: "orden_actualizada", payload: { id: orden.id, estatus: orden.estatus }, origen: "drive", ts: new Date().toISOString() });
      return guardada;
    },
    async actualizarEstatus(id: string, estatus: Orden["estatus"], extra?: Partial<Orden>): Promise<void> {
      if (hayApi) {
        if (estatus === "en_origen") {
          const oferta = ofertasConocidas.get(id);
          if (!oferta) throw new Error("La solicitud ya no está disponible.");
          await apiDrive.aceptar(id, oferta.unidad);
          await apiDrive.avanzar(id, "en_origen"); // aceptar deja la orden "asignada"; el conductor sale hacia el origen
        } else if (estatus === "buscando") {
          // Rechazo de una oferta: no se vuelve a mostrar en esta sesión
          ordenesRechazadas.add(id);
          try { await apiDrive.soltar(id); } catch { /* era solo una oferta, no una orden aceptada */ }
        } else if (estatus === "cancelada") {
          try { await apiDrive.cancelar(id, extra?.cancelacion_razon ?? ""); }
          catch (e) { if (e instanceof ApiError && e.codigo === "usa_soltar_antes_de_recoger") await apiDrive.soltar(id); else throw e; }
        } else {
          if (estatus === "completada") await evidenciaEnCurso.get(id); // la evidencia debe estar guardada antes de cerrar
          await avanzarConCola(id, estatus, ultimaPosicion?.lat, ultimaPosicion?.lng);
        }
        return;
      }
      if (hayBackend) { await api(`/ordenes/${id}/estatus`, { method: "PATCH", body: JSON.stringify({ estatus, ...extra }) }); return; }
      const orden = await ordenesLocal.obtener(id);
      if (orden) await this.guardar({ ...orden, estatus, ...extra });
    },
  },

  maniobras: {
    async guardar(m: ManiobraEvidencia): Promise<ManiobraEvidencia> {
      if (hayApi) {
        // Las fotos salen del teléfono una vez: se suben al servidor y la evidencia las enlaza
        const subida = (async () => {
          const f = async (d: string) => (d ? apiDrive.subirFoto(d, "evidencia", m.orden_id) : "");
          const [placa, frente, izq, tras, der] = await Promise.all([f(m.foto_placa_url), f(m.foto_frente_url), f(m.foto_izquierdo_url), f(m.foto_trasero_url), f(m.foto_derecho_url)]);
          const extras = await Promise.all((m.fotos_adicionales_urls ?? []).map((d) => apiDrive.subirFoto(d, "evidencia", m.orden_id)));
          const firma = m.firma_cliente_url ? await apiDrive.subirFoto(m.firma_cliente_url, "firma", m.orden_id) : "";
          await apiDrive.evidencia(m.orden_id, {
            ...m, orden_id: undefined, foto_placa_url: placa, foto_frente_url: frente, foto_izquierdo_url: izq,
            foto_trasero_url: tras, foto_derecho_url: der, fotos_adicionales_urls: extras, firma_cliente_url: firma,
          });
        })();
        evidenciaEnCurso.set(m.orden_id, subida);
        await subida;
        return m;
      }
      if (hayBackend) return api<ManiobraEvidencia>("/maniobras", { method: "PUT", body: JSON.stringify(m) });
      return maniobrasLocal.guardar(m);
    },
    async obtener(ordenId: string): Promise<ManiobraEvidencia | undefined> {
      if (hayBackend) return api<ManiobraEvidencia | undefined>(`/maniobras/${ordenId}`);
      return maniobrasLocal.obtener(ordenId);
    },
  },

  chat: {
    async listarPorOrden(ordenId: string): Promise<ChatMensaje[]> {
      if (hayBackend) return api<ChatMensaje[]>(`/chat?orden_id=${ordenId}`);
      return chatLocal.porIndice("orden_id", ordenId);
    },
    /* Historial por PAR cliente↔operador: sobrevive entre servicios del mismo par */
    async listarPorPar(parId: string): Promise<ChatMensaje[]> {
      if (hayBackend) return api<ChatMensaje[]>(`/chat?par_id=${encodeURIComponent(parId)}`);
      return chatLocal.porIndice("par_id", parId);
    },
    async enviar(msg: Omit<ChatMensaje, "id" | "ts" | "leido">): Promise<ChatMensaje> {
      const completo: ChatMensaje = { ...msg, id: uuid(), ts: new Date().toISOString(), leido: false };
      if (hayBackend) return api<ChatMensaje>("/chat", { method: "POST", body: JSON.stringify(completo) });
      await chatLocal.guardar(completo);
      const origen = msg.emisor_rol === "cliente" ? "cliente" : msg.emisor_rol === "central" ? "central" : "drive";
      realtime.publicar({ tipo: "chat", payload: completo, origen, ts: completo.ts });
      return completo;
    },
  },

  logs: {
    async registrar(log: Omit<AuditoriaLog, "id" | "ts">): Promise<void> {
      const completo: AuditoriaLog = { ...log, id: uuid(), ts: new Date().toISOString() };
      if (hayBackend) { await api("/auditoria", { method: "POST", body: JSON.stringify(completo) }).catch(() => {}); return; }
      await logsLocal.guardar(completo).catch(() => {});
    },
  },

  /* Catálogos (solo lectura operativa; los administra Central) */
  catalogos: {
    organizaciones: {
      ...crudLocal<Organizacion>("organizaciones"),
      async obtener(id: string): Promise<Organizacion | undefined> {
        if (hayApi) { try { return (await apiDrive.socioOrganizacion()) as Organizacion; } catch { return undefined; } }
        return crudLocal<Organizacion>("organizaciones").obtener(id);
      },
    },
    vehiculos: crudLocal<VehiculoMaestro>("vehiculos_maestro"),
    tarifas: crudLocal<UnidadTarifa>("catalogo_unidades_tarifas"),
    auxilioVial: crudLocal<ConceptoAuxilioVial>("conceptos_auxilio_vial"),
    diasFestivos: crudLocal<DiaFestivo>("dias_festivos"),
    facturas: crudLocal<FacturaCfdi>("facturas_cfdi"),
  },
};

/* ============================================================================
   AUTENTICACIÓN — backend (VITE_TOWZ_API_URL) o credencial local.
   ZERO-MOCK: no hay cuentas semilla. Las cuentas las crea TOWZ Central (o el
   Socio de Flotilla para sus operadores). En modo local las credenciales se
   guardan con hash SHA-256+sal en `towz_credenciales` (alta explícita del
   administrador — ver traspaso/27 y 29).
   ========================================================================== */
const LS_CRED = "towz_credenciales";

async function sha256(texto: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texto));
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, "0")).join("");
}

function leerCredenciales(): Record<string, { hash: string; sal: string }> {
  try { return JSON.parse(localStorage.getItem(LS_CRED) || "{}"); } catch { return {}; }
}

/** Alta explícita de una credencial local (modo sin backend). La usan las
    pantallas de administración; NUNCA se invoca con datos prefabricados. */
export async function registrarCredencialLocal(correo: string, password: string): Promise<void> {
  const sal = crypto.randomUUID();
  const todas = leerCredenciales();
  todas[correo.trim().toLowerCase()] = { hash: await sha256(sal + password), sal };
  localStorage.setItem(LS_CRED, JSON.stringify(todas));
}

/* ---------- Bootstrap del SUPERUSUARIO de verificación (vía ENV) ----------
   Las credenciales llegan por variables de entorno (NUNCA hardcodeadas en el
   código fuente): VITE_TOWZ_BOOTSTRAP_SU_CORREO / VITE_TOWZ_BOOTSTRAP_SU_PASSWORD.
   Se ejecuta UNA sola vez por dispositivo: si el correo ya tiene usuario o
   credencial, no hace nada. Pensado para verificación local/staging — en
   producción el superusuario lo provisiona el backend y estas variables se
   retiran del build (Vite las hornea en el bundle: no son secreto ahí). */
/* Credenciales del superusuario de verificación. DOS fuentes en cadena:
   1) ENV de Vite (horneado en build) — la preferida.
   2) public/towz-bootstrap.json (runtime) — fallback porque la plataforma de
      preview puede reconstruir SIN el .env. Mismo nivel de exposición que el
      bundle; el JSON se ELIMINA en producción (documentado en README). */
let suRuntime: { correo: string; password: string } | null | undefined; // undefined = aún no cargado

export async function cargarBootstrapRuntime(): Promise<void> {
  if (suRuntime !== undefined || hayBackend) return;
  try {
    const resp = await fetch("/towz-bootstrap.json", { cache: "no-store" });
    if (!resp.ok) { suRuntime = null; return; }
    const json = await resp.json() as { superusuario?: { correo?: string; password?: string } };
    const su = json.superusuario;
    suRuntime = su?.correo && su?.password
      ? { correo: su.correo.trim().toLowerCase(), password: su.password }
      : null;
  } catch { suRuntime = null; }
}

function credencialesEnvSU(): { correo: string; password: string } | null {
  const correo = (import.meta.env.VITE_TOWZ_BOOTSTRAP_SU_CORREO as string | undefined)?.trim().toLowerCase();
  const password = import.meta.env.VITE_TOWZ_BOOTSTRAP_SU_PASSWORD as string | undefined;
  if (correo && password && !hayBackend) return { correo, password };
  if (!hayBackend && suRuntime) return suRuntime; // fallback runtime (JSON)
  return null;
}

/** true cuando el build trae horneado el bootstrap del superusuario (UI puede
    mostrar el indicador "Verificación local activa"). NO expone la contraseña. */
export function haySuperusuarioEnv(): boolean {
  return credencialesEnvSU() !== null;
}

/* Identidad del superusuario ENV. Persistida en IndexedDB cuando es posible;
   TRANSITORIA (mismo shape) cuando el storage del navegador está bloqueado —
   el acceso de verificación NO debe depender de IndexedDB. */
const SU_ENV_ID = "su-env-bootstrap";
function usuarioSUEnv(correo: string, id?: string): Usuario {
  return {
    id: id ?? SU_ENV_ID,
    rol: "superusuario",
    nombre_pila: "Superusuario",
    apellidos: "TOWZ",
    correo,
    telefono: "",
    permiso_facturacion: true,
    acceso_app_cliente: true,
    acceso_portal_viewer: true,
    es_operador_activo: false,
    activo: true,
  };
}

export async function bootstrapSuperusuario(): Promise<boolean> {
  const env = credencialesEnvSU();
  if (!env) return false;
  try {
    const credenciales = leerCredenciales();
    if (!credenciales[env.correo]) await registrarCredencialLocal(env.correo, env.password);
    const existente = await db.usuarios.porCorreo(env.correo).catch(() => undefined);
    if (!existente) await db.usuarios.guardar(usuarioSUEnv(env.correo));
    console.info("[TOWZ] Superusuario de verificación listo:", env.correo);
    return true;
  } catch (e) {
    /* El acceso NO se pierde por esto: auth.login valida el par ENV directo */
    console.warn("[TOWZ] Bootstrap SU no pudo persistir (storage bloqueado?) — el login ENV sigue disponible.", e);
    return false;
  }
}

export const auth = {
  /** Con una sesión guardada (VITE_API_URL): trae la cuenta del servidor, sin contraseña */
  async restaurar(): Promise<Usuario> { return usuarioDesdeApi(await apiDrive.yo()); },
  /** Valida correo+contraseña y devuelve el Usuario del contrato.
      Lanza Error con mensaje en español para la UI. */
  async login(correo: string, password: string): Promise<Usuario> {
    const limpio = correo.trim().toLowerCase();
    if (hayApi) {
      try { return usuarioDesdeApi(await apiDrive.login(limpio, password)); }
      catch (e) { throw new Error(mensajeApi(e)); }
    }
    await cargarBootstrapRuntime(); // fallback JSON cargado antes de comparar
    if (hayBackend) {
      const r = await api<{ usuario: Usuario }>("/auth/login", { method: "POST", body: JSON.stringify({ correo: limpio, password }) });
      return r.usuario;
    }
    /* 1) Superusuario de verificación por ENV: comparación DIRECTA (sin hash
       ni IndexedDB en el camino crítico) — funciona aunque el storage del
       navegador esté bloqueado. Persiste best-effort para la sesión. */
    const env = credencialesEnvSU();
    if (env && limpio === env.correo) {
      if (password !== env.password) throw new Error("Contraseña incorrecta del superusuario de verificación (distingue mayúsculas y minúsculas).");
      void bootstrapSuperusuario();
      const persistido = await db.usuarios.porCorreo(limpio).catch(() => undefined);
      return persistido ?? usuarioSUEnv(limpio);
    }
    /* 2) Credenciales locales (SHA-256 + sal) */
    const cred = leerCredenciales()[limpio];
    if (!cred || cred.hash !== await sha256(cred.sal + password)) {
      throw new Error("Credenciales incorrectas. Tu cuenta se da de alta en TOWZ Central.");
    }
    const usuario = await db.usuarios.porCorreo(limpio);
    if (!usuario) throw new Error("La credencial existe pero el usuario no está en este dispositivo. Sincroniza con TOWZ Central.");
    if (!usuario.activo) throw new Error("Esta cuenta está desactivada. Contacta a TOWZ Central.");
    return usuario;
  },

  /** Cambio de contraseña del usuario autenticado. Verifica la actual y
      re-almacena SOLO el hash (SHA-256 + sal) — jamás texto plano. */
  async cambiarPassword(correo: string, actual: string, nueva: string): Promise<void> {
    const limpio = correo.trim().toLowerCase();
    if (hayBackend) {
      await api("/auth/cambiar-password", { method: "POST", body: JSON.stringify({ correo: limpio, actual, nueva }) });
      return;
    }
    const cred = leerCredenciales()[limpio];
    if (!cred || cred.hash !== await sha256(cred.sal + actual)) {
      throw new Error("La contraseña actual no es correcta.");
    }
    await registrarCredencialLocal(limpio, nueva);
  },
};

/* ---------- Validación de versión (Splash Handshake) ---------- */
export function validarSchema(): boolean {
  const guardada = localStorage.getItem(LS.schema);
  if (guardada !== SCHEMA_VERSION) {
    localStorage.setItem(LS.schema, SCHEMA_VERSION);
  }
  return true;
}
