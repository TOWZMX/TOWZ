/* ================= COMPLEMENTO DE PAGO (REP 2.0) DE UNA FACTURA PPD — TOWZ CENTRAL =================
   Una factura a crédito (PPD) no se paga al emitirla: cada vez que la organización transfiere, Central registra el
   pago aquí y se timbra un complemento ante el SAT. El saldo, el número de parcialidad y el saldo anterior los calcula
   el servidor. Un complemento de prueba lo dice con letras grandes: no tiene valor fiscal. */
import { useCallback, useEffect, useState } from "react";
import { Download, Loader2, ReceiptText } from "lucide-react";
import { ApiError, apiCentral, type ComplementoApi, type PagosFacturaApi } from "../services/api";
import { mxnExacto as mxn } from "./datos";

const ESTATUS: Record<string, { txt: string; cls: string }> = {
  timbrada: { txt: "Timbrado", cls: "bg-green-500/20 text-green-300 border-green-500/40" },
  cancelada: { txt: "Cancelado", cls: "bg-neutral-700/40 text-neutral-300 border-neutral-600" },
  pendiente: { txt: "En proceso", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  cancelando: { txt: "Cancelando", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  error: { txt: "Con error", cls: "bg-red-500/20 text-red-300 border-red-500/40" },
};
const FORMAS: Record<string, string> = { "03": "Transferencia (SPEI)", "01": "Efectivo", "02": "Cheque nominativo", "04": "Tarjeta de crédito", "28": "Tarjeta de débito" };
const ERRORES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.",
  monto_invalido: "Escribe un monto válido.",
  fecha_futura: "La fecha del pago no puede ser futura.",
  factura_sin_complemento: "Solo una factura a crédito (PPD) de una orden recibe complemento de pago.",
  factura_no_timbrada: "La factura tiene que estar timbrada.",
  complemento_en_tramite: "Hay un complemento todavía en proceso. Actualiza antes de registrar otro pago.",
  facturacion_no_configurada: "La facturación aún no está configurada en el servidor.",
  pac_error: "El proveedor de facturas rechazó el complemento. Revisa los datos e intenta de nuevo.",
};
const msg = (e: unknown) => {
  if (!(e instanceof ApiError)) return "No se pudo completar.";
  if (e.status === 403) return "Solo un administrador puede hacer esto.";
  if (e.codigo === "monto_excede_saldo") {
    const saldo = (e.detalle as { saldo?: string } | null)?.saldo;
    return saldo ? `El monto es mayor que el saldo pendiente (${mxn(Number(saldo))}).` : "El monto es mayor que el saldo pendiente.";
  }
  if (e.status === 400 && e.detalle && typeof e.detalle === "object") {
    const campos = Object.keys(e.detalle as object).filter(k => k !== "codigo");
    if (campos.length) return `Revisa estos datos: ${campos.map(c => c.replace(/_/g, " ")).join(", ")}.`;
  }
  return ERRORES[e.codigo] ?? `No se pudo completar (${e.codigo}).`;
};
const dia = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "numeric" });
const hoy = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export default function ComplementosPago({ facturaId, esAdmin }: { facturaId: string; esAdmin: boolean }) {
  const [d, setD] = useState<PagosFacturaApi | null>(null);
  const [error, setError] = useState("");
  const [ocupado, setOcupado] = useState("");
  const [cancelando, setCancelando] = useState("");
  const [f, setF] = useState({ monto: "", fecha_pago: hoy(), forma_pago: "03", referencia: "" });

  const cargar = useCallback(() => apiCentral.pagosFactura(facturaId).then(setD).catch(e => setError(msg(e))), [facturaId]);
  useEffect(() => { void cargar(); }, [cargar]);

  if (!d || !d.aplica) return error ? <p className="text-red-400 text-xs">{error}</p> : null;

  const saldo = Number(d.saldo ?? 0);
  const enTramite = d.complementos.some(c => c.estatus === "pendiente" || c.estatus === "cancelando");
  const valido = /^\d+(\.\d{1,2})?$/.test(f.monto.trim()) && Number(f.monto) > 0 && !!f.fecha_pago;

  const registrar = async () => {
    setOcupado("registrar"); setError("");
    try {
      await apiCentral.registrarPagoFactura(facturaId, { monto: f.monto.trim(), fecha_pago: f.fecha_pago, forma_pago: f.forma_pago, referencia: f.referencia.trim() });
      setF({ monto: "", fecha_pago: hoy(), forma_pago: "03", referencia: "" });
    } catch (e) { setError(msg(e)); } finally { await cargar(); setOcupado(""); }
  };
  const bajar = async (c: ComplementoApi, tipo: "pdf" | "xml") => {
    setOcupado(`${c.id}${tipo}`); setError("");
    try {
      const blob = await apiCentral.archivoComplemento(c.id, tipo);
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `complemento_${c.uuid_sat || c.id}.${tipo}`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };
  const cancelar = async (id: string) => {
    setOcupado(`cancelar${id}`); setError("");
    try { await apiCentral.cancelarComplemento(id); setCancelando(""); } catch (e) { setError(msg(e)); } finally { await cargar(); setOcupado(""); }
  };
  const campo = "w-full h-10 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-white text-sm outline-none focus:border-orange-600";

  return (
    <div className="space-y-2 pt-2 border-t border-neutral-800/60">
      <div className="flex items-center justify-between gap-2">
        <p className="text-neutral-300 text-xs font-bold flex items-center gap-1.5"><ReceiptText className="w-3.5 h-3.5" /> Complementos de pago</p>
        <span className={`px-2 py-0.5 rounded-lg border text-[10px] font-bold ${saldo <= 0 ? "bg-green-500/20 text-green-300 border-green-500/40" : "bg-amber-500/20 text-amber-300 border-amber-500/40"}`}>
          {saldo <= 0 ? "Pagada por completo" : `Saldo ${mxn(saldo)}`}
        </span>
      </div>
      <p className="text-neutral-500 text-[11px]">Pagado {mxn(Number(d.pagado ?? 0))} de {mxn(Number(d.total ?? 0))}</p>
      {d.complementos.length === 0 && <p className="text-neutral-600 text-[11px]">Aún no se registra ningún pago de esta factura.</p>}

      {d.complementos.map(c => {
        const e = ESTATUS[c.estatus] ?? ESTATUS.error;
        return (
          <div key={c.id} className="space-y-1.5 bg-neutral-900/70 border border-neutral-800 rounded-xl px-3 py-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-neutral-200 text-xs font-bold">Parcialidad {c.parcialidad} · {mxn(Number(c.monto))}</span>
              <span className={`px-2 py-0.5 rounded-lg border text-[10px] font-bold ${e.cls}`}>{e.txt}</span>
            </div>
            <p className="text-neutral-500 text-[11px]">{dia(c.fecha_pago)} · {FORMAS[c.forma_pago_sat] ?? `Forma ${c.forma_pago_sat}`}{c.referencia ? ` · ${c.referencia}` : ""} · saldo anterior {mxn(Number(c.saldo_anterior))}</p>
            {c.es_prueba && <p className="text-amber-300 text-[11px] font-bold bg-amber-500/10 border border-amber-500/30 rounded-lg px-2.5 py-1">COMPLEMENTO DE PRUEBA — sin valor fiscal</p>}
            {c.uuid_sat && <p className="text-neutral-600 text-[10px] break-all">UUID {c.uuid_sat}</p>}
            {c.estatus === "error" && <p className="text-red-300 text-[11px]">El proveedor devolvió un error{c.error ? ` (${c.error})` : ""}. Puedes volver a registrar el pago.</p>}
            {(c.estatus === "pendiente" || c.estatus === "cancelando") && (
              <div className="flex items-center gap-2">
                <p className="text-amber-200 text-[11px] flex-1">{c.estatus === "pendiente" ? "El proveedor aún está timbrando este complemento." : "La cancelación espera confirmación."}</p>
                <button onClick={() => void cargar()} className="h-8 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-[11px] font-bold active:scale-95">Actualizar</button>
              </div>
            )}
            {c.estatus === "timbrada" && (
              <div className="flex flex-wrap gap-2">
                {(["pdf", "xml"] as const).map(t => (
                  <button key={t} onClick={() => void bajar(c, t)} disabled={!!ocupado}
                    className="h-8 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-[11px] font-bold flex items-center gap-1.5 disabled:opacity-40 active:scale-95">
                    {ocupado === `${c.id}${t}` ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} {t.toUpperCase()}
                  </button>
                ))}
                {esAdmin && cancelando !== c.id && <button onClick={() => setCancelando(c.id)} className="h-8 px-3 rounded-xl text-red-400 text-[11px] font-bold hover:bg-red-500/10 active:scale-95">Cancelar complemento</button>}
              </div>
            )}
            {cancelando === c.id && (
              <div className="space-y-2 bg-red-500/10 border border-red-500/30 rounded-xl p-2.5">
                <p className="text-red-200 text-[11px]">Se cancela ante el SAT y no se puede deshacer. Después puedes registrar el pago de nuevo.</p>
                <div className="flex gap-2">
                  <button onClick={() => setCancelando("")} className="flex-1 h-8 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-300 text-[11px] font-semibold active:scale-95">No cancelar</button>
                  <button onClick={() => void cancelar(c.id)} disabled={ocupado === `cancelar${c.id}`} className="flex-1 h-8 rounded-xl bg-red-600 text-white text-[11px] font-bold disabled:opacity-40 active:scale-95">Sí, cancelar</button>
                </div>
              </div>
            )}
          </div>
        );
      })}

      {esAdmin && saldo > 0 && (
        <div className="space-y-2 pt-1">
          {enTramite && <p className="text-amber-200 text-[11px]">Hay un complemento en proceso: actualiza antes de registrar otro pago.</p>}
          <p className="text-neutral-400 text-[11px]">Registra una transferencia ya conciliada. Se timbra un complemento por cada pago.</p>
          <div className="grid grid-cols-2 gap-2">
            <input inputMode="decimal" placeholder="Monto" value={f.monto} onChange={e => setF({ ...f, monto: e.target.value })} className={campo} />
            <input type="date" max={hoy()} value={f.fecha_pago} onChange={e => setF({ ...f, fecha_pago: e.target.value })} className={campo} />
          </div>
          <select value={f.forma_pago} onChange={e => setF({ ...f, forma_pago: e.target.value })} className={campo}>
            {Object.entries(FORMAS).map(([k, v]) => <option key={k} value={k}>{k} · {v}</option>)}
          </select>
          <input placeholder="Clave de rastreo o referencia (opcional)" maxLength={80} value={f.referencia} onChange={e => setF({ ...f, referencia: e.target.value })} className={campo} />
          <button disabled={!valido || !!ocupado || enTramite} onClick={() => void registrar()}
            className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-2 active:scale-95 disabled:opacity-40">
            {ocupado === "registrar" ? <Loader2 className="w-4 h-4 animate-spin" /> : <ReceiptText className="w-4 h-4" />} Registrar pago y timbrar complemento
          </button>
        </div>
      )}
      {error && <p className="text-red-400 text-xs">{error}</p>}
    </div>
  );
}
