/* ================= ÓRDENES — TOWZ CENTRAL v2.0.0 (ZERO-MOCK) =================
   Panel de estadísticas, filtros, búsqueda, exportación CSV y vistas.
   LeerOrdenes ahora es async (desde adapter). Sin mocks.
   ============================================================================= */

import { useEffect, useMemo, useRef, useState } from "react";
import { Search, Download, CalendarDays, BarChart3, List, Flame, ClipboardList } from "lucide-react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { TILE_ATRIBUCION, TILE_URL } from "../utils/mapConfig";
import { ESTATUS_ORDEN, guardarUi, leerOrdenes, leerUi, mxn, NOMBRE_ESTATUS, type EstatusOrden, type Orden as OrdenFila } from "./datos";
import DetalleOrden from "./DetalleOrden";
import OrdenTelefono from "./OrdenTelefono";
import { puntosCalorDesdeOrdenes, horasPicoDesdeOrdenes, resumenHorasPico, avenidasTopDesdeOrdenes } from "./heat";

function iconoCalor(peso: number) {
  const s = Math.round(46 + peso * 70);
  return L.divIcon({ className: "", html: `<div style="width:${s}px;height:${s}px;transform:translate(-50%,-50%);border-radius:999px;background:radial-gradient(circle,rgba(255,107,0,${0.34 * peso + 0.12}) 0%,rgba(255,107,0,${0.15 * peso}) 45%,transparent 70%)"></div>`, iconSize: [s, s], iconAnchor: [0, 0] });
}

