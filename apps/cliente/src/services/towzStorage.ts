/* =====================================================================================
   TOWZ STORAGE — 4 capas de arquitectura de datos (v2.0.0)
   =====================================================================================
   Capa 1: localStorage (< 100 KB) — sesión, config, tema, correos confirmados
   Capa 2: IndexedDB("TOWZ_ECOSYSTEM_DB", 2) — 12 object stores con índices
   Capa 3: BroadcastChannel("towz_realtime") — sync entre pestañas/apps
   Capa 4: TowzDataAdapter (db.*) — API unificada lista para swap a PostgreSQL

   SWAP POINT (Capa 4): reemplazar las implementaciones internas de cada
   método db.* por fetch() a backend sin cambiar la firma de los consumidores.
   ===================================================================================== */

import type {
  Organizacion, Usuario, UnidadFlotilla, Orden,
  VehiculoMaestro, UnidadTarifa, ConceptoAuxilioVial, DiaFestivo,
  ChatMensaje, AuditoriaLog,
} from "@/types/towzSchema";

/* ================= CAPA 1: localStorage ================= */
const LS = {
  get<T>(key: string, fallback: T): T {
    try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : fallback; } catch { return fallback; }
  },
  set(key: string, value: unknown): void {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* lleno */ }
  },
  remove(key: string): void {
    try { localStorage.removeItem(key); } catch { /* */ }
  },
};

/* Persistencia ligera: sesión activa, tema, config de Central, correos confirmados */
export const session = {
  get sesion() { return LS.get<string | null>("towz_sesion", null); },
  set sesion(v: string | null) { LS.set("towz_sesion", v); },
  get loginMetodo() { return LS.get<string | null>("towz_login_metodo", null); },
  set loginMetodo(v: string | null) { LS.set("towz_login_metodo", v); },
  get cuenta() { return LS.get<Record<string, unknown> | null>("towz_cuenta_datos", null); },
  set cuenta(v: Record<string, unknown> | null) { LS.set("towz_cuenta_datos", v); },
  get schemaVersion() { return LS.get<string>("towz_schema_version", ""); },
  set schemaVersion(v: string) { LS.set("towz_schema_version", v); },
};

/* Lista de correos confirmados (capa 1, migrable a campo de Usuario en backend).
   Con RESPALDO EN MEMORIA: si localStorage está bloqueado (iframe sandbox,
   modo privado) la confirmación sigue funcionando durante la sesión. */
let memCorreosConf: string[] | null = null;
function leerCorreosConf(): string[] {
  if (memCorreosConf === null) memCorreosConf = LS.get<string[]>("towz_correo_conf", []);
  return memCorreosConf;
}
export function correoEstaConfirmado(correo: string): boolean {
  return leerCorreosConf().includes(correo.trim().toLowerCase());
}
export function marcarCorreoConfirmado(correo: string): void {
  const l = leerCorreosConf();
  const e = correo.trim().toLowerCase();
  if (!l.includes(e)) { l.push(e); LS.set("towz_correo_conf", l); }
}

/* ================= CAPA 2: IndexedDB ================= */
const DB_NAME = "TOWZ_ECOSYSTEM_DB";
const DB_VERSION = 2;

type StoreName =
  | "organizaciones" | "usuarios" | "unidades_flotilla" | "ordenes"
  | "maniobra_evidencias" | "vehiculos_maestro" | "unidades_tarifas"
  | "conceptos_auxilio_vial" | "dias_festivos" | "chat_mensajes"
  | "facturas_cfdi" | "auditoria_logs";

const STORE_NAMES: StoreName[] = [
  "organizaciones", "usuarios", "unidades_flotilla", "ordenes",
  "maniobra_evidencias", "vehiculos_maestro", "unidades_tarifas",
  "conceptos_auxilio_vial", "dias_festivos", "chat_mensajes",
  "facturas_cfdi", "auditoria_logs",
];

let dbPromise: Promise<IDBDatabase> | null = null;

