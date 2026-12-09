/* =====================================================================================
   TowzDataAdapter — Capa de persistencia ZERO-MOCK para TOWZ ECOSYSTEM
   IndexedDB "TOWZ_ECOSYSTEM_DB" + BroadcastChannel "towz_realtime"
   (fallback: CustomEvent local para Safari sin BC).
   ===================================================================================== */

import { SCHEMA_VERSION } from "../types/towzSchema";
import { apiCentral, hayApi } from "./api";
import type {
  Organizacion, Usuario, UnidadFlotilla, Orden, ManiobraEvidencia,
  CatalogoVehiculoMaestro, CatalogoUnidadTarifa, CatalogoAuxilioVial,
  DiaFestivo, ChatMensaje, FacturaCfdi, AuditoriaLog,
} from "../types/towzSchema";

const DB_NAME = "TOWZ_ECOSYSTEM_DB";
const DB_VERSION = 1;
const BC_NAME = "towz_realtime";

/* ---------- Tablas maestras ---------- */
const STORES = [
  "organizaciones",
  "usuarios",
  "unidades_flotilla",
  "ordenes",
  "maniobras_evidencia",
  "catalogo_vehiculos_maestro",
  "catalogo_unidades_tarifas",
  "catalogo_auxilio_vial",
  "dias_festivos",
  "chat_mensajes",
  "facturas_cfdi",
  "auditoria_logs",
] as const;

type StoreName = typeof STORES[number];

/* ---------- BroadcastChannel con fallback Safari ---------- */
class TowzRealtimeChannel {
  #bc: BroadcastChannel | null = null;
  #listeners = new Map<string, Set<(data: unknown) => void>>();

  constructor() {
    try { this.#bc = new BroadcastChannel(BC_NAME); } catch { /* Safari sin BC */ }
    if (this.#bc) {
      this.#bc.onmessage = (ev) => this.#_dispatch(ev.data);
    }
    /* Fallback: escucha eventos locales en la misma pestaña */
    try {
      window.addEventListener("towz_realtime_fallback", (e: Event) => {
        this.#_dispatch((e as CustomEvent).detail);
      });
    } catch { /* sin window */ }
  }

  #_dispatch(payload: { tipo: string; datos: unknown }) {
    if (!payload || !payload.tipo) return;
    this.#listeners.get(payload.tipo)?.forEach(cb => cb(payload.datos));
  }