function VistaMapaCalor() {
  const divMapa = useRef<HTMLDivElement>(null);
  const mapaRef = useRef<L.Map | null>(null);
  const [hist, setHist] = useState<{ hora: number; viajes: number }[]>([]);
  const [avenidas, setAvenidas] = useState<{ nombre: string; indice: number }[]>([]);
  const [sinDatos, setSinDatos] = useState(false);
  const maxHist = Math.max(1, ...hist.map(h => h.viajes));

  useEffect(() => {
    horasPicoDesdeOrdenes().then(setHist).catch(() => setHist([]));
    avenidasTopDesdeOrdenes().then(setAvenidas).catch(() => setAvenidas([]));
  }, []);

  useEffect(() => {
    if (!divMapa.current || mapaRef.current) return;
    const map = L.map(divMapa.current, { zoomControl: false }).setView([25.67, -100.31], 11);
    L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: 19 }).addTo(map);
    divMapa.current.classList.add("towz-mapa-duocromo");
    puntosCalorDesdeOrdenes().then(pts => {
      setSinDatos(pts.length === 0);
      pts.forEach(p => L.marker([p.lat, p.lng], { icon: iconoCalor(p.peso), interactive: false, keyboard: false }).addTo(map));
    }).catch(() => setSinDatos(true));
    L.control.zoom({ position: "bottomright" }).addTo(map);
    mapaRef.current = map;
    setTimeout(() => map.invalidateSize(), 120);
    return () => { map.remove(); mapaRef.current = null; };
  }, []);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
      <div className="relative">
        <div ref={divMapa} className="h-[520px] rounded-2xl border border-neutral-800 overflow-hidden z-0" />
        {sinDatos && (
          <div className="absolute inset-0 z-[500] flex items-center justify-center pointer-events-none">
            <div className="bg-neutral-950/85 border border-neutral-800 rounded-2xl px-6 py-5 text-center max-w-xs">
              <Flame className="w-6 h-6 text-orange-500 mx-auto mb-2" />
              <p className="text-white text-sm font-bold">Aún No Hay Viajes Registrados</p>
              <p className="text-neutral-400 text-[11px] mt-1">El mapa de calor se enciende automáticamente con los orígenes y destinos de las órdenes reales.</p>
            </div>
          </div>
        )}
      </div>
      <div className="space-y-4">
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4">
          <p className="text-white text-xs font-bold mb-3 flex items-center gap-1.5"><Flame className="w-3.5 h-3.5 text-orange-400" /> Avenidas Más Recorridas</p>
          {avenidas.length > 0 ? (
            <div className="space-y-2">
              {avenidas.map(a => (
                <div key={a.nombre}>
                  <div className="flex justify-between text-[11px] mb-0.5">
                    <span className="text-neutral-300">{a.nombre}</span>
                    <span className="text-orange-400 font-bold">{a.indice}</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-neutral-800 overflow-hidden">
                    <div className="h-full rounded-full bg-orange-600" style={{ width: `${a.indice}%` }} />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-neutral-600 text-[10px]">Aún no hay avenidas recorridas — se calculan de las direcciones de origen de las órdenes reales.</p>
          )}
        </div>
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4">
          <p className="text-white text-xs font-bold mb-1">Horas Pico Detectadas</p>
          <p className="text-[10px] text-neutral-500 mb-3">{resumenHorasPico(hist).length > 0 ? resumenHorasPico(hist).join(" · ") : "Sin viajes registrados todavía"}</p>
          <div className="flex items-end gap-[2px] h-20">
            {hist.map(h => (
              <div key={h.hora} className="flex-1 rounded-t bg-orange-600/80" style={{ height: `${(h.viajes / maxHist) * 100}%` }} title={`${String(h.hora).padStart(2, "0")}:00 — ${h.viajes} viajes`} />
            ))}
          </div>
          <div className="flex justify-between text-[9px] text-neutral-600 mt-1"><span>00:00</span><span>12:00</span><span>23:00</span></div>
        </div>
        <p className="text-[10px] text-neutral-600 px-1">Con estos datos enriquecemos la navegación propia de TOWZ específicamente en Monterrey.</p>
      </div>
    </div>
  );
}

const COLORES_EST: Record<EstatusOrden, string> = {
  buscando: "#eab308", asignada: "#f59e0b", en_origen: "#f97316", maniobra: "#fb923c", en_traslado: "#38bdf8", descenso: "#818cf8",
  completada: "#22c55e", liquidada: "#10b981", cancelada: "#ef4444",
};
const fmtK = (n: number) => n >= 1000 ? `$${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : `$${Math.round(n)}`;

function VistaGraficas({ ordenes, diasHist, setDiasHist }: { ordenes: Awaited<ReturnType<typeof leerOrdenes>>; diasHist: number; setDiasHist: (d: number) => void }) {
  const dias = useMemo(() => {
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    const ini = new Date(hoy.getTime() - (diasHist - 1) * 864e5);
    const mapa = new Map<string, { viajes: number; ingresos: number }>();
    ordenes.forEach(o => {
      const t = new Date(o.fecha + "T12:00:00").getTime();
      if (t < ini.getTime()) return;
      const rec = mapa.get(o.fecha) ?? { viajes: 0, ingresos: 0 };
      rec.viajes += 1;
      if (o.estatus === "completada" || o.estatus === "liquidada") rec.ingresos += o.total;
      mapa.set(o.fecha, rec);
    });
    const out: { f: string; viajes: number; ingresos: number }[] = [];
    for (let d = new Date(ini); d <= hoy; d = new Date(d.getTime() + 864e5)) {
      const f = ISO(d);
      out.push({ f, ...(mapa.get(f) ?? { viajes: 0, ingresos: 0 }) });
    }
    return out;
  }, [ordenes, diasHist]);

  const resumen = useMemo(() => {
    const viajes = dias.reduce((s, d) => s + d.viajes, 0);
    const ingresos = dias.reduce((s, d) => s + d.ingresos, 0);
    const mejor = dias.reduce((m, d) => d.ingresos > m.ingresos ? d : m, { f: "", viajes: 0, ingresos: 0 });
    return { viajes, ingresos, ticket: viajes ? ingresos / viajes : 0, mejor };
  }, [dias]);

  const porEstatus = useMemo(() => {
    const ini = ISO(new Date(Date.now() - (diasHist - 1) * 864e5));
    const c = Object.fromEntries(ESTATUS_ORDEN.map(e => [e, 0])) as Record<EstatusOrden, number>;
    ordenes.forEach(o => { if (o.fecha >= ini) c[o.estatus] += 1; });
    return c;
  }, [ordenes, diasHist]);

  const W = 860, H = 260, PAD = { l: 44, r: 14, t: 18, b: 34 };
  const maxV = Math.max(1, ...dias.map(d => d.viajes));
  const maxI = Math.max(1, ...dias.map(d => d.ingresos));
  const x = (i: number) => PAD.l + (i / Math.max(1, dias.length - 1)) * (W - PAD.l - PAD.r);
  const yV = (v: number) => PAD.t + (1 - v / maxV) * (H - PAD.t - PAD.b);
  const yI = (v: number) => PAD.t + (1 - v / maxI) * (H - PAD.t - PAD.b);
  const etiquetaCada = Math.ceil(dias.length / 9);
  const barW = Math.max(2, ((W - PAD.l - PAD.r) / dias.length) * 0.62);
  const lineaIng = dias.map((d, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${yI(d.ingresos).toFixed(1)}`).join(" ");
  const areaIng = `${lineaArea(dias, x, yI, H, PAD)} Z`;
  function lineaArea(dd: typeof dias, xx: (i: number) => number, yy: (v: number) => number, hh: number, pp: typeof PAD) {
    if (!dd.length) return "";
    return `${dd.map((d, i) => `${i === 0 ? "M" : "L"} ${xx(i).toFixed(1)} ${yy(d.ingresos).toFixed(1)}`).join(" ")} L ${xx(dd.length - 1).toFixed(1)} ${hh - pp.b} L ${xx(0).toFixed(1)} ${hh - pp.b}`;
  }

  const totalEst = Object.values(porEstatus).reduce((a, b) => a + b, 0);
  let acum = 0;
  const segmentos = (Object.keys(porEstatus) as EstatusOrden[]).map(k => {
    const v = porEstatus[k]; const frac = totalEst ? v / totalEst : 0;
    const seg = { k, v, ini: acum, frac }; acum += frac; return seg;
  }).filter(s => s.v > 0);
  const CIRC = 2 * Math.PI * 44;

  return (
    <div className="space-y-4">
      <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5 flex flex-wrap items-center gap-3">
        <p className="text-neutral-400 text-xs font-semibold">Historial:</p>
        {DIAS_HIST.map(d => (
          <button key={d} onClick={() => setDiasHist(d)}
            className={`h-8 px-3 rounded-lg text-xs font-bold border active:scale-95 transition ${diasHist === d ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-800 border-neutral-700 text-neutral-400"}`}>{d} días</button>
        ))}
        <div className="flex-1" />
        {[
          ["Viajes", String(resumen.viajes)],
          ["Cobrado", mxn(resumen.ingresos)],
          ["Ticket Promedio", mxn(resumen.ticket)],
          ["Mejor Día", resumen.mejor.f ? `${mxn(resumen.mejor.ingresos)} · ${resumen.mejor.f.slice(5).split("-").reverse().join("/")}` : "—"],
        ].map(([k, v]) => (
          <div key={k} className="bg-neutral-950/60 border border-neutral-800 rounded-xl px-4 py-2">
            <p className="text-neutral-500 text-[10px]">{k}</p>
            <p className="text-white text-sm font-bold">{v}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-5">
        <div className="xl:col-span-3 bg-neutral-900 border border-neutral-800 rounded-2xl p-5">
          <p className="text-white text-sm font-bold">Viajes Por Día</p>
          <p className="text-neutral-500 text-[11px] mb-3">Todos los estatus · ventana de {diasHist} días</p>
          <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
            <defs>
              <linearGradient id="gbar" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#FF6B00" /><stop offset="100%" stopColor="#FF6B00" stopOpacity="0.35" />
              </linearGradient>
            </defs>
            {[0.25, 0.5, 0.75, 1].map(g => Math.round(maxV * g)).filter((v, i, a) => v > 0 && a.indexOf(v) === i).map(v => (
              <g key={v}>
                <line x1={PAD.l} x2={W - PAD.r} y1={yV(v)} y2={yV(v)} stroke="#262626" strokeWidth="1" />
                <text x={PAD.l - 6} y={yV(v) + 3} textAnchor="end" fontSize="9" fill="#525252">{v}</text>
              </g>
            ))}
            {dias.map((d, i) => (
              <g key={d.f}>
                <rect x={x(i) - barW / 2} y={yV(d.viajes)} width={barW} height={Math.max(0, H - PAD.b - yV(d.viajes))} rx={Math.min(3, barW / 2)} fill="url(#gbar)">
                  <title>{`${d.f}: ${d.viajes} viajes`}</title>
                </rect>
                {i % etiquetaCada === 0 && <text x={x(i)} y={H - PAD.b + 14} textAnchor="middle" fontSize="9" fill="#525252">{d.f.slice(5)}</text>}
              </g>
            ))}
          </svg>
        </div>

        <div className="xl:col-span-2 bg-neutral-900 border border-neutral-800 rounded-2xl p-5">
          <p className="text-white text-sm font-bold">Reparto Por Estatus</p>
          <p className="text-neutral-500 text-[11px] mb-3">{totalEst} órdenes en la ventana</p>
          <div className="flex items-center gap-5">
            <svg viewBox="0 0 120 120" className="w-32 shrink-0">
              {segmentos.map(s => (
                <circle key={s.k} cx="60" cy="60" r="44" fill="none" stroke={COLORES_EST[s.k]} strokeWidth="15"
                  strokeDasharray={`${(s.frac * CIRC).toFixed(1)} ${CIRC.toFixed(1)}`} strokeDashoffset={(-s.ini * CIRC).toFixed(1)}
                  transform="rotate(-90 60 60)" strokeLinecap="butt">
                  <title>{`${NOMBRE_ESTATUS[s.k]}: ${s.v}`}</title>
                </circle>
              ))}
              <text x="60" y="57" textAnchor="middle" fontSize="17" fontWeight="800" fill="#fff">{totalEst}</text>
              <text x="60" y="72" textAnchor="middle" fontSize="8" fill="#737373">órdenes</text>
            </svg>
            <div className="space-y-1.5 flex-1">
              {segmentos.map(s => (
                <div key={s.k} className="flex items-center gap-2 text-[11px]">
                  <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ background: COLORES_EST[s.k] }} />
                  <span className="text-neutral-300 flex-1">{NOMBRE_ESTATUS[s.k]}</span>
                  <span className="text-neutral-500">{s.v} · {Math.round(s.frac * 100)}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5">
        <p className="text-white text-sm font-bold">Ingresos Cobrados Por Día</p>
        <p className="text-neutral-500 text-[11px] mb-3">Solo órdenes completadas y liquidadas · {mxn(resumen.ingresos)} en la ventana</p>
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
          <defs>
            <linearGradient id="garea" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#22c55e" stopOpacity="0.45" /><stop offset="100%" stopColor="#22c55e" stopOpacity="0.02" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75, 1].map(g => Math.round(maxI * g)).filter((v, i, a) => v > 0 && a.indexOf(v) === i).map(v => (
            <g key={v}>
              <line x1={PAD.l} x2={W - PAD.r} y1={yI(v)} y2={yI(v)} stroke="#262626" strokeWidth="1" />
              <text x={PAD.l - 6} y={yI(v) + 3} textAnchor="end" fontSize="9" fill="#525252">{fmtK(v)}</text>
            </g>
          ))}
          <path d={areaIng} fill="url(#garea)" />
          <path d={lineaIng} fill="none" stroke="#22c55e" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
          {dias.map((d, i) => (
            <g key={d.f}>
              {d.ingresos > 0 && <circle cx={x(i)} cy={yI(d.ingresos)} r={dias.length > 60 ? 2 : 3.5} fill="#22c55e" stroke="#0a0a0a" strokeWidth="1.5"><title>{`${d.f}: ${mxn(d.ingresos)}`}</title></circle>}
              {i % etiquetaCada === 0 && <text x={x(i)} y={H - PAD.b + 14} textAnchor="middle" fontSize="9" fill="#525252">{d.f.slice(5)}</text>}
            </g>
          ))}
        </svg>
      </div>
    </div>
  );
}

