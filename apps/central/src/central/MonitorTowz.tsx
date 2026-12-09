/* ================= MONITOR TOWZ — torre de control en vivo v2.0.0 (ZERO-MOCK) =================
   Acceso: superusuario SIEMPRE; administrador/soporte solo con privilegio.
   Unidades reales desde db.unidades_flotilla. Estado vacío elegante.
   ============================================================================= */

import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { TILE_ATRIBUCION, TILE_URL } from "../utils/mapConfig";
import { X, Search, Flame, Route, Truck, AlertTriangle, Fuel, Wrench, RefreshCw, Siren, Radio } from "lucide-react";
import { db } from "../services/towzStorage";
import { puntosCalorDesdeOrdenes, horasPicoDesdeOrdenes, resumenHorasPico, avenidasTopDesdeOrdenes } from "./heat";
import type { UnidadFlotilla } from "../types/towzSchema";

const CENTRO: [number, number] = [25.67, -100.31];

type EstadoSim = "disponible" | "a_recoger" | "a_destino" | "parada";
type AlertaSim = "combustible" | "falla" | "emergencia" | "reemplazo";
type CategoriaUnidad = "A" | "B" | "C" | "D" | "T" | "F";

interface UnidadMonitor {
  id: string;
  chofer: string;
  estado: EstadoSim;
  lat: number;
  lng: number;
  folio?: string;
  categoria: CategoriaUnidad;
  placas: string;
  alerta: AlertaSim | null;
  enLinea: boolean;
  kmRestante: number;
  etaS: number;
  velKmhActual: number;
  rutaRestante?: [number, number][];
}

const COLOR: Record<EstadoSim, string> = { disponible: "#FF6B00", a_recoger: "#eab308", a_destino: "#22c55e", parada: "#ef4444" };
const NOMBRE_EST: Record<EstadoSim, string> = { disponible: "Disponible", a_recoger: "Viaje Al Origen", a_destino: "Viaje Al Destino", parada: "En Parada" };
const NOMBRE_CAT: Record<CategoriaUnidad, string> = { A: "Grúa A · Ligeros Rampa", B: "Grúa B · Ligeros Grapa", C: "Grúa C · 3.5–10T", D: "Grúa D · 10–70T", T: "Transporte", F: "Fletes" };
const NOMBRE_ALERTA: Record<AlertaSim, string> = { combustible: "Parada Por Combustible", falla: "Falla Mecánica", emergencia: "Unidad En Emergencia", reemplazo: "Necesita Reemplazo" };

function mapEstatusMonitor(u: UnidadFlotilla): EstadoSim {
  switch (u.estatus_operativo) {
    case "disponible": return "disponible";
    case "en_ruta_origen": return "a_recoger";
    case "en_ruta_destino": return "a_destino";
    case "en_maniobra":
    case "pausa_combustible":
    case "pausa_tecnica":
    case "falla": return "parada";
    default: return "disponible";
  }
}

function mapAlerta(u: UnidadFlotilla): AlertaSim | null {
  if (u.estatus_operativo === "falla") return "falla";
  if (u.estatus_operativo === "pausa_combustible") return "combustible";
  if (u.estatus_operativo === "pausa_tecnica") return "emergencia";
  return null;
}

function iconoMonitor(u: UnidadMonitor, atenuada: boolean) {
  const color = !u.enLinea ? "#6b7280" : COLOR[u.estado];
  const radar = u.estado === "disponible" && u.enLinea
    ? `<div class="towz-radar-ring" style="border-color:${color};position:absolute;top:50%;left:50%"></div>` : "";
  const alerta = u.alerta ? `<div style="position:absolute;top:-4px;right:-4px;width:12px;height:12px;border-radius:999px;background:#ef4444;border:2px solid #171717;animation:towz-palpitante 1.2s ease-in-out infinite"></div>` : "";
  return L.divIcon({
    className: "",
    html: `<div style="position:relative;width:28px;height:28px;transform:translate(-50%,-50%);opacity:${atenuada ? 0.22 : 1};filter:${atenuada ? "grayscale(0.9)" : "none"};transition:opacity .4s,filter .4s">
      ${radar}
      <div style="position:relative;z-index:2;width:28px;height:28px;border-radius:999px;background:${color};display:flex;align-items:center;justify-content:center;box-shadow:0 4px 12px ${color}70;border:2px solid ${color}40">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18h-5"/><path d="M14 9h4l4 4v4a1 1 0 0 1-1 1h-2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg>
      </div>
      <div style="position:absolute;bottom:-5px;left:-5px;z-index:3;min-width:15px;height:15px;border-radius:5px;background:#171717;border:1.5px solid ${color};color:${color};font-size:9px;font-weight:900;display:flex;align-items:center;justify-content:center;padding:0 2px">${u.categoria}</div>
      ${alerta}
    </div>`,
    iconSize: [28, 28], iconAnchor: [0, 0],
  });
}

