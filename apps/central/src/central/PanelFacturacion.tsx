/* ================= FACTURAS GLOBALES Y DOMINIOS DEL PORTAL — TOWZ CENTRAL (Panel) =================
   Factura global: una por mes y forma de pago para los tickets de público en general sin factura propia.
   "Simular" solo muestra lo que se haría; "Generar" las timbra. Dominios: los correos autorizados de cada organización
   (empresas) para que su visor del portal vea sus órdenes. Los importes y reglas los pone el servidor. */
import { useCallback, useEffect, useState } from "react";
import { Loader2, FileText, Globe } from "lucide-react";
import { ApiError, apiCentral, type FacturaGlobalApi, type OrganizacionPortalApi, type ResultadoGlobalApi } from "../services/api";
import { mxnExacto as mxn } from "./datos";
import { Caja } from "./PanelUi";

const ERRORES: Record<string, string> = {
  sin_conexion: "Sin conexión con el servidor.",
  mes_invalido: "Elige un mes válido.",
  mes_no_cerrado: "Ese mes todavía no termina: la factura global se hace al cerrar el mes.",
  emisor_cp_no_configurado: "Falta configurar el código postal fiscal del emisor en el servidor (CFDI_EMISOR_CP).",
  facturacion_no_configurada: "La facturación aún no está configurada en el servidor.",
  pac_error: "El proveedor de facturas rechazó la solicitud.",
};
const msg = (e: unknown) => {
  if (!(e instanceof ApiError)) return "No se pudo completar.";
  if (e.status === 403) return "Solo un administrador puede hacer esto.";
  if (e.status === 400 && e.detalle && typeof e.detalle === "object") {
    const d = e.detalle as Record<string, unknown>;
    const campo = Object.keys(d).find(k => k !== "codigo");
    const t = campo ? d[campo] : null;
    if (campo) return Array.isArray(t) ? String(t[0]) : String(t);
  }
  return ERRORES[e.codigo] ?? `No se pudo completar (${e.codigo}).`;
};
const FORMA: Record<string, string> = { "01": "Efectivo", "04": "Tarjeta de crédito", "03": "Transferencia", "28": "Tarjeta de débito" };
const RESULTADO: Record<string, string> = { simulado: "Se timbraría", timbrada: "Timbrada", ya_existia: "Ya existía", sin_ordenes: "Sin tickets", error: "Con error", pendiente: "En proceso" };
const mesAnterior = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const campo = "h-10 px-3 rounded-xl bg-neutral-950 border border-neutral-700 text-white text-sm outline-none focus:border-orange-500";

