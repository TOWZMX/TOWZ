/* Pago con tarjeta (Conekta). El número de tarjeta se convierte en un TOKEN de un solo uso
   directamente con Conekta (conekta.js + llave pública); a nuestro servidor solo llega el token.
   Un token no se puede guardar para después: se pide la tarjeta al solicitar el servicio. */
import { api } from "./api";

declare global { interface Window { Conekta?: any } }

const LLAVE_CONFIG = "towz_central_config"; // el mismo interruptor que ya usa utils/central.ts
const URL_CONEKTA_JS = "https://cdn.conekta.io/js/latest/conekta.js";
let llavePublica = "";
let cargando: Promise<void> | null = null;

/* Pregunta al servidor si puede cobrar con tarjeta y enciende (o apaga) la opción "Crédito o Débito" */
export async function sincronizarPagos(): Promise<void> {
  try {
    const c = await api.pagosConfig();
    llavePublica = c.configurado ? c.public_key : "";
    const g = JSON.parse(localStorage.getItem(LLAVE_CONFIG) || "null") || {};
    g.pagos = { ...(g.pagos ?? {}), conekta: c.configurado ? "conekta" : "" };
    localStorage.setItem(LLAVE_CONFIG, JSON.stringify(g));
  } catch { /* sin conexión: la opción queda como estaba */ }
}

function cargarConektaJs(): Promise<void> {
  if (window.Conekta) return Promise.resolve();
  if (cargando) return cargando;
  cargando = new Promise<void>((ok, fallo) => {
    const s = document.createElement("script");
    s.src = URL_CONEKTA_JS; s.async = true;
    s.onload = () => (window.Conekta ? ok() : fallo(new Error("conekta_no_cargo")));
    s.onerror = () => { cargando = null; fallo(new Error("conekta_no_cargo")); };
    document.head.appendChild(s);
  });
  return cargando;
}

export type DatosTarjeta = { numero: string; nombre: string; mes: string; anio: string; cvc: string };

/* Devuelve el token de un solo uso. Lanza Error con un mensaje apto para mostrar al cliente. */
export async function tokenizarTarjeta(d: DatosTarjeta): Promise<string> {
  if (!llavePublica) await sincronizarPagos();
  if (!llavePublica) throw new Error("El pago con tarjeta no está disponible por ahora.");
  try { await cargarConektaJs(); } catch { throw new Error("No pudimos conectar con el procesador de pagos. Revisa tu internet."); }
  window.Conekta.setPublicKey(llavePublica);
  return new Promise<string>((ok, fallo) => {
    window.Conekta.Token.create(
      { card: { number: d.numero.replace(/\D/g, ""), name: d.nombre.trim(), exp_year: d.anio, exp_month: d.mes, cvc: d.cvc } },
      (t: { id: string }) => ok(t.id),
      (e: { message_to_purchaser?: string; message?: string }) => fallo(new Error(e?.message_to_purchaser || e?.message || "No pudimos validar la tarjeta.")),
    );
  });
}