function openDB(): Promise<IDBDatabase> {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onerror = () => reject(req.error);
    req.onsuccess = () => resolve(req.result);
    req.onupgradeneeded = (event) => {
      const db = (event.target as IDBOpenDBRequest).result;
      for (const name of STORE_NAMES) {
        if (!db.objectStoreNames.contains(name)) {
          const store = db.createObjectStore(name, { keyPath: "id" });
          if (name === "usuarios") store.createIndex("correo", "correo", { unique: true });
          if (name === "ordenes") {
            store.createIndex("cliente_id", "cliente_id", { unique: false });
            store.createIndex("folio_global", "folio_global", { unique: false });
          }
          if (name === "unidades_flotilla") {
            store.createIndex("organizacion_id", "organizacion_id", { unique: false });
            store.createIndex("operador_actual_id", "operador_actual_id", { unique: false });
          }
          if (name === "chat_mensajes") {
            store.createIndex("par_id", "par_id", { unique: false });
            store.createIndex("orden_id", "orden_id", { unique: false });
          }
          if (name === "auditoria_logs") store.createIndex("usuario_id", "usuario_id", { unique: false });
        }
      }
    };
  });
  return dbPromise;
}

async function tx<T>(store: StoreName, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction([store], mode);
    const objectStore = transaction.objectStore(store);
    const req = fn(objectStore);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function getAll<T>(store: StoreName): Promise<T[]> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction([store], "readonly");
    const objectStore = transaction.objectStore(store);
    const req = objectStore.getAll();
    req.onsuccess = () => resolve(req.result as T[]);
    req.onerror = () => reject(req.error);
  });
}

async function getByIndex<T>(store: StoreName, indexName: string, value: IDBValidKey): Promise<T[]> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction([store], "readonly");
    const objectStore = transaction.objectStore(store);
    const index = objectStore.index(indexName);
    const req = index.getAll(value);
    req.onsuccess = () => resolve(req.result as T[]);
    req.onerror = () => reject(req.error);
  });
}

/* ================= CAPA 3: BroadcastChannel ================= */
const BC_NAME = "towz_realtime";

function getBC(): BroadcastChannel | null {
  try { return new BroadcastChannel(BC_NAME); } catch { return null; }
}

function emitBC(tipo: string, payload: unknown): void {
  const bc = getBC();
  if (!bc) return;
  try { bc.postMessage({ tipo, payload, ts: Date.now() }); } catch { /* */ }
}

function onBC(tipo: string, cb: (payload: unknown) => void): () => void {
  const bc = getBC();
  if (!bc) return () => {};
  const handler = (ev: MessageEvent) => {
    if (ev.data?.tipo === tipo) cb(ev.data.payload);
  };
  bc.addEventListener("message", handler);
  return () => bc.removeEventListener("message", handler);
}

/* Respaldo con storage event para Safari/iOS */
function onStorage(tipo: string, cb: (payload: unknown) => void): () => void {
  const handler = (e: StorageEvent) => {
    if (e.key !== "towz_bc_emit") return;
    try {
      const d = JSON.parse(e.newValue || "{}");
      if (d.tipo === tipo) cb(d.payload);
    } catch { /* */ }
  };
  window.addEventListener("storage", handler);
  return () => window.removeEventListener("storage", handler);
}

/* ================= CAPA 4: TowzDataAdapter ================= */

/* Subscriptores internos por dominio */
const subs = {
  ordenes: new Set<() => void>(),
  unidades: new Set<() => void>(),
  usuarios: new Set<() => void>(),
  organizaciones: new Set<() => void>(),
  chat: new Set<() => void>(),
  logs: new Set<() => void>(),
};

function notify(domain: keyof typeof subs) {
  subs[domain].forEach((fn) => { try { fn(); } catch { /* */ } });
  emitBC(`db:${domain}`, {});
}

function subscribe(domain: keyof typeof subs, cb: () => void): () => void {
  subs[domain].add(cb);
  const offBC = onBC(`db:${domain}`, cb);
  const offStorage = onStorage(`db:${domain}`, cb);
  return () => {
    subs[domain].delete(cb);
    offBC();
    offStorage();
  };
}

