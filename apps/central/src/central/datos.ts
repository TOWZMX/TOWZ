/* =====================================================================================
   DATOS Y CONFIG — TOWZ CENTRAL v2.0.0 (ZERO-MOCK)
   Capa 1: localStorage (<100 KB) → sesión, tema, config maestra, UI memory.
   Capa 2: IndexedDB → TOWZ_ECOSYSTEM_DB (via towzStorage.ts).
   ===================================================================================== */

import { db } from "../services/towzStorage";
import { apiCentral, hayApi } from "../services/api";
import type { Usuario } from "../types/towzSchema";

/* ===== ROLES (compat v1) ===== */
export type RolInterno = "superusuario" | "administrador" | "soporte";
export type TipoCliente = "Empresa gubernamental" | "Rama / dependencia de gobierno" | "Dependencia de la ley"
  | "Empresa privada" | "Empresa pequeña" | "Registrado en oficina";

export type UsuarioInterno = { correo: string; nombre: string; rol: RolInterno; creado: string; monitor?: boolean; password?: string };
export type Cliente = { id: string; nombre: string; correo: string; telefono: string; tipo: TipoCliente; creado: string };

/* Papelería requerida de proveedores */
export const PAPELERIA_PROVEEDOR = [
  "Tarjeta de circulación / documentación del vehículo",
  "Licencia de conducir vigente",
  "Póliza de seguro de la unidad",
  "Identificación oficial",
  "Cuenta de banco CLABE (para redirigir pagos)",
] as const;

export type Proveedor = {
  id: string; nombre: string; correo: string; telefono: string;
  unidad: string; placas: string; tipoGrua: "A" | "B" | "C" | "D";
  clabe: string; documentos: string[];
  creado: string;
};

/* ===== TARIFAS ===== */
export type Tarifa = { nombre: string; flag: number; km: number; multiplicador: number };
export type Tarifas = Record<"A" | "B" | "C" | "D", Tarifa>;
export const TARIFAS_BASE: Tarifas = {
  A: { nombre: "Ligeros con Rampa", flag: 450, km: 38, multiplicador: 1 },
  B: { nombre: "Ligeros con Grapa", flag: 650, km: 45, multiplicador: 1 },
  C: { nombre: "3.5 a 10T", flag: 1500, km: 50, multiplicador: 1 },
  D: { nombre: "10 a 70T", flag: 1500, km: 50, multiplicador: 1 },
};
export const FEE_PLATAFORMA = 0.30;

/* ===== CONDICIONES ===== */
export type RangoHora = { id: string; desde: string; hasta: string; pct: number; activo: boolean };
export type Condiciones = {
  horaPico: { activo: boolean; rangos: RangoHora[] };
  finSemana: { activo: boolean; dias: number[]; pct: number };
  diaFestivo: { activo: boolean; pct: number };
};
export const CONDICIONES_INICIAL: Condiciones = {
  horaPico: { activo: true, rangos: [
    { id: "hp1", desde: "07:00", hasta: "09:00", pct: 15, activo: true },
    { id: "hp2", desde: "17:00", hasta: "20:00", pct: 20, activo: true },
  ] },
  finSemana: { activo: true, dias: [0, 6], pct: 10 },
  diaFestivo: { activo: true, pct: 25 },
};

/* ===== COSTOS ===== */
export type CostosTipo = { banderazo: number; cargoMinimo: number; porKm: number; maniobraEspecial: number; horaEspera: number; cancelacion: number };
export const COSTOS_INICIAL: Record<"A" | "B" | "C" | "D", CostosTipo> = {
  A: { banderazo: 450, cargoMinimo: 900, porKm: 38, maniobraEspecial: 600, horaEspera: 250, cancelacion: 400 },
  B: { banderazo: 650, cargoMinimo: 1200, porKm: 45, maniobraEspecial: 800, horaEspera: 300, cancelacion: 500 },
  C: { banderazo: 1500, cargoMinimo: 3000, porKm: 50, maniobraEspecial: 1500, horaEspera: 500, cancelacion: 900 },
  D: { banderazo: 1500, cargoMinimo: 3500, porKm: 50, maniobraEspecial: 2000, horaEspera: 600, cancelacion: 1200 },
};

