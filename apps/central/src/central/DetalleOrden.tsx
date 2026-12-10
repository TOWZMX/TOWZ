/* ================= DETALLE DE ORDEN — TOWZ CENTRAL =================
   Todo lo que Central necesita ver de una orden: quién, dónde, cuánto y cómo se reparte.
   Los importes vienen del servidor; aquí no se calcula nada. */
import { useState } from "react";
import { X, Copy, Check } from "lucide-react";
import { mxnExacto as mxn, NOMBRE_ESTATUS, type Orden } from "./datos";
import { hayApi } from "../services/api";
import FacturaOrden from "./FacturaOrden";
import PagosCreditoOrden from "./PagosCreditoOrden";

const METODO: Record<string, string> = { efectivo: "Efectivo", tarjeta: "Tarjeta", conekta_tarjeta: "Tarjeta", credito: "Crédito de organización", credito_ppd: "Crédito de organización", paypal: "PayPal" };
const PAGO: Record<string, string> = {
  sin_pago: "Sin cobro todavía", preautorizado: "Preautorizado", capturado: "Cobrado", liberado: "Liberado", reembolsado: "Reembolsado", pendiente: "Pendiente",
};

export default function DetalleOrden({ orden, onCerrar }: { orden: Orden; onCerrar: () => void }) {
  const [copiado, setCopiado] = useState(false);
  const d = orden.desglose;
  const fila = (k: string, v: string, fuerte = false) => (
    <div className="flex items-baseline justify-between gap-4 py-1.5 border-b border-neutral-800/60 last:border-0">
      <span className="text-neutral-500 text-xs">{k}</span>
      <span className={`text-right text-sm ${fuerte ? "text-white font-bold" : "text-neutral-200"}`}>{v}</span>
    </div>
  );
  const copiar = async () => {
    if (!orden.urlRastreo) return;
    try { await navigator.clipboard.writeText(orden.urlRastreo); setCopiado(true); setTimeout(() => setCopiado(false), 2000); } catch { /* sin portapapeles */ }
  };
  return (
    <div className="fixed inset-0 z-[800] flex justify-end bg-black/60" onClick={onCerrar}>
      <div className="w-full max-w-md h-full bg-neutral-900 border-l border-neutral-800 overflow-y-auto p-6 space-y-5" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between">
          <div>
            <p className="text-orange-400 font-bold text-lg">{orden.folio}</p>
            <p className="text-neutral-500 text-xs mt-0.5">{NOMBRE_ESTATUS[orden.estatus]} · {orden.fecha}{orden.canal === "central_cabina" ? " · Tomada por teléfono" : ""}</p>
          </div>
          <button onClick={onCerrar} className="w-9 h-9 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center active:scale-95"><X className="w-4 h-4 text-neutral-300" /></button>
        </div>

        <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
          {fila("Cliente", orden.cliente)}
          {fila("Conductor", orden.chofer)}
          {orden.unidad && fila("Unidad", orden.unidad)}
          {fila("Tipo de grúa", orden.vehiculo)}
          {fila("Origen", orden.origen)}
          {fila("Destino", orden.destino)}
          {fila("Distancia", `${orden.km.toFixed(1)} km`)}
        </div>

        <div>
          <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Cobro y reparto</p>
          <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
            {fila("Total al cliente", mxn(orden.total), true)}
            {d && fila("Método de pago", METODO[d.metodoPago] ?? d.metodoPago)}
            {d && fila("Estado del cobro", d.metodoPago === "efectivo" && d.estatusPago === "sin_pago" ? "Efectivo: lo cobra el socio"
              : ["credito", "credito_ppd"].includes(d.metodoPago) ? "Se cobra a la organización (ver abajo)" : (PAGO[d.estatusPago] ?? d.estatusPago))}
            {d && d.cancelacionCargo > 0 && fila("Cargo por cancelación", mxn(d.cancelacionCargo))}
          </div>
          {d && (
            <div className="mt-3 bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
              {fila("Socio de flotilla", mxn(d.socio))}
              {fila("   · de ello, conductor", mxn(d.operador))}
              {fila("TOWZ", mxn(d.towz))}
              {fila("Reserva API", mxn(d.api))}
              {fila("Liquidación al socio", d.payoutEstatus ? d.payoutEstatus.replace(/_/g, " ") : "—")}
            </div>
          )}
        </div>

        {hayApi && orden.id && orden.estatus === "completada" && ["credito", "credito_ppd"].includes(d?.metodoPago ?? "") && <PagosCreditoOrden ordenId={orden.id} />}

        {hayApi && orden.id && (orden.estatus === "completada" || orden.estatus === "liquidada") && <FacturaOrden ordenId={orden.id} />}

        {orden.urlRastreo && !orden.urlRastreo.startsWith("/") && (
          <div>
            <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Enlace de rastreo público</p>
            <div className="flex items-center gap-2">
              <p className="flex-1 min-w-0 truncate text-xs text-neutral-300 bg-neutral-950/60 border border-neutral-800 rounded-xl px-3 py-2.5">{orden.urlRastreo}</p>
              <button onClick={() => void copiar()} className="h-10 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 active:scale-95">
                {copiado ? <Check className="w-4 h-4 text-green-400" /> : <Copy className="w-4 h-4" />} {copiado ? "Copiado" : "Copiar"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
