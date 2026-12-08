/* ============================================================================
   ⚠⚠⚠  SEED DEMO ***TEMPORAL*** — BORRAR AL TERMINAR LA REVISIÓN  ⚠⚠⚠
   ----------------------------------------------------------------------------
   Pedido explícito del cliente (2026-12-08): "genérame información demo…
   Nada más entro, lo voy a checar que todo esté bien, hacemos cambios y luego
   ya lo volvemos a quitar todos la información mock y demo".

   PARA ELIMINARLO POR COMPLETO (3 pasos, sin tocar lógica):
   1. Borrar este archivo (src/services/seedDemoTemporal.ts).
   2. Quitar la sección "demo" de public/towz-bootstrap.json.
   3. Quitar el import y la llamada seedDemoTemporal() en el Splash de
      src/pages/Home.tsx (buscar "seedDemoTemporal").
   Y en el navegador: borrar datos del sitio para limpiar lo ya sembrado.

   QUÉ SIEMBRA (idempotente — marca localStorage "towz_demo_seed_v1"):
   · 1 Organización (flotilla) + 1 Socio de Flotilla (MODO A).
   · 5 Operadores: 3 atados a las 3 UNIDADES DEL SOCIO + 2 con UNIDAD PROPIA.
   · 5 Unidades con ubicaciones demo del AMMonterrey y estatus variados.
   · 8 Órdenes completadas/liquidadas (para Operaciones y Finanzas).
   · Credenciales locales (SHA-256 + sal) para socio y operadores — misma
     contraseña demo para todos (viene del JSON de bootstrap).
   ========================================================================== */

import { db, registrarCredencialLocal, hayBackend } from "./towzStorage";
import type { Organizacion, Usuario, UnidadFlotilla, Orden } from "../types/towzSchema";

const MARCA = "towz_demo_seed_v2"; // v2: viajes activos + requiere_cambio_password + foto obligatoria

interface DemoCfg { activo: boolean; password: string; socioCorreo: string }

function leerCfg(json: unknown): DemoCfg | null {
  const j = json as { demo?: { activo?: boolean; password?: string; socio_correo?: string } };
  if (!j?.demo?.activo || !j.demo.password || !j.demo.socio_correo) return null;
  return { activo: true, password: j.demo.password, socioCorreo: j.demo.socio_correo.trim().toLowerCase() };
}

const ORG_ID = "demo-org-flotilla-norte";
const SOCIO_ID = "demo-socio-ricardo";

const organizacionDemo: Organizacion = {
  id: ORG_ID,
  tipo_entidad: "flotilla",
  nombre_comercial: "Grúas Demo Norte",
  razon_social: "Grúas Demo Norte SA de CV",
  rfc: "GDN260101DEM",
  clabe_interbancaria: "012580001234567890",
  metodo_pago_autorizado: "tarjeta_digital",
  payout_operador_tipo: "porcentaje",
  payout_operador_valor: 40,
  payout_dispersion_auto: false, // manual → se ve "Marcar Pagado" en Finanzas
  requiere_folio_oficio: false,
  contrato_vigencia: "2026-12-31",
  activo: true,
};

const socioDemo: Usuario = {
  id: SOCIO_ID,
  organizacion_id: ORG_ID,
  rol: "socio_flotilla",
  nombre_pila: "Ricardo",
  apellidos: "Garza Leal",
  correo: "", // se llena con demo.socio_correo del JSON
  telefono: "8180000001",
  requiere_cambio_password: true, // alta recién hecha por Central → primer inicio obliga cambio + foto
  permiso_facturacion: true,
  acceso_app_cliente: false,
  acceso_portal_viewer: false,
  es_operador_activo: true, // puede activarse como operador desde móvil
  activo: true,
};

/* 5 operadores: los 3 primeros manejan unidades DEL SOCIO; los 2 últimos
   traen UNIDAD PROPIA (diferenciado en numero_economico: TOWZ- vs PROP-) */
