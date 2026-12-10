import { useEffect, useState, type JSX } from "react";
import { api, ApiError, hayApi, type FacturaViajeApi } from "../services/api";
import { validarRFC } from "../lib/rfc";

const REGIMENES: [string, string][] = [
  ["601", "General de Ley Personas Morales"], ["603", "Personas Morales sin fines de lucro"], ["605", "Sueldos y salarios"],
  ["606", "Arrendamiento"], ["612", "Personas físicas con actividades empresariales"], ["616", "Sin obligaciones fiscales"],
  ["621", "Incorporación Fiscal"], ["626", "Régimen Simplificado de Confianza"],
];
const USOS: [string, string][] = [["G03", "Gastos en general"], ["G01", "Adquisición de mercancías"], ["S01", "Sin efectos fiscales"]];

const ERRORES: Record<string, string> = {
  rfc_requerido: "Escribe tu RFC.", rfc_generico_no_soportado: "Para público en general no se pide factura individual.",
  orden_no_facturable: "Este viaje todavía no se puede facturar.", ya_facturada: "Este viaje ya tiene factura.",
  ya_en_factura_global: "Este viaje ya quedó en la factura global del mes.", facturacion_no_configurada: "La facturación no está disponible por ahora.",
  pac_error: "No se pudo timbrar la factura. Revisa tus datos o inténtalo más tarde.", sin_conexion: "Sin conexión con el servidor. Revisa tu internet.",
};

const CAMPO = "w-full h-12 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm outline-none focus:border-orange-500";

/** Ventana para pedir o descargar la factura (CFDI) de un viaje terminado. */
export default function FacturaViaje({ ordenId, folio, rfcInicial, nombreInicial, onCerrar }: {
  ordenId: string; folio: string; rfcInicial: string; nombreInicial: string; onCerrar: () => void;
}): JSX.Element {
  const [facturas, setFacturas] = useState<FacturaViajeApi[] | null>(null);
  const [rfc, setRfc] = useState(rfcInicial);
  const [razon, setRazon] = useState(nombreInicial);
  const [cp, setCp] = useState("");
  const [regimen, setRegimen] = useState("612");
  const [uso, setUso] = useState("G03");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!hayApi) return;
    let vivo = true;
    api.facturasDeViaje(ordenId).then(l => { if (vivo) setFacturas(l); }).catch(() => { if (vivo) setFacturas([]); });
    return () => { vivo = false; };
  }, [ordenId]);

  const vigente = (facturas ?? []).find(f => f.estatus === "timbrada" || f.estatus === "pendiente");
  const rfcOk = validarRFC(rfc).valido;
  const listo = rfcOk && razon.trim().length > 2 && /^\d{5}$/.test(cp);

  const pedir = async () => {
    setEnviando(true); setError("");
    try {
      const f = await api.pedirFactura(ordenId, { rfc: rfc.trim().toUpperCase(), razon_social: razon.trim(), codigo_postal: cp, regimen_fiscal: regimen, uso_cfdi: uso });
      setFacturas([f]);
    } catch (e) {
      setError(ERRORES[e instanceof ApiError ? e.codigo : ""] ?? "No se pudo pedir la factura. Inténtalo de nuevo.");
    } finally { setEnviando(false); }
  };
  const bajar = (f: FacturaViajeApi, tipo: "pdf" | "xml") =>
    api.descargarFactura(f.id, tipo, `factura-${folio || f.id}`).catch(() => setError("No se pudo descargar el archivo."));

  return (
    <div className="absolute inset-0 z-[950] bg-neutral-950/80 backdrop-blur-sm flex items-end justify-center" onClick={onCerrar}>
      <div className="w-full bg-neutral-900 rounded-t-3xl p-6 max-h-[90%] overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="w-10 h-1 bg-neutral-600 rounded-full mx-auto mb-5" />
        <div className="text-white font-bold text-lg">Factura</div>
        <div className="text-neutral-500 text-xs mb-4">{folio}</div>
        {facturas === null && hayApi ? <p className="text-neutral-500 text-xs text-center py-4">Cargando…</p> : vigente ? (
          <div className="space-y-3">
            <p className="text-green-400 text-sm">{vigente.estatus === "pendiente" ? "Tu factura se está timbrando. Vuelve a abrir esta ventana en unos minutos." : "Tu factura está lista."}</p>
            {vigente.es_prueba && <p className="text-amber-400 text-xs">Factura de prueba, sin valor fiscal.</p>}
            <p className="text-neutral-400 text-xs">{vigente.razon_social} · {vigente.rfc}</p>
            {vigente.estatus === "timbrada" && (
              <div className="grid grid-cols-2 gap-3">
                <button className="h-12 rounded-xl bg-orange-500 text-neutral-950 font-bold" onClick={() => bajar(vigente, "pdf")}>PDF</button>
                <button className="h-12 rounded-xl bg-neutral-800 text-white font-bold border border-neutral-700" onClick={() => bajar(vigente, "xml")}>XML</button>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <input className={CAMPO} placeholder="RFC" value={rfc} onChange={e => setRfc(e.target.value.toUpperCase())} maxLength={13} autoCapitalize="characters" />
            {rfc && !rfcOk && <p className="text-red-400 text-[11px] -mt-2">El RFC no es válido.</p>}
            <input className={CAMPO} placeholder="Nombre o razón social (como en tu constancia)" value={razon} onChange={e => setRazon(e.target.value)} maxLength={250} />
            <input className={CAMPO} placeholder="Código postal fiscal (5 dígitos)" value={cp} onChange={e => setCp(e.target.value.replace(/\D/g, "").slice(0, 5))} inputMode="numeric" />
            <select className={CAMPO} value={regimen} onChange={e => setRegimen(e.target.value)}>{REGIMENES.map(([c, n]) => <option key={c} value={c}>{c} · {n}</option>)}</select>
            <select className={CAMPO} value={uso} onChange={e => setUso(e.target.value)}>{USOS.map(([c, n]) => <option key={c} value={c}>{c} · {n}</option>)}</select>
            <button disabled={!listo || enviando} onClick={pedir} className="w-full h-12 rounded-xl bg-orange-500 text-neutral-950 font-bold disabled:opacity-40">{enviando ? "Timbrando…" : "Pedir factura"}</button>
          </div>
        )}
        {error && <p className="text-red-400 text-xs mt-3">{error}</p>}
        <button onClick={onCerrar} className="w-full h-12 rounded-xl bg-neutral-800 text-white font-semibold mt-5">Cerrar</button>
      </div>
    </div>
  );
}
