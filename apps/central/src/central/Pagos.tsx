/* ================= PAGOS A SOCIOS — TOWZ CENTRAL =================
   Pago semanal a cada socio de flotilla por sus viajes con tarjeta, menos lo que debe en efectivo.
   "Calcular" solo muestra la cuenta; "Crear pagos" los registra. El envío por SPEI es manual:
   se hace la transferencia y aquí se anota su clave de rastreo. */
import { useCallback, useEffect, useState } from "react";
import { Banknote, Calculator, Check, X } from "lucide-react";
import { ApiError, apiCentral, type PagoSocioApi, type ResumenPagosApi } from "../services/api";
import { mxnExacto as mxn } from "./datos";

const ESTATUS: Record<string, { txt: string; cls: string }> = {
  pendiente: { txt: "Por enviar", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  dispersado: { txt: "Pagado", cls: "bg-green-500/20 text-green-300 border-green-500/40" },
  fallido: { txt: "Falló", cls: "bg-red-500/20 text-red-300 border-red-500/40" },
  retenido: { txt: "Retenido por falta de CLABE", cls: "bg-neutral-500/20 text-neutral-300 border-neutral-500/40" },
};
const RESULTADO: Record<string, string> = {
  simulado: "Se creará", creado: "Creado", ya_existia: "Ya existía", sin_ordenes: "Sin viajes con tarjeta", retenido_sin_clabe: "Se retiene: falta su CLABE",
};
const ERRORES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.", pago_ya_dispersado: "Ese pago ya estaba marcado como pagado.",
  pago_no_existe: "Ese pago ya no existe.", referencia_requerida: "Anota la clave de rastreo del SPEI.",
};
const fecha = (iso: string) => new Date(iso + "T12:00:00").toLocaleDateString("es-MX", { day: "numeric", month: "short" });
const msg = (e: unknown) => e instanceof ApiError ? (e.status === 403 ? "Solo un administrador puede hacer esto." : ERRORES[e.codigo] ?? `No se pudo completar (${e.codigo}).`) : "No se pudo completar.";

