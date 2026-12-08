/* =====================================================================================
   TOWZ ECOSYSTEM SCHEMA v2.0.0 — Contrato Compartido de las 3 Apps
   12 tablas maestras homologadas para IndexedDB / PostgreSQL / Supabase.
   ===================================================================================== */

export const SCHEMA_VERSION = "2.0.0";

/* ---------- 1. organizaciones ---------- */
export type TipoEntidad = "flotilla" | "gobierno" | "autoridad" | "aseguradora" | "empresa";
export type MetodoPagoAutorizado = "tarjeta_digital" | "efectivo" | "credito_ppd_transferencia";
export type PayoutOperadorTipo = "porcentaje" | "cuota_fija" | "manual_efectivo";

export interface Organizacion {
  id: string;                          // UUID PK
  tipo_entidad: TipoEntidad;
  nombre_comercial: string;
  razon_social: string;
  rfc: string;                         // 12 o 13 caracteres
  csf_url?: string;
  logo_url?: string;
  municipio_jurisdiccion?: string;     // ABAC: obligatorio gobierno/autoridad
  dominios_correo: string[];           // ABAC: ej. ["@qualitas.com.mx"]
  clabe_interbancaria?: string;        // 18 dígitos
  metodo_pago_autorizado: MetodoPagoAutorizado;
  payout_operador_tipo?: PayoutOperadorTipo;   // solo flotilla
  payout_operador_valor?: number;              // % o monto fijo
  payout_dispersion_auto: boolean;
  requiere_folio_oficio: boolean;
  contrato_url?: string;
  contrato_vigencia?: string;          // YYYY-MM-DD
  creado_en: string;                   // ISO
  activo: boolean;
}

/* ---------- 2. usuarios ---------- */
export type RolUsuario =
  | "superusuario"
  | "admin"
  | "servicio_cliente"
  | "consultor"
  | "viewer_gobierno"
  | "viewer_empresa"
  | "socio_flotilla"
  | "operador"
  | "cliente";

export interface Usuario {
  id: string;                          // UUID PK
  organizacion_id?: string;            // FK → organizaciones (NULL = cliente calle)
  parent_socio_id?: string;            // FK → usuarios (jerarquía operador→socio)
  rol: RolUsuario;
  nombre_pila: string;
  apellidos: string;
  correo: string;                      // UNIQUE
  telefono: string;
  avatar_url?: string;
  permiso_facturacion: boolean;
  acceso_app_cliente: boolean;
  acceso_portal_viewer: boolean;
  es_operador_activo: boolean;
  licencia_numero?: string;
  licencia_vigencia?: string;          // YYYY-MM-DD
  clabe_operador?: string;             // 18 dígitos
  password_hash: string;               // En AWS: bcrypt/argon2; ahora: texto plano temporal
  activo: boolean;
  creado_en: string;                   // ISO
}

/* ---------- 3. unidades_flotilla ---------- */
export type EstatusUnidad =
  | "desconectado"
  | "disponible"
  | "en_ruta_origen"
  | "en_maniobra"
  | "en_ruta_destino"
  | "pausa_combustible"
  | "pausa_tecnica"
  | "falla";

export interface UnidadFlotilla {
  id: string;                          // UUID PK
  organizacion_id: string;             // FK → organizaciones
  operador_actual_id?: string;         // FK → usuarios
  numero_economico: string;
  tipo_unidad_clave: string;           // A, B, C, D, F, T…
  marca_modelo_anio: string;
  placas: string;                      // UNIQUE
  poliza_seguro_url?: string;
  estatus_operativo: EstatusUnidad;
  lat?: number;
  lng?: number;
  velocidad_kmh?: number;
  creado_en: string;
  activo: boolean;
}

/* ---------- 4. ordenes ---------- */
export type CanalOrigen = "app_cliente" | "central_cabina" | "portal_gobierno";
export type CategoriaServicio = "traslado" | "auxilio_vial";
export type EstatusOrden =
  | "buscando"
  | "asignada"
  | "en_origen"
  | "maniobra"
  | "en_traslado"
  | "descenso"
  | "completada"
  | "liquidada"
  | "cancelada";
export type MetodoPago = "conekta_tarjeta" | "paypal" | "efectivo" | "credito_ppd";
export type PayoutEstatus = "pendiente" | "programado" | "dispersado";
export type CancelacionRegla = "cargo_cancelacion_mas_recorrido" | "cobro_completo_entrega_parcial";

export interface Orden {
  id: string;                          // UUID PK
  folio_global: string;                // UNIQUE: TWZ-AAMMDD-XXXXX
  canal_origen: CanalOrigen;
  categoria_servicio: CategoriaServicio;
  tipo_unidad_clave: string;
  cliente_id: string;                  // FK → usuarios
  organizacion_cliente_id?: string;    // FK → organizaciones
  operador_id?: string;                // FK → usuarios
  unidad_id?: string;                  // FK → unidades_flotilla
  origen_direccion: string;
  origen_lat?: number;
  origen_lng?: number;
  destino_direccion: string;
  destino_lat?: number;
  destino_lng?: number;
  destino_tipo: string;
  destino_detalle?: string;
  distancia_estimada_km?: number;
  ruta_recorrida_geojson?: string;     // JSON stringified
  ruta_restante_geojson?: string;      // JSON stringified
  foto_contexto_cliente_url?: string;
  estatus: EstatusOrden;
  subtotal_base?: number;
  porcentaje_extra_aplicado?: number;
  sobrecargo_efectivo_monto?: number;
  total_final?: number;
  metodo_pago?: MetodoPago;
  payout_socio_monto?: number;
  payout_towz_monto?: number;
  payout_api_monto?: number;
  payout_estatus?: PayoutEstatus;
  cancelacion_razon?: string;
  cancelacion_regla?: CancelacionRegla;
  ts_solicitud?: string;
  ts_aceptacion?: string;
  ts_inicio_maniobra?: string;
  ts_fin?: string;
  creado_en: string;
}