const operadoresDemo: Omit<Usuario, "correo">[] = [
  { id: "demo-op-mauricio", organizacion_id: ORG_ID, parent_socio_id: SOCIO_ID, rol: "operador", nombre_pila: "Mauricio", apellidos: "Zavala", telefono: "8180000011", requiere_cambio_password: true, licencia_numero: "NL-A-102030", licencia_vigencia: "2027-06-30", clabe_operador: "012580009876543210", permiso_facturacion: false, acceso_app_cliente: false, acceso_portal_viewer: false, es_operador_activo: true, activo: true },
  { id: "demo-op-juanpablo", organizacion_id: ORG_ID, parent_socio_id: SOCIO_ID, rol: "operador", nombre_pila: "Juan Pablo", apellidos: "Reyes Cantú", telefono: "8180000012", requiere_cambio_password: true, licencia_numero: "NL-B-203040", licencia_vigencia: "2027-03-15", clabe_operador: "012580009876543211", permiso_facturacion: false, acceso_app_cliente: false, acceso_portal_viewer: false, es_operador_activo: true, activo: true },
  { id: "demo-op-luisfer", organizacion_id: ORG_ID, parent_socio_id: SOCIO_ID, rol: "operador", nombre_pila: "Luis Fernando", apellidos: "Cantú Villarreal", telefono: "8180000013", requiere_cambio_password: true, licencia_numero: "NL-A-304050", licencia_vigencia: "2026-11-20", clabe_operador: "012580009876543212", permiso_facturacion: false, acceso_app_cliente: false, acceso_portal_viewer: false, es_operador_activo: true, activo: true },
  { id: "demo-op-diego", organizacion_id: ORG_ID, parent_socio_id: SOCIO_ID, rol: "operador", nombre_pila: "Diego Alejandro", apellidos: "Mora Elizondo", telefono: "8180000014", requiere_cambio_password: true, licencia_numero: "NL-C-405060", licencia_vigencia: "2028-01-10", clabe_operador: "012580009876543213", permiso_facturacion: false, acceso_app_cliente: false, acceso_portal_viewer: false, es_operador_activo: true, activo: true },
  { id: "demo-op-sergio", organizacion_id: ORG_ID, parent_socio_id: SOCIO_ID, rol: "operador", nombre_pila: "Sergio Iván", apellidos: "Villarreal Peña", telefono: "8180000015", requiere_cambio_password: true, licencia_numero: "NL-B-506070", licencia_vigencia: "2027-09-05", clabe_operador: "012580009876543214", permiso_facturacion: false, acceso_app_cliente: false, acceso_portal_viewer: false, es_operador_activo: true, activo: true },
];

const ahora = () => new Date().toISOString();

/* 5 unidades con UBICACIONES DEMO del AMMonterrey (Centro, San Pedro,
   Guadalupe, Apodaca, San Nicolás) y estatus variados para el mapa */
const unidadesDemo: UnidadFlotilla[] = [
  { id: "demo-un-towz01", organizacion_id: ORG_ID, operador_actual_id: "demo-op-mauricio", numero_economico: "TOWZ-01", tipo_unidad_clave: "A", marca_modelo_anio: "Nissan NP300 2022", placas: "RZT-814-A", estatus_operativo: "disponible", lat: 25.6714, lng: -100.3092, velocidad_kmh: 0, ultimo_ping_ts: ahora() }, // Centro MTY
  { id: "demo-un-towz02", organizacion_id: ORG_ID, operador_actual_id: "demo-op-juanpablo", numero_economico: "TOWZ-02", tipo_unidad_clave: "B", marca_modelo_anio: "Ford F-350 2021", placas: "KLM-207-B", estatus_operativo: "en_ruta_origen", lat: 25.6560, lng: -100.4020, velocidad_kmh: 42, ultimo_ping_ts: ahora() }, // San Pedro
  { id: "demo-un-towz03", organizacion_id: ORG_ID, operador_actual_id: "demo-op-luisfer", numero_economico: "TOWZ-03", tipo_unidad_clave: "C", marca_modelo_anio: "International 4300 2020", placas: "QWE-963-C", estatus_operativo: "pausa_combustible", lat: 25.6760, lng: -100.2560, velocidad_kmh: 0, ultimo_ping_ts: ahora() }, // Guadalupe
  { id: "demo-un-prop01", organizacion_id: ORG_ID, operador_actual_id: "demo-op-diego", numero_economico: "PROP-01", tipo_unidad_clave: "A", marca_modelo_anio: "Toyota Hilux 2023", placas: "ASD-551-D", estatus_operativo: "disponible", lat: 25.7810, lng: -100.1880, velocidad_kmh: 0, ultimo_ping_ts: ahora() }, // Apodaca
  { id: "demo-un-prop02", organizacion_id: ORG_ID, operador_actual_id: "demo-op-sergio", numero_economico: "PROP-02", tipo_unidad_clave: "F", marca_modelo_anio: "Freightliner M2 2019", placas: "ZXC-730-F", estatus_operativo: "desconectado", lat: 25.7430, lng: -100.2860, velocidad_kmh: 0, ultimo_ping_ts: ahora() }, // San Nicolás
];

/* 8 órdenes concluidas en los últimos 30 días (para KPIs y tabla de Finanzas).
   payout_socio = 75% del total; payout_operador = 40% del payout_socio. */