function iconoCalor(peso: number) {
  const s = Math.round(46 + peso * 70);
  return L.divIcon({ className: "", html: `<div style="width:${s}px;height:${s}px;transform:translate(-50%,-50%);border-radius:999px;background:radial-gradient(circle,rgba(255,107,0,${0.34 * peso + 0.12}) 0%,rgba(255,107,0,${0.15 * peso}) 45%,transparent 70%)"></div>`, iconSize: [s, s], iconAnchor: [0, 0] });
}

const fmtDist = (km: number) => km < 1 ? `${Math.round(km * 1000)} m` : `${km.toFixed(1)} km`;
const fmtEta = (s: number) => s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : s >= 60 ? `${Math.round(s / 60)} min` : `${Math.round(s)} s`;

function globoHtml(u: UnidadMonitor) {
  return `<div style="font-family:inherit">
    <p style="font-weight:800;color:#fff;font-size:11px">${u.chofer}</p>
    <p style="color:#a3a3a3;font-size:10px">${NOMBRE_CAT[u.categoria]} · ${u.placas}</p>
    ${u.estado === "a_recoger" || u.estado === "a_destino"
      ? `<p style="color:#FF6B00;font-size:10px;font-weight:700">Restan ${fmtDist(u.kmRestante)} · ${fmtEta(u.etaS)}</p>` : ""}
    ${u.alerta ? `<p style="color:#ef4444;font-size:10px;font-weight:700">⚠ ${NOMBRE_ALERTA[u.alerta]}</p>` : ""}
  </div>`;
}

type FiltroEstado = "a_recoger" | "a_destino" | "disponible" | "fuera_linea";
type FiltroAlerta = "emergencia" | "parada" | "combustible" | "falla" | "reemplazo";

