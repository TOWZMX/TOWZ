/* ================= CONFIGURACIÓN DESDE TOWZ CENTRAL (v16) =================
   Punto ÚNICO de lectura de la configuración que TOWZ Central le dicta a esta
   app. Hoy (Fase 0) se lee del dispositivo (localStorage `towz_central_config`)
   con defaults de fábrica; en producción la app la descarga del servidor al
   arrancar y este módulo es el ÚNICO que se reemplaza — el resto de la app
   nunca lee la configuración directamente.

   Primer uso: LLAVES DE API DE INICIO DE SESIÓN SOCIAL.
   TOWZ Central captura y administra las llaves OAuth (Google / Apple /
   Facebook). Si una llave NO está dada de alta y activa en Central, su botón
   de "Continuar con …" NO APARECE en el login de esta app; si ninguna está
   activa, "Continuar con Email" queda como primer (y único) botón de acceso.

   Segundo uso: CONEXIONES DE PAGO.
   TOWZ Central liga los procesadores: Conekta (tarjeta de débito/crédito) y
   PayPal. Si la conexión NO está activa en Central, ese método NO es
   seleccionable en esta app — el cliente nunca ve una opción de pago que no
   puede cobrarse. Efectivo siempre está disponible (no requiere API). */

export type LlavesLoginSocial = {
  google: string;   // GOOGLE_CLIENT_ID
  apple: string;    // APPLE_SERVICE_ID
  facebook: string; // FACEBOOK_APP_ID
};

export type ConexionesPago = {
  conekta: string; // conexión Conekta (débito/crédito) — la llave privada vive en el backend; aquí solo la bandera de conexión
  paypal: string;  // conexión PayPal — igual: bandera de que Central ya la ligó
};

export type ConfigCentral = {
  apisLogin: LlavesLoginSocial;
  pagos: ConexionesPago;
};

/* Defaults de fábrica: NINGUNA llave social ni conexión de pago activa — el
   acceso arranca solo con correo y el pago solo en efectivo, hasta que TOWZ
   Central dé de alta las APIs correspondientes */
const CENTRAL_DEFAULT: ConfigCentral = {
  apisLogin: { google: "", apple: "", facebook: "" },
  pagos: { conekta: "", paypal: "" },
};

const LLAVE_CONFIG = "towz_central_config";

export function leerConfigCentral(): ConfigCentral {
  try {
    const guardada = JSON.parse(localStorage.getItem(LLAVE_CONFIG) || "null");
    if (guardada && typeof guardada === "object") {
      return {
        ...CENTRAL_DEFAULT,
        ...guardada,
        apisLogin: { ...CENTRAL_DEFAULT.apisLogin, ...(guardada.apisLogin ?? {}) },
        pagos: { ...CENTRAL_DEFAULT.pagos, ...(guardada.pagos ?? {}) },
      };
    }
  } catch { /* configuración corrupta: se usan los defaults */ }
  return CENTRAL_DEFAULT;
}

/* Un proveedor social solo está DISPONIBLE si Central tiene su llave activa */
export function proveedorSocialActivo(red: keyof LlavesLoginSocial): boolean {
  return leerConfigCentral().apisLogin[red].trim().length > 0;
}

/* Un método de pago solo es SELECCIONABLE si Central ya ligó su procesador.
   Efectivo nunca requiere API: siempre está disponible. */
export function metodoPagoActivo(metodo: "tarjeta" | "paypal" | "efectivo"): boolean {
  if (metodo === "efectivo") return true;
  const pagos = leerConfigCentral().pagos;
  return metodo === "tarjeta" ? pagos.conekta.trim().length > 0 : pagos.paypal.trim().length > 0;
}