/* ------------------------------------------------------------------
   SWAP POINT: las implementaciones de cada método debajo se reemplazan
   por fetch() a backend PostgreSQL / Supabase manteniendo las mismas
   firmas de función. Los consumidores (componentes) NO se tocan.
   ------------------------------------------------------------------ */

export const db = {
  /* ===== ORGANIZACIONES ===== */
  organizaciones: {
    async crear(o: Organizacion): Promise<Organizacion> {
      await tx("organizaciones", "readwrite", (s) => s.put(o));
      notify("organizaciones");
      return o;
    },
    async obtener(id: string): Promise<Organizacion | undefined> {
      return tx("organizaciones", "readonly", (s) => s.get(id));
    },
    async porNombre(nombreComercial: string): Promise<Organizacion | undefined> {
      const all = await getAll<Organizacion>("organizaciones");
      return all.find((o) => o.nombre_comercial === nombreComercial);
    },
    suscribir(cb: () => void): () => void {
      return subscribe("organizaciones", cb);
    },
  },

  /* ===== ÓRDENES ===== */
  ordenes: {
    async crear(o: Orden): Promise<Orden> {
      await tx("ordenes", "readwrite", (s) => s.put(o));
      notify("ordenes");
      return o;
    },
    async obtener(id: string): Promise<Orden | undefined> {
      return tx("ordenes", "readonly", (s) => s.get(id));
    },
    async actualizar(id: string, cambios: Partial<Orden>): Promise<Orden | undefined> {
      const existing = await db.ordenes.obtener(id);
      if (!existing) return undefined;
      const updated = { ...existing, ...cambios };
      await tx("ordenes", "readwrite", (s) => s.put(updated));
      notify("ordenes");
      return updated;
    },
    async listarPorCliente(clienteId: string): Promise<Orden[]> {
      return getByIndex<Orden>("ordenes", "cliente_id", clienteId);
    },
    async listarTodas(): Promise<Orden[]> {
      return getAll<Orden>("ordenes");
    },
    suscribir(cb: () => void): () => void {
      return subscribe("ordenes", cb);
    },
  },

  /* ===== UNIDADES ===== */
  unidades: {
    async crear(u: UnidadFlotilla): Promise<UnidadFlotilla> {
      await tx("unidades_flotilla", "readwrite", (s) => s.put(u));
      notify("unidades");
      return u;
    },
    async obtener(id: string): Promise<UnidadFlotilla | undefined> {
      return tx("unidades_flotilla", "readonly", (s) => s.get(id));
    },
    async actualizar(id: string, cambios: Partial<UnidadFlotilla>): Promise<UnidadFlotilla | undefined> {
      const existing = await db.unidades.obtener(id);
      if (!existing) return undefined;
      const updated = { ...existing, ...cambios };
      await tx("unidades_flotilla", "readwrite", (s) => s.put(updated));
      notify("unidades");
      return updated;
    },
    async listarDisponibles(): Promise<UnidadFlotilla[]> {
      const all = await getAll<UnidadFlotilla>("unidades_flotilla");
      return all.filter((u) => u.estatus_operativo === "disponible");
    },
    suscribir(cb: () => void): () => void {
      return subscribe("unidades", cb);
    },
  },

  /* ===== USUARIOS ===== */
  usuarios: {
    async crear(u: Usuario): Promise<Usuario> {
      await tx("usuarios", "readwrite", (s) => s.put(u));
      notify("usuarios");
      return u;
    },
    async obtener(id: string): Promise<Usuario | undefined> {
      return tx("usuarios", "readonly", (s) => s.get(id));
    },
    async porCorreo(correo: string): Promise<Usuario | undefined> {
      const result = await getByIndex<Usuario>("usuarios", "correo", correo.trim().toLowerCase());
      return result[0];
    },
    async actualizar(id: string, cambios: Partial<Usuario>): Promise<Usuario | undefined> {
      const existing = await db.usuarios.obtener(id);
      if (!existing) return undefined;
      const updated = { ...existing, ...cambios };
      await tx("usuarios", "readwrite", (s) => s.put(updated));
      notify("usuarios");
      return updated;
    },
    suscribir(cb: () => void): () => void {
      return subscribe("usuarios", cb);
    },
  },

  /* ===== CHAT ===== */
  chat: {
    async crear(m: ChatMensaje): Promise<ChatMensaje> {
      await tx("chat_mensajes", "readwrite", (s) => s.put(m));
      notify("chat");
      return m;
    },
    async listarPorPar(parId: string): Promise<ChatMensaje[]> {
      return getByIndex<ChatMensaje>("chat_mensajes", "par_id", parId).then((arr) =>
        arr.sort((a, b) => new Date(a.ts).getTime() - new Date(b.ts).getTime())
      );
    },
    async listarPorOrden(ordenId: string): Promise<ChatMensaje[]> {
      return getByIndex<ChatMensaje>("chat_mensajes", "orden_id", ordenId).then((arr) =>
        arr.sort((a, b) => new Date(a.ts).getTime() - new Date(b.ts).getTime())
      );
    },
    async marcarLeidosPorPar(parId: string): Promise<void> {
      const msgs = await db.chat.listarPorPar(parId);
      const txw = await openDB().then((d) => d.transaction(["chat_mensajes"], "readwrite"));
      const store = txw.objectStore("chat_mensajes");
      for (const m of msgs) {
        if (!m.leido) store.put({ ...m, leido: true });
      }
      notify("chat");
    },
    suscribir(cb: () => void): () => void {
      return subscribe("chat", cb);
    },
  },

  /* ===== LOGS ===== */
  logs: {
    async crear(l: AuditoriaLog): Promise<AuditoriaLog> {
      await tx("auditoria_logs", "readwrite", (s) => s.put(l));
      notify("logs");
      return l;
    },
    async listarPorUsuario(usuarioId: string): Promise<AuditoriaLog[]> {
      return getByIndex<AuditoriaLog>("auditoria_logs", "usuario_id", usuarioId);
    },
    async listarTodas(): Promise<AuditoriaLog[]> {
      return getAll<AuditoriaLog>("auditoria_logs");
    },
    suscribir(cb: () => void): () => void {
      return subscribe("logs", cb);
    },
  },

  /* ===== CATÁLOGOS AUXILIARES (solo IndexedDB; se llenan desde Central) ===== */
  catalogos: {
    async guardarTarifa(t: UnidadTarifa): Promise<UnidadTarifa> {
      await tx("unidades_tarifas", "readwrite", (s) => s.put(t));
      return t;
    },
    async listarTarifas(): Promise<UnidadTarifa[]> {
      return getAll<UnidadTarifa>("unidades_tarifas");
    },
    async guardarVehiculoMaestro(v: VehiculoMaestro): Promise<VehiculoMaestro> {
      await tx("vehiculos_maestro", "readwrite", (s) => s.put(v));
      return v;
    },
    async listarVehiculosMaestro(): Promise<VehiculoMaestro[]> {
      return getAll<VehiculoMaestro>("vehiculos_maestro");
    },
    async guardarConceptoAuxilio(c: ConceptoAuxilioVial): Promise<ConceptoAuxilioVial> {
      await tx("conceptos_auxilio_vial", "readwrite", (s) => s.put(c));
      return c;
    },
    async listarConceptosAuxilio(): Promise<ConceptoAuxilioVial[]> {
      return getAll<ConceptoAuxilioVial>("conceptos_auxilio_vial");
    },
    async guardarDiaFestivo(d: DiaFestivo): Promise<DiaFestivo> {
      await tx("dias_festivos", "readwrite", (s) => s.put(d));
      return d;
    },
    async listarDiasFestivos(): Promise<DiaFestivo[]> {
      return getAll<DiaFestivo>("dias_festivos");
    },
  },
};

/* Inicialización: marca la versión del schema en localStorage */
try { session.schemaVersion = "2.0.0"; } catch { /* */ }
