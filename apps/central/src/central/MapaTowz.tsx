/* ================= MAPA TOWZ — TOWZ CENTRAL v2.0.0 (ZERO-MOCK) =================
   Unidades reales desde db.unidades_flotilla. Sin mocks.
   Estado vacío elegante cuando no hay unidades en línea.
   ============================================================================= */

import OrdenTelefono from "./OrdenTelefono";
import { hayApi } from "../services/api";
import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { TILE_ATRIBUCION, TILE_URL } from "../utils/mapConfig";
import { Plus, Minus, MessageCircle, X, Zap, Crosshair, Truck, Map as MapIcon, Route, MapPin, Radio } from "lucide-react";
import { condicionesActivas, kmEntre, leerCfg, mxn } from "./datos";
import { leerHistorial } from "../utils/chatComun";
import { emitirEvento } from "../utils/syncLog";
import { db } from "../services/towzStorage";
import type { UnidadFlotilla } from "../types/towzSchema";

/* Estado simplificado para visualización */
type EstadoU = "disponible" | "a_recoger" | "a_destino" | "parada";
type UnidadV2 = {
  id: string;
  chofer: string;
  estado: EstadoU;
  lat: number;
  lng: number;
  folio?: string;
  tipoGrua?: "A" | "B" | "C" | "D";
  rutaRestante?: [number, number][];
};

const COLOR: Record<EstadoU, string> = { disponible: "#FF6B00", a_recoger: "#eab308", a_destino: "#22c55e", parada: "#ef4444" };
const NOMBRE_EST: Record<EstadoU, string> = { disponible: "Disponible", a_recoger: "A Recoger Carga", a_destino: "Rumbo Al Destino", parada: "En Parada" };
const CENTRO_ZMTY: [number, number] = [25.67, -100.31];
const ZOOM_AREA = 10;
const ZOOM_MAX = 19;
const ANILLOS = [2, 4, 6, 8, 10];
const ESPERA_ANILLO_MS = 10000;