export function TabFacturasGlobalesApi() {
  const [mes, setMes] = useState(mesAnterior());
  const [lista, setLista] = useState<FacturaGlobalApi[] | null>(null);
  const [resumen, setResumen] = useState<ResultadoGlobalApi | null>(null);
  const [ocupado, setOcupado] = useState("");
  const [error, setError] = useState("");

  const cargar = useCallback(() => apiCentral.facturasGlobales(mes).then(setLista).catch(e => { setLista([]); setError(msg(e)); }), [mes]);
  useEffect(() => { setResumen(null); setError(""); void cargar(); }, [cargar]);

  const correr = async (simular: boolean) => {
    setOcupado(simular ? "simular" : "generar"); setError("");
    try { setResumen(await apiCentral.generarFacturaGlobal(mes, simular)); if (!simular) await cargar(); }
    catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };
  const valido = /^\d{4}-(0[1-9]|1[0-2])$/.test(mes);

  return (
    <Caja titulo="Facturas Globales" desc="Una factura por mes y forma de pago para los tickets de público en general que no pidieron factura. Se hace al cerrar el mes. Simula primero.">
      <div className="flex flex-wrap items-center gap-2">
        <input type="month" value={mes} onChange={e => setMes(e.target.value)} className={campo} />
        <button disabled={!valido || !!ocupado} onClick={() => void correr(true)}
          className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-100 text-xs font-bold flex items-center gap-2 active:scale-95 disabled:opacity-40">
          {ocupado === "simular" ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileText className="w-4 h-4" />} Simular
        </button>
        {resumen?.simulacion && resumen.grupos.some(g => g.resultado === "simulado") && (
          <button disabled={!!ocupado} onClick={() => void correr(false)}
            className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-2 active:scale-95 disabled:opacity-40">
            {ocupado === "generar" ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileText className="w-4 h-4" />} Generar y timbrar
          </button>
        )}
      </div>
      {resumen && (
        <div className="mt-3 space-y-2">
          <p className="text-neutral-400 text-xs">{resumen.simulacion ? "Simulación: no se timbró nada." : "Resultado de generar:"}</p>
          {resumen.grupos.length === 0 && <p className="text-neutral-500 text-xs">No hay tickets sin factura en ese mes.</p>}
          {resumen.grupos.map(g => (
            <div key={g.forma_pago} className="flex items-baseline justify-between gap-3 bg-neutral-950/60 border border-neutral-800 rounded-xl px-3 py-2 text-xs">
              <span className="text-neutral-200">{FORMA[g.forma_pago] ?? `Forma ${g.forma_pago}`} · {g.ordenes} {g.ordenes === 1 ? "ticket" : "tickets"}</span>
              <span className="text-right text-neutral-100 font-bold">{mxn(Number(g.total))} · <span className="text-neutral-400 font-normal">{RESULTADO[g.resultado] ?? g.resultado}</span>{g.error ? ` (${g.error})` : ""}</span>
            </div>
          ))}
          {resumen.en_revision_por_reembolso > 0 && <p className="text-amber-200 text-[11px]">{resumen.en_revision_por_reembolso} con reembolso quedan fuera para revisarlos.</p>}
          {!!resumen.fuera_de_plazo && <p className="text-amber-200 text-[11px]">Hay tickets fuera de plazo para facturar.</p>}
        </div>
      )}
      <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mt-4 mb-2">Ya emitidas en {mes}</p>
      {!lista && <p className="text-neutral-500 text-xs flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Cargando…</p>}
      {lista && lista.length === 0 && <p className="text-neutral-500 text-xs">Aún no hay facturas globales de este mes.</p>}
      {lista?.map(f => (
        <div key={f.id} className="flex items-baseline justify-between gap-3 text-xs border-t border-neutral-800/60 py-2">
          <span className="text-neutral-300">{FORMA[f.forma_pago_sat] ?? f.forma_pago_sat} · {f.ordenes} tickets{f.es_prueba ? " · FACTURA DE PRUEBA" : ""}</span>
          <span className="text-neutral-100 font-bold">{RESULTADO[f.estatus] ?? f.estatus}</span>
        </div>
      ))}
      {error && <p className="text-red-300 text-xs mt-2">{error}</p>}
    </Caja>
  );
}

export function TabPortalApi() {
  const [orgs, setOrgs] = useState<OrganizacionPortalApi[] | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [ocupado, setOcupado] = useState("");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");

  useEffect(() => { apiCentral.organizacionesPortal().then(setOrgs).catch(e => { setOrgs([]); setError(msg(e)); }); }, []);
  const texto = (o: OrganizacionPortalApi) => edit[o.id] ?? o.dominios_correo.join(", ");
  const guardar = async (o: OrganizacionPortalApi) => {
    setOcupado(o.id); setError(""); setOk("");
    try {
      const lista = texto(o).split(/[,\s]+/).map(x => x.trim()).filter(Boolean);
      const nuevo = await apiCentral.dominiosOrganizacion(o.id, lista);
      setOrgs(prev => prev?.map(x => x.id === o.id ? nuevo : x) ?? null);
      setEdit(prev => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== o.id))); setOk(`Guardado: ${o.nombre}.`);
    } catch (e) { setError(msg(e)); } finally { setOcupado(""); }
  };

  return (
    <Caja titulo="Portal: Correos Autorizados" desc="Una empresa ve sus órdenes en el portal solo si el correo de quien las pidió termina en uno de estos dominios. Sin dominios, su visor no ve nada.">
      {!orgs && <p className="text-neutral-500 text-xs flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Cargando…</p>}
      {orgs && orgs.length === 0 && <p className="text-neutral-500 text-xs">No hay organizaciones con portal.</p>}
      {orgs?.map(o => (
        <div key={o.id} className="border-t border-neutral-800/60 py-3 space-y-2">
          <p className="text-white text-sm font-bold flex items-center gap-2"><Globe className="w-4 h-4 text-neutral-500" /> {o.nombre}
            <span className="text-neutral-500 text-[11px] font-normal">{o.tipo.replace(/_/g, " ")}</span></p>
          <div className="flex gap-2">
            <input value={texto(o)} onChange={e => setEdit({ ...edit, [o.id]: e.target.value })} placeholder="empresa.com, otra.com.mx" className={`${campo} flex-1 min-w-0`} />
            <button disabled={!!ocupado || edit[o.id] === undefined} onClick={() => void guardar(o)}
              className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold active:scale-95 disabled:opacity-40">{ocupado === o.id ? "…" : "Guardar"}</button>
          </div>
          {o.dominios_correo.length === 0 && texto(o).trim() === "" && <p className="text-amber-200 text-[11px]">Sin dominios: su visor del portal no ve ninguna orden.</p>}
        </div>
      ))}
      {ok && <p className="text-green-300 text-xs mt-2">{ok}</p>}
      {error && <p className="text-red-300 text-xs mt-2">{error}</p>}
    </Caja>
  );
}