  emitir(tipo: string, datos: unknown) {
    const payload = { tipo, datos, _ts: Date.now() };
    if (this.#bc) this.#bc.postMessage(payload);
    /* Fallback: emite también por CustomEvent local */
    try {
      window.dispatchEvent(new CustomEvent("towz_realtime_fallback", { detail: payload }));
    } catch { /* sin window */ }
  }

  escuchar(tipo: string, cb: (data: unknown) => void): () => void {
    if (!this.#listeners.has(tipo)) this.#listeners.set(tipo, new Set());
    this.#listeners.get(tipo)!.add(cb);
    return () => this.#listeners.get(tipo)?.delete(cb);
  }
}

const canal = new TowzRealtimeChannel();

/* ---------- Utilidades ---------- */
function uuid(): string {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, c => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function ahoraIso(): string {
  return new Date().toISOString();
}

/* ---------- Adaptador genérico por tabla ---------- */
class TowzEntityAdapter<T extends object> {
  #store: StoreName;
  #keyPath: string;

  constructor(store: StoreName, keyPath = "id") {
    this.#store = store;
    this.#keyPath = keyPath;
  }

  #tx(mode: IDBTransactionMode): Promise<{ db: IDBDatabase; store: IDBObjectStore }> {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onerror = () => reject(req.error);
      req.onsuccess = () => {
        const db = req.result;
        try {
          const tx = db.transaction(this.#store, mode);
          resolve({ db, store: tx.objectStore(this.#store) });
        } catch (e) { db.close(); reject(e); }
      };
      req.onupgradeneeded = () => {
        const db = req.result;
        STORES.forEach(s => { if (!db.objectStoreNames.contains(s)) db.createObjectStore(s, { keyPath: "id" }); });
      };
    });
  }

  async listar(): Promise<T[]> {
    const { db, store } = await this.#tx("readonly");
    return new Promise((resolve, reject) => {
      const req = store.getAll();
      req.onsuccess = () => { db.close(); resolve(req.result as T[]); };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }

  async obtener(id: string): Promise<T | undefined> {
    const { db, store } = await this.#tx("readonly");
    return new Promise((resolve, reject) => {
      const req = store.get(id);
      req.onsuccess = () => { db.close(); resolve(req.result as T | undefined); };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }

  async crear(obj: Omit<T, "id"> & { id?: string }): Promise<T> {
    const conId = { ...obj, id: (obj as unknown as { id?: string }).id ?? uuid() } as unknown as T;
    const { db, store } = await this.#tx("readwrite");
    return new Promise((resolve, reject) => {
      const req = store.put(conId);
      req.onsuccess = () => {
        db.close();
        canal.emitir(`${this.#store}:creado`, conId);
        resolve(conId);
      };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }

  async actualizar(id: string, patch: Partial<T>): Promise<T> {
    const existente = await this.obtener(id);
    if (!existente) throw new Error(`No encontrado: ${id} en ${this.#store}`);
    const actualizado = { ...existente, ...patch, [this.#keyPath]: id } as unknown as T;
    const { db, store } = await this.#tx("readwrite");
    return new Promise((resolve, reject) => {
      const req = store.put(actualizado);
      req.onsuccess = () => {
        db.close();
        canal.emitir(`${this.#store}:actualizado`, actualizado);
        resolve(actualizado);
      };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }

  async borrar(id: string): Promise<void> {
    const { db, store } = await this.#tx("readwrite");
    return new Promise((resolve, reject) => {
      const req = store.delete(id);
      req.onsuccess = () => {
        db.close();
        canal.emitir(`${this.#store}:borrado`, { id });
        resolve();
      };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }
}

/* ---------- Seed de primer arranque ---------- */
const SEED_KEY = "towz_db_seeded_v2";

async function seedInicial(): Promise<void> {

  /* Abre/crea la base para asegurar que los stores existen */
  await new Promise<void>((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onerror = () => reject(req.error);
    req.onsuccess = () => { req.result.close(); resolve(); };
    req.onupgradeneeded = () => {
      const db = req.result;
      STORES.forEach(s => { if (!db.objectStoreNames.contains(s)) db.createObjectStore(s, { keyPath: "id" }); });
    };
  });

  /* Superusuario semilla — credenciales SOLO desde .env (nunca hardcodeadas).
     En AWS: secretos en SSM/Secrets Manager + hash real (bcrypt/argon2). */
  const env = import.meta.env as Record<string, string | undefined>;
  const superCorreo = (env.VITE_TOWZ_SUPER_CORREO ?? "").trim().toLowerCase();
  const superPassword = env.VITE_TOWZ_SUPER_PASSWORD ?? "";
  if (!superCorreo || !superPassword) {
    console.error("[TOWZ CENTRAL] Faltan VITE_TOWZ_SUPER_CORREO / VITE_TOWZ_SUPER_PASSWORD en .env — no se sembró el superusuario.");
    return;
  }
  const superusuario: Usuario = {
    id: uuid(),
    rol: "superusuario",
    nombre_pila: "Carlos",
    apellidos: "Servín",
    correo: superCorreo,
    telefono: "",
    password_hash: superPassword, // En AWS: hash real (bcrypt/argon2)
    permiso_facturacion: true,
    acceso_app_cliente: false,
    acceso_portal_viewer: true,
    es_operador_activo: false,
    activo: true,
    creado_en: ahoraIso(),
  };

  /* Idempotente: si el superusuario ya existe, sincroniza su contraseña con el .env */
  const existentes = await db.usuarios.listar();
  const previo = existentes.find(u => u.correo.toLowerCase() === superCorreo);
  if (previo) {
    if (previo.password_hash !== superPassword) {
      await db.usuarios.actualizar(previo.id, { password_hash: superPassword });
      console.info("[TOWZ CENTRAL] Contraseña del superusuario sincronizada desde .env");
    }
  } else {
    await db.usuarios.crear(superusuario);
  }

  /* Purga de usuarios de cabina temporales de versiones anteriores —
     el único usuario semilla permanente es el superusuario del .env */
  const LEGACY_CABINA = ["admin@towz.mx", "servicio@towz.mx"];
  for (const correoLegacy of LEGACY_CABINA) {
    const residual = existentes.find(u => u.correo.toLowerCase() === correoLegacy);
    if (residual) {
      await db.usuarios.borrar(residual.id);
      console.info(`[TOWZ CENTRAL] Usuario temporal purgado: ${correoLegacy}`);
    }
  }

  try { localStorage.setItem(SEED_KEY, "1"); } catch { /* lleno */ }

  /* Catálogo de tarifas inicial (compatibilidad v1) */
  const tarifasIniciales: CatalogoUnidadTarifa[] = [
    { clave: "A", nombre_corto: "Ligeros con Rampa", descripcion: "Grúa tipo A para vehículos ligeros con rampa", banderazo: 450, por_km: 38, cargo_minimo: 900, cancelacion: 400, maniobra_especial: 600, hora_espera: 250, segmento_vinculado: "civil", activo: true },
    { clave: "B", nombre_corto: "Ligeros con Grapa", descripcion: "Grúa tipo B para vehículos ligeros con grapa", banderazo: 650, por_km: 45, cargo_minimo: 1200, cancelacion: 500, maniobra_especial: 800, hora_espera: 300, segmento_vinculado: "civil", activo: true },
    { clave: "C", nombre_corto: "3.5 a 10T", descripcion: "Grúa tipo C para vehículos medianos (3.5 a 10 toneladas)", banderazo: 1500, por_km: 50, cargo_minimo: 3000, cancelacion: 900, maniobra_especial: 1500, hora_espera: 500, segmento_vinculado: "civil", activo: true },
    { clave: "D", nombre_corto: "10 a 70T", descripcion: "Grúa tipo D para vehículos pesados (10 a 70 toneladas)", banderazo: 1500, por_km: 50, cargo_minimo: 3500, cancelacion: 1200, maniobra_especial: 2000, hora_espera: 600, segmento_vinculado: "civil", activo: true },
  ];
  for (const t of tarifasIniciales) {
    try { await db.catalogo_unidades_tarifas.crear(t); } catch { /* ya existe */ }
  }

  /* Días festivos iniciales 2026 */
  const festivosIniciales: DiaFestivo[] = [
    { id: uuid(), fecha: "2026-01-01", conmemoracion: "Año Nuevo", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-02-02", conmemoracion: "Día de la Constitución", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-03-16", conmemoracion: "Natalicio de Benito Juárez", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-05-01", conmemoracion: "Día del Trabajo", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-09-16", conmemoracion: "Día de la Independencia", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-11-16", conmemoracion: "Revolución Mexicana", ambito: "nacional", activo: true },
    { id: uuid(), fecha: "2026-12-25", conmemoracion: "Navidad", ambito: "nacional", activo: true },
  ];
  for (const f of festivosIniciales) {
    try { await db.dias_festivos.crear(f); } catch { /* ya existe */ }
  }

  try { localStorage.setItem(SEED_KEY, SCHEMA_VERSION); } catch { /* lleno */ }
}

/* ---------- API pública ---------- */
export const db = {
  organizaciones: new TowzEntityAdapter<Organizacion>("organizaciones"),
  usuarios: new TowzEntityAdapter<Usuario>("usuarios"),
  unidades_flotilla: new TowzEntityAdapter<UnidadFlotilla>("unidades_flotilla"),
  ordenes: new TowzEntityAdapter<Orden>("ordenes"),
  maniobras_evidencia: new TowzEntityAdapter<ManiobraEvidencia>("maniobras_evidencia"),
  catalogo_vehiculos_maestro: new TowzEntityAdapter<CatalogoVehiculoMaestro>("catalogo_vehiculos_maestro"),
  catalogo_unidades_tarifas: new TowzEntityAdapter<CatalogoUnidadTarifa>("catalogo_unidades_tarifas", "clave"),
  catalogo_auxilio_vial: new TowzEntityAdapter<CatalogoAuxilioVial>("catalogo_auxilio_vial"),
  dias_festivos: new TowzEntityAdapter<DiaFestivo>("dias_festivos"),
  chat_mensajes: new TowzEntityAdapter<ChatMensaje>("chat_mensajes"),
  facturas_cfdi: new TowzEntityAdapter<FacturaCfdi>("facturas_cfdi"),
  auditoria_logs: new TowzEntityAdapter<AuditoriaLog>("auditoria_logs"),

  eventos: {
    emitir: (tipo: string, app: string, datos: Record<string, unknown>) => {
      canal.emitir(tipo, { app, datos, ts: ahoraIso() });
    },
    escuchar: (tipo: string, cb: (data: { app: string; datos: Record<string, unknown>; ts: string }) => void) => {
      return canal.escuchar(tipo, (raw) => {
        const d = raw as { app: string; datos: Record<string, unknown>; ts: string };
        cb(d);
      });
    },
  },

  init: seedInicial,
};

/* Con servidor, las unidades y las órdenes salen del backend (solo lectura para Central).
   El mapa y el monitor las piden con db.unidades_flotilla / db.ordenes; se refrescan cada 5 s. */
if (hayApi) {
  const num = (v: string | null) => (v == null ? undefined : Number(v));
  db.unidades_flotilla.listar = async () => (await apiCentral.unidades()).map((u) => ({
    id: u.id, organizacion_id: u.organizacion, operador_actual_id: undefined, numero_economico: u.numero_economico,
    tipo_unidad_clave: u.tipo_unidad, marca_modelo_anio: u.marca_modelo_anio, placas: u.placas,
    estatus_operativo: u.estatus_operativo as UnidadFlotilla["estatus_operativo"],
    lat: num(u.lat), lng: num(u.lng), velocidad_kmh: u.velocidad_kmh ?? undefined, creado_en: "", activo: true,
    operador_nombre: u.operador ?? undefined,
  } as UnidadFlotilla));
  db.usuarios.listar = async () => [];
  db.ordenes.listar = async () => [];
  if (typeof window !== "undefined") setInterval(() => db.eventos.emitir("unidades_flotilla:actualizado", "central", {}), 5000);
}

/* Auto-init: si falla, queda en consola (el login fuerza un reintento de todos modos) */
if (typeof window !== "undefined") {
  db.init().catch((e) => { console.error("[TOWZ CENTRAL] Seed inicial falló — el login reintentará:", e); });
}
