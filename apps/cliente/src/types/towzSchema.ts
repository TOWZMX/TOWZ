export const SCHEMA_VERSION = "2.0.0";

export type RolUsuario =
  | "superusuario" | "admin" | "servicio_cliente" | "consultor"
  | "viewer_gobierno" | "viewer_empresa"
  | "socio_flotilla" | "operador" | "cliente";

export type TipoEntidad = "flotilla" | "gobierno" | "autoridad" | "aseguradora" | "empresa";

export type EstatusUnidad =
  | "desconectado" | "disponible" | "en_ruta_origen" | "en_maniobra"
  | "en_ruta_destino" | "pausa_combustible" | "pausa_tecnica" | "falla";

export type EstatusOrden =
  | "buscando" | "asignada" | "en_origen" | "maniobra"
  | "en_traslado" | "descenso" | "completada" | "liquidada" | "cancelada";

export interface Organizacion {
  id: string;
  tipo_entidad: TipoEntidad;
  nombre_comercial: string;
  razon_social: string;
  rfc: string;
  csf_url?: string;
  logo_url?: string;
  municipio_jurisdiccion?: string;
  dominios_correo?: string[];
  clabe_interbancaria?: string;
  metodo_pago_autorizado: "tarjeta_digital" | "efectivo" | "credito_ppd_transferencia";
  payout_operador_tipo?: "porcentaje" | "cuota_fija" | "manual_efectivo";
  payout_operador_valor?: number;
  payout_dispersion_auto: boolean;
  requiere_folio_oficio: boolean;
  contrato_url?: string;
  contrato_vigencia?: string;
  activo: boolean;
}

export interface Usuario {
  id: string;
  organizacion_id?: string;
  parent_socio_id?: string;
  rol: RolUsuario;
  nombre_pila: string;
  apellidos: string;
  correo: string;
  telefono: string;
  avatar_url?: string;
  rfc_facturacion?: string;
  permiso_facturacion: boolean;
  acceso_app_cliente: boolean;
  acceso_portal_viewer: boolean;
  es_operador_activo: boolean;
  licencia_numero?: string;
  licencia_vigencia?: string;
  clabe_operador?: string;
  activo: boolean;
}

export interface UnidadFlotilla {
  id: string;
  organizacion_id: string;
  operador_actual_id?: string;
  numero_economico: string;
  tipo_unidad_clave: string;
  marca_modelo_anio: string;
  placas: string;
  poliza_seguro_url?: string;
  estatus_operativo: EstatusUnidad;
  lat?: number;
  lng?: number;
  velocidad_kmh?: number;
  ultimo_ping_ts?: string;
}

export interface Orden {
  id: string;
  folio_global?: string;
  canal_origen: "app_cliente" | "central_cabina" | "portal_gobierno";
  categoria_servicio: "traslado" | "auxilio_vial";
  tipo_unidad_clave: string;
  cliente_id: string;
  organizacion_cliente_id?: string;
  operador_id?: string;
  unidad_id?: string;
  origen_direccion: string;
  origen_lat: number;
  origen_lng: number;
  destino_direccion: string;
  destino_lat: number;
  destino_lng: number;
  destino_tipo: string;
  destino_detalle?: string;
  distancia_estimada_km: number;
  ruta_recorrida_coords: [number, number][];
  ruta_restante_coords: [number, number][];
  foto_contexto_cliente_url?: string;
  estatus: EstatusOrden;
  subtotal_base: number;
  porcentaje_extra_aplicado: number;
  sobrecargo_efectivo_monto: number;
  total_final: number;
  metodo_pago: "conekta_tarjeta" | "paypal" | "efectivo" | "credito_ppd";
  payout_socio_monto: number;
  payout_towz_monto: number;
  payout_api_monto: number;
  payout_operador_monto: number;
  payout_estatus: "pendiente" | "programado" | "dispersado";
  cancelacion_razon?: string;
  cancelacion_regla?: "cargo_cancelacion_mas_recorrido" | "cobro_completo_entrega_parcial";
  punto_entrega_parcial?: { lat: number; lng: number };
  calificacion_estrellas?: number;
  calificacion_comentario?: string;
  ts_solicitud: string;
  ts_aceptacion?: string;
  ts_inicio_maniobra?: string;
  ts_fin?: string;
}

export interface ManiobraEvidencia {
  orden_id: string;
  vehiculo_segmento: "civil" | "industrial";
  es_gubernamental: boolean;
  numero_economico_oficial?: string;
  marca: string;
  modelo: string;
  categoria: string;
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
  firma_cliente_url: string;
  reporte_estatus: "concluso" | "inconcluso";
  reporte_notas: string;
}

export interface VehiculoMaestro {
  id: string;
  segmento: "civil" | "industrial";
  marca: string;
  modelo: string;
  categoria: string;
  anios_disponibles?: number[];
  rodaje?: string;
  peso_ton?: number;
}

export interface UnidadTarifa {
  clave: string;
  nombre_corto: string;
  descripcion: string;
  icono: string;
  banderazo: number;
  por_km: number;
  cargo_minimo: number;
  cancelacion: number;
  maniobra_especial: number;
  hora_espera: number;
  segmento_vinculado: "civil" | "industrial" | "ambos";
  activo: boolean;
}

export interface ConceptoAuxilioVial {
  id: string;
  concepto: string;
  costo_base: number;
  aplica_condiciones: boolean;
  activo: boolean;
}

export interface DiaFestivo {
  id: string;
  fecha: string;
  conmemoracion: string;
  ambito: string;
  activo: boolean;
}

export interface ChatMensaje {
  id: string;
  par_id: string;
  orden_id: string;
  emisor_rol: "cliente" | "operador" | "central";
  texto?: string;
  foto_url?: string;
  leido: boolean;
  ts: string;
}

export interface FacturaCfdi {
  id: string;
  orden_id: string;
  uuid_sat?: string;
  metodo_sat: "PUE" | "PPD";
  forma_pago_sat: string;
  estatus_timbrado: "pendiente" | "timbrada" | "cancelada";
  mes_fiscal: string;
  xml_url?: string;
  pdf_url?: string;
  rep_uuid_sat?: string;
}

export interface AuditoriaLog {
  id: string;
  ts: string;
  usuario_id: string;
  usuario_rol: RolUsuario;
  app_origen: "cliente" | "drive" | "central";
  accion: string;
  folio_relacionado?: string;
  placa_consultada?: string;
  detalle_json: Record<string, unknown>;
}
