/* ================= FACTURA (CFDI) DE UNA ORDEN — TOWZ CENTRAL =================
   Se muestra en el detalle de una orden concluida. Un administrador puede pedir la factura con los datos
   fiscales del cliente, descargar PDF y XML, y cancelarla. Una factura de prueba lo dice con letras grandes:
   no tiene valor fiscal. */
import { useCallback, useEffect, useState } from "react";
import { FileText, Download, Loader2 } from "lucide-react";
import { ApiError, apiCentral, type FacturaApi } from "../services/api";
import { leerSesion } from "./datos";
import ComplementosPago from "./ComplementosPago";

const ESTATUS: Record<string, { txt: string; cls: string }> = {
  timbrada: { txt: "Timbrada", cls: "bg-green-500/20 text-green-300 border-green-500/40" },
  cancelada: { txt: "Cancelada", cls: "bg-neutral-700/40 text-neutral-300 border-neutral-600" },
  pendiente: { txt: "En proceso", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  cancelando: { txt: "Cancelando", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  error: { txt: "Con error", cls: "bg-red-500/20 text-red-300 border-red-500/40" },
};
const MOTIVOS: Record<string, string> = {
  "02": "02 · Comprobante con errores sin relación", "01": "01 · Comprobante con errores con relación", "03": "03 · No se llevó a cabo la operación", "04": "04 · Operación nominativa en factura global",
};
const ERRORES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.",
  facturacion_no_configurada: "La facturación aún no está configurada en el servidor.",
  ya_facturada: "Esta orden ya tiene una factura vigente.",
  rfc_generico_no_soportado: "Con el RFC genérico (público en general) hace falta una factura global, que aún no está disponible.",
  orden_no_facturable: "Solo se factura una orden concluida con importe.",
  rfc_requerido: "Escribe el RFC: el cliente no tiene uno guardado.",
  factura_no_timbrada: "Solo se puede cancelar una factura timbrada.",
  pac_error: "El proveedor de facturas rechazó la solicitud. Revisa los datos fiscales e intenta de nuevo.",
};
const msg = (e: unknown) => {
  if (!(e instanceof ApiError)) return "No se pudo completar.";
  if (e.status === 403) return "Solo un administrador puede hacer esto.";
  if (e.status === 400 && e.detalle && typeof e.detalle === "object") {
    const campos = Object.keys(e.detalle as object).filter(k => k !== "codigo");
    if (campos.length) return `Revisa estos datos: ${campos.map(c => c.replace(/_/g, " ")).join(", ")}.`;
  }
  return ERRORES[e.codigo] ?? `No se pudo completar (${e.codigo}).`;
};
const fecha = (iso: string) => new Date(iso).toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "numeric" });

