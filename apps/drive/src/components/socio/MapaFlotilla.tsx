import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { UnidadFlotilla, Orden, Usuario } from "../../types/towzSchema";
import { db, realtime } from "../../services/towzStorage";
import { TILE_URL, TILE_ATRIBUCION } from "../../utils/mapConfig";
import { formatTituloTowz, formatFecha, formatCoords } from "../../utils/formato";
import { Button } from "@/components/ui/button";
import {
  MapPin,
  Navigation,
  X,
  Clock,
  Truck,
  User,
  PhoneOff,
} from "lucide-react";

interface MapaFlotillaProps {
  usuario: Usuario;
  unidades: UnidadFlotilla[];
  operadores: Usuario[];
}

/* ========== Iconos Leaflet por estatus ========== */
function unidadIcon(estatus: UnidadFlotilla["estatus_operativo"], size = 34) {
  const colorMap: Record<string, string> = {
    disponible: "#FF6B00",
    en_ruta_origen: "#FACC15",
    en_ruta_destino: "#22C55E",
    en_maniobra: "#3B82F6",
    pausa_combustible: "#EF4444",
    pausa_tecnica: "#EF4444",
    falla: "#EF4444",
    desconectado: "#525252",
  };
  const color = colorMap[estatus] ?? "#525252";
  const radar = estatus === "disponible";
  const pulse = ["pausa_combustible", "pausa_tecnica", "falla"].includes(estatus);
  const rings = radar
    ? `<div class="towz-radar-ring" style="border-color:${color};position:absolute;top:50%;left:50%"></div><div class="towz-radar-ring towz-radar-ring--2" style="border-color:${color};position:absolute;top:50%;left:50%"></div>`
    : "";
  const pulseCls = pulse ? `animation:towz-pulse-k 1.5s ease-in-out infinite;` : "";
  const svgSize = Math.round(size * 0.56);
  return L.divIcon({
    className: "towz-truck",
    html: `<div style="position:relative;width:${size}px;height:${size}px;transform:translate(-50%,-50%)">
      ${rings}
      <div style="position:relative;z-index:2;width:${size}px;height:${size}px;border-radius:999px;background:${color};display:flex;align-items:center;justify-content:center;box-shadow:0 4px 14px ${color}80;border:3px solid ${color}40;${pulseCls}">
        <svg width="${svgSize}" height="${svgSize}" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18h-5"/><path d="M14 9h4l4 4v4a1 1 0 0 1-1 1h-2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg>
      </div>
    </div>`,
    iconSize: [size, size],
    iconAnchor: [0, 0],
  });
}

function pinAB(label: string, color: string) {
  return L.divIcon({
    className: "",
    html: `<div style="position:relative;display:flex;flex-direction:column;align-items:center;transform:translate(-50%,-100%)">
      <div style="position:relative;width:28px;height:28px;z-index:2">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="${color}" stroke="${color}" stroke-width="1.5"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3" fill="#16181d"/></svg>
      </div>
      <div style="position:absolute;top:4px;left:50%;transform:translateX(-50%);z-index:3;font-weight:bold;font-size:11px;color:#16181d;font-family:sans-serif">${label}</div>
    </div>`,
    iconSize: [28, 28],
    iconAnchor: [0, 0],
  });
}