function ordenDemo(n: number, diasAtras: number, unidad: UnidadFlotilla, total: number, liquidada: boolean, metodo: Orden["metodo_pago"], origen: string, destino: string, km: number): Orden {
  const ts = new Date(Date.now() - diasAtras * 86400_000);
  const socio = Math.round(total * 0.75);
  return {
    id: `demo-ord-${String(n).padStart(2, "0")}`,
    folio_global: `TWZ-${String(ts.getFullYear()).slice(2)}${String(ts.getMonth() + 1).padStart(2, "0")}${String(ts.getDate()).padStart(2, "0")}-${String(n).padStart(5, "0")}`,
    canal_origen: "app_cliente",
    categoria_servicio: "traslado",
    tipo_unidad_clave: unidad.tipo_unidad_clave,
    cliente_id: `demo-cliente-${n}`,
    organizacion_cliente_id: undefined,
    operador_id: unidad.operador_actual_id,
    unidad_id: unidad.id,
    origen_direccion: origen, origen_lat: unidad.lat ?? 25.67, origen_lng: unidad.lng ?? -100.31,
    destino_direccion: destino, destino_lat: 25.68, destino_lng: -100.30,
    destino_tipo: "taller",
    distancia_estimada_km: km,
    ruta_recorrida_coords: [], ruta_restante_coords: [],
    estatus: liquidada ? "liquidada" : "completada",
    subtotal_base: total,
    porcentaje_extra_aplicado: 0,
    sobrecargo_efectivo_monto: metodo === "efectivo" ? Math.round(total * 0.1) : 0,
    total_final: total,
    metodo_pago: metodo,
    payout_socio_monto: socio,
    payout_towz_monto: Math.round(total * 0.23),
    payout_api_monto: Math.round(total * 0.02),
    payout_operador_monto: Math.round(socio * 0.40),
    payout_estatus: liquidada ? "dispersado" : "pendiente",
    ts_solicitud: ts.toISOString(),
    ts_aceptacion: new Date(ts.getTime() + 300_000).toISOString(),
    ts_fin: new Date(ts.getTime() + 5400_000).toISOString(),
  };
}

const ordenesDemo: Orden[] = [
  ordenDemo(1, 2, unidadesDemo[0], 1450, true, "conekta_tarjeta", "Av. Constitución 400, Centro, Monterrey", "Taller Hermanos García, Guadalupe", 12.4),
  ordenDemo(2, 4, unidadesDemo[1], 2380, true, "paypal", "Calzada del Valle 220, San Pedro", "Agencia Ford Regia, Valle Oriente", 18.2),
  ordenDemo(3, 7, unidadesDemo[0], 980, true, "efectivo", "Av. Madero 1100, Centro, Monterrey", "Corralón El Mirador, Monterrey", 7.8),
  ordenDemo(4, 10, unidadesDemo[2], 3650, false, "conekta_tarjeta", "Av. Eloy Cavazos 500, Guadalupe", "Parque Industrial Apodaca", 24.6),
  ordenDemo(5, 13, unidadesDemo[3], 1120, false, "conekta_tarjeta", "Blvd. Díaz Ordaz 300, Apodaca", "Taller Diesel del Norte, San Nicolás", 9.3),
  ordenDemo(6, 17, unidadesDemo[1], 1890, true, "efectivo", "Av. Vasconcelos 900, San Pedro", "Av. Universidad 750, San Nicolás", 15.1),
  ordenDemo(7, 22, unidadesDemo[4], 4200, false, "conekta_tarjeta", "Av. Lázaro Cárdenas 2400, Monterrey", "Parque Industrial Santa Catarina", 31.7),
  ordenDemo(8, 27, unidadesDemo[0], 1260, true, "paypal", "Av. Garza Sada 1892, Monterrey", "Agencia Toyota Campestre, Guadalupe", 11.2),
];

const correosOperadores = [
  "mauricio.demo@towz.mx", "juanpablo.demo@towz.mx", "luisfer.demo@towz.mx",
  "diego.demo@towz.mx", "sergio.demo@towz.mx",
];

/* 2 VIAJES ACTIVOS (v2): para que el Mapa de Flotilla pinte el TRAMO — la
   ruta recorrida (gris), la restante (amarilla) y el destino [B] de las
   unidades ocupadas, igual que la vista de TOWZ Central */
