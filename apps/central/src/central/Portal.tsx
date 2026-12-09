/* ================= PORTAL DE CONSULTA — TOWZ CENTRAL =================
   Para cuentas de gobierno y de empresa: solo ven los servicios de su propia organización.
   Lista con filtros, expediente de cada servicio (fotos, firma, línea de tiempo) y descarga en CSV.
   Nunca se muestra el reparto del pago, teléfonos ni apellidos: el servidor no los envía. */
import { useCallback, useEffect, useState } from "react";
import { Download, FileSearch, X, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { ApiError, apiCentral, urlApi, type PortalExpedienteApi, type PortalListaApi } from "../services/api";
import { mxnExacto as mxn, NOMBRE_ESTATUS, type EstatusOrden } from "./datos";

const PAGINA = 50;
const GRUPOS: { id: string; txt: string; valor: string }[] = [
  { id: "todos", txt: "Todos", valor: "" },
  { id: "concluidos", txt: "Concluidos", valor: "completada,liquidada" },
  { id: "en_curso", txt: "En curso", valor: "buscando,asignada,en_origen,maniobra,en_traslado,descenso" },
  { id: "cancelados", txt: "Cancelados", valor: "cancelada" },
];
const METODO: Record<string, string> = { efectivo: "Efectivo", tarjeta: "Tarjeta", conekta_tarjeta: "Tarjeta", credito: "Crédito de organización", credito_ppd: "Crédito de organización", paypal: "PayPal" };
const hoy = () => new Date().toISOString().slice(0, 10);
const hace = (d: number) => new Date(Date.now() - d * 864e5).toISOString().slice(0, 10);
const cuando = (iso: string | null) => (iso ? new Date(iso).toLocaleString("es-MX", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
const estatus = (e: string) => NOMBRE_ESTATUS[e as EstatusOrden] ?? e;
const textoError = (e: unknown) =>
  e instanceof ApiError
    ? e.codigo === "sin_conexion" ? "Sin conexión con el servidor."
      : e.status === 403 ? "Tu cuenta no tiene acceso al portal."
      : e.status === 404 ? "Ese servicio no está en tu portal."
      : `No se pudo completar (${e.codigo}).`
    : "No se pudo completar.";

/* ---------- ventana que pide el folio oficial (solo cuentas de gobierno que lo exigen) ---------- */
function PedirFolio({ onListo, onCancelar }: { onListo: (folio: string) => void; onCancelar: () => void }) {
  const [v, setV] = useState("");
  return (
    <div className="fixed inset-0 z-[900] bg-black/70 flex items-center justify-center p-6" onClick={onCancelar}>
      <div className="w-full max-w-sm bg-neutral-900 border border-neutral-700 rounded-2xl p-6 space-y-4" onClick={e => e.stopPropagation()}>
        <div>
          <p className="text-white font-bold">Folio del oficio</p>
          <p className="text-neutral-400 text-xs mt-1">Tu dependencia exige el número de oficio para consultar un expediente o descargar la lista. Queda registrado junto con tu consulta.</p>
        </div>
        <input autoFocus value={v} onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && v.trim()) onListo(v.trim()); }}
          placeholder="Ej. OF-2026-0148" className="w-full h-12 rounded-xl bg-neutral-800 border border-neutral-700 px-4 text-sm text-white outline-none focus:border-orange-600" />
        <div className="flex gap-2">
          <button onClick={onCancelar} className="flex-1 h-11 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-300 text-sm font-semibold active:scale-95">Cancelar</button>
          <button disabled={!v.trim()} onClick={() => onListo(v.trim())} className="flex-1 h-11 rounded-xl bg-orange-600 text-white text-sm font-bold disabled:opacity-40 active:scale-95">Continuar</button>
        </div>
      </div>
    </div>
  );
}