/* ========== Componente ========== */
export default function MapaFlotilla({
  usuario: _usuario,
  unidades,
  operadores,
}: MapaFlotillaProps): React.JSX.Element {
  const mapRef = useRef<L.Map | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const unidadLayersRef = useRef<Map<string, L.Marker>>(new Map());
  const unidadEstatusRef = useRef<Map<string, string>>(new Map());
  const rutaLayersRef = useRef<L.LayerGroup | null>(null);
  const pinLayersRef = useRef<L.LayerGroup | null>(null);

  const [enfoqueUnidad, setEnfoqueUnidad] = useState<UnidadFlotilla | null>(null);
  const [ordenActiva, setOrdenActiva] = useState<Orden | null>(null);
  const [unidadesVivas, setUnidadesVivas] = useState<UnidadFlotilla[]>(unidades);
  /* Viajes ACTIVOS de toda la flotilla (vista general): tramos + pines A/B
     visibles SIN tener que enfocar cada unidad — como la vista de TOWZ Central */
  const [viajesActivos, setViajesActivos] = useState<{ unidad: UnidadFlotilla; orden: Orden }[]>([]);
  const viajesLayersRef = useRef<L.LayerGroup | null>(null);

  /* Sincronizar unidades iniciales */
  useEffect(() => {
    setUnidadesVivas(unidades);
  }, [unidades]);

  /* Inicializar mapa */
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      zoomControl: false,
      attributionControl: false,
    });
    L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: 19 }).addTo(map);
    containerRef.current.classList.add("towz-mapa-duocromo");
    L.control.attribution({ position: "bottomright", prefix: false }).addTo(map);

    /* Encuadre inicial Monterrey */
    map.fitBounds(
      L.latLngBounds([
        [25.9, -100.45],
        [25.55, -100.05],
      ]),
      { padding: [20, 20], maxZoom: 14 }
    );

    rutaLayersRef.current = L.layerGroup().addTo(map);
    pinLayersRef.current = L.layerGroup().addTo(map);
    viajesLayersRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => map.invalidateSize()) : null;
    if (containerRef.current) ro?.observe(containerRef.current);
    window.addEventListener("resize", () => map.invalidateSize());

    return () => {
      ro?.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  /* Suscripción realtime unidad_ping */
  useEffect(() => {
    const unsub = realtime.suscribir((msg) => {
      if (msg.tipo !== "unidad_ping") return;
      const p = msg.payload as { id: string; lat: number; lng: number; velocidad_kmh?: number; ultimo_ping_ts?: string };
      setUnidadesVivas((prev) =>
        prev.map((u) =>
          u.id === p.id
            ? { ...u, lat: p.lat, lng: p.lng, velocidad_kmh: p.velocidad_kmh, ultimo_ping_ts: p.ultimo_ping_ts }
            : u
        )
      );
    });
    return unsub;
  }, []);

  /* Cargar viajes ACTIVOS de toda la flotilla (para pintar tramos en general) */
  useEffect(() => {
    let cancelado = false;
    const ids = unidades.map((u) => u.id);
    if (ids.length === 0) { setViajesActivos([]); return; }
    void db.ordenes.listarPorUnidades(ids).then((ords) => {
      if (cancelado) return;
      const activas = ords.filter((o) => !["completada", "liquidada", "cancelada"].includes(o.estatus));
      setViajesActivos(
        activas
          .map((o) => ({ unidad: unidades.find((u) => u.id === o.unidad_id), orden: o }))
          .filter((v): v is { unidad: UnidadFlotilla; orden: Orden } => v.unidad != null)
      );
    }).catch(() => { if (!cancelado) setViajesActivos([]); });
    return () => { cancelado = true; };
  }, [unidades]);

  /* Pintar TRAMOS de los viajes activos en la vista general: recorrido gris,
     restante amarillo (punteado para distinguirlo del modo enfoque), pines
     A (origen, rojo) y B (destino, verde). En modo enfoque manda la ruta del
     panel de detalle y esta capa se oculta */
  useEffect(() => {
    const g = viajesLayersRef.current;
    if (!g) return;
    g.clearLayers();
    if (enfoqueUnidad) return;
    for (const { unidad, orden } of viajesActivos) {
      if (orden.ruta_recorrida_coords && orden.ruta_recorrida_coords.length > 1) {
        L.polyline(orden.ruta_recorrida_coords.map((c) => [c[0], c[1]] as [number, number]),
          { color: "#525252", weight: 4, opacity: 0.9 }).addTo(g);
      }
      const restante: [number, number][] = orden.ruta_restante_coords && orden.ruta_restante_coords.length > 1
        ? orden.ruta_restante_coords.map((c) => [c[0], c[1]] as [number, number])
        : unidad.lat != null && unidad.lng != null
          ? [[unidad.lat, unidad.lng], [orden.destino_lat, orden.destino_lng]]
          : [];
      if (restante.length > 1) {
        L.polyline(restante, { color: "#FACC15", weight: 4, opacity: 0.85, dashArray: "1 7" }).addTo(g);
      }
      L.marker([orden.origen_lat, orden.origen_lng], { icon: pinAB("A", "#EF4444"), interactive: false }).addTo(g);
      L.marker([orden.destino_lat, orden.destino_lng], { icon: pinAB("B", "#22C55E"), interactive: false }).addTo(g);
    }
  }, [viajesActivos, enfoqueUnidad]);

  /* Dibujar / actualizar marcadores de unidades */
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const vivos = new Set<string>();
    const layers = unidadLayersRef.current;
    const estatusMap = unidadEstatusRef.current;

    for (const u of unidadesVivas) {
      if (enfoqueUnidad && u.id !== enfoqueUnidad.id) continue; // modo enfoque: solo la seleccionada
      if (u.lat == null || u.lng == null) continue;

      vivos.add(u.id);
      let m = layers.get(u.id);
      const estatusActual = estatusMap.get(u.id);
      if (!m) {
        m = L.marker([u.lat, u.lng], {
          icon: unidadIcon(u.estatus_operativo),
          zIndexOffset: 100,
        })
          .on("click", () => activarEnfoque(u))
          .addTo(map);
        layers.set(u.id, m);
        estatusMap.set(u.id, u.estatus_operativo);
      } else {
        m.setLatLng([u.lat, u.lng]);
        if (estatusActual !== u.estatus_operativo) {
          m.setIcon(unidadIcon(u.estatus_operativo));
          estatusMap.set(u.id, u.estatus_operativo);
        }
      }
    }

    /* Eliminar marcadores que ya no aplican */
    layers.forEach((m, id) => {
      if (!vivos.has(id)) {
        m.remove();
        layers.delete(id);
        estatusMap.delete(id);
      }
    });
  }, [unidadesVivas, enfoqueUnidad]);

  /* Activar enfoque: buscar orden activa y centrar */
  const activarEnfoque = useCallback(async (u: UnidadFlotilla) => {
    setEnfoqueUnidad(u);
    const ordenes = await db.ordenes.listarPorUnidades([u.id]);
    const activa = ordenes.find(
      (o) => !["completada", "liquidada", "cancelada"].includes(o.estatus)
    );
    setOrdenActiva(activa ?? null);

    const map = mapRef.current;
    if (!map) return;

    if (activa) {
      const pts: L.LatLngExpression[] = [];
      if (activa.ruta_recorrida_coords?.length) {
        pts.push(...activa.ruta_recorrida_coords.map((c) => [c[0], c[1]] as [number, number]));
      }
      if (activa.ruta_restante_coords?.length) {
        pts.push(...activa.ruta_restante_coords.map((c) => [c[0], c[1]] as [number, number]));
      }
      pts.push([activa.origen_lat, activa.origen_lng]);
      pts.push([activa.destino_lat, activa.destino_lng]);
      if (u.lat != null && u.lng != null) pts.push([u.lat, u.lng]);

      map.fitBounds(L.latLngBounds(pts), {
        paddingTopLeft: [20, 80],
        paddingBottomRight: [380, 20],
        maxZoom: 16,
        animate: true,
      });
    } else if (u.lat != null && u.lng != null) {
      map.flyTo([u.lat, u.lng], 15, { duration: 1.2 });
    }
  }, []);

  /* Dibujar rutas y pines A/B en modo enfoque */
  useEffect(() => {
    const rutaGroup = rutaLayersRef.current;
    const pinGroup = pinLayersRef.current;
    if (!rutaGroup || !pinGroup) return;
    rutaGroup.clearLayers();
    pinGroup.clearLayers();

    if (!enfoqueUnidad || !ordenActiva) return;

    const o = ordenActiva;

    // Tramo recorrido en gris
    if (o.ruta_recorrida_coords && o.ruta_recorrida_coords.length > 1) {
      L.polyline(
        o.ruta_recorrida_coords.map((c) => [c[0], c[1]] as [number, number]),
        { color: "#525252", weight: 4, opacity: 0.9 }
      ).addTo(rutaGroup);
    }

    // Tramo restante en amarillo
    if (o.ruta_restante_coords && o.ruta_restante_coords.length > 1) {
      L.polyline(
        o.ruta_restante_coords.map((c) => [c[0], c[1]] as [number, number]),
        { color: "#FACC15", weight: 4, opacity: 0.95 }
      ).addTo(rutaGroup);
    }

    // Pin A rojo en origen
    L.marker([o.origen_lat, o.origen_lng], {
      icon: pinAB("A", "#EF4444"),
      interactive: false,
    }).addTo(pinGroup);

    // Pin B verde en destino
    L.marker([o.destino_lat, o.destino_lng], {
      icon: pinAB("B", "#22C55E"),
      interactive: false,
    }).addTo(pinGroup);
  }, [enfoqueUnidad, ordenActiva]);

  const salirEnfoque = useCallback(() => {
    setEnfoqueUnidad(null);
    setOrdenActiva(null);
    const map = mapRef.current;
    if (!map) return;
    // Restaurar vista general
    const coords = unidadesVivas
      .filter((u) => u.lat != null && u.lng != null)
      .map((u) => [u.lat!, u.lng!] as [number, number]);
    if (coords.length > 0) {
      map.fitBounds(L.latLngBounds(coords), { padding: [40, 40], maxZoom: 14 });
    } else {
      map.fitBounds(
        L.latLngBounds([
          [25.9, -100.45],
          [25.55, -100.05],
        ]),
        { padding: [20, 20] }
      );
    }
  }, [unidadesVivas]);

  const operadorDeUnidad = useMemo(() => {
    if (!enfoqueUnidad?.operador_actual_id) return null;
    return operadores.find((op) => op.id === enfoqueUnidad.operador_actual_id) ?? null;
  }, [enfoqueUnidad, operadores]);

  return (
    <div className="relative w-full h-full flex">
      <style>{`
        @keyframes towz-pulse-k {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: 0.72; transform: scale(1.1); }
        }
      `}</style>
      {/* Mapa */}
      <div ref={containerRef} className="flex-1 h-full" style={{ background: "#16181d" }} />

      {/* Panel derecho flotante en modo enfoque */}
      {enfoqueUnidad && (
        <div className="absolute top-5 right-5 bottom-5 w-[340px] max-w-[calc(100%-40px)] rounded-3xl bg-neutral-900/95 border border-neutral-800 flex flex-col overflow-hidden z-[500] shadow-2xl">
          {/* Header */}
          <div className="flex items-center justify-between p-4 border-b border-neutral-800">
            <h3 className="text-white font-bold text-sm flex items-center gap-2">
              <Truck className="size-4 text-[#FF6B00]" />
              {formatTituloTowz("detalle de unidad")}
            </h3>
            <button
              onClick={salirEnfoque}
              className="text-neutral-400 hover:text-white transition"
            >
              <X className="size-5" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto towz-noscroll p-4 space-y-3">
            {/* Mini-tarjeta cronología */}
            {ordenActiva && (
              <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-3 space-y-2">
                <h4 className="text-white font-medium text-xs flex items-center gap-2">
                  <Clock className="size-3 text-[#FF6B00]" />
                  {formatTituloTowz("cronología del servicio")}
                </h4>
                <div className="space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="text-neutral-500">{formatTituloTowz("canal")}</span>
                    <span className="text-white capitalize">{ordenActiva.canal_origen.replace(/_/g, " ")}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-neutral-500">{formatTituloTowz("solicitud")}</span>
                    <span className="text-white">{formatFecha(ordenActiva.ts_solicitud)}</span>
                  </div>
                  {ordenActiva.ts_aceptacion && (
                    <div className="flex justify-between">
                      <span className="text-neutral-500">{formatTituloTowz("aceptación")}</span>
                      <span className="text-white">{formatFecha(ordenActiva.ts_aceptacion)}</span>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Tarjeta unidad + operador */}
            <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-3 space-y-2">
              <h4 className="text-white font-medium text-xs flex items-center gap-2">
                <Truck className="size-3 text-[#FF6B00]" />
                {formatTituloTowz("unidad y operador")}
              </h4>
              <div className="space-y-1 text-xs">
                <div className="flex justify-between">
                  <span className="text-neutral-500">{formatTituloTowz("placas")}</span>
                  <span className="text-white font-mono">{enfoqueUnidad.placas}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-neutral-500">{formatTituloTowz("núm. económico")}</span>
                  <span className="text-white">{enfoqueUnidad.numero_economico}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-neutral-500">{formatTituloTowz("tipo")}</span>
                  <span className="text-white">{enfoqueUnidad.tipo_unidad_clave}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-neutral-500">{formatTituloTowz("estatus")}</span>
                  <span className="text-white capitalize">{enfoqueUnidad.estatus_operativo.replace(/_/g, " ")}</span>
                </div>
                {operadorDeUnidad && (
                  <>
                    <div className="border-t border-neutral-800 my-1" />
                    <div className="flex justify-between">
                      <span className="text-neutral-500 flex items-center gap-1">
                        <User className="size-3" /> {formatTituloTowz("operador")}
                      </span>
                      <span className="text-white">{operadorDeUnidad.nombre_pila}</span>
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* Cliente protegido */}
            {ordenActiva && (
              <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-3 space-y-2">
                <h4 className="text-white font-medium text-xs flex items-center gap-2">
                  <User className="size-3 text-[#FF6B00]" />
                  {formatTituloTowz("cliente")}
                </h4>
                <div className="flex items-center gap-2 text-xs text-neutral-400">
                  <PhoneOff className="size-3" />
                  <span>{formatTituloTowz("datos protegidos — solo nombre visible")}</span>
                </div>
                <p className="text-white text-xs">
                  {formatTituloTowz("solicitud recibida vía")}{" "}
                  <span className="capitalize">{ordenActiva.canal_origen.replace(/_/g, " ")}</span>
                </p>
              </div>
            )}

            {/* Ubicaciones */}
            {ordenActiva && (
              <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-3 space-y-2">
                <h4 className="text-white font-medium text-xs flex items-center gap-2">
                  <Navigation className="size-3 text-[#FF6B00]" />
                  {formatTituloTowz("ubicaciones")}
                </h4>
                <div className="space-y-2 text-xs">
                  <div className="flex items-start gap-2">
                    <MapPin className="size-3 text-red-500 mt-0.5 shrink-0" />
                    <div>
                      <p className="text-white font-medium">{formatTituloTowz("origen [a]")}</p>
                      <p className="text-neutral-400">{ordenActiva.origen_direccion}</p>
                      <p className="text-neutral-500 font-mono">{formatCoords(ordenActiva.origen_lat, ordenActiva.origen_lng)}</p>
                    </div>
                  </div>
                  <div className="flex items-start gap-2">
                    <MapPin className="size-3 text-green-500 mt-0.5 shrink-0" />
                    <div>
                      <p className="text-white font-medium">{formatTituloTowz("destino [b]")}</p>
                      <p className="text-neutral-400">{ordenActiva.destino_direccion}</p>
                      <p className="text-neutral-500 font-mono">{formatCoords(ordenActiva.destino_lat, ordenActiva.destino_lng)}</p>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {!ordenActiva && (
              <p className="text-neutral-400 text-xs text-center py-4">
                {formatTituloTowz("esta unidad no tiene una orden activa en este momento.")}
              </p>
            )}
          </div>

          <div className="p-4 border-t border-neutral-800">
            <Button
              onClick={salirEnfoque}
              className="w-full bg-neutral-800 text-white hover:bg-neutral-700 rounded-xl h-12 font-medium"
            >
              {formatTituloTowz("salir del enfoque")}
            </Button>
          </div>
        </div>
      )}

      {/* Leyenda de estatus (solo cuando no hay enfoque) */}
      {!enfoqueUnidad && (
        <div className="absolute bottom-5 left-5 rounded-2xl bg-neutral-900/95 border border-neutral-800 p-3 space-y-2 z-[400] max-w-[220px]">
          <p className="text-white text-xs font-bold">{formatTituloTowz("estatus de unidades")}</p>
          {viajesActivos.length > 0 && (
            <p className="text-[#FACC15] text-xs font-semibold border border-yellow-500/30 bg-yellow-500/10 rounded-lg px-2 py-1">
              {viajesActivos.length === 1
                ? formatTituloTowz("1 viaje activo en curso")
                : formatTituloTowz(`${viajesActivos.length} viajes activos en curso`)}
            </p>
          )}
          <div className="space-y-1.5">
            {[
              { color: "#FF6B00", label: "Disponible" },
              { color: "#FACC15", label: "En Ruta Origen" },
              { color: "#22C55E", label: "En Ruta Destino" },
              { color: "#EF4444", label: "Pausa / Falla" },
              { color: "#525252", label: "Desconectado" },
            ].map((item) => (
              <div key={item.label} className="flex items-center gap-2 text-xs">
                <span className="size-3 rounded-full shrink-0" style={{ background: item.color }} />
                <span className="text-neutral-300">{item.label}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