function ordenActivaDemo(n: number, unidad: UnidadFlotilla, estatus: Orden["estatus"], total: number, metodo: Orden["metodo_pago"],
  origen: string, oLat: number, oLng: number, destino: string, dLat: number, dLng: number, km: number,
  recorrida: [number, number][], restante: [number, number][]): Orden {
  const ts = new Date(Date.now() - 25 * 60_000); // solicitada hace 25 min
  const socio = Math.round(total * 0.75);
  return {
    id: `demo-ord-activa-${String(n).padStart(2, "0")}`,
    folio_global: `TWZ-${String(ts.getFullYear()).slice(2)}${String(ts.getMonth() + 1).padStart(2, "0")}${String(ts.getDate()).padStart(2, "0")}-${String(100 + n).padStart(5, "0")}`,
    canal_origen: "app_cliente",
    categoria_servicio: "traslado",
    tipo_unidad_clave: unidad.tipo_unidad_clave,
    cliente_id: `demo-cliente-activa-${n}`,
    operador_id: unidad.operador_actual_id,
    unidad_id: unidad.id,
    origen_direccion: origen, origen_lat: oLat, origen_lng: oLng,
    destino_direccion: destino, destino_lat: dLat, destino_lng: dLng,
    destino_tipo: "taller",
    distancia_estimada_km: km,
    ruta_recorrida_coords: recorrida,
    ruta_restante_coords: restante,
    estatus,
    subtotal_base: total,
    porcentaje_extra_aplicado: 0,
    sobrecargo_efectivo_monto: 0,
    total_final: total,
    metodo_pago: metodo,
    payout_socio_monto: socio,
    payout_towz_monto: Math.round(total * 0.23),
    payout_api_monto: Math.round(total * 0.02),
    payout_operador_monto: Math.round(socio * 0.40),
    payout_estatus: "pendiente",
    ts_solicitud: ts.toISOString(),
    ts_aceptacion: new Date(ts.getTime() + 240_000).toISOString(),
  };
}

const ordenesActivasDemo: Orden[] = [
  /* TOWZ-02 (Juan Pablo, San Pedro) va CAMINO AL ORIGEN [A] del servicio */
  ordenActivaDemo(1, unidadesDemo[1], "asignada", 1890, "conekta_tarjeta",
    "Calzada del Valle 410, San Pedro", 25.6505, -100.3780,
    "Cintermex, Av. Fundidora 501, Monterrey", 25.6780, -100.3160, 14.8,
    [], // aún no inicia el traslado: no hay tramo recorrido
    [[25.6560, -100.4020], [25.6520, -100.3920], [25.6505, -100.3780]]),
  /* TOWZ-03 (Luis Fernando, Guadalupe) está EN TRASLADO, en pausa combustible:
     lleva tramo recorrido y le falta el restante hasta el destino [B] */
  ordenActivaDemo(2, unidadesDemo[2], "en_traslado", 2750, "conekta_tarjeta",
    "Av. La Pastora 200, Guadalupe", 25.6820, -100.2900,
    "Parque Industrial Apodaca, Apodaca", 25.7580, -100.2050, 16.4,
    [[25.6820, -100.2900], [25.6790, -100.2730], [25.6760, -100.2560]],
    [[25.6760, -100.2560], [25.7120, -100.2340], [25.7580, -100.2050]]),
];

/** Siembra el paquete demo UNA sola vez (idempotente). No-op con backend. */
export async function seedDemoTemporal(): Promise<void> {
  if (hayBackend) return;
  try {
    if (localStorage.getItem(MARCA)) return;
    /* La config demo (activo + contraseña + correo del socio) vive en el JSON
       de bootstrap — mismo archivo que el superusuario de verificación */
    const resp = await fetch("/towz-bootstrap.json", { cache: "no-store" });
    if (!resp.ok) return;
    const cfg = leerCfg(await resp.json());
    if (!cfg) return;

    await db.catalogos.organizaciones.guardar(organizacionDemo);
    await db.usuarios.guardar({ ...socioDemo, correo: cfg.socioCorreo });
    await registrarCredencialLocal(cfg.socioCorreo, cfg.password);
    for (let i = 0; i < operadoresDemo.length; i++) {
      const correo = correosOperadores[i];
      await db.usuarios.guardar({ ...operadoresDemo[i], correo });
      await registrarCredencialLocal(correo, cfg.password);
    }
    for (const u of unidadesDemo) await db.unidades.guardar(u);
    for (const o of ordenesDemo) await db.ordenes.guardar(o);
    for (const o of ordenesActivasDemo) await db.ordenes.guardar(o); // viajes ACTIVOS (tramos en el mapa)

    localStorage.setItem(MARCA, new Date().toISOString());
    console.info("[TOWZ] Seed DEMO temporal listo — socio:", cfg.socioCorreo, "· conductor:", correosOperadores[0]);
  } catch (e) {
    console.warn("[TOWZ] Seed demo no pudo completarse:", e);
  }
}