export default function FacturaOrden({ ordenId }: { ordenId: string }) {
  const esAdmin = ["superusuario", "administrador"].includes(leerSesion()?.rol ?? "");
  const [facturas, setFacturas] = useState<FacturaApi[] | null>(null);
  const [error, setError] = useState("");
  const [ocupado, setOcupado] = useState("");
  const [formulario, setFormulario] = useState(false);
  const [f, setF] = useState({ rfc: "", razon_social: "", codigo_postal: "", regimen_fiscal: "", uso_cfdi: "G03" });
  const [cancelando, setCancelando] = useState<{ id: string; motivo: string; sustitucion: string } | null>(null);

  const cargar = useCallback(() => apiCentral.facturas(ordenId).then(setFacturas).catch(e => { setFacturas([]); setError(msg(e)); }), [ordenId]);
  useEffect(() => { void cargar(); }, [cargar]);

  const vigente = facturas?.some(x => x.estatus === "timbrada" || x.estatus === "pendiente" || x.estatus === "cancelando") ?? false;
  const valido = f.razon_social.trim().length > 2 && /^\d{5}$/.test(f.codigo_postal) && /^\d{3}$/.test(f.regimen_fiscal) && /^[A-Za-z]\d{2}$/.test(f.uso_cfdi);

  const pedir = async () => {
    setOcupado("pedir"); setError("");
    try {
      await apiCentral.pedirFactura(ordenId, { ...(f.rfc.trim() ? { rfc: f.rfc.trim().toUpperCase() } : {}), razon_social: f.razon_social.trim(), codigo_postal: f.codigo_postal, regimen_fiscal: f.regimen_fiscal, uso_cfdi: f.uso_cfdi.toUpperCase() });
      setFormulario(false); await cargar();
    } catch (e) { setError(msg(e)); await cargar(); } finally { setOcupado(""); }
  };
  const bajar = async (x: FacturaApi, tipo: "pdf" | "xml") => {
    setOcupado(`${x.id}${tipo}`); setError("");
    try {
      const blob = await apiCentral.archivoFactura(x.id, tipo);
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `factura_${x.uuid_sat || x.id}.${tipo}`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };
  const cancelar = async () => {
    if (!cancelando) return;
    setOcupado("cancelar"); setError("");
    try { await apiCentral.cancelarFactura(cancelando.id, cancelando.motivo, cancelando.sustitucion); setCancelando(null); await cargar(); }
    catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };
  const refrescar = async (id: string) => {
    setOcupado(`act${id}`); setError("");
    try { await apiCentral.actualizarFactura(id); await cargar(); }
    catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };
  const campo = (k: keyof typeof f, ph: string, ancho = "") => (
    <input value={f[k]} onChange={e => setF(v => ({ ...v, [k]: e.target.value }))} placeholder={ph}
      className={`h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white outline-none focus:border-orange-600 ${ancho}`} />
  );

  return (
    <div>
      <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Factura (CFDI)</p>
      <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-3 space-y-3">
        {facturas === null && <p className="text-neutral-500 text-xs">Cargando…</p>}
        {facturas?.length === 0 && !formulario && <p className="text-neutral-500 text-xs">Esta orden aún no tiene factura.</p>}

        {facturas?.map(x => {
          const e = ESTATUS[x.estatus] ?? ESTATUS.error;
          return (
            <div key={x.id} className="space-y-2 pb-3 border-b border-neutral-800/60 last:border-0 last:pb-0">
              <div className="flex items-center justify-between gap-2">
                <span className={`px-2 py-0.5 rounded-lg border text-[11px] font-bold ${e.cls}`}>{e.txt}</span>
                <span className="text-neutral-500 text-[11px]">{fecha(x.creado_en)}</span>
              </div>
              {x.es_prueba && <p className="text-amber-300 text-xs font-bold bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-1.5">FACTURA DE PRUEBA — sin valor fiscal</p>}
              <p className="text-neutral-200 text-sm">{x.razon_social} <span className="text-neutral-500 text-xs">· {x.rfc}</span></p>
              {x.uuid_sat && <p className="text-neutral-500 text-[10px] break-all">UUID {x.uuid_sat}</p>}
              {x.estatus === "error" && <p className="text-red-300 text-xs">El proveedor devolvió un error{x.error ? ` (${x.error})` : ""}. Puedes volver a intentarlo.</p>}
              {(x.estatus === "pendiente" || x.estatus === "cancelando") && (
                <div className="space-y-2">
                  <p className="text-amber-200 text-xs">{x.estatus === "pendiente"
                    ? "El proveedor aún está timbrando esta factura. No pidas otra: actualiza en unos segundos."
                    : "La cancelación espera la confirmación del receptor o del SAT. La factura sigue vigente mientras tanto."}</p>
                  <button onClick={() => void refrescar(x.id)} disabled={!!ocupado}
                    className="h-9 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 disabled:opacity-40 active:scale-95">
                    {ocupado === `act${x.id}` ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null} Actualizar estado
                  </button>
                </div>
              )}
              {x.estatus === "timbrada" && (
                <div className="flex flex-wrap gap-2">
                  {(["pdf", "xml"] as const).map(t => (
                    <button key={t} onClick={() => void bajar(x, t)} disabled={!!ocupado}
                      className="h-9 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 disabled:opacity-40 active:scale-95">
                      {ocupado === `${x.id}${t}` ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />} {t.toUpperCase()}
                    </button>
                  ))}
                  {esAdmin && !cancelando && (
                    <button onClick={() => setCancelando({ id: x.id, motivo: "02", sustitucion: "" })} className="h-9 px-3 rounded-xl text-red-400 text-xs font-bold hover:bg-red-500/10 active:scale-95">Cancelar factura</button>
                  )}
                </div>
              )}
              {x.estatus === "timbrada" && x.metodo_sat === "PPD" && !x.es_global && <ComplementosPago facturaId={x.id} esAdmin={esAdmin} />}
              {cancelando?.id === x.id && (
                <div className="space-y-2 bg-red-500/10 border border-red-500/30 rounded-xl p-3">
                  <p className="text-red-200 text-xs">Se cancela ante el SAT. No se puede deshacer; si hace falta, se emite otra factura.</p>
                  <select value={cancelando.motivo} onChange={e => setCancelando({ id: x.id, motivo: e.target.value, sustitucion: cancelando.sustitucion })}
                    className="w-full h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-xs text-white">
                    {Object.entries(MOTIVOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                  {(cancelando.motivo === "01" || cancelando.motivo === "04") && (
                    <input value={cancelando.sustitucion} onChange={e => setCancelando({ ...cancelando, sustitucion: e.target.value })}
                      placeholder="UUID de la factura que la sustituye"
                      className="w-full h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-xs text-white outline-none focus:border-orange-600" />
                  )}
                  <div className="flex gap-2">
                    <button onClick={() => setCancelando(null)} className="flex-1 h-9 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-300 text-xs font-semibold active:scale-95">No cancelar</button>
                    <button onClick={() => void cancelar()} disabled={ocupado === "cancelar"} className="flex-1 h-9 rounded-xl bg-red-600 text-white text-xs font-bold disabled:opacity-40 active:scale-95">Sí, cancelar factura</button>
                  </div>
                </div>
              )}
            </div>
          );
        })}

        {esAdmin && !vigente && !formulario && (
          <button onClick={() => { setFormulario(true); setError(""); }}
            className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-2 active:scale-95"><FileText className="w-4 h-4" /> Pedir factura</button>
        )}
        {!esAdmin && !vigente && facturas?.length === 0 && <p className="text-neutral-600 text-[11px]">Solo un administrador puede pedir facturas.</p>}

        {formulario && (
          <div className="space-y-2">
            <p className="text-neutral-400 text-xs">Datos fiscales del cliente. Si dejas el RFC vacío se usa el que el cliente tiene guardado.</p>
            {campo("rfc", "RFC (opcional)", "w-full")}
            {campo("razon_social", "Razón social, como aparece en su constancia", "w-full")}
            <div className="grid grid-cols-3 gap-2">
              {campo("codigo_postal", "C.P. fiscal")}
              {campo("regimen_fiscal", "Régimen (ej. 601)")}
              {campo("uso_cfdi", "Uso (G03)")}
            </div>
            <div className="flex gap-2">
              <button onClick={() => setFormulario(false)} className="flex-1 h-10 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-300 text-xs font-semibold active:scale-95">Cancelar</button>
              <button onClick={() => void pedir()} disabled={!valido || ocupado === "pedir"} className="flex-1 h-10 rounded-xl bg-orange-600 text-white text-xs font-bold disabled:opacity-40 active:scale-95 flex items-center justify-center">
                {ocupado === "pedir" ? <Loader2 className="w-4 h-4 animate-spin" /> : "Emitir factura"}</button>
            </div>
          </div>
        )}
        {error && <p className="text-red-400 text-xs">{error}</p>}
      </div>
    </div>
  );
}
