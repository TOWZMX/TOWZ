/* ================= PAGOS DE CRÉDITO DE UNA ORDEN — TOWZ CENTRAL =================
   Una orden a crédito (gobierno, aseguradoras, empresas) se cobra a la organización por transferencia. Aquí un
   administrador registra cada transferencia recibida. Cuando suman el total, la orden queda pagada y la parte del socio
   entra al pago semanal. Los importes los calcula el servidor. Esto NO timbra el complemento de pago: eso es aparte. */
import { useCallback, useEffect, useState } from "react";
import { Loader2, Landmark } from "lucide-react";
import { ApiError, apiCentral, type PagosCreditoApi } from "../services/api";
import { leerSesion, mxnExacto as mxn } from "./datos";

const ERRORES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.",
  excede_saldo: "El monto es mayor que lo que falta por cobrar.",
  ya_pagada: "Esta orden ya está pagada por completo.",
  fecha_futura: "La fecha del pago no puede ser futura.",
  orden_no_completada: "Solo se registran pagos de una orden concluida.",
  no_es_credito: "Esta orden no es a crédito.",
  monto_invalido: "Escribe un monto válido.",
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
const dia = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "numeric" });
const hoy = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export default function PagosCreditoOrden({ ordenId }: { ordenId: string }) {
  const esAdmin = ["superusuario", "administrador"].includes(leerSesion()?.rol ?? "");
  const [datos, setDatos] = useState<PagosCreditoApi | null>(null);
  const [error, setError] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [f, setF] = useState({ monto: "", fecha_pago: hoy(), referencia: "" });

  const cargar = useCallback(() => apiCentral.pagosCredito(ordenId).then(setDatos).catch(e => setError(msg(e))), [ordenId]);
  useEffect(() => { void cargar(); }, [cargar]);

  const valido = /^\d+(\.\d{1,2})?$/.test(f.monto.trim()) && Number(f.monto) > 0 && !!f.fecha_pago;
  const registrar = async () => {
    setOcupado(true); setError("");
    try {
      await apiCentral.registrarPagoCredito(ordenId, { monto: f.monto.trim(), fecha_pago: f.fecha_pago, referencia: f.referencia.trim() });
      setF({ monto: "", fecha_pago: hoy(), referencia: "" }); await cargar();
    } catch (e) { setError(msg(e)); await cargar(); } finally { setOcupado(false); }
  };

  const campo = "w-full h-10 px-3 rounded-xl bg-neutral-950 border border-neutral-700 text-white text-sm outline-none focus:border-orange-500";
  return (
    <div>
      <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Cobro a la organización</p>
      <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl p-4 space-y-3">
        {!datos && !error && <p className="text-neutral-500 text-xs flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Cargando…</p>}
        {datos && (
          <>
            <div className="flex items-center justify-between gap-3">
              <p className="text-white text-sm font-bold">{mxn(Number(datos.pagado))} de {mxn(Number(datos.total))}</p>
              <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${datos.pagada ? "bg-green-500/20 text-green-300 border-green-500/40" : "bg-amber-500/20 text-amber-300 border-amber-500/40"}`}>
                {datos.pagada ? "Pagada" : `Falta ${mxn(Number(datos.saldo))}`}
              </span>
            </div>
            {datos.pagos.length === 0 && <p className="text-neutral-500 text-xs">Aún no se registra ninguna transferencia.</p>}
            {datos.pagos.map(p => (
              <div key={p.id} className="flex items-baseline justify-between gap-3 text-xs border-t border-neutral-800/60 pt-2">
                <span className="text-neutral-400 min-w-0 truncate">{dia(p.fecha_pago)}{p.referencia ? ` · ${p.referencia}` : ""}</span>
                <span className="text-neutral-100 font-bold">{mxn(Number(p.monto))}</span>
              </div>
            ))}
            {datos.pagada && <p className="text-neutral-500 text-[11px] leading-snug">La parte del socio entra al pago semanal de la semana de la fecha de transferencia del último pago.</p>}
            {esAdmin && !datos.pagada && (
              <div className="space-y-2 border-t border-neutral-800/60 pt-3">
                <div className="grid grid-cols-2 gap-2">
                  <input inputMode="decimal" placeholder="Monto" value={f.monto} onChange={e => setF({ ...f, monto: e.target.value })} className={campo} />
                  <input type="date" max={hoy()} value={f.fecha_pago} onChange={e => setF({ ...f, fecha_pago: e.target.value })} className={campo} />
                </div>
                <input placeholder="Clave de rastreo o referencia (opcional)" maxLength={80} value={f.referencia} onChange={e => setF({ ...f, referencia: e.target.value })} className={campo} />
                <button disabled={!valido || ocupado} onClick={() => void registrar()}
                  className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-2 active:scale-95 disabled:opacity-40">
                  {ocupado ? <Loader2 className="w-4 h-4 animate-spin" /> : <Landmark className="w-4 h-4" />} Registrar transferencia recibida
                </button>
              </div>
            )}
          </>
        )}
        {error && <p className="text-red-300 text-xs">{error}</p>}
      </div>
    </div>
  );
}