const EST_PILLS: ("todas" | EstatusOrden)[] = ["todas", ...ESTATUS_ORDEN];
const COLOR_EST: Record<EstatusOrden, string> = {
  buscando: "bg-yellow-500/20 text-yellow-300 border-yellow-500/40",
  asignada: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  en_origen: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  maniobra: "bg-orange-400/20 text-orange-200 border-orange-400/40",
  en_traslado: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  descenso: "bg-indigo-500/20 text-indigo-300 border-indigo-500/40",
  completada: "bg-green-500/20 text-green-300 border-green-500/40",
  liquidada: "bg-emerald-600/20 text-emerald-300 border-emerald-500/40",
  cancelada: "bg-red-500/20 text-red-300 border-red-500/40",
};
const DIAS_HIST = [7, 30, 90, 180] as const;
const ISO = (d: Date) => d.toISOString().slice(0, 10);

export default function Ordenes() {
  const [ordenes, setOrdenes] = useState<Awaited<ReturnType<typeof leerOrdenes>>>([]);
  const [cargando, setCargando] = useState(true);
  const [est, setEst] = useState<"todas" | EstatusOrden>("todas");
  const [q, setQ] = useState("");
  const [vista, setVistaState] = useState<"lista" | "calendario" | "graficas" | "calor">(() => (leerUi().ordenesVista as "lista" | "calendario" | "graficas" | "calor") || "lista");
  const setVista = (v: "lista" | "calendario" | "graficas" | "calor") => { setVistaState(v); guardarUi({ ordenesVista: v }); };
  const [desde, setDesde] = useState(ISO(new Date(Date.now() - 30 * 864e5)));
  const [hasta, setHasta] = useState(ISO(new Date()));
  const [diasHist, setDiasHistState] = useState<number>(() => leerUi().ordenesDias || 30);
  const setDiasHist = (d: number) => { setDiasHistState(d); guardarUi({ ordenesDias: d }); };

  const [detalle, setDetalle] = useState<OrdenFila | null>(null);
  const [nueva, setNueva] = useState(false);
  const recargar = () => leerOrdenes().then(o => { setOrdenes(o); setCargando(false); }).catch(() => setCargando(false));
  useEffect(() => {
    setCargando(true);
    void recargar();
    const t = setInterval(() => void recargar(), 5000); // con servidor, la lista se mantiene al día sola
    return () => clearInterval(t);
  }, []);

  const filtradas = useMemo(() => ordenes.filter(o => {
    if (est !== "todas" && o.estatus !== est) return false;
    if (o.fecha < desde || o.fecha > hasta) return false;
    const t = q.trim().toLowerCase();
    if (t && ![o.folio, o.vehiculo, o.origen, o.destino, o.cliente, o.chofer].join(" ").toLowerCase().includes(t)) return false;
    return true;
  }), [ordenes, est, q, desde, hasta]);

  const stats = useMemo(() => {
    const sem = ordenes.filter(o => o.fecha >= ISO(new Date(Date.now() - 7 * 864e5)));
    return {
      total: ordenes.length,
      semana: sem.length,
      km: ordenes.reduce((s, o) => s + (o.estatus === "completada" || o.estatus === "liquidada" ? o.km : 0), 0),
      cotizaciones: ordenes.filter(o => o.fecha >= ISO(new Date(Date.now() - 7 * 864e5)) && o.estatus === "buscando").length,
    };
  }, [ordenes]);

  const exportarCSV = () => {
    const filas = [["folio", "fecha", "estatus", "cliente", "chofer", "vehiculo", "origen", "destino", "km", "total"]];
    filtradas.forEach(o => filas.push([o.folio, o.fecha, NOMBRE_ESTATUS[o.estatus], o.cliente, o.chofer, o.vehiculo, o.origen, o.destino, String(o.km), String(o.total)]));
    const blob = new Blob([filas.map(f => f.map(c => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `ordenes_${desde}_${hasta}.csv`; a.click(); URL.revokeObjectURL(a.href);
  };

  const cal = useMemo(() => {
    const hoy = new Date();
    const y = hoy.getFullYear(), m = hoy.getMonth();
    const primero = new Date(y, m, 1).getDay();
    const nDias = new Date(y, m + 1, 0).getDate();
    const porDia = new Map<string, number>();
    ordenes.forEach(o => porDia.set(o.fecha, (porDia.get(o.fecha) ?? 0) + 1));
    return { primero, nDias, porDia, y, m };
  }, [ordenes]);

  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-5">
      {/* Estadísticas */}
      <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))" }}>
        {[
          ["Órdenes Totales", String(stats.total)],
          ["Esta Semana", String(stats.semana)],
          ["Km Facturables Acumulados", `${stats.km.toLocaleString("es-MX", { maximumFractionDigits: 0 })} km`],
          ["Cotizaciones (7 días)", String(stats.cotizaciones)],
        ].map(([k, v]) => (
          <div key={k} className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4">
            <p className="text-neutral-500 text-[11px]">{k}</p>
            <p className="text-white text-2xl font-bold mt-1">{v}</p>
          </div>
        ))}
      </div>

      {/* Barra de herramientas */}
      <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {EST_PILLS.map(e => (
            <button key={e} onClick={() => setEst(e)}
              className={`h-9 px-3.5 rounded-xl text-xs font-bold border active:scale-95 transition ${est === e ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-800 border-neutral-700 text-neutral-400 hover:border-neutral-500"}`}>
              {e === "todas" ? "Todas" : NOMBRE_ESTATUS[e]}
            </button>
          ))}
          <div className="flex-1" />
          {([["lista", List], ["calendario", CalendarDays], ["graficas", BarChart3], ["calor", Flame]] as const).map(([v, Ic]) => (
            <button key={v} onClick={() => setVista(v)} title={`Vista ${v}`}
              className={`w-9 h-9 rounded-xl border flex items-center justify-center active:scale-95 transition ${vista === v ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-800 border-neutral-700 text-neutral-400"}`}>
              <Ic className="w-4 h-4" />
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-52">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Buscar por folio, vehiculo, origen, destino o nombre…"
              className="w-full h-10 rounded-xl bg-neutral-800 border border-neutral-700 pl-9 pr-3 text-sm text-white focus:outline-none focus:border-orange-600" />
          </div>
          <input type="date" value={desde} onChange={e => setDesde(e.target.value)} className="h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white [color-scheme:dark]" />
          <span className="text-neutral-600 text-xs">a</span>
          <input type="date" value={hasta} onChange={e => setHasta(e.target.value)} className="h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white [color-scheme:dark]" />
          <button onClick={() => setNueva(true)} className="h-10 px-4 rounded-xl bg-orange-600 border border-orange-500 text-white text-xs font-bold flex items-center gap-1.5 active:scale-95 transition hover:bg-orange-500">
            + Orden por teléfono
          </button>
          <button onClick={exportarCSV} className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition hover:border-orange-600">
            <Download className="w-4 h-4" /> Exportar CSV ({filtradas.length})
          </button>
        </div>
      </div>

      {/* Estado vacío */}
      {cargando && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <p className="text-neutral-400 text-sm">Cargando órdenes…</p>
        </div>
      )}
      {!cargando && ordenes.length === 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <div className="w-14 h-14 rounded-2xl bg-orange-600/10 border border-orange-600/30 flex items-center justify-center mx-auto mb-3">
            <ClipboardList className="w-7 h-7 text-orange-400" />
          </div>
          <p className="text-neutral-400 text-sm font-semibold">Aún No Hay Órdenes</p>
          <p className="text-neutral-600 text-xs mt-1 max-w-md mx-auto">
            El panel de órdenes se llenará automáticamente cuando los clientes soliciten servicios o cuando crees órdenes desde el Mapa TOWZ.
          </p>
        </div>
      )}

      {!cargando && ordenes.length > 0 && (
        <>
          {vista === "lista" && (
            <div className="bg-neutral-900 border border-neutral-800 rounded-2xl overflow-hidden">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-neutral-500 text-[11px] border-b border-neutral-800">
                  {["Folio", "Fecha", "Estatus", "Cliente", "Chofer", "Vehículo", "Ruta", "Km", "Importe"].map(h => <th key={h} className="px-4 py-3 font-medium">{h}</th>)}
                </tr></thead>
                <tbody>
                  {filtradas.map(o => (
                    <tr key={o.id ?? o.folio} onClick={() => setDetalle(o)} className="border-b border-neutral-800/60 hover:bg-neutral-800/40 cursor-pointer">
                      <td className="px-4 py-2.5 text-orange-400 font-semibold text-xs">{o.folio}</td>
                      <td className="px-4 py-2.5 text-neutral-400 text-xs">{o.fecha}</td>
                      <td className="px-4 py-2.5"><span className={`text-[10px] px-2 py-1 rounded-full border font-semibold ${COLOR_EST[o.estatus]}`}>{NOMBRE_ESTATUS[o.estatus]}</span></td>
                      <td className="px-4 py-2.5 text-neutral-200 text-xs">{o.cliente}</td>
                      <td className="px-4 py-2.5 text-neutral-400 text-xs">{o.chofer}</td>
                      <td className="px-4 py-2.5 text-neutral-400 text-xs">{o.vehiculo}</td>
                      <td className="px-4 py-2.5 text-neutral-400 text-xs">{o.origen} → {o.destino}</td>
                      <td className="px-4 py-2.5 text-neutral-300 text-xs">{o.km.toFixed(1)}</td>
                      <td className="px-4 py-2.5 text-neutral-200 text-xs font-semibold">{mxn(o.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {filtradas.length === 0 && <p className="p-6 text-center text-neutral-500 text-sm">Sin órdenes con esos filtros.</p>}
            </div>
          )}

          {vista === "calendario" && (
            <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5">
              <p className="text-white font-bold mb-4 capitalize">{new Date(cal.y, cal.m).toLocaleDateString("es-MX", { month: "long", year: "numeric" })}</p>
              <div className="rounded-2xl border border-neutral-800 overflow-hidden">
                <div className="grid grid-cols-7 bg-neutral-800/60">
                  {["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"].map(d => (
                    <p key={d} className="text-neutral-400 text-[11px] font-bold py-2.5 text-center border-r border-neutral-800 last:border-r-0">{d}</p>
                  ))}
                </div>
                <div className="grid grid-cols-7">
                  {Array.from({ length: cal.primero }).map((_, i) => <div key={`v${i}`} className="min-h-[88px] bg-neutral-950/40 border-r border-b border-neutral-800" />)}
                  {Array.from({ length: cal.nDias }).map((_, i) => {
                    const f = `${cal.y}-${String(cal.m + 1).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
                    const n = cal.porDia.get(f) ?? 0;
                    const esHoy = f === ISO(new Date());
                    return (
                      <div key={f} className={`min-h-[88px] p-2 border-r border-b border-neutral-800 align-top ${n ? "bg-orange-600/10" : ""} ${esHoy ? "outline outline-1 outline-orange-500 -outline-offset-1" : ""}`}>
                        <p className={`text-[11px] font-semibold ${esHoy ? "text-orange-400" : "text-neutral-500"}`}>{i + 1}</p>
                        {n > 0 && <span className="inline-block mt-1.5 text-[10px] font-bold text-orange-300 bg-orange-600/25 rounded-full px-2 py-0.5">{n} ord.</span>}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {vista === "graficas" && <VistaGraficas ordenes={ordenes} diasHist={diasHist} setDiasHist={setDiasHist} />}

          {vista === "calor" && <VistaMapaCalor />}
        </>
      )}
      {detalle && <DetalleOrden orden={detalle} onCerrar={() => setDetalle(null)} />}
      {nueva && <OrdenTelefono onCerrar={() => setNueva(false)} onCreada={() => { setNueva(false); void recargar(); }} />}
    </div>
  );
}