export default function Pagos() {
  const [pagos, setPagos] = useState<PagoSocioApi[] | null>(null);
  const [resumen, setResumen] = useState<ResumenPagosApi | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState("");
  const [accion, setAccion] = useState<{ id: string; tipo: "pagar" | "fallo"; texto: string } | null>(null);

  const cargar = useCallback(() => apiCentral.pagosSocios().then(setPagos).catch(e => setError(msg(e))), []);
  useEffect(() => { void cargar(); const t = setInterval(cargar, 10000); return () => clearInterval(t); }, [cargar]);

  const generar = async (simular: boolean) => {
    setOcupado(true); setError("");
    try { setResumen(await apiCentral.generarPagos(simular)); if (!simular) await cargar(); }
    catch (e) { setError(msg(e)); } finally { setOcupado(false); }
  };
  const confirmar = async () => {
    if (!accion) return;
    const texto = accion.texto.trim();
    if (accion.tipo === "pagar" && !texto) { setError(ERRORES.referencia_requerida); return; }
    setOcupado(true); setError("");
    try {
      if (accion.tipo === "pagar") await apiCentral.pagoDispersado(accion.id, texto); else await apiCentral.pagoFallido(accion.id, texto);
      setAccion(null); await cargar();
    } catch (e) { setError(msg(e)); } finally { setOcupado(false); }
  };

  const hayParaCrear = resumen?.simulacion && resumen.organizaciones.some(o => o.resultado === "simulado");

  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-white text-xl font-bold">Pagos a socios</p>
          <p className="text-neutral-500 text-xs mt-1 max-w-2xl">Cada semana se suma lo que ganó cada socio por viajes con tarjeta y se le resta lo que debe en efectivo. Primero calcula; si la cuenta es correcta, crea los pagos.</p>
        </div>
        <div className="flex gap-2">
          <button disabled={ocupado} onClick={() => generar(true)} className="px-4 py-2 rounded-xl bg-neutral-800 hover:bg-neutral-700 text-white text-sm font-semibold flex items-center gap-2 disabled:opacity-50">
            <Calculator className="w-4 h-4" /> Calcular semana
          </button>
          {hayParaCrear && (
            <button disabled={ocupado} onClick={() => generar(false)} className="px-4 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-black text-sm font-bold disabled:opacity-50">Crear pagos</button>
          )}
        </div>
      </div>
      {error && <p className="text-red-400 text-sm">{error}</p>}

      {resumen && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5 space-y-3">
          <p className="text-white font-bold text-sm">Semana del {fecha(resumen.periodo_inicio)} al {fecha(resumen.periodo_fin)} <span className="text-neutral-500 font-normal">{resumen.simulacion ? "· solo cálculo, nada se ha creado" : "· pagos creados"}</span></p>
          {resumen.organizaciones.length === 0 && <p className="text-neutral-500 text-sm">No hay socios de flotilla.</p>}
          {resumen.organizaciones.map(o => (
            <div key={o.organizacion_id} className="grid grid-cols-[1.4fr_repeat(3,1fr)_1.2fr] gap-3 text-xs items-center border-t border-neutral-800 pt-2">
              <span className="text-white font-semibold">{o.organizacion}</span>
              <span className="text-neutral-400">Tarjeta <b className="text-white">{mxn(Number(o.bruto))}</b></span>
              <span className="text-neutral-400">Efectivo que debe <b className="text-amber-300">−{mxn(Number(o.compensacion))}</b></span>
              <span className="text-neutral-400">A pagar <b className="text-green-300">{mxn(Number(o.neto))}</b></span>
              <span className="text-neutral-500">{RESULTADO[o.resultado] ?? o.resultado}{o.en_revision > 0 ? ` · ${o.en_revision} con reembolso o disputa, por revisar` : ""}</span>
            </div>
          ))}
        </div>
      )}

      {pagos && pagos.length === 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <Banknote className="w-8 h-8 text-orange-400 mx-auto mb-2" />
          <p className="text-neutral-400 text-sm font-semibold">Aún no hay pagos creados</p>
        </div>
      )}
      <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(360px, 1fr))" }}>
        {pagos?.map(p => {
          const st = ESTATUS[p.estatus] ?? ESTATUS.pendiente;
          const abierto = accion?.id === p.id;
          return (
            <div key={p.id} className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-white font-bold">{p.organizacion}</p>
                  <p className="text-neutral-500 text-xs mt-0.5">{fecha(p.periodo_inicio)} al {fecha(p.periodo_fin)} · {p.ordenes} {p.ordenes === 1 ? "viaje" : "viajes"}</p>
                </div>
                <span className={`text-[10px] font-bold px-2 py-1 rounded-full border ${st.cls}`}>{st.txt}</span>
              </div>
              <div>
                <p className="text-3xl font-bold text-white">{mxn(Number(p.monto_neto))}</p>
                <p className="text-neutral-500 text-[11px] mt-0.5">a transferir</p>
              </div>
              <div className="text-xs text-neutral-400 space-y-1 border-t border-neutral-800 pt-2">
                <div className="flex justify-between"><span>Viajes con tarjeta</span><span className="text-white">{mxn(Number(p.monto_bruto))}</span></div>
                <div className="flex justify-between"><span>Menos efectivo que debía</span><span className="text-amber-300">−{mxn(Number(p.compensacion_efectivo))}</span></div>
                {p.estatus === "retenido" && <p className="text-amber-300">El socio no tiene CLABE. El pago se libera solo en cuanto la guarde.</p>}
                {Number(p.monto_neto) > 0 && p.estatus !== "retenido" && <div className="flex justify-between"><span>CLABE</span><span className="text-neutral-300 font-mono">{p.clabe_destino}</span></div>}
                {p.referencia && <div className="flex justify-between"><span>{p.referencia === "compensado_con_efectivo" ? "Cubierto con su adeudo" : "Clave de rastreo"}</span><span className="text-neutral-300">{p.referencia === "compensado_con_efectivo" ? "sin transferencia" : p.referencia}</span></div>}
              </div>
              {p.estatus !== "dispersado" && p.estatus !== "retenido" && !abierto && (
                <div className="flex gap-2 pt-1">
                  <button onClick={() => { setError(""); setAccion({ id: p.id, tipo: "pagar", texto: "" }); }} className="flex-1 py-2 rounded-xl bg-green-600/90 hover:bg-green-500 text-white text-xs font-bold flex items-center justify-center gap-1"><Check className="w-3.5 h-3.5" /> Marcar como pagado</button>
                  {p.estatus === "pendiente" && <button onClick={() => { setError(""); setAccion({ id: p.id, tipo: "fallo", texto: "" }); }} className="px-3 py-2 rounded-xl bg-neutral-800 hover:bg-neutral-700 text-neutral-300 text-xs font-semibold">Falló</button>}
                </div>
              )}
              {abierto && accion && (
                <div className="space-y-2 pt-1">
                  <input autoFocus value={accion.texto} onChange={e => setAccion({ ...accion, texto: e.target.value })} maxLength={accion.tipo === "pagar" ? 80 : 200}
                    placeholder={accion.tipo === "pagar" ? "Clave de rastreo del SPEI" : "¿Qué pasó? (opcional)"}
                    className="w-full bg-neutral-950 border border-neutral-700 rounded-xl px-3 py-2 text-sm text-white placeholder:text-neutral-600 outline-none focus:border-orange-500" />
                  <div className="flex gap-2">
                    <button disabled={ocupado} onClick={confirmar} className="flex-1 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-black text-xs font-bold disabled:opacity-50">{accion.tipo === "pagar" ? "Confirmar pago" : "Marcar como fallido"}</button>
                    <button onClick={() => setAccion(null)} className="px-3 py-2 rounded-xl bg-neutral-800 text-neutral-400"><X className="w-3.5 h-3.5" /></button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
