/* ================= RASTREO PÚBLICO — TOWZ =================
   Página que abre quien recibe el enlace (por ejemplo, una llamada tomada por Central).
   Sin cuenta ni inicio de sesión: la dirección lleva un código al azar de esa sola orden.
   No muestra apellidos, teléfono ni importes. */
import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { peticion } from "../services/api";
import { TILE_ATRIBUCION, TILE_URL } from "../utils/mapConfig";

type Rastreo = {
  folio_global: string | null; estatus: string; origen_direccion: string; destino_direccion: string;
  origen_lat: string; origen_lng: string; destino_lat: string; destino_lng: string; operador_nombre_pila: string | null;
  unidad: { placas: string; marca_modelo_anio: string; lat: string | null; lng: string | null; ultimo_ping_ts: string | null } | null;
};
const TEXTO: Record<string, [string, string]> = {
  buscando: ["Buscando una grúa cercana", "Estamos avisando a las unidades disponibles."],
  asignada: ["Tu grúa fue asignada", "Va en camino hacia ti."],
  en_origen: ["Tu grúa va en camino", "Llegará a tu ubicación en unos minutos."],
  maniobra: ["Realizando la maniobra", "Tu vehículo se está documentando y cargando."],
  en_traslado: ["En traslado a destino", "Tu vehículo va en camino."],
  descenso: ["Entregando tu vehículo", "Casi terminamos."],
  completada: ["Servicio concluido", "Gracias por confiar en TOWZ."],
  liquidada: ["Servicio concluido", "Gracias por confiar en TOWZ."],
  cancelada: ["Servicio cancelado", "Si fue un error, llama a TOWZ Central."],
};

export default function RastreoPublico() {
  const { token } = useParams();
  const [d, setD] = useState<Rastreo | null>(null);
  const [error, setError] = useState(false);
  const mapaRef = useRef<HTMLDivElement>(null);
  const mapa = useRef<L.Map | null>(null);
  const capas = useRef<{ origen?: L.CircleMarker; destino?: L.CircleMarker; unidad?: L.CircleMarker }>({});

  useEffect(() => {
    let vivo = true;
    const cargar = () => peticion<Rastreo>(`/rastreo/${token}/`, { auth: false })
      .then(r => { if (vivo) { setD(r); setError(false); } }).catch(() => { if (vivo) setError(true); });
    void cargar();
    const t = setInterval(cargar, 4000);
    return () => { vivo = false; clearInterval(t); };
  }, [token]);

  useEffect(() => {
    if (!d || !mapaRef.current) return;
    if (!mapa.current) {
      mapa.current = L.map(mapaRef.current, { zoomControl: false, attributionControl: true }).setView([Number(d.origen_lat), Number(d.origen_lng)], 14);
      L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: 19 }).addTo(mapa.current);
    }
    const m = mapa.current, c = capas.current;
    const pt = (lat: string, lng: string) => [Number(lat), Number(lng)] as [number, number];
    c.origen ??= L.circleMarker(pt(d.origen_lat, d.origen_lng), { radius: 8, color: "#fff", weight: 2, fillColor: "#22c55e", fillOpacity: 1 }).addTo(m).bindTooltip("Origen");
    c.destino ??= L.circleMarker(pt(d.destino_lat, d.destino_lng), { radius: 8, color: "#fff", weight: 2, fillColor: "#ef4444", fillOpacity: 1 }).addTo(m).bindTooltip("Destino");
    if (d.unidad?.lat && d.unidad?.lng) {
      const p = pt(d.unidad.lat, d.unidad.lng);
      if (!c.unidad) { c.unidad = L.circleMarker(p, { radius: 10, color: "#fff", weight: 3, fillColor: "#FF6B00", fillOpacity: 1 }).addTo(m).bindTooltip("Tu grúa"); m.fitBounds(L.latLngBounds([p, pt(d.origen_lat, d.origen_lng), pt(d.destino_lat, d.destino_lng)]).pad(0.3)); }
      else c.unidad.setLatLng(p);
    }
  }, [d]);
  useEffect(() => () => { mapa.current?.remove(); mapa.current = null; capas.current = {}; }, []);

  const [titulo, sub] = d ? (TEXTO[d.estatus] ?? [d.estatus, ""]) : ["", ""];
  return (
    <div className="min-h-screen bg-neutral-950 text-white flex flex-col">
      <header className="px-5 py-4 flex items-center gap-3 border-b border-neutral-800">
        <img src="/towz-logo-sm.png" alt="TOWZ" className="w-9 h-9 object-contain" />
        <p className="text-orange-500 text-xs font-black tracking-[0.3em]">RASTREO</p>
        {d?.folio_global && <p className="ml-auto text-neutral-400 text-xs">Folio {d.folio_global}</p>}
      </header>
      {error && !d && <p className="p-6 text-neutral-400 text-sm">No encontramos este servicio. Revisa que el enlace esté completo.</p>}
      {d && (
        <>
          <div className="px-5 py-5 space-y-1">
            <p className="text-xl font-bold">{titulo}</p>
            <p className="text-neutral-400 text-sm">{sub}</p>
          </div>
          <div ref={mapaRef} className="flex-1 min-h-[280px]" />
          <div className="px-5 py-4 space-y-2 border-t border-neutral-800 text-sm">
            {d.operador_nombre_pila && d.unidad && (
              <p className="text-neutral-200"><b>{d.operador_nombre_pila}</b> · {d.unidad.marca_modelo_anio} · placas {d.unidad.placas}</p>
            )}
            <p className="text-neutral-400"><span className="text-green-400">●</span> {d.origen_direccion}</p>
            <p className="text-neutral-400"><span className="text-red-400">●</span> {d.destino_direccion}</p>
          </div>
        </>
      )}
    </div>
  );
}