/* ===== DÍAS FESTIVOS (v1 view) ===== */
export type DiaFestivo = { fecha: string; nombre: string };

/* ===== CONFIG ===== */
export type CfgCentral = {
  tarifas: Tarifas;
  llaves: { googleMaps: string; conecta: string; paypal: string; facturacion: string; google: string; apple: string; facebook: string; voip: string };
  mapasGenericos: boolean;
  auth: { google: boolean; apple: boolean; facebook: boolean };
  pagosConectados: boolean;
  facturacionActiva: boolean;
  payout: { chofer: number; empresa: number; plataforma: number };
  clabe: { chofer: string; empresa: string; plataforma: string };
  descensoM: number;
  condiciones: Condiciones;
  costos: Record<"A" | "B" | "C" | "D", CostosTipo>;
  diasFestivos: DiaFestivo[];
};

export const CFG_INICIAL: CfgCentral = {
  tarifas: TARIFAS_BASE,
  llaves: { googleMaps: "", conecta: "", paypal: "", facturacion: "", google: "", apple: "", facebook: "", voip: "" },
  mapasGenericos: true,
  auth: { google: true, apple: true, facebook: true },
  pagosConectados: false,
  facturacionActiva: false,
  payout: { chofer: 55, empresa: 25, plataforma: 20 },
  clabe: { chofer: "", empresa: "", plataforma: "" },
  descensoM: 30,
  condiciones: CONDICIONES_INICIAL,
  costos: COSTOS_INICIAL,
  diasFestivos: [],
};

/* Condiciones activas en este momento */
export function condicionesActivas(cfg: CfgCentral, ahora = new Date()): { nombre: string; pct: number }[] {
  const out: { nombre: string; pct: number }[] = [];
  const c = cfg.condiciones;
  if (c.horaPico.activo) {
    const hhmm = `${String(ahora.getHours()).padStart(2, "0")}:${String(ahora.getMinutes()).padStart(2, "0")}`;
    const r = c.horaPico.rangos.find(r => r.activo && hhmm >= r.desde && hhmm < r.hasta);
    if (r) out.push({ nombre: `Hora pico ${r.desde}–${r.hasta}`, pct: r.pct });
  }
  if (c.finSemana.activo && c.finSemana.dias.includes(ahora.getDay()))
    out.push({ nombre: "Fin de semana", pct: c.finSemana.pct });
  if (c.diaFestivo.activo) {
    const hoy = ahora.toISOString().slice(0, 10);
    const f = cfg.diasFestivos.find(f => f.fecha === hoy);
    if (f) out.push({ nombre: `Día festivo · ${f.nombre}`, pct: c.diaFestivo.pct });
  }
  return out;
}

/* Próximo día festivo */
export function proximoFestivo(festivos: DiaFestivo[], hoy = new Date()): { f: DiaFestivo; dias: number } | null {
  const hoyISO = hoy.toISOString().slice(0, 10);
  const futuros = festivos.filter(f => f.fecha >= hoyISO).sort((a, b) => a.fecha.localeCompare(b.fecha));
  if (!futuros.length) return null;
  const ms = new Date(futuros[0].fecha + "T12:00:00").getTime() - hoy.getTime();
  return { f: futuros[0], dias: Math.max(0, Math.ceil(ms / 86400000)) };
}