/* ---------- 5. maniobras_evidencia ---------- */
export type VehiculoSegmento = "civil" | "industrial";
export type ReporteEstatus = "concluso" | "inconcluso";

export interface ManiobraEvidencia {
  orden_id: string;                    // PK, FK → ordenes
  vehiculo_segmento: VehiculoSegmento;
  es_gubernamental: boolean;
  marca: string;
  modelo: string;
  categoria?: string;
  anio?: number;
  placas_vehiculo: string;
  color: string;
  razones_maniobra: string[];
  agente_transito_presente: boolean;
  agente_nombre?: string;
  agente_placa?: string;
  foto_placa_url: string;
  foto_frente_url: string;
  foto_izquierdo_url: string;
  foto_trasero_url: string;
  foto_derecho_url: string;
  fotos_adicionales_urls: string[];
  firma_cliente_url?: string;
  reporte_estatus: ReporteEstatus;
  reporte_notas?: string;
  creado_en: string;
}

/* ---------- 6. catalogo_vehiculos_maestro ---------- */
export interface CatalogoVehiculoMaestro {
  id: string;
  segmento: "civil" | "industrial";
  marca: string;
  modelo: string;
  categoria: string;
  anios_disponibles: number[];         // expandido de rangos
  rodaje: string;
  peso_ton: number;
  activo: boolean;
}

/* ---------- 7. catalogo_unidades_tarifas ---------- */
export interface CatalogoUnidadTarifa {
  clave: string;                       // PK: A, B, C, D, F, T…
  nombre_corto: string;
  descripcion: string;
  icono?: string;
  banderazo: number;
  por_km: number;
  cargo_minimo: number;
  cancelacion: number;
  maniobra_especial: number;
  hora_espera: number;
  segmento_vinculado: string;          // civil | industrial
  activo: boolean;
}

/* ---------- 8. catalogo_auxilio_vial ---------- */
export interface CatalogoAuxilioVial {
  id: string;
  concepto: string;
  costo_base: number;
  aplica_condiciones: boolean;
  activo: boolean;
}

/* ---------- 9. dias_festivos ---------- */
export interface DiaFestivo {
  id: string;
  fecha: string;                       // YYYY-MM-DD
  conmemoracion: string;
  ambito: string;
  activo: boolean;
}

/* ---------- 10. chat_mensajes ---------- */
export type EmisorRol = "cliente" | "operador" | "sistema" | "central";

export interface ChatMensaje {
  id: string;
  par_id: string;                      // clienteId_operadorId
  orden_id?: string;
  emisor_rol: EmisorRol;
  texto?: string;
  foto_url?: string;
  leido: boolean;
  ts: string;                          // ISO
}

/* ---------- 11. facturas_cfdi ---------- */
export type MetodoSat = "PUE" | "PPD";
export type EstatusTimbrado = "pendiente" | "timbrada" | "cancelada";

export interface FacturaCfdi {
  id: string;
  orden_id: string;
  uuid_sat?: string;
  metodo_sat?: MetodoSat;
  forma_pago_sat?: string;
  estatus_timbrado: EstatusTimbrado;
  mes_fiscal?: string;                 // YYYY-MM
  xml_url?: string;
  pdf_url?: string;
  rep_uuid_sat?: string;               // complemento de pago
  creado_en: string;
}

/* ---------- 12. auditoria_logs ---------- */
export type AppOrigen = "central" | "drive" | "cliente";

export interface AuditoriaLog {
  id: string;
  ts: string;                          // ISO
  usuario_id?: string;
  usuario_rol?: RolUsuario;
  app_origen: AppOrigen;
  accion: string;
  folio_relacionado?: string;
  placa_consultada?: string;
  detalle_json?: string;               // JSON stringified
}

/* ---------- Tipos auxiliares para compatibilidad v1→v2 ---------- */
export type SesionV2 = {
  correo: string;
  nombre: string;
  rol: RolUsuario;
  ultActividad: number;
  persistir: boolean;
};

export type CfgCentralV2 = {
  tarifas: Record<string, { nombre: string; flag: number; km: number; multiplicador: number }>;
  condiciones: {
    horaPico: { activo: boolean; rangos: { id: string; desde: string; hasta: string; pct: number; activo: boolean }[] };
    finSemana: { activo: boolean; dias: number[]; pct: number };
    diaFestivo: { activo: boolean; pct: number };
  };
  costos: Record<string, { banderazo: number; cargoMinimo: number; porKm: number; maniobraEspecial: number; horaEspera: number; cancelacion: number }>;
  diasFestivos: { fecha: string; nombre: string }[];
  descensoM: number;
  payout: { chofer: number; empresa: number; plataforma: number };
  clabe: { chofer: string; empresa: string; plataforma: string };
  pagosConectados: boolean;
  facturacionActiva: boolean;
  auth: { google: boolean; apple: boolean; facebook: boolean };
  llaves: { googleMaps: string; conecta: string; paypal: string; facturacion: string; google: string; apple: string; facebook: string; voip: string };
  mapasGenericos: boolean;
};
