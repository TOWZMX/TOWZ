/* ================= CUENTA DE EFECTIVO — TOWZ CENTRAL =================
   Cuánto debe cada socio de flotilla a TOWZ por viajes cobrados en efectivo.
   Saldo positivo = el socio debe a TOWZ. Al pasar el límite, sus viajes en efectivo se suspenden solos. */
import { useEffect, useState } from "react";
import { Wallet, AlertTriangle } from "lucide-react";
import { ApiError, apiCentral, type CuentaEfectivoApi } from "../services/api";
import { mxnExacto as mxn } from "./datos";

const TIPO: Record<string, string> = {
  cobro_efectivo: "Cobro en efectivo", pago_socio: "Pago al socio", pago_a_towz: "Pago a TOWZ", ajuste: "Ajuste", liquidacion: "Depósito del socio", compensacion_payout: "Descontado del pago semanal",
};

export default function Efectivo() {
  const [cuentas, setCuentas] = useState<CuentaEfectivoApi[] | null>(null);
  const [error, setError] = useState(false);
  const [deposito, setDeposito] = useState<{ org: string; monto: string } | null>(null);
  const [errDep, setErrDep] = useState("");
  const [recarga, setRecarga] = useState(0);
  const [errBloqueo, setErrBloqueo] = useState("");
  useEffect(() => {
    let vivo = true;
    const cargar = () => apiCentral.cuentasEfectivo().then(c => { if (vivo) { setCuentas(c); setError(false); } }).catch(() => { if (vivo) setError(true); });
    void cargar();
    const t = setInterval(cargar, 8000);
    return () => { vivo = false; clearInterval(t); };
  }, [recarga]);

  const registrarDeposito = async () => {
    if (!deposito) return;
    const monto = deposito.monto.replace(",", ".").trim();
    if (!/^\d+(\.\d{1,2})?$/.test(monto) || Number(monto) <= 0) { setErrDep("Escribe un monto válido, por ejemplo 150.00."); return; }
    try {
      await apiCentral.liquidarEfectivo(deposito.org, monto, "Depósito registrado en Central");
      setDeposito(null); setErrDep(""); setRecarga(n => n + 1);
    } catch (e) {
      const c = e instanceof ApiError ? e.codigo : "";
      setErrDep(e instanceof ApiError && e.status === 403 ? "Solo un administrador puede registrar depósitos." : c === "monto_mayor_al_saldo" ? "El depósito es mayor que lo que debe el socio." : "No se pudo registrar el depósito.");
    }
  };

  const cambiarBloqueo = async (org: string, bloqueado: boolean) => {
    setErrBloqueo("");
    try { await apiCentral.bloqueoEfectivo(org, bloqueado); setRecarga(n => n + 1); }
    catch (e) { setErrBloqueo(e instanceof ApiError && e.status === 403 ? "Solo un administrador puede hacer esto." : "No se pudo cambiar el bloqueo."); }
  };

  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-5">
      <div>
        <p className="text-white text-xl font-bold">Cuenta de efectivo</p>
        <p className="text-neutral-500 text-xs mt-1">Lo que cada socio debe a TOWZ por viajes cobrados en efectivo. Al pasar su límite se suspenden sus viajes en efectivo.</p>
      </div>
      {error && <p className="text-red-400 text-sm">No se pudo leer la cuenta. Reintentando…</p>}
      {errBloqueo && <p className="text-red-400 text-sm">{errBloqueo}</p>}
      {cuentas && cuentas.length === 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <Wallet className="w-8 h-8 text-orange-400 mx-auto mb-2" />
          <p className="text-neutral-400 text-sm font-semibold">Aún no hay socios de flotilla</p>
        </div>
      )}
      <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(360px, 1fr))" }}>
        {cuentas?.map(c => {
          const pct = Math.min(100, Math.max(0, Number(c.usado_pct)));
          const color = c.efectivo_suspendido ? "bg-red-500" : pct >= 80 ? "bg-amber-500" : "bg-green-500";
          return (
            <div key={c.organizacion} className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-white font-bold">{c.nombre}</p>
                  <p className="text-neutral-500 text-xs mt-0.5">Límite {mxn(Number(c.limite))}</p>
                </div>
                {c.efectivo_suspendido && (
                  <span className="text-[10px] font-bold px-2 py-1 rounded-full border bg-red-500/20 text-red-300 border-red-500/40 flex items-center gap-1">
                    <AlertTriangle className="w-3 h-3" /> {c.bloqueo_manual ? "Bloqueado por un administrador" : "Efectivo suspendido"}
                  </span>
                )}
              </div>
              <div>
                <p className="text-3xl font-bold text-white">{mxn(Number(c.saldo))}</p>
                <p className="text-neutral-500 text-[11px] mt-0.5">{Number(c.saldo) > 0 ? "debe a TOWZ" : "sin adeudo"}</p>
              </div>
              <div className="h-2 rounded-full bg-neutral-800 overflow-hidden"><div className={`h-full ${color} transition-all`} style={{ width: `${pct}%` }} /></div>
              <p className="text-neutral-500 text-[11px]">{pct.toFixed(0)}% del límite usado</p>
              {Number(c.saldo) > 0 && (deposito?.org === c.organizacion ? (
                <div className="space-y-2">
                  <input autoFocus inputMode="decimal" value={deposito.monto} onChange={e => setDeposito({ org: c.organizacion, monto: e.target.value })} placeholder="Monto depositado"
                    className="w-full bg-neutral-950 border border-neutral-700 rounded-xl px-3 py-2 text-sm text-white placeholder:text-neutral-600 outline-none focus:border-orange-500" />
                  {errDep && <p className="text-red-400 text-[11px]">{errDep}</p>}
                  <div className="flex gap-2">
                    <button onClick={registrarDeposito} className="flex-1 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-black text-xs font-bold">Registrar depósito</button>
                    <button onClick={() => { setDeposito(null); setErrDep(""); }} className="px-3 py-2 rounded-xl bg-neutral-800 text-neutral-400 text-xs">Cancelar</button>
                  </div>
                </div>
              ) : (
                <button onClick={() => { setDeposito({ org: c.organizacion, monto: "" }); setErrDep(""); }} className="w-full py-2 rounded-xl bg-neutral-800 hover:bg-neutral-700 text-neutral-200 text-xs font-semibold">Registrar depósito del socio</button>
              ))}
              {c.bloqueo_manual
                ? <button onClick={() => cambiarBloqueo(c.organizacion, false)} className="w-full py-2 rounded-xl bg-green-600/90 hover:bg-green-500 text-white text-xs font-semibold">Quitar el bloqueo (al pagar no se quita solo)</button>
                : <button onClick={() => cambiarBloqueo(c.organizacion, true)} className="w-full py-2 rounded-xl bg-neutral-800 hover:bg-red-900/60 text-neutral-300 text-xs font-semibold">Bloquear efectivo a mano</button>}
              {c.movimientos.length > 0 && (
                <div className="pt-2 border-t border-neutral-800 space-y-1.5">
                  <p className="text-neutral-500 text-[11px] font-bold tracking-wider uppercase">Últimos movimientos</p>
                  {c.movimientos.map((m, i) => (
                    <div key={i} className="flex items-center justify-between text-xs">
                      <span className="text-neutral-400">{TIPO[m.tipo] ?? m.tipo}{m.folio ? ` · ${m.folio}` : ""}</span>
                      <span className={Number(m.monto) >= 0 ? "text-amber-300" : "text-green-300"}>{mxn(Number(m.monto))}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