/* ===== BUZÓN ===== */
export type Sugerencia = { de: string; texto: string; ts: string };
const LLAVE_BUZON = "towz_central_buzon";
export function leerBuzon(): Sugerencia[] {
  try { const v = JSON.parse(localStorage.getItem(LLAVE_BUZON) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
}
export function agregarSugerencia(s: Sugerencia): void {
  try { localStorage.setItem(LLAVE_BUZON, JSON.stringify([...leerBuzon(), s].slice(-200))); } catch { /* lleno */ }
}

/* ===== ÓRDENES (v1 view — lee del adapter v2) ===== */
export type EstatusOrden = "buscando" | "asignada" | "en_origen" | "maniobra" | "en_traslado" | "descenso" | "completada" | "liquidada" | "cancelada";
export const ESTATUS_ORDEN: EstatusOrden[] = ["buscando", "asignada", "en_origen", "maniobra", "en_traslado", "descenso", "completada", "liquidada", "cancelada"];
export type Desglose = { socio: number; towz: number; api: number; operador: number; payoutEstatus: string; metodoPago: string; estatusPago: string; cancelacionCargo: number };
export type Orden = { folio: string; fecha: string; cliente: string; chofer: string; vehiculo: string;
  origen: string; destino: string; km: number; total: number; estatus: EstatusOrden;
  id?: string; canal?: string; unidad?: string; urlRastreo?: string; desglose?: Desglose };
export const NOMBRE_ESTATUS: Record<EstatusOrden, string> = {
  buscando: "Buscando", asignada: "Asignada", en_origen: "Hacia el origen", maniobra: "En maniobra", en_traslado: "En traslado",
  descenso: "Descenso", completada: "Completada", liquidada: "Liquidada", cancelada: "Cancelada" };

export async function leerOrdenes(): Promise<Orden[]> {
  try {
    if (hayApi) {
      const n = (v: string | null | undefined) => (v == null ? 0 : Number(v));
      return (await apiCentral.ordenes()).map(o => ({
        id: o.id, folio: o.folio_global ?? "Sin folio", fecha: (o.ts_solicitud ?? "").slice(0, 10),
        cliente: o.cliente_info?.nombre_pila ?? "—", chofer: o.operador_info?.nombre_pila ?? "—",
        vehiculo: o.tipo_unidad, origen: o.origen_direccion, destino: o.destino_direccion,
        km: Number(o.distancia_estimada_km ?? 0), total: n(o.total_final), estatus: o.estatus as EstatusOrden,
        canal: o.canal_origen, unidad: o.unidad_info ? `${o.unidad_info.numero_economico} · ${o.unidad_info.placas}` : undefined,
        urlRastreo: o.share_token ? `${((import.meta.env.VITE_CLIENTE_URL as string | undefined) ?? "").replace(/\/+$/, "")}/rastreo/${o.share_token}` : undefined,
        desglose: { socio: n(o.payout_socio_monto), towz: n(o.payout_towz_monto), api: n(o.payout_api_monto), operador: n(o.payout_operador_monto),
          payoutEstatus: o.payout_estatus, metodoPago: o.metodo_pago, estatusPago: o.estatus_pago, cancelacionCargo: n(o.cancelacion_cargo) },
      }));
    }
    const ordenes = await db.ordenes.listar();
    return ordenes.map(o => ({
      folio: o.folio_global,
      fecha: o.creado_en.slice(0, 10),
      cliente: o.cliente_id,
      chofer: o.operador_id ?? "—",
      vehiculo: o.tipo_unidad_clave,
      origen: o.origen_direccion,
      destino: o.destino_direccion,
      km: o.distancia_estimada_km ?? 0,
      total: o.total_final ?? 0,
      estatus: o.estatus as EstatusOrden,
    }));
  } catch { return []; }
}

/* ===== AGENDA (v1 — ahora vacía; solo localStorage manual) ===== */
export type EntradaAgenda = { id: string; nombre: string; contacto: string; extra: Record<string, string>; creado: string; contactos: number };
export type TipoAgenda = "proveedores" | "aseguradoras" | "dependencias" | "municipios" | "corralones" | "agencias";
export const NOMBRE_AGENDA: Record<TipoAgenda, string> = {
  proveedores: "Proveedores", aseguradoras: "Aseguradoras", dependencias: "Dependencias de gobierno",
  municipios: "Municipios de NL", corralones: "Corralones privados", agencias: "Agencias / distribuidores" };
const LLAVE_AGENDA = (t: TipoAgenda) => `towz_central_agenda_${t}`;
function leerLista<T>(llave: string): T[] {
  try { const v = JSON.parse(localStorage.getItem(llave) || "null"); return Array.isArray(v) ? v : []; } catch { return []; }
}
function guardarLista<T>(llave: string, lista: T[]): void {
  try { localStorage.setItem(llave, JSON.stringify(lista)); } catch { /* lleno */ }
}
export function leerAgenda(t: TipoAgenda): EntradaAgenda[] {
  return leerLista<EntradaAgenda>(LLAVE_AGENDA(t));
}
export function agregarAgenda(t: TipoAgenda, e: EntradaAgenda): void {
  guardarLista(LLAVE_AGENDA(t), [...leerLista<EntradaAgenda>(LLAVE_AGENDA(t)), e]);
}

/* ===== Validación de contraseña ===== */
export function validarPasswordSegura(p: string): { ok: boolean; reglas: { texto: string; cumple: boolean }[] } {
  const reglas = [
    { texto: "Mínimo 10 caracteres", cumple: p.length >= 10 },
    { texto: "Al menos una mayúscula", cumple: /[A-Z]/.test(p) },
    { texto: "Al menos un número", cumple: /\d/.test(p) },
    { texto: "Al menos un carácter especial", cumple: /[^A-Za-z0-9]/.test(p) },
  ];
  return { ok: reglas.every(r => r.cumple), reglas };
}
export function generarPasswordSegura(): string {
  const may = "ABCDEFGHJKLMNPQRSTUVWXYZ", min = "abcdefghijkmnpqrstuvwxyz", num = "23456789", esp = "!@#$%&*?";
  const pick = (s: string) => s[Math.floor(Math.random() * s.length)];
  let p = pick(may) + pick(num) + pick(esp);
  const todo = may + min + num + esp;
  while (p.length < 12) p += pick(todo);
  return p.split("").sort(() => Math.random() - 0.5).join("");
}

/* ===== CONFIG ===== */
const LLAVE_CFG = "towz_central_cfg";
export function leerCfg(): CfgCentral {
  try {
    const v = JSON.parse(localStorage.getItem(LLAVE_CFG) || "null");
    if (!v) return CFG_INICIAL;
    const base: CfgCentral = {
      tarifas: { ...TARIFAS_BASE, ...(v.tarifas ?? {}) },
      llaves: { ...CFG_INICIAL.llaves, ...(v.llaves ?? {}) },
      mapasGenericos: v.mapasGenericos ?? true,
      auth: { ...CFG_INICIAL.auth, ...(v.auth ?? {}) },
      pagosConectados: v.pagosConectados ?? false,
      facturacionActiva: v.facturacionActiva ?? false,
      payout: { ...CFG_INICIAL.payout, ...(v.payout ?? {}) },
      clabe: { ...CFG_INICIAL.clabe, ...(v.clabe ?? {}) },
      descensoM: v.descensoM ?? 30,
      condiciones: {
        horaPico: { ...CFG_INICIAL.condiciones.horaPico, ...(v.condiciones?.horaPico ?? {}) },
        finSemana: { ...CFG_INICIAL.condiciones.finSemana, ...(v.condiciones?.finSemana ?? {}) },
        diaFestivo: { ...CFG_INICIAL.condiciones.diaFestivo, ...(v.condiciones?.diaFestivo ?? {}) },
      },
      costos: { ...CFG_INICIAL.costos, ...(v.costos ?? {}) },
      diasFestivos: Array.isArray(v.diasFestivos) ? v.diasFestivos : CFG_INICIAL.diasFestivos,
    };
    return base;
  } catch { return CFG_INICIAL; }
}
export function guardarCfg(cfg: CfgCentral): void {
  try { localStorage.setItem(LLAVE_CFG, JSON.stringify(cfg)); } catch { /* lleno */ }
  try { localStorage.setItem("towz_cfg_descenso_m", String(cfg.descensoM)); } catch { /* lleno */ }
}

/* ===== SESIÓN ===== */
export type Sesion = { correo: string; nombre: string; rol: RolInterno; ultActividad: number; persistir: boolean;
  /* Cuentas de consulta (gobierno o empresa): solo ven el Portal de sus propios servicios */
  visor?: "gobierno" | "empresa" };
const LLAVE_SESION = "towz_central_sesion";
export const SIETE_DIAS_MS = 7 * 24 * 60 * 60 * 1000;

/* Las credenciales del superusuario viven SOLO en .env (VITE_TOWZ_SUPER_CORREO / VITE_TOWZ_SUPER_PASSWORD)
   y se siembran desde services/towzStorage.ts. Nada de contraseñas en el código. */

export function leerSesion(): Sesion | null {
  try {
    const s = JSON.parse(localStorage.getItem(LLAVE_SESION) || "null") as Sesion | null;
    if (!s) return null;
    if (!s.persistir && Date.now() - s.ultActividad > SIETE_DIAS_MS) { cerrarSesion(); return null; }
    return s;
  } catch { return null; }
}
export function guardarSesion(s: Sesion): void {
  try { localStorage.setItem(LLAVE_SESION, JSON.stringify(s)); } catch { /* lleno */ }
}
export function tocarSesion(): void {
  const s = leerSesion(); if (s) guardarSesion({ ...s, ultActividad: Date.now() });
}
export function cerrarSesion(): void { try { localStorage.removeItem(LLAVE_SESION); } catch { /* sin storage */ } }
export const LLAVE_RECORDAR = "towz_central_correo";

/* ===== UI MEMORY ===== */
export type UiCentral = { modulo?: string; panelTab?: string; agendaTipo?: TipoAgenda; ordenesVista?: string; ordenesDias?: number };
const LLAVE_UI = "towz_central_ui";
export function leerUi(): UiCentral {
  try { return JSON.parse(localStorage.getItem(LLAVE_UI) || "{}"); } catch { return {}; }
}
export function guardarUi(parcial: UiCentral): void {
  try { localStorage.setItem(LLAVE_UI, JSON.stringify({ ...leerUi(), ...parcial })); } catch { /* lleno */ }
}

/* ===== USUARIOS (ahora desde adapter v2) ===== */
function mapUsuarioV2aInterno(u: Usuario): UsuarioInterno {
  const rolMap: Record<string, RolInterno> = {
    superusuario: "superusuario",
    admin: "administrador",
    servicio_cliente: "soporte",
    consultor: "soporte",
    viewer_gobierno: "soporte",
    viewer_empresa: "soporte",
  };
  return {
    correo: u.correo,
    nombre: `${u.nombre_pila} ${u.apellidos}`.trim(),
    rol: rolMap[u.rol] ?? "soporte",
    creado: u.creado_en.slice(0, 10),
    monitor: u.acceso_portal_viewer,
    password: u.password_hash,
  };
}

export async function leerInternos(): Promise<UsuarioInterno[]> {
  try {
    const todos = await db.usuarios.listar();
    return todos
      .filter(u => ["superusuario", "admin", "servicio_cliente", "consultor", "viewer_gobierno", "viewer_empresa"].includes(u.rol))
      .map(mapUsuarioV2aInterno);
  } catch { return []; }
}

export async function agregarInterno(u: UsuarioInterno): Promise<void> {
  const rolMap: Record<RolInterno, string> = {
    superusuario: "superusuario",
    administrador: "admin",
    soporte: "servicio_cliente",
  };
  const [nombrePila, ...resto] = u.nombre.split(" ");
  const nuevo: Omit<Usuario, "id"> = {
    correo: u.correo,
    nombre_pila: nombrePila ?? u.nombre,
    apellidos: resto.join(" "),
    rol: rolMap[u.rol] as Usuario["rol"],
    telefono: "",
    password_hash: u.password ?? generarPasswordSegura(),
    permiso_facturacion: false,
    acceso_app_cliente: false,
    acceso_portal_viewer: u.monitor ?? false,
    es_operador_activo: false,
    activo: true,
    creado_en: new Date().toISOString(),
  };
  await db.usuarios.crear(nuevo);
}

export async function guardarInterno(u: UsuarioInterno): Promise<void> {
  try {
    const todos = await db.usuarios.listar();
    const existente = todos.find(x => x.correo === u.correo);
    if (!existente) { await agregarInterno(u); return; }
    const rolMap: Record<RolInterno, string> = {
      superusuario: "superusuario",
      administrador: "admin",
      soporte: "servicio_cliente",
    };
    const [nombrePila, ...resto] = u.nombre.split(" ");
    await db.usuarios.actualizar(existente.id, {
      nombre_pila: nombrePila ?? u.nombre,
      apellidos: resto.join(" "),
      rol: rolMap[u.rol] as Usuario["rol"],
      acceso_portal_viewer: u.monitor ?? false,
      ...(u.password ? { password_hash: u.password } : {}),
    });
  } catch { /* fallo silencioso */ }
}

/* ===== PROVEEDORES / CLIENTES (ahora vacíos; solo localStorage manual) ===== */
const LLAVE_PROV = "towz_central_proveedores";
const LLAVE_CLIENTES = "towz_central_clientes";
export function leerProveedores(): Proveedor[] {
  return leerLista<Proveedor>(LLAVE_PROV);
}
export function agregarProveedor(p: Proveedor): void {
  guardarLista(LLAVE_PROV, [...leerLista<Proveedor>(LLAVE_PROV), p]);
}
export function leerClientes(): Cliente[] {
  return leerLista<Cliente>(LLAVE_CLIENTES);
}
export function agregarCliente(c: Cliente): void {
  guardarLista(LLAVE_CLIENTES, [...leerLista<Cliente>(LLAVE_CLIENTES), c]);
}

/* ===== UNIDADES (ahora desde adapter v2) ===== */
export type Unidad = { id: string; chofer: string; estado: "disponible" | "en_servicio" | "parada"; lat: number; lng: number; folio?: string };
export async function leerUnidades(): Promise<Unidad[]> {
  try {
    const unidades = await db.unidades_flotilla.listar();
    const usuarios = await db.usuarios.listar();
    const ordenes = await db.ordenes.listar();
    return unidades.filter(u => u.activo).map(u => {
      const op = usuarios.find(x => x.id === u.operador_actual_id);
      const orden = ordenes.find(o => o.unidad_id === u.id && o.estatus !== "completada" && o.estatus !== "liquidada" && o.estatus !== "cancelada");
      let estado: Unidad["estado"] = "disponible";
      if (u.estatus_operativo === "en_ruta_origen" || u.estatus_operativo === "en_ruta_destino" || u.estatus_operativo === "en_maniobra") estado = "en_servicio";
      else if (u.estatus_operativo === "pausa_combustible" || u.estatus_operativo === "pausa_tecnica" || u.estatus_operativo === "falla") estado = "parada";
      return {
        id: u.id,
        chofer: op ? `${op.nombre_pila} ${op.apellidos}`.trim() : u.numero_economico,
        estado,
        lat: u.lat ?? 25.67,
        lng: u.lng ?? -100.31,
        folio: orden?.folio_global,
      };
    });
  } catch { return []; }
}

/* ===== HISTORIAL (ahora desde adapter v2) ===== */
export type ViajeHistorial = { folio: string; fecha: string; cliente: string; proveedor: string; km: number; total: number; estatus: string };
export async function leerHistorialViajes(): Promise<ViajeHistorial[]> {
  try {
    const ordenes = await db.ordenes.listar();
    const usuarios = await db.usuarios.listar();
    return ordenes
      .filter(o => o.estatus === "completada" || o.estatus === "liquidada" || o.estatus === "cancelada")
      .map(o => {
        const op = usuarios.find(x => x.id === o.operador_id);
        const cli = usuarios.find(x => x.id === o.cliente_id);
        return {
          folio: o.folio_global,
          fecha: o.ts_fin ? o.ts_fin.slice(0, 10) : o.creado_en.slice(0, 10),
          cliente: cli ? `${cli.nombre_pila} ${cli.apellidos}`.trim() : o.cliente_id,
          proveedor: op ? `${op.nombre_pila} ${op.apellidos}`.trim() : (o.operador_id ?? "—"),
          km: o.distancia_estimada_km ?? 0,
          total: o.total_final ?? 0,
          estatus: o.estatus === "cancelada" ? "Cancelado" : "Concluido",
        };
      });
  } catch { return []; }
}

/* ===== Utilidades ===== */
export function kmEntre(a: { lat: number; lng: number }, b: { lat: number; lng: number }): number {
  const R = 6371, dLat = (b.lat - a.lat) * Math.PI / 180, dLng = (b.lng - a.lng) * Math.PI / 180;
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * Math.PI / 180) * Math.cos(b.lat * Math.PI / 180) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}
export const mxn = (n: number) => n.toLocaleString("es-MX", { style: "currency", currency: "MXN", maximumFractionDigits: 0 });
/** Con centavos: para el reparto de una orden, donde redondear cada parte a pesos hace que la suma no cuadre. */
export const mxnExacto = (n: number) => n.toLocaleString("es-MX", { style: "currency", currency: "MXN", minimumFractionDigits: 2, maximumFractionDigits: 2 });