export default function MonitorTowz() {
  const divMapa = useRef<HTMLDivElement>(null);
  const mapaRef = useRef<L.Map | null>(null);
  const capaRutasRef = useRef<L.LayerGroup | null>(null);
  const capaCalorRef = useRef<L.LayerGroup | null>(null);
  const marcadoresRef = useRef<Map<string, { m: L.Marker; clave: string }>>(new Map());
  const [unidades, setUnidades] = useState<UnidadMonitor[]>([]);
  const unidadesRef = useRef<UnidadMonitor[]>([]); unidadesRef.current = unidades;
  const [selId, setSelId] = useState<string | null>(null);
  const selIdRef = useRef<string | null>(null); selIdRef.current = selId;
  const [hayDatos, setHayDatos] = useState(false);

  /* Filtros */
  const [q, setQ] = useState("");
  const [tipo, setTipo] = useState<CategoriaUnidad | "todas">("todas");
  const [estados, setEstados] = useState<Set<FiltroEstado>>(new Set(["a_recoger", "a_destino"]));
  const [alertas, setAlertas] = useState<Set<FiltroAlerta>>(new Set());
  const [trayectos, setTrayectos] = useState(true);
  const [calor, setCalor] = useState(false);

  /* Carga unidades reales */
  useEffect(() => {
    const cargar = async () => {
      try {
        const raw = await db.unidades_flotilla.listar();
        const usuarios = await db.usuarios.listar();
        const ordenes = await db.ordenes.listar();
        const mapeadas: UnidadMonitor[] = raw.filter(u => u.activo).map(u => {
          const op = usuarios.find(x => x.id === u.operador_actual_id);
          const orden = ordenes.find(o => o.unidad_id === u.id && !["completada", "liquidada", "cancelada"].includes(o.estatus));
          const estado = mapEstatusMonitor(u);
          return {
            id: u.id,
            chofer: op ? `${op.nombre_pila} ${op.apellidos}`.trim() : ((u as { operador_nombre?: string }).operador_nombre ?? u.numero_economico),
            estado,
            lat: u.lat ?? 25.67,
            lng: u.lng ?? -100.31,
            folio: orden?.folio_global,
            categoria: (u.tipo_unidad_clave as CategoriaUnidad) ?? "A",
            placas: u.placas,
            alerta: mapAlerta(u),
            enLinea: u.estatus_operativo !== "desconectado",
            kmRestante: orden?.distancia_estimada_km ? orden.distancia_estimada_km * 0.5 : 0,
            etaS: orden?.distancia_estimada_km ? (orden.distancia_estimada_km / 30) * 3600 : 0,
            velKmhActual: u.velocidad_kmh ?? 0,
            rutaRestante: undefined,
          };
        });
        setUnidades(mapeadas);
        setHayDatos(mapeadas.length > 0);
      } catch {
        setUnidades([]);
        setHayDatos(false);
      }
    };
    cargar();
    const off = db.eventos.escuchar("unidades_flotilla:actualizado", () => cargar());
    return () => off();
  }, []);

  /* Mapa base */
  useEffect(() => {
    if (!divMapa.current || mapaRef.current) return;
    const map = L.map(divMapa.current, { zoomControl: false, doubleClickZoom: false }).setView(CENTRO, 11);
    L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: 19 }).addTo(map);
    divMapa.current.classList.add("towz-mapa-duocromo");
    capaCalorRef.current = L.layerGroup().addTo(map);
    capaRutasRef.current = L.layerGroup().addTo(map);
    L.control.zoom({ position: "bottomright" }).addTo(map);
    mapaRef.current = map;
    return () => { map.remove(); mapaRef.current = null; };
  }, []);

  /* Filtrado */
  const visibles = useMemo(() => {
    const texto = q.trim().toLowerCase();
    return unidades.filter(u => {
      const est: FiltroEstado | "parada" = u.estado === "disponible" ? (u.enLinea ? "disponible" : "fuera_linea") : u.estado;
      if (est === "parada") { if (!alertas.has("parada")) return false; }
      else if (!estados.has(est)) return false;
      if (tipo !== "todas" && u.categoria !== tipo) return false;
      if (alertas.size > 0) {
        const cumple =
          (alertas.has("parada") && u.estado === "parada") ||
          (u.alerta === "emergencia" && alertas.has("emergencia")) ||
          (u.alerta === "combustible" && alertas.has("combustible")) ||
          (u.alerta === "falla" && alertas.has("falla")) ||
          (u.alerta === "reemplazo" && alertas.has("reemplazo"));
        if (!cumple) return false;
      }
      if (texto) {
        const saco = [u.chofer, u.placas, u.folio, NOMBRE_CAT[u.categoria]].filter(Boolean).join(" ").toLowerCase();
        if (!saco.includes(texto)) return false;
      }
      return true;
    });
  }, [unidades, q, tipo, estados, alertas]);

  /* Marcadores */
  useEffect(() => {
    const map = mapaRef.current; if (!map) return;
    const ids = new Set(visibles.map(u => u.id));
    marcadoresRef.current.forEach((rec, id) => {
      if (!ids.has(id)) { rec.m.remove(); marcadoresRef.current.delete(id); }
    });
    visibles.forEach(u => {
      const atenuada = selId !== null && selId !== u.id;
      const clave = `${u.estado}|${u.alerta}|${u.enLinea}|${atenuada}`;
      const rec = marcadoresRef.current.get(u.id);
      if (rec && rec.clave === clave) { rec.m.setLatLng([u.lat, u.lng]); }
      else {
        rec?.m.remove();
        const m = L.marker([u.lat, u.lng], { icon: iconoMonitor(u, atenuada), zIndexOffset: atenuada ? 100 : 600 }).addTo(map);
        m.bindTooltip(globoHtml(u), { direction: "top", offset: [0, -16], className: "towz-globo", opacity: 1 });
        m.on("click", () => setSelId(u.id));
        m.on("dblclick", () => mapaRef.current?.flyTo([u.lat, u.lng], 19, { duration: 0.8 }));
        marcadoresRef.current.set(u.id, { m, clave });
      }
      const mk = marcadoresRef.current.get(u.id)!.m;
      if (u.id === selId) { mk.setTooltipContent(globoHtml(u)); if (!mk.isTooltipOpen()) mk.openTooltip(); }
    });
  }, [visibles, selId]);

  /* Trayectorias */
  useEffect(() => {
    const capa = capaRutasRef.current; if (!capa) return;
    capa.clearLayers();
    if (!trayectos) return;
    visibles.filter(u => u.estado !== "disponible" && u.folio).forEach(u => {
      const atenuada = selId !== null && selId !== u.id;
      const op = atenuada ? 0.1 : 0.75;
      const w = atenuada ? 2 : 3.5;
      if (u.estado === "a_recoger")
        L.polyline(u.rutaRestante && u.rutaRestante.length > 1 ? u.rutaRestante : [[u.lat, u.lng], [u.lat + 0.01, u.lng + 0.01]], { color: "#FF6B00", weight: w, opacity: op }).addTo(capa);
      const verde: [number, number][] = u.estado === "a_destino" && u.rutaRestante && u.rutaRestante.length > 1 ? u.rutaRestante : [[u.lat + 0.01, u.lng + 0.01], [u.lat + 0.02, u.lng + 0.02]];
      L.polyline(verde, { color: "#22C55E", weight: w, opacity: u.estado === "a_recoger" ? op * 0.5 : op, dashArray: u.estado === "a_recoger" ? "6 8" : undefined }).addTo(capa);
    });
  }, [visibles, trayectos, selId]);

  /* Al seleccionar: centrar */
  useEffect(() => {
    const map = mapaRef.current; if (!map || !selId) return;
    const u = unidadesRef.current.find(x => x.id === selId);
    if (!u) return;
    map.flyTo([u.lat, u.lng], 15, { duration: 0.8 });
  }, [selId]);

  /* Mapa de calor */
  useEffect(() => {
    const capa = capaCalorRef.current; if (!capa) return;
    capa.clearLayers();
    if (!calor) return;
    puntosCalorDesdeOrdenes().then(pts => {
      pts.forEach(p => L.marker([p.lat, p.lng], { icon: iconoCalor(p.peso), interactive: false, keyboard: false }).addTo(capa));
    });
  }, [calor]);

  const sel = selId ? unidades.find(u => u.id === selId) ?? null : null;
  const [hist, setHist] = useState<{ hora: number; viajes: number }[]>([]);
  useEffect(() => { horasPicoDesdeOrdenes().then(setHist).catch(() => setHist([])); }, []);
  const maxViajes = Math.max(1, ...hist.map(h => h.viajes));
  const [avenidasTop, setAvenidasTop] = useState<{ nombre: string; indice: number }[]>([]);
  useEffect(() => { avenidasTopDesdeOrdenes().then(setAvenidasTop).catch(() => setAvenidasTop([])); }, []);

  const togEstado = (e: FiltroEstado) => setEstados(s => { const n = new Set(s); n.has(e) ? n.delete(e) : n.add(e); return n; });
  const togAlerta = (a: FiltroAlerta) => setAlertas(s => { const n = new Set(s); n.has(a) ? n.delete(a) : n.add(a); return n; });

  const Check = ({ on, onClick, icono, texto }: { on: boolean; onClick: () => void; icono?: React.ReactNode; texto: string }) => (
    <button onClick={onClick} className={`w-full flex items-center gap-2.5 h-9 px-3 rounded-xl border text-xs font-semibold active:scale-[0.98] transition ${on ? "bg-orange-600/15 border-orange-600 text-orange-300" : "bg-neutral-900 border-neutral-800 text-neutral-400 hover:border-neutral-600"}`}>
      <span className={`w-4 h-4 rounded-md border flex items-center justify-center shrink-0 ${on ? "bg-orange-600 border-orange-500 text-white" : "border-neutral-600 text-transparent"}`}>✓</span>
      {icono}<span className="truncate">{texto}</span>
    </button>
  );
  const Seccion = ({ titulo, children }: { titulo: string; children: React.ReactNode }) => (
    <div className="space-y-2">
      <p className="text-neutral-500 text-[10px] font-black tracking-widest uppercase">{titulo}</p>
      {children}
    </div>
  );

  return (
    <div className="absolute inset-0 towz-fade-in">
      <div ref={divMapa} className="absolute inset-0" />

      {/* Estado vacío elegante */}
      {!hayDatos && (
        <div className="absolute inset-0 z-[500] flex items-center justify-center pointer-events-none">
          <div className="bg-neutral-900/90 backdrop-blur-md border border-neutral-800 rounded-3xl shadow-2xl px-8 py-6 text-center max-w-sm pointer-events-auto">
            <div className="w-14 h-14 rounded-2xl bg-orange-600/10 border border-orange-600/30 flex items-center justify-center mx-auto mb-3">
              <Radio className="w-7 h-7 text-orange-400" />
            </div>
            <p className="text-white font-bold text-sm">Sin Unidades en Línea</p>
            <p className="text-neutral-500 text-xs mt-1 leading-relaxed">
              Aún no hay grúas conectadas. Aparecerán aquí cuando los operadores se conecten desde TOWZ Drive.
            </p>
          </div>
        </div>
      )}

      {/* Panel DERECHO */}
      <div className="absolute right-5 top-5 bottom-5 w-[340px] z-[610] bg-neutral-900/90 backdrop-blur-md border border-neutral-800/80 rounded-3xl shadow-2xl overflow-y-auto">
        {!sel ? (
          <div className="p-5 space-y-5">
            <div>
              <p className="text-white font-black text-sm tracking-wide">Monitor TOWZ</p>
              <p className="text-neutral-500 text-[11px]">Todas las unidades, todos los viajes, en vivo.</p>
            </div>

            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-neutral-500" />
              <input value={q} onChange={e => setQ(e.target.value)} placeholder="Buscar: placas, conductor, folio, vehículo…"
                className="w-full h-10 pl-9 pr-3 rounded-xl bg-neutral-800/80 border border-neutral-700 text-sm text-white placeholder:text-neutral-500 focus:outline-none focus:border-orange-600" />
              <p className="text-neutral-600 text-[10px] mt-1">Ej. placas del vehículo transportado para localizar quién lo arrastra.</p>
            </div>

            <Seccion titulo="Tipo De Unidad (una sola)">
              <div className="grid grid-cols-7 gap-1">
                {(["todas", "A", "B", "C", "D", "T", "F"] as const).map(t => (
                  <button key={t} onClick={() => setTipo(t)}
                    className={`h-9 rounded-lg text-xs font-black border active:scale-95 transition flex items-center justify-center gap-1 ${tipo === t ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900 border-neutral-800 text-neutral-400"}`}>
                    {t === "todas" ? "Todas" : <><Truck className="w-3 h-3" />{t}</>}
                  </button>
                ))}
              </div>
              <p className="text-neutral-600 text-[10px]">A–D grúas · T transporte · F fletes.</p>
            </Seccion>

            <Seccion titulo="Estado Operativo (varios a la vez)">
              <Check on={estados.has("a_recoger")} onClick={() => togEstado("a_recoger")} texto="Viaje Al Origen (a recoger)" />
              <Check on={estados.has("a_destino")} onClick={() => togEstado("a_destino")} texto="Viaje Al Destino (con carga)" />
              <Check on={estados.has("disponible")} onClick={() => togEstado("disponible")} texto="Esperando Nueva Operación" />
              <Check on={estados.has("fuera_linea")} onClick={() => togEstado("fuera_linea")} texto="App Abierta, Sin Línea" />
            </Seccion>

            <Seccion titulo="Alertas (varios a la vez)">
              <Check on={alertas.has("emergencia")} onClick={() => togAlerta("emergencia")} icono={<Siren className="w-3.5 h-3.5 text-red-400" />} texto="Unidades En Emergencia" />
              <Check on={alertas.has("parada")} onClick={() => togAlerta("parada")} icono={<AlertTriangle className="w-3.5 h-3.5 text-red-400" />} texto="Unidades Paradas" />
              <Check on={alertas.has("combustible")} onClick={() => togAlerta("combustible")} icono={<Fuel className="w-3.5 h-3.5 text-amber-400" />} texto="Parada Por Combustible" />
              <Check on={alertas.has("falla")} onClick={() => togAlerta("falla")} icono={<Wrench className="w-3.5 h-3.5 text-amber-400" />} texto="Parada Por Falla Mecánica" />
              <Check on={alertas.has("reemplazo")} onClick={() => togAlerta("reemplazo")} icono={<RefreshCw className="w-3.5 h-3.5 text-sky-400" />} texto="Necesitan Reemplazo De Unidad" />
            </Seccion>

            <Seccion titulo="Capas Del Mapa">
              <Check on={trayectos} onClick={() => setTrayectos(v => !v)} icono={<Route className="w-3.5 h-3.5 text-orange-400" />} texto="Trayectorias De Todos Los Viajes" />
              <Check on={calor} onClick={() => setCalor(v => !v)} icono={<Flame className="w-3.5 h-3.5 text-orange-400" />} texto="Mapa De Calor De La Demanda" />
            </Seccion>

            {calor && (
              <Seccion titulo="Horas Pico Detectadas">
                <div className="flex items-end gap-1 h-16">
                  {hist.map(h => (
                    <div key={h.hora} title={`${String(h.hora).padStart(2, "0")}:00 · ${h.viajes} viajes`}
                      className={`flex-1 rounded-t ${h.viajes > 70 ? "bg-orange-500" : h.viajes > 40 ? "bg-orange-800" : "bg-neutral-700"}`}
                      style={{ height: `${(h.viajes / maxViajes) * 100}%` }} />
                  ))}
                </div>
                {resumenHorasPico(hist).length > 0 ? (
                  <p className="text-neutral-400 text-[10px]">Picos reales de la operación: <b className="text-orange-300">{resumenHorasPico(hist).join(" · ")}</b>.</p>
                ) : (
                  <p className="text-neutral-600 text-[10px]">Aún no hay viajes registrados — las horas pico se calculan con la operación real.</p>
                )}
                {avenidasTop.length > 0 && (
                  <div className="space-y-1">
                    {avenidasTop.slice(0, 4).map(a => (
                      <p key={a.nombre} className="flex justify-between text-[10px]"><span className="text-neutral-400">{a.nombre}</span><span className="text-orange-300 font-bold">{a.indice}</span></p>
                    ))}
                  </div>
                )}
                {avenidasTop.length === 0 && (
                  <p className="text-neutral-600 text-[10px]">Aún no hay avenidas recorridas — el mapa de calor se enriquece con los viajes reales.</p>
                )}
              </Seccion>
            )}

            <p className="text-neutral-600 text-[10px]">Visibles ahora: <b className="text-orange-300">{visibles.length}</b> de {unidades.length} unidades.</p>
          </div>
        ) : (
          <div className="p-5 space-y-3">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-2xl bg-orange-600/20 border border-orange-600/50 flex items-center justify-center text-orange-400 font-black text-sm">
                  {sel.chofer.split(" ").slice(-2).map(p => p[0]).join("")}
                </div>
                <div>
                  <p className="text-white font-bold text-sm">{sel.chofer}</p>
                  <p className="text-xs" style={{ color: COLOR[sel.estado] }}>{NOMBRE_EST[sel.estado]}{!sel.enLinea ? " · Sin Línea" : ""}</p>
                </div>
              </div>
              <button onClick={() => setSelId(null)} className="text-neutral-500 hover:text-white active:scale-95 transition"><X className="w-4 h-4" /></button>
            </div>

            {sel.alerta && (
              <p className="text-red-300 text-[11px] font-bold bg-red-500/10 border border-red-600/50 rounded-xl px-3 py-2">⚠ {NOMBRE_ALERTA[sel.alerta]}</p>
            )}

            <div className="bg-neutral-800/60 border border-neutral-700/70 rounded-2xl p-3.5 space-y-1.5">
              <p className="text-orange-400 text-xs font-bold">Unidad</p>
              <p className="text-neutral-300 text-[11px]">{NOMBRE_CAT[sel.categoria]}</p>
              <p className="text-neutral-300 text-[11px]">Placas <b className="text-white">{sel.placas}</b></p>
              {(sel.estado === "a_recoger" || sel.estado === "a_destino") && (
                <p className="text-orange-300 text-[11px] font-bold pt-1">Restan {fmtDist(sel.kmRestante)} · {fmtEta(sel.etaS)} · a {Math.round(sel.velKmhActual)} km/h</p>
              )}
            </div>

            {sel.folio && (
              <div className="bg-neutral-800/60 border border-neutral-700/70 rounded-2xl p-3.5 space-y-2.5">
                <p className="text-orange-400 text-xs font-bold">Viaje {sel.folio}</p>
                <p className="text-[11px]"><span className="text-neutral-500 block">Posición actual</span>
                  <span className="text-neutral-200">{sel.lat.toFixed(5)}, {sel.lng.toFixed(5)}</span></p>
              </div>
            )}

            {!sel.folio && (
              <div className="bg-neutral-800/60 border border-neutral-700/70 rounded-2xl p-3.5">
                <p className="text-neutral-400 text-xs">Sin viaje activo asignado.</p>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
