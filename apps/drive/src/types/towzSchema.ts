/* ============================================================================
   TOWZ_ECOSYSTEM_DB — Esquema homologado v2.0 (CONTRATO COMPARTIDO)
   Idéntico en las 3 apps: Cliente, Drive y Central.
   Fuente: "PROMPT Y ARQUITECTURA MAESTRA — TOWZ DRIVE + CONTRATO DE BASE
   DE DATOS HOMOLOGADA (v2.0)". NO modificar sin actualizar las 3 apps.
   ========================================================================== */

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

// TABLA 1: organizaciones
export interface Organizacion {
  id: string; // UUID PK
  tipo_entidad: TipoEntidad;
  nombre_comercial: string;
  razon_social: string;
  rfc: string;
  csf_url?: string;
  logo_url?: string;
  municipio_jurisdiccion?: string; // Metadato ABAC Gobierno/Autoridad
  dominios_correo?: string[]; // Metadato ABAC Aseguradora/Empresa
  clabe_interbancaria?: string; // 18 dígitos para dispersiones SPEI Conekta
  metodo_pago_autorizado: "tarjeta_digital" | "efectivo" | "credito_ppd_transferencia";
  // Directriz fijada exclusivamente por Superusuario en Central:
  payout_operador_tipo?: "porcentaje" | "cuota_fija" | "manual_efectivo";
  payout_operador_valor?: number; // Ej. 40 (%) o 350 ($ MXN)
  payout_dispersion_auto: boolean; // True = SPEI automático API; False = Manual
  requiere_folio_oficio: boolean;
  contrato_url?: string;
  contrato_vigencia?: string;
  activo: boolean;
}

// TABLA 2: usuarios
export interface Usuario {
  id: string; // UUID PK
  organizacion_id?: string; // FK -> organizaciones.id
  parent_socio_id?: string; // FK -> usuarios.id (Jerarquía Parent-Child para operadores)
  rol: RolUsuario;
  nombre_pila: string; // Visible en tarjetas operativas
  apellidos: string; // Oculto en tarjetas operativas y para Servicio al Cliente/Consultores
  correo: string;
  telefono: string; // Privado: jamás expuesto entre Cliente <-> Operador
  avatar_url?: string; // Foto OBLIGATORIA del usuario (socio/operador) — se exige en el primer inicio de sesión
  requiere_cambio_password?: boolean; // true tras alta o reset por Central → la app OBLIGA a cambiarla antes de operar
  permiso_facturacion: boolean;
  acceso_app_cliente: boolean;
  acceso_portal_viewer: boolean;
  es_operador_activo: boolean; // Permite a socio_flotilla conducir (solo desde móvil)
  licencia_numero?: string;
  licencia_vigencia?: string;
  clabe_operador?: string; // 18 dígitos para dispersión desde su Socio de Flotilla
  activo: boolean;
}

// TABLA 3: unidades_flotilla
export interface UnidadFlotilla {
  id: string; // UUID PK
  organizacion_id: string; // FK -> organizaciones.id (Socio de Flotilla)
  operador_actual_id?: string; // FK -> usuarios.id
  numero_economico: string;
  tipo_unidad_clave: string; // FK -> catalogo_unidades_tarifas.clave (A, B, C, D, F, T...)
  marca_modelo_anio: string;
  placas: string;
  foto_url?: string; // Foto OBLIGATORIA de la unidad — se captura en el alta (Central)
  poliza_seguro_url?: string;
  estatus_operativo: EstatusUnidad;
  lat?: number;
  lng?: number;
  velocidad_kmh?: number;
  ultimo_ping_ts?: string;
  /** Avisos de documentos que manda el servidor (licencia, póliza, tarjeta de circulación) */
  documentos?: import("../services/api").DocumentoAviso[];
  bloqueada_por_documentos?: boolean;
}