/* ---------- expediente de un servicio ---------- */
function Expediente({ d, onCerrar }: { d: PortalExpedienteApi; onCerrar: () => void }) {
  const ev = d.evidencia;
  const fila = (k: string, v: string | number | null | undefined) => (
    <div className="flex items-baseline justify-between gap-4 py-1.5 border-b border-neutral-800/60 last:border-0">
      <span className="text-neutral-500 text-xs">{k}</span><span className="text-right text-sm text-neutral-200">{v === null || v === undefined || v === "" ? "—" : v}</span>
    </div>
  );
  const fotos = ev ? ([["Placa", ev.fotos.placa], ["Frente", ev.fotos.frente], ["Izquierdo", ev.fotos.izquierdo], ["Trasero", ev.fotos.trasero], ["Derecho", ev.fotos.derecho],
    ...ev.fotos.adicionales.map((u, i) => [`Adicional ${i + 1}`, u] as [string, string])] as [string, string][]).filter(([, u]) => u) : [];
  const razones = ev ? (Array.isArray(ev.razones_maniobra) ? ev.razones_maniobra.join(", ") : ev.razones_maniobra) : "";
  return (
    <div className="fixed inset-0 z-[800] flex justify-end bg-black/60" onClick={onCerrar}>
      <div className="w-full max-w-lg h-full bg-neutral-900 border-l border-neutral-800 overflow-y-auto p-6 space-y-5" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between">
          <div>
            <p className="text-orange-400 font-bold text-lg">{d.folio ?? "Sin folio"}</p>
            <p className="text-neutral-500 text-xs mt-0.5">{estatus(d.estatus)} · {cuando(d.ts_solicitud)}{d.folio_oficio ? ` · Oficio ${d.folio_oficio}` : ""}</p>
          </div>
          <button onClick={onCerrar} className="w-9 h-9 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center active:scale-95"><X className="w-4 h-4 text-neutral-300" /></button>
        </div>

        <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
          {fila("Origen", d.origen_direccion)}
          {fila("Destino", d.destino_direccion)}
          {fila("Distancia", d.distancia_km ? `${Number(d.distancia_km).toFixed(1)} km` : null)}
          {fila("Cliente", d.cliente.nombre_pila)}
          {fila("Conductor", d.operador?.nombre_pila)}
          {fila("Grúa", d.unidad ? `${d.unidad.numero_economico} · ${d.unidad.placas}` : null)}
          {fila("Tipo de servicio", d.categoria_servicio)}
          {fila("Total", d.total_final ? mxn(Number(d.total_final)) : null)}
          {fila("Método de pago", METODO[d.metodo_pago] ?? d.metodo_pago)}
          {d.cancelacion_cargo && Number(d.cancelacion_cargo) > 0 && fila("Cargo por cancelación", mxn(Number(d.cancelacion_cargo)))}
          {Array.isArray(d.ruta_recorrida) && d.ruta_recorrida.length > 0 && fila("Ruta registrada", `${d.ruta_recorrida.length} puntos`)}
        </div>

        <div>
          <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Línea de tiempo</p>
          <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
            {d.historial.length === 0 && <p className="text-neutral-500 text-xs py-2">Sin movimientos registrados.</p>}
            {d.historial.map((h, i) => <div key={i}>{fila(estatus(h.estatus), cuando(h.ts))}</div>)}
          </div>
        </div>

        <div>
          <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Evidencia del servicio</p>
          {!ev ? (
            <p className="text-neutral-500 text-xs bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-3">El conductor aún no guarda la evidencia de este servicio.</p>
          ) : (
            <div className="space-y-3">
              <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl px-4 py-2">
                {fila("Vehículo", [ev.marca, ev.modelo, ev.anio].filter(Boolean).join(" "))}
                {fila("Placas", ev.placas_vehiculo)}
                {fila("Color", ev.color)}
                {fila("Categoría", ev.categoria)}
                {ev.es_gubernamental && fila("Número económico oficial", ev.numero_economico_oficial)}
                {fila("Razones de la maniobra", razones)}
                {fila("Agente de tránsito", ev.agente_transito_presente ? [ev.agente_nombre, ev.agente_placa].filter(Boolean).join(" · ") || "Presente" : "No estuvo presente")}
                {fila("Reporte", ev.reporte_estatus)}
                {ev.reporte_notas && fila("Notas", ev.reporte_notas)}
              </div>
              {fotos.length > 0 && (
                <div className="grid grid-cols-3 gap-2">
                  {fotos.map(([t, u]) => (
                    <a key={t} href={urlApi(u)} target="_blank" rel="noreferrer" className="block">
                      <img src={urlApi(u)} alt={t} loading="lazy" className="w-full aspect-square object-cover rounded-xl bg-neutral-800 border border-neutral-800" />
                      <p className="text-neutral-500 text-[10px] mt-1 text-center">{t}</p>
                    </a>
                  ))}
                </div>
              )}
              {ev.firma_cliente_url && (
                <div>
                  <p className="text-neutral-500 text-[10px] mb-1">Firma del cliente</p>
                  <img src={urlApi(ev.firma_cliente_url)} alt="Firma del cliente" className="w-full max-h-40 object-contain rounded-xl bg-white p-2" />
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Portal() {
  const [grupo, setGrupo] = useState("todos");
  const [desde, setDesde] = useState(hace(30));
  const [hasta, setHasta] = useState(hoy());
  const [q, setQ] = useState("");
  const [pag, setPag] = useState(0);
  const [lista, setLista] = useState<PortalListaApi | null>(null);
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(false);
  const [folio, setFolio] = useState("");
  const [pidiendo, setPidiendo] = useState<null | { despues: (f: string) => void }>(null);
  const [exp, setExp] = useState<PortalExpedienteApi | null>(null);
  const [abriendo, setAbriendo] = useState("");
  const [bajando, setBajando] = useState(false);

  const filtros = useCallback((extra?: Record<string, string>) => {
    const p = new URLSearchParams();
    const g = GRUPOS.find(x => x.id === grupo)?.valor;
    if (g) p.set("estatus", g);
    if (desde) p.set("desde", desde);
    if (hasta) p.set("hasta", hasta);
    if (q.trim()) p.set("q", q.trim());
    for (const [k, v] of Object.entries(extra ?? {})) p.set(k, v);
    return p;
  }, [grupo, desde, hasta, q]);

  useEffect(() => {
    let vivo = true;
    const t = setTimeout(() => {
      setCargando(true);
      apiCentral.portalOrdenes(filtros({ limite: String(PAGINA), desplazamiento: String(pag * PAGINA) }))
        .then(l => { if (vivo) { setLista(l); setError(""); } })
        .catch(e => { if (vivo) setError(textoError(e)); })
        .finally(() => { if (vivo) setCargando(false); });
    }, q ? 350 : 0); // al escribir se espera un instante para no consultar en cada letra
    return () => { vivo = false; clearTimeout(t); };
  }, [filtros, pag, q]);

  const cambiar = (f: () => void) => { f(); setPag(0); };

  const abrir = async (id: string, folioDado = folio) => {
    setAbriendo(id); setError("");
    try { setExp(await apiCentral.portalExpediente(id, folioDado)); if (folioDado) setFolio(folioDado); }
    catch (e) {
      if (e instanceof ApiError && e.codigo === "folio_oficio_requerido") setPidiendo({ despues: f => { setPidiendo(null); void abrir(id, f); } });
      else setError(textoError(e));
    } finally { setAbriendo(""); }
  };

  const descargar = async (folioDado = folio) => {
    setBajando(true); setError("");
    try {
      const blob = await apiCentral.portalCsv(filtros(folioDado ? { folio_oficio: folioDado } : undefined));
      if (folioDado) setFolio(folioDado);
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `servicios_${desde}_${hasta}.csv`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) {
      if (e instanceof ApiError && e.codigo === "folio_oficio_requerido") setPidiendo({ despues: f => { setPidiendo(null); void descargar(f); } });
      else setError(textoError(e));
    } finally { setBajando(false); }
  };

  const total = lista?.total ?? 0;
  const desdeN = total === 0 ? 0 : pag * PAGINA + 1;
  const hastaN = Math.min(total, (pag + 1) * PAGINA);

  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-white text-xl font-bold">Servicios de tu organización</p>
          <p className="text-neutral-500 text-xs mt-1">Consulta los servicios, su expediente con fotos y firma, y descarga la lista en Excel.</p>
        </div>
        <button disabled={bajando || total === 0} onClick={() => void descargar()}
          className="h-11 px-5 rounded-xl bg-orange-600 text-white text-sm font-bold flex items-center gap-2 disabled:opacity-40 active:scale-95">
          {bajando ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />} Descargar CSV
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {GRUPOS.map(g => (
          <button key={g.id} onClick={() => cambiar(() => setGrupo(g.id))}
            className={`h-10 px-4 rounded-xl border text-xs font-bold active:scale-95 transition ${grupo === g.id ? "bg-orange-600 border-orange-600 text-white" : "bg-neutral-900 border-neutral-800 text-neutral-400"}`}>{g.txt}</button>
        ))}
        <input type="date" value={desde} onChange={e => cambiar(() => setDesde(e.target.value))} className="h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white [color-scheme:dark]" />
        <span className="text-neutral-600 text-xs">a</span>
        <input type="date" value={hasta} onChange={e => cambiar(() => setHasta(e.target.value))} className="h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white [color-scheme:dark]" />
        <input value={q} onChange={e => cambiar(() => setQ(e.target.value))} placeholder="Folio, oficio o placas"
          className="h-10 w-56 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white outline-none focus:border-orange-600" />
      </div>

      {lista && (
        <div className="grid grid-cols-2 gap-3 max-w-xl">
          <div className="bg-neutral-900 border border-neutral-800 rounded-2xl px-5 py-3">
            <p className="text-neutral-500 text-[11px]">Servicios concluidos</p>
            <p className="text-white text-2xl font-bold">{lista.resumen.servicios_concluidos}</p>
          </div>
          <div className="bg-neutral-900 border border-neutral-800 rounded-2xl px-5 py-3">
            <p className="text-neutral-500 text-[11px]">Importe de concluidos</p>
            <p className="text-white text-2xl font-bold">{mxn(Number(lista.resumen.importe_concluido))}</p>
          </div>
        </div>
      )}

      {error && <p className="text-red-400 text-sm bg-red-500/10 border border-red-500/30 rounded-xl px-4 py-2.5">{error}</p>}

      {lista && lista.resultados.length === 0 && !cargando && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <FileSearch className="w-8 h-8 text-orange-400 mx-auto mb-2" />
          <p className="text-neutral-300 text-sm font-semibold">No hay servicios con estos filtros</p>
          <p className="text-neutral-500 text-xs mt-1">Amplía las fechas o cambia el estado.</p>
        </div>
      )}

      {lista && lista.resultados.length > 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl overflow-x-auto">
          <table className="w-full text-sm min-w-[860px]">
            <thead>
              <tr className="text-left text-neutral-500 text-[11px] uppercase tracking-wider border-b border-neutral-800">
                <th className="px-4 py-3">Folio</th><th className="px-4 py-3">Fecha</th><th className="px-4 py-3">Estado</th>
                <th className="px-4 py-3">Origen → Destino</th><th className="px-4 py-3">Placas</th><th className="px-4 py-3 text-right">Total</th><th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody>
              {lista.resultados.map(o => (
                <tr key={o.id} className="border-b border-neutral-800/60 last:border-0 hover:bg-neutral-800/40 cursor-pointer" onClick={() => void abrir(o.id)}>
                  <td className="px-4 py-3 text-orange-400 font-semibold whitespace-nowrap">{o.folio ?? "Sin folio"}{o.folio_oficio && <span className="block text-neutral-500 text-[10px] font-normal">Oficio {o.folio_oficio}</span>}</td>
                  <td className="px-4 py-3 text-neutral-300 whitespace-nowrap">{cuando(o.ts_solicitud)}</td>
                  <td className="px-4 py-3 text-neutral-200">{estatus(o.estatus)}</td>
                  <td className="px-4 py-3 text-neutral-400 text-xs max-w-[320px]"><span className="line-clamp-2">{o.origen_direccion} → {o.destino_direccion}</span></td>
                  <td className="px-4 py-3 text-neutral-300 text-xs whitespace-nowrap">{o.placas_vehiculo || "—"}</td>
                  <td className="px-4 py-3 text-right text-white font-semibold whitespace-nowrap">{o.total_final ? mxn(Number(o.total_final)) : "—"}</td>
                  <td className="px-4 py-3 text-right text-neutral-500 text-xs">{abriendo === o.id ? <Loader2 className="w-4 h-4 animate-spin inline" /> : "Ver"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {lista && total > PAGINA && (
        <div className="flex items-center justify-between text-xs text-neutral-400">
          <span>{desdeN}–{hastaN} de {total}</span>
          <div className="flex gap-2">
            <button disabled={pag === 0} onClick={() => setPag(p => p - 1)} className="w-10 h-10 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center disabled:opacity-30 active:scale-95"><ChevronLeft className="w-4 h-4" /></button>
            <button disabled={hastaN >= total} onClick={() => setPag(p => p + 1)} className="w-10 h-10 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center disabled:opacity-30 active:scale-95"><ChevronRight className="w-4 h-4" /></button>
          </div>
        </div>
      )}

      {exp && <Expediente d={exp} onCerrar={() => setExp(null)} />}
      {pidiendo && <PedirFolio onListo={pidiendo.despues} onCancelar={() => setPidiendo(null)} />}
    </div>
  );
}