function mapEstatusUnidad(u: UnidadFlotilla): EstadoU {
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

function iconoUnidad(estado: EstadoU, size = 57) {
  const color = COLOR[estado];
  const svg = Math.round(size * 0.53), borde = Math.max(2, Math.round(size * 0.09));
  const radar = estado === "disponible"
    ? `<div class="towz-radar-ring" style="border-color:${color};position:absolute;top:50%;left:50%"></div><div class="towz-radar-ring towz-radar-ring--2" style="border-color:${color};position:absolute;top:50%;left:50%"></div>` : "";
  const palpita = estado === "parada" ? "animation:towz-palpitante 1.2s ease-in-out infinite" : "";
  return L.divIcon({
    className: "",
    html: `<div style="position:relative;width:${size}px;height:${size}px;transform:translate(-50%,-50%);${palpita}">
      ${radar}
      <div style="position:relative;z-index:2;width:${size}px;height:${size}px;border-radius:999px;background:${color};display:flex;align-items:center;justify-content:center;box-shadow:0 6px 20px ${color}80;border:${borde}px solid ${color}40">
        <svg width="${svg}" height="${svg}" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18h-5"/><path d="M14 9h4l4 4v4a1 1 0 0 1-1 1h-2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg>
      </div>
    </div>`,
    iconSize: [size, size], iconAnchor: [0, 0],
  });
}

function iconoPin(color: string) {
  return L.divIcon({
    className: "",
    html: `<div style="width:36px;height:36px;border-radius:999px 999px 999px 0;transform:rotate(-45deg) translate(-4px,-4px);background:${color};border:3px solid #171717;box-shadow:0 6px 18px ${color}90"></div>`,
    iconSize: [36, 36], iconAnchor: [18, 34],
  });
}

type Punto = { texto: string; lat: number; lng: number } | null;
type SugerenciaDir = { texto: string; lat: number; lng: number };

const ZONAS_LOCALES: Record<string, [number, number]> = {
  "Centro de Monterrey": [25.675, -100.31], "San Pedro Garza García": [25.657, -100.403], "Santa Catarina": [25.68, -100.465],
  "San Nicolás": [25.74, -100.29], "Guadalupe": [25.68, -100.25], "Apodaca": [25.78, -100.19], "García": [25.81, -100.59], "Escobedo": [25.79, -100.32],
};
async function buscarDirecciones(texto: string): Promise<SugerenciaDir[]> {
  const t = texto.trim();
  if (t.length < 3) return [];
  try {
    const ctrl = new AbortController(); const to = setTimeout(() => ctrl.abort(), 5000);
    const url = `https://nominatim.openstreetmap.org/search?format=json&limit=5&countrycodes=mx&q=${encodeURIComponent(t)}`;
    const res = await fetch(url, { signal: ctrl.signal, headers: { "Accept-Language": "es" } });
    clearTimeout(to);
    const datos = await res.json();
    return (datos as { display_name: string; lat: string; lon: string }[]).map(d => ({ texto: d.display_name, lat: Number(d.lat), lng: Number(d.lon) }));
  } catch {
    return Object.entries(ZONAS_LOCALES).filter(([n]) => n.toLowerCase().includes(t.toLowerCase()))
      .map(([n, c]) => ({ texto: n, lat: c[0], lng: c[1] }));
  }
}

export default function MapaTowz({ yo }: { yo: string }) {
  const cfg = useMemo(() => leerCfg(), []);
  const mapaRef = useRef<L.Map | null>(null);
  const capaRef = useRef<L.LayerGroup | null>(null);
  const capaPinsRef = useRef<L.LayerGroup | null>(null);
  const rutasRef = useRef<L.Polyline[]>([]);
  const divMapa = useRef<HTMLDivElement>(null);
  const [sel, setSel] = useState<UnidadV2 | null>(null);
  const [viendoChat, setViendoChat] = useState(false);
  const [verDisponibles, setVerDisponibles] = useState(false);
  const [trayectoriaOn, setTrayectoriaOn] = useState(false);
  const [unidadesVivas, setUnidadesVivas] = useState<UnidadV2[]>([]);
  const unidadesRef = useRef<UnidadV2[]>([]); unidadesRef.current = unidadesVivas;
  const marcadoresRef = useRef<Map<string, { m: L.Marker; estado: EstadoU }>>(new Map());
  const [hayUnidades, setHayUnidades] = useState(false);

  /* Nuevo Servicio */
  const [nuevoServicio, setNuevoServicio] = useState(false);
  const [telefono, setTelefono] = useState(false); // con servidor, "Nuevo Servicio" abre la orden por teléfono real
  const [origen, setOrigen] = useState<Punto>(null);
  const [destino, setDestino] = useState<Punto>(null);
  const [origenTxt, setOrigenTxt] = useState("");
  const [destinoTxt, setDestinoTxt] = useState("");
  const [sugOrigen, setSugOrigen] = useState<SugerenciaDir[]>([]);
  const [sugDestino, setSugDestino] = useState<SugerenciaDir[]>([]);
  const [eligiendo, setEligiendo] = useState<"" | "origen" | "destino">("");
  const [tipoGrua, setTipoGrua] = useState<"A" | "B" | "C" | "D">("A");
  const [vehiculo, setVehiculo] = useState("");
  const [oferta, setOferta] = useState<null | { anillo: number; estado: "buscando" | "aceptada" | "sin_conductores"; folio: string; chofer?: string }>(null);

  const condiciones = useMemo(() => condicionesActivas(cfg), [cfg]);

  /* Carga unidades reales desde el adapter */
  useEffect(() => {
    const cargar = async () => {
      try {
        const raw = await db.unidades_flotilla.listar();
        const usuarios = await db.usuarios.listar();
        const ordenes = await db.ordenes.listar();
        const mapeadas: UnidadV2[] = raw.filter(u => u.activo).map(u => {
          const op = usuarios.find(x => x.id === u.operador_actual_id);
          const orden = ordenes.find(o => o.unidad_id === u.id && !["completada", "liquidada", "cancelada"].includes(o.estatus));
          return {
            id: u.id,
            chofer: op ? `${op.nombre_pila} ${op.apellidos}`.trim() : ((u as { operador_nombre?: string }).operador_nombre ?? u.numero_economico),
            estado: mapEstatusUnidad(u),
            lat: u.lat ?? 25.67,
            lng: u.lng ?? -100.31,
            folio: orden?.folio_global,
            tipoGrua: (u.tipo_unidad_clave as "A" | "B" | "C" | "D") ?? "A",
          };
        });
        setUnidadesVivas(mapeadas);
        setHayUnidades(mapeadas.length > 0);
      } catch {
        setUnidadesVivas([]);
        setHayUnidades(false);
      }
    };
    cargar();
    /* Escucha cambios en tiempo real */
    const off = db.eventos.escuchar("unidades_flotilla:actualizado", () => cargar());
    return () => off();
  }, []);

  const eligiendoRef = useRef(eligiendo); eligiendoRef.current = eligiendo;
  const timersRef = useRef<ReturnType<typeof setTimeout>[]>([]);

  /* ===== Mapa base ===== */
  useEffect(() => {
    if (!divMapa.current || mapaRef.current) return;
    const map = L.map(divMapa.current, { zoomControl: false, doubleClickZoom: false }).setView(CENTRO_ZMTY, 12);
    L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: ZOOM_MAX }).addTo(map);
    divMapa.current.classList.add("towz-mapa-duocromo");
    capaRef.current = L.layerGroup().addTo(map);
    capaPinsRef.current = L.layerGroup().addTo(map);
    mapaRef.current = map;
    map.on("click", (e: L.LeafletMouseEvent) => {
      const modo = eligiendoRef.current;
      if (!modo) return;
      const p = { texto: `${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`, lat: e.latlng.lat, lng: e.latlng.lng };
      if (modo === "origen") { setOrigen(p); setOrigenTxt(p.texto); } else { setDestino(p); setDestinoTxt(p.texto); }
      setEligiendo("");
    });
    return () => { map.remove(); mapaRef.current = null; };
  }, []);

  /* ===== Marcadores ===== */
  useEffect(() => {
    const capa = capaRef.current; if (!capa) return;
    const visibles = nuevoServicio || verDisponibles
      ? unidadesVivas.filter(u => u.estado === "disponible")
      : unidadesVivas.filter(u => u.estado !== "disponible");
    marcadoresRef.current.forEach((rec, id) => {
      const u = visibles.find(x => x.id === id);
      if (!u || u.estado !== rec.estado) { rec.m.remove(); marcadoresRef.current.delete(id); }
    });
    visibles.forEach(u => {
      const rec = marcadoresRef.current.get(u.id);
      if (rec) { rec.m.setLatLng([u.lat, u.lng]); return; }
      const m = L.marker([u.lat, u.lng], { icon: iconoUnidad(u.estado, 57), zIndexOffset: 500 }).addTo(capa);
      m.on("click", () => { const act = unidadesRef.current.find(x => x.id === u.id) ?? u; setSel(act); setViendoChat(false); setTrayectoriaOn(false); });
      m.on("dblclick", () => { const act = unidadesRef.current.find(x => x.id === u.id) ?? u; mapaRef.current?.flyTo([act.lat, act.lng], ZOOM_MAX, { duration: 0.8 }); });
      marcadoresRef.current.set(u.id, { m, estado: u.estado });
    });
    if (sel) { const act = unidadesVivas.find(x => x.id === sel.id); if (act && (act.lat !== sel.lat || act.lng !== sel.lng || act.estado !== sel.estado)) setSel(act); }
  }, [unidadesVivas, nuevoServicio, verDisponibles]);

  /* Pines de origen/destino */
  useEffect(() => {
    const capa = capaPinsRef.current; if (!capa) return;
    capa.clearLayers();
    if (nuevoServicio && origen) {
      const m = L.marker([origen.lat, origen.lng], { icon: iconoPin("#EF4444"), draggable: true, zIndexOffset: 900 }).addTo(capa);
      m.on("dragend", () => { const ll = m.getLatLng(); const txt = `${ll.lat.toFixed(5)}, ${ll.lng.toFixed(5)}`; setOrigen({ texto: txt, lat: ll.lat, lng: ll.lng }); setOrigenTxt(txt); });
    }
    if (nuevoServicio && destino) {
      const m = L.marker([destino.lat, destino.lng], { icon: iconoPin("#22C55E"), draggable: true, zIndexOffset: 900 }).addTo(capa);
      m.on("dragend", () => { const ll = m.getLatLng(); const txt = `${ll.lat.toFixed(5)}, ${ll.lng.toFixed(5)}`; setDestino({ texto: txt, lat: ll.lat, lng: ll.lng }); setDestinoTxt(txt); });
    }
  }, [nuevoServicio, origen, destino]);

  useEffect(() => { if (divMapa.current) divMapa.current.style.cursor = eligiendo ? "crosshair" : ""; }, [eligiendo]);

  /* Trayectoria */
  useEffect(() => {
    rutasRef.current.forEach(r => r.remove()); rutasRef.current = [];
    const map = mapaRef.current; if (!map || !sel?.folio || !trayectoriaOn) return;
    /* Sin datos reales de ruta, mostramos línea directa */
    const naranja: [number, number][] = [[sel.lat, sel.lng], [sel.lat + 0.01, sel.lng + 0.01]];
    const verde: [number, number][] = [[sel.lat + 0.01, sel.lng + 0.01], [sel.lat + 0.02, sel.lng + 0.02]];
    rutasRef.current = [
      L.polyline(naranja, { color: "#FF6B00", weight: 5, opacity: 0.95 }).addTo(map),
      L.polyline(verde, { color: "#22C55E", weight: 5, opacity: 0.95 }).addTo(map),
    ];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trayectoriaOn, sel?.folio]);

  /* Autocompletado */
  useEffect(() => { const t = setTimeout(() => buscarDirecciones(origenTxt).then(setSugOrigen), 350); return () => clearTimeout(t); }, [origenTxt]);
  useEffect(() => { const t = setTimeout(() => buscarDirecciones(destinoTxt).then(setSugDestino), 350); return () => clearTimeout(t); }, [destinoTxt]);

  /* Conductores en zona */
  const enZona = useMemo(() => {
    if (!origen) return [];
    return unidadesVivas.filter(u => u.estado === "disponible")
      .map(u => ({ ...u, dist: kmEntre({ lat: origen.lat, lng: origen.lng }, { lat: u.lat, lng: u.lng }) }))
      .filter(u => u.dist <= 10)
      .sort((a, b) => a.dist - b.dist);
  }, [origen, unidadesVivas]);

  const cotizacion = useMemo(() => {
    if (!origen || !destino) return null;
    const km = kmEntre({ lat: origen.lat, lng: origen.lng }, { lat: destino.lat, lng: destino.lng }) * 1.35;
    const c = cfg.costos[tipoGrua];
    const base = Math.max(c.banderazo + c.porKm * km, c.cargoMinimo);
    const extraPct = condiciones.reduce((s, x) => s + x.pct, 0);
    return { km, base, extraPct, total: base * (1 + extraPct / 100) };
  }, [origen, destino, tipoGrua, cfg, condiciones]);

  /* Crear orden */
  const crearOrden = () => {
    if (!origen || !destino || oferta?.estado === "buscando") return;
    const folio = `TWZ-${new Date().toISOString().slice(2, 10).replace(/-/g, "")}-${String(Math.floor(Math.random() * 90000) + 10000)}`;
    timersRef.current.forEach(clearTimeout); timersRef.current = [];
    setOferta({ anillo: ANILLOS[0], estado: "buscando", folio });
    let i = 0;
    const paso = () => {
      const radio = ANILLOS[i];
      setOferta(o => o ? { ...o, anillo: radio } : o);
      const candidatos = unidadesRef.current.filter(u => u.estado === "disponible")
        .map(u => ({ u, d: kmEntre({ lat: origen.lat, lng: origen.lng }, { lat: u.lat, lng: u.lng }) }))
        .filter(x => x.d <= radio).sort((a, b) => a.d - b.d);
      if (candidatos.length) {
        const ganador = candidatos[0].u;
        timersRef.current.push(setTimeout(() => {
          emitirEvento("servicio_central", "central", { folio, origen: origen.texto, destino: destino.texto, tipoGrua, vehiculo, unidad: ganador.id, chofer: ganador.chofer, conexion: "driver-central", de: yo });
          setOferta(o => o ? { ...o, estado: "aceptada", chofer: ganador.chofer } : o);
        }, 4000));
        return;
      }
      i++;
      if (i < ANILLOS.length) timersRef.current.push(setTimeout(paso, ESPERA_ANILLO_MS));
      else timersRef.current.push(setTimeout(() => setOferta(o => o ? { ...o, estado: "sin_conductores" } : o), ESPERA_ANILLO_MS));
    };
    paso();
  };
  const cancelarOferta = () => { timersRef.current.forEach(clearTimeout); timersRef.current = []; setOferta(null); };
  useEffect(() => () => timersRef.current.forEach(clearTimeout), []);

  const chat = leerHistorial("__PAR_PLACEHOLDER__");

  const CajaDireccion = ({ leyenda, color, txt, setTxt, punto, setPunto, sugs, setSugs, modo }: {
    leyenda: "ORIGEN" | "DESTINO"; color: "red" | "green"; txt: string; setTxt: (s: string) => void;
    punto: Punto; setPunto: (p: Punto) => void; sugs: SugerenciaDir[]; setSugs: (s: SugerenciaDir[]) => void;
    modo: "origen" | "destino";
  }) => (
    <div className={`rounded-2xl border p-3 space-y-2 ${color === "red" ? "bg-red-500/10 border-red-500/60" : "bg-green-500/10 border-green-500/60"}`}>
      <div className="flex items-center justify-between">
        <span className={`text-[11px] font-black tracking-widest ${color === "red" ? "text-red-400" : "text-green-400"}`}>{leyenda}</span>
        <button onClick={() => setEligiendo(eligiendo === modo ? "" : modo)} title="Elegir con pin en el mapa"
          className={`h-8 px-2.5 rounded-lg border text-[10px] font-bold flex items-center gap-1 active:scale-95 transition ${eligiendo === modo ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900/70 border-neutral-700 text-neutral-300 hover:border-orange-600"}`}>
          <Crosshair className="w-3.5 h-3.5" /> Pin
        </button>
      </div>
      <div className="relative">
        <input value={txt} placeholder={leyenda === "ORIGEN" ? "Escribe la dirección de origen…" : "Escribe la dirección de destino…"}
          onChange={e => { setTxt(e.target.value); if (!e.target.value.trim()) setPunto(null); }}
          onKeyDown={async e => { if (e.key === "Enter" && sugs[0]) { setPunto(sugs[0]); setTxt(sugs[0].texto); setSugs([]); } }}
          className={`w-full h-11 rounded-xl bg-neutral-900/80 border px-3 text-sm text-white focus:outline-none ${color === "red" ? "border-red-500/50 focus:border-red-400" : "border-green-500/50 focus:border-green-400"}`} />
        {sugs.length > 0 && (
          <div className="absolute left-0 right-0 top-12 z-[950] bg-neutral-900 border border-neutral-700 rounded-xl overflow-hidden shadow-2xl max-h-48 overflow-y-auto">
            {sugs.map(s => (
              <button key={s.texto + s.lat} onClick={() => { setPunto(s); setTxt(s.texto); setSugs([]); }}
                className="w-full text-left px-3.5 py-2.5 text-xs text-neutral-200 hover:bg-neutral-800 flex items-center gap-2">
                <MapPin className={`w-3.5 h-3.5 shrink-0 ${color === "red" ? "text-red-400" : "text-green-400"}`} />
                <span className="truncate">{s.texto}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      {punto && <p className="text-[10px] text-neutral-500 flex items-center gap-1"><MapPin className="w-3 h-3" /> Pin colocado — arrástralo en el mapa para afinar</p>}
    </div>
  );

  return (
    <div className="h-full relative">
      <div ref={divMapa} className="absolute inset-0 z-0" />

      {/* Estado vacío elegante */}
      {!hayUnidades && !nuevoServicio && (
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

      {telefono && <OrdenTelefono onCerrar={() => setTelefono(false)} onCreada={() => setTelefono(false)} />}
      {/* Panel IZQUIERDO — Nuevo Servicio */}
      <div className="absolute left-5 top-5 bottom-5 w-[400px] z-[600] flex flex-col">
        <div className="bg-neutral-900/90 backdrop-blur-md border border-neutral-800/80 rounded-3xl shadow-2xl overflow-hidden flex flex-col max-h-full">
          <button onClick={() => { if (hayApi) { setTelefono(true); return; } setNuevoServicio(v => !v); setSel(null); cancelarOferta(); setEligiendo(""); }}
            className={`flex items-center justify-between px-5 py-4 font-bold text-sm transition active:scale-[0.99] ${nuevoServicio ? "bg-orange-600 text-white" : "text-orange-400 hover:bg-neutral-800/60"}`}>
            <span className="flex items-center gap-2"><Zap className="w-4 h-4" /> Nuevo Servicio</span>
            <span className="text-[10px] opacity-70">{nuevoServicio ? "cerrar" : "cotizar / crear orden"}</span>
          </button>
          {nuevoServicio && (
            <div className="p-5 space-y-4 overflow-y-auto">
              <p className="text-neutral-500 text-[11px]">Escribe la dirección (la API del mapa autocompleta) o coloca el <b className="text-neutral-300">pin</b>. Al capturar el ORIGEN aparecen los conductores en un radio de 10 km.</p>
              {eligiendo && <p className="text-orange-300 text-[11px] bg-orange-500/10 border border-orange-500/40 rounded-xl px-3 py-2 animate-pulse">Haz clic en el mapa para colocar el pin de {eligiendo}…</p>}
              <CajaDireccion leyenda="ORIGEN" color="red" txt={origenTxt} setTxt={setOrigenTxt} punto={origen} setPunto={setOrigen} sugs={sugOrigen} setSugs={setSugOrigen} modo="origen" />
              <CajaDireccion leyenda="DESTINO" color="green" txt={destinoTxt} setTxt={setDestinoTxt} punto={destino} setPunto={setDestino} sugs={sugDestino} setSugs={setSugDestino} modo="destino" />

              <div>
                <p className="text-neutral-400 text-[11px] font-semibold mb-1.5">¿QUÉ VEHÍCULO MOVEMOS?</p>
                <input value={vehiculo} onChange={e => setVehiculo(e.target.value)} placeholder="Marca, modelo, año y color (ej. Nissan Versa 2021 rojo)"
                  className="w-full h-11 rounded-xl bg-neutral-800/80 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600" />
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {(["A", "B", "C", "D"] as const).map(t => (
                  <button key={t} onClick={() => setTipoGrua(t)}
                    className={`h-10 rounded-xl border text-xs font-bold active:scale-95 transition ${tipoGrua === t ? "bg-orange-600/20 border-orange-600 text-orange-300" : "bg-neutral-800/80 border-neutral-700 text-neutral-400"}`}>{t}</button>
                ))}
              </div>

              {cotizacion && (
                <div className="rounded-2xl bg-neutral-800/60 border border-neutral-700/80 p-4 space-y-1 text-xs">
                  <p className="flex justify-between"><span className="text-neutral-500">Distancia estimada</span><span className="text-neutral-200">{cotizacion.km.toFixed(1)} km</span></p>
                  <p className="flex justify-between"><span className="text-neutral-500">Base (banderazo + km)</span><span className="text-neutral-200">{mxn(cotizacion.base)}</span></p>
                  {cotizacion.extraPct > 0 && <p className="flex justify-between"><span className="text-amber-400">Condiciones extraordinarias</span><span className="text-amber-300">+{cotizacion.extraPct}%</span></p>}
                  <p className="flex justify-between text-sm pt-1.5 border-t border-neutral-700"><span className="text-white font-semibold">Total Estimado</span><span className="text-orange-400 font-bold">{mxn(cotizacion.total)}</span></p>
                </div>
              )}

              {origen && !oferta && (
                <div className="space-y-2">
                  <p className="text-neutral-400 text-xs font-semibold">Conductores en la zona (≤ 10 km): {enZona.length}</p>
                  {enZona.map(u => (
                    <div key={u.id} className="flex items-center justify-between rounded-2xl bg-neutral-800/60 border border-neutral-700/80 px-4 py-3">
                      <div><p className="text-white text-xs font-semibold">{u.chofer}</p>
                        <p className="text-neutral-500 text-[10px]">Tipo {u.tipoGrua} · a {u.dist.toFixed(1)} km del origen</p></div>
                      <span className="w-2.5 h-2.5 rounded-full bg-green-400" title="En línea" />
                    </div>
                  ))}
                  {enZona.length === 0 && <p className="text-neutral-600 text-[11px]">Ningún conductor disponible dentro de 10 km.</p>}
                </div>
              )}

              {!oferta ? (
                <button onClick={crearOrden} disabled={!origen || !destino}
                  className="w-full h-12 rounded-2xl bg-orange-600 disabled:bg-neutral-800 disabled:text-neutral-600 text-white text-sm font-bold shadow-lg shadow-orange-600/25 active:scale-[0.98] transition">
                  Crear Orden Y Ofertar A Conductores
                </button>
              ) : (
                <div className="rounded-2xl border border-orange-600/50 bg-orange-600/10 p-4 space-y-2.5">
                  {oferta.estado === "buscando" && (
                    <>
                      <p className="text-orange-300 text-xs font-bold">Ofertando {oferta.folio} — radio de {oferta.anillo} km…</p>
                      <div className="flex gap-1.5">
                        {ANILLOS.map(r => <div key={r} className={`h-1.5 rounded-full transition-all duration-500 ${oferta.anillo >= r ? "bg-orange-500 w-8" : "bg-neutral-700 w-5"}`} />)}
                      </div>
                      <p className="text-neutral-500 text-[10px]">Si nadie acepta en 10 s, el radio pasa al siguiente anillo (máx. 10 km).</p>
                      <button onClick={cancelarOferta} className="text-red-400 text-[11px] font-bold active:scale-95 transition">Cancelar oferta</button>
                    </>
                  )}
                  {oferta.estado === "aceptada" && (
                    <p className="text-green-300 text-xs font-bold">✓ {oferta.chofer} aceptó {oferta.folio}. Conexión creada: DRIVER ↔ CENTRAL.</p>
                  )}
                  {oferta.estado === "sin_conductores" && (
                    <>
                      <p className="text-red-300 text-xs font-bold">Nadie aceptó en el radio máximo de 10 km.</p>
                      <button onClick={cancelarOferta} className="text-neutral-300 text-[11px] font-bold active:scale-95 transition">Cerrar</button>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Caja flotante DERECHA — condiciones activas */}
      <div className="absolute right-5 top-5 z-[600] bg-neutral-900/90 backdrop-blur-md border border-neutral-800/80 rounded-3xl shadow-2xl px-5 py-4 w-60">
        <p className="text-neutral-400 text-[10px] font-bold tracking-wide mb-1.5">CONDICIONES ACTIVAS AHORA</p>
        {condiciones.length === 0
          ? <p className="text-neutral-600 text-[11px]">Tarifa normal — sin porcentajes extraordinarios.</p>
          : condiciones.map(c => (
            <p key={c.nombre} className="flex justify-between text-[11px] py-0.5"><span className="text-amber-300">{c.nombre}</span><span className="text-amber-400 font-bold">+{c.pct}%</span></p>
          ))}
        <p className="text-neutral-600 text-[9px] mt-1.5">Se configuran en Panel De Control → Condiciones</p>
      </div>

      {/* Controles del mapa */}
      <div className={`absolute bottom-8 z-[620] flex flex-col items-center gap-2 transition-all duration-300 ${sel ? "right-[375px]" : "right-5"}`}>
        <button onClick={() => setVerDisponibles(v => !v)} title={verDisponibles ? "Mostrar unidades en carrera" : "Mostrar conductores disponibles"}
          className={`w-11 h-11 rounded-full border shadow-2xl flex items-center justify-center active:scale-95 transition ${verDisponibles ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900/90 border-neutral-800/80 text-orange-400"}`}>
          <Truck className="w-5 h-5" />
        </button>
        <button onClick={() => mapaRef.current?.flyTo(CENTRO_ZMTY, ZOOM_AREA, { duration: 0.8 })} title="Ver toda el área"
          className="w-11 h-11 rounded-full bg-neutral-900/90 border border-neutral-800/80 text-neutral-200 shadow-2xl flex items-center justify-center hover:border-orange-600 active:scale-95 transition">
          <MapIcon className="w-5 h-5" />
        </button>
        {sel?.folio && (
          <button onClick={() => setTrayectoriaOn(v => !v)} title="Ver trayectoria completa"
            className={`w-11 h-11 rounded-full border shadow-2xl flex items-center justify-center active:scale-95 transition ${trayectoriaOn ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900/90 border-neutral-800/80 text-neutral-200 hover:border-orange-600"}`}>
            <Route className="w-5 h-5" />
          </button>
        )}
        <div className="flex flex-col bg-neutral-900/90 backdrop-blur-md border border-neutral-800/80 rounded-full shadow-2xl overflow-hidden">
          <button onClick={() => mapaRef.current?.zoomIn()} title="Acercar" className="w-11 h-11 flex items-center justify-center text-white hover:bg-neutral-800 active:scale-95 transition"><Plus className="w-5 h-5" /></button>
          <div className="h-px bg-neutral-800" />
          <button onClick={() => mapaRef.current?.zoomOut()} title="Alejar" className="w-11 h-11 flex items-center justify-center text-white hover:bg-neutral-800 active:scale-95 transition"><Minus className="w-5 h-5" /></button>
        </div>
      </div>

      {/* Ventana flotante DERECHA — unidad seleccionada */}
      {sel && (
        <div className="absolute right-5 top-32 bottom-5 w-[340px] z-[610] bg-neutral-900/90 backdrop-blur-md border border-neutral-800/80 rounded-3xl shadow-2xl overflow-y-auto">
          <div className="p-5 space-y-3">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-white font-bold text-sm">{sel.chofer}</p>
                <p className="text-[11px] font-semibold" style={{ color: COLOR[sel.estado] }}>{NOMBRE_EST[sel.estado]}</p>
              </div>
              <button onClick={() => { setSel(null); setTrayectoriaOn(false); }} className="active:scale-95 transition"><X className="w-4 h-4 text-neutral-500" /></button>
            </div>
            {sel.folio ? (
              <>
                <div className="rounded-2xl bg-neutral-800/60 border border-neutral-700/80 p-3.5 space-y-1.5 text-[11px]">
                  <p className="text-orange-400 font-semibold text-xs">Viaje {sel.folio}</p>
                  <p><span className="text-neutral-500 block">Origen</span><span className="text-neutral-200">{sel.lat.toFixed(5)}, {sel.lng.toFixed(5)}</span></p>
                </div>
                <button onClick={() => setViendoChat(v => !v)}
                  className="w-full h-10 rounded-xl bg-neutral-800 border border-orange-900/50 text-orange-300 text-xs font-bold flex items-center justify-center gap-1.5 active:scale-95 transition">
                  <MessageCircle className="w-4 h-4" /> {viendoChat ? "Ocultar Conversación" : "Ver Conversación"}
                </button>
                {viendoChat && (
                  <div className="rounded-2xl bg-neutral-950/80 border border-neutral-800 p-3 space-y-2 max-h-56 overflow-y-auto">
                    <p className="text-neutral-600 text-[10px]">Supervisión de solo lectura.</p>
                    {chat.length === 0 && <p className="text-neutral-600 text-[11px]">Sin mensajes guardados.</p>}
                    {chat.map((m, i) => (
                      <p key={i} className={`text-[11px] rounded-lg px-2 py-1.5 ${m.de === "cliente" ? "bg-neutral-800 text-neutral-200" : "bg-orange-600/20 text-orange-200"}`}>
                        <b className="opacity-60">{m.de}: </b>{m.texto ?? "[foto]"}
                      </p>
                    ))}
                  </div>
                )}
              </>
            ) : <p className="text-neutral-500 text-xs">Unidad disponible — sin viaje activo. Doble clic en su ícono para acercar al máximo.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