// TABLA 4: ordenes
export interface Orden {
  id: string; // UUID PK (ID temporal previo al Handshake)
  folio_global?: string; // Sellado por Central en Handshake: TWZ-AAMMDD-XXXXX | TWC-... | TWG-...
  canal_origen: "app_cliente" | "central_cabina" | "portal_gobierno";
  categoria_servicio: "traslado" | "auxilio_vial";
  tipo_unidad_clave: string;
  cliente_id: string; // FK -> usuarios.id
  organizacion_cliente_id?: string; // FK -> organizaciones.id
  operador_id?: string; // FK -> usuarios.id
  unidad_id?: string; // FK -> unidades_flotilla.id
  origen_direccion: string;
  origen_lat: number;
  origen_lng: number;
  destino_direccion: string;
  destino_lat: number;
  destino_lng: number;
  destino_tipo: string;
  destino_detalle?: string;
  distancia_estimada_km: number;
  ruta_recorrida_coords: [number, number][]; // Se pinta en gris oscuro (#525252)
  ruta_restante_coords: [number, number][]; // Se pinta en amarillo precaución (#FACC15)
  foto_contexto_cliente_url?: string; // Foto 1:1 enviada por el cliente al solicitar
  estatus: EstatusOrden;
  subtotal_base: number;
  porcentaje_extra_aplicado: number;
  sobrecargo_efectivo_monto: number; // +10% editable si metodo_pago === "efectivo"
  total_final: number; // Precio único final (sin recargo externo x1.30)
  metodo_pago: "conekta_tarjeta" | "paypal" | "efectivo" | "credito_ppd";
  payout_socio_monto: number; // Default 75%
  payout_towz_monto: number; // Default 23%
  payout_api_monto: number; // Default 2%
  payout_operador_monto: number; // Calculado según directriz del Socio de Flotilla
  payout_estatus: "pendiente" | "programado" | "dispersado";
  cancelacion_razon?: string;
  cancelacion_regla?: "cargo_cancelacion_mas_recorrido" | "cobro_completo_entrega_parcial";
  punto_entrega_parcial?: { lat: number; lng: number };
  ts_solicitud: string;
  ts_aceptacion?: string;
  ts_inicio_maniobra?: string;
  ts_fin?: string;
}

// TABLA 5: maniobras_evidencia
export interface ManiobraEvidencia {
  orden_id: string; // PK, FK -> ordenes.id
  vehiculo_segmento: "civil" | "industrial";
  es_gubernamental: boolean; // Activa tag Gubernamental y numero_economico_oficial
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
  foto_placa_url: string; // overlay-placa.png (1500x1500, JPEG 0.6)
  foto_frente_url: string; // overlay-frente.png
  foto_izquierdo_url: string; // overlay-izquierdo.png
  foto_trasero_url: string; // overlay-trasero.png
  foto_derecho_url: string; // overlay-derecho.png
  fotos_adicionales_urls: string[];
  firma_cliente_url: string;
  reporte_estatus: "concluso" | "inconcluso";
  reporte_notas: string;
}

// TABLA 6: vehiculos_maestro
export interface VehiculoMaestro {
  id: string;
  segmento: "civil" | "industrial";
  marca: string;
  modelo: string;
  categoria: string;
  anios_disponibles?: number[]; // Expandido de "1981 – 1984" -> [1981, 1982, 1983, 1984]
  rodaje?: string;
  peso_ton?: number;
}

// TABLA 7: catalogo_unidades_tarifas
export interface UnidadTarifa {
  clave: string; // A, B, C, D, F, T...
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

// TABLA 8: conceptos_auxilio_vial
export interface ConceptoAuxilioVial {
  id: string;
  concepto: string;
  costo_base: number;
  aplica_condiciones: boolean;
  activo: boolean;
}

// TABLA 9: dias_festivos
export interface DiaFestivo {
  id: string;
  fecha: string; // YYYY-MM-DD
  conmemoracion: string;
  ambito: string;
  activo: boolean;
}

// TABLA 10: chat_mensajes
export interface ChatMensaje {
  id: string;
  par_id: string; // `${cliente_id}_${operador_id}`
  orden_id: string;
  emisor_rol: "cliente" | "operador" | "central";
  texto?: string;
  foto_url?: string;
  leido: boolean;
  ts: string;
}

// TABLA 11: facturas_cfdi
export interface FacturaCfdi {
  id: string;
  orden_id: string;
  uuid_sat?: string;
  metodo_sat: "PUE" | "PPD";
  forma_pago_sat: string;
  estatus_timbrado: "pendiente" | "timbrada" | "cancelada";
  mes_fiscal: string; // YYYY-MM
  xml_url?: string;
  pdf_url?: string;
  rep_uuid_sat?: string;
}

// TABLA 12: auditoria_log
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
