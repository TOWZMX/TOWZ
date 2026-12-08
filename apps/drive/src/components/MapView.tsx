import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { TILE_URL, TILE_ATRIBUCION } from "../utils/mapConfig";

export type LatLng = { lat: number; lng: number };

// Capa de tiles centralizada en src/utils/mapConfig.ts (proveedor genérico
// temporal: OpenStreetMap — al decidir Google Maps u otro se cambia solo ahí)

// Pin limpio: sin globo de texto (la dirección vive en los botones de la interfaz)
function pinIcon(color: string, radar = false) {
  // Los anillos nacen en la PUNTA del pin (top:100% del envoltorio = el punto exacto
  // seleccionado sobre el suelo), no en la cabeza del pin
  const rings = radar
    ? `<div class="towz-radar-ring" style="border-color:${color};top:100%"></div><div class="towz-radar-ring towz-radar-ring--2" style="border-color:${color};top:100%"></div>`
    : "";
  return L.divIcon({
    className: "",
    html: `<div style="position:relative;display:flex;flex-direction:column;align-items:center;transform:translate(-50%,-100%)">
      <div style="position:relative;width:26px;height:26px;z-index:2">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="${color}" stroke="${color}" stroke-width="1.5"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3" fill="#16181d"/></svg>
      </div>
      ${rings}
    </div>`,
    iconSize: [26, 26],
    iconAnchor: [0, 0],
  });
}

function truckIcon(color = "#FF6B00", radar = false, size = 38) {
  const rings = radar
    ? `<div class="towz-radar-ring" style="border-color:${color};position:absolute;top:50%;left:50%"></div><div class="towz-radar-ring towz-radar-ring--2" style="border-color:${color};position:absolute;top:50%;left:50%"></div>`
    : "";
  const svg = Math.round(size * 0.53);
  const borde = size >= 38 ? 4 : 3;
  return L.divIcon({
    className: "towz-truck", // transición CSS: movimiento suavizado en cada ping de ubicación
    html: `<div style="position:relative;width:${size}px;height:${size}px;transform:translate(-50%,-50%)">
      ${rings}
      <div class="towz-truck-rot" style="position:relative;z-index:2;width:${size}px;height:${size}px;border-radius:999px;background:${color};display:flex;align-items:center;justify-content:center;box-shadow:0 6px 20px ${color}80;border:${borde}px solid ${color}40;transition:transform .6s linear">
        <svg width="${svg}" height="${svg}" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18h-5"/><path d="M14 9h4l4 4v4a1 1 0 0 1-1 1h-2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg>
      </div>
    </div>`,
    iconSize: [size, size],
    iconAnchor: [0, 0],
  });
}

/* Marcador de NAVEGACIÓN: flecha/triángulo estilo puntero GPS (naranja #FF6B00
   con borde oscuro). El SVG apunta hacia ARRIBA (= dirección de viaje en
   heading-up); el envoltorio .towz-truck-rot recibe la contra-rotación con
   transición suave (misma clase que el camión) */
function flechaNavIcon(color = "#FF6B00", size = 44) {
  const svg = Math.round(size * 0.62);
  return L.divIcon({
    className: "towz-truck", // misma transición CSS de movimiento suavizado
    html: `<div style="position:relative;width:${size}px;height:${size}px;transform:translate(-50%,-50%)">
      <div class="towz-truck-rot" style="position:relative;z-index:2;width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;transition:transform .6s linear;filter:drop-shadow(0 4px 10px ${color}80)">
        <svg width="${svg}" height="${svg}" viewBox="0 0 24 24"><path d="M12 2 L20 21 L12 16.4 L4 21 Z" fill="${color}" stroke="#16181d" stroke-width="2" stroke-linejoin="round"/></svg>
      </div>
    </div>`,
    iconSize: [size, size],
    iconAnchor: [0, 0],
  });
}

// Grúa de muestra en búsqueda: mini, sin círculo permanente; parpadea UNA vez al aparecer
function gruaFantasmaIcon() {
  return L.divIcon({
    className: "towz-grua-fantasma",
    html: `<div style="position:relative;width:19px;height:19px;transform:translate(-50%,-50%);transition:opacity 1s ease">
      <div class="towz-blink-ring"></div>
      <div style="position:relative;z-index:2;width:19px;height:19px;border-radius:999px;background:#FF6B00;display:flex;align-items:center;justify-content:center;box-shadow:0 3px 10px #FF6B0080;border:2px solid #FF6B0040">
        <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18h-5"/><path d="M14 9h4l4 4v4a1 1 0 0 1-1 1h-2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/></svg>
      </div>
    </div>`,
    iconSize: [19, 19],
    iconAnchor: [0, 0],
  });
}

export default function MapView({
  center = [25.67, -100.31] as [number, number],
  zoom = 13,
  origen,
  destino,
  truck,
  gruas = null,
  follow = null,
  onVista = null,
  fitInstantaneo = false,
  routeColor,
  sinEtiquetas = false,
  bloqueado = false,
  flechaDoble = false,
  route,
  route2 = null,
  route2Color = null,
  radarOrigen = false,
  animarRuta = false,
  truckColor = "#FF6B00",
  truckRadar = false,
  truckRotation = 0,
  flechaNav = false,
  fly = null,
  zoomFollow = 18,
  zoomManual = null,
  onExplorar = null,
  fitTick = 0,
  padBottom,
  padBottomFrac,
  padTop = 70,
  fitMaxZoom = 15,
  fineTune = 0,
  autoFit = true,
  pinOffset = false,
  onTap,
  interactivo = true,
}: {
  center?: [number, number];
  zoom?: number;
  origen?: (LatLng & { texto: string }) | null;
  destino?: (LatLng & { texto: string }) | null;
  truck?: LatLng | null;
  gruas?: { id: string; lat: number; lng: number; opacidad?: number }[] | null;
  follow?: LatLng | null;
  onVista?: ((center: [number, number], zoom: number) => void) | null; // reporta el encuadre actual (transición sin brinco)
  fitInstantaneo?: boolean; // encuadre de ruta SIN animación
  routeColor?: string;
  sinEtiquetas?: boolean; // true (navegación): tiles SIN nombres de calle (TILE_URL_SIN_ETIQUETAS)
  bloqueado?: boolean; // true (navegación): mapa SIN manipulación directa (solo botones −/+ y viaje completo)
  flechaDoble?: boolean; // true (navegación): la flecha de navegación se dibuja al 200% (44 → 88px)
  route?: LatLng[] | null;
  route2?: LatLng[] | null; // segundo tramo PUNTEADO (vista global: origen→destino mientras el chofer llega)
  route2Color?: string | null;
  radarOrigen?: boolean;
  animarRuta?: boolean;
  truckColor?: string;
  truckRadar?: boolean;
  truckRotation?: number; // contra-rotación del ícono del camión/flecha (heading-up: siempre apunta hacia arriba)
  flechaNav?: boolean; // true (navOrigen/navDestino): el marcador es una FLECHA de navegación en vez del camión
  fly?: { center: [number, number]; zoom: number } | null;
  zoomFollow?: number; // zoom del seguimiento al conductor (18 = segundo nivel más cercano; 19 es el máximo)
  zoomManual?: number | null; // zoom elegido por el conductor (píldora −/+) mientras EXPLORA (follow pausado)
  onExplorar?: (() => void) | null; // el conductor movió la vista a mano (pan o zoom): pausar el follow y ofrecer recentrar
  fitTick?: number;
  padBottom?: number;
  padBottomFrac?: number;
  padTop?: number;
  fitMaxZoom?: number; // tope de zoom del encuadre automático (vista global: más cerca para aprovechar la zona libre)
  fineTune?: number;
  autoFit?: boolean;
  pinOffset?: boolean;
  onTap?: (p: LatLng) => void;
  interactivo?: boolean; // false: solo representación (sin arrastrar, sin zoom, sin gestos)
}) {
  const ref = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layersRef = useRef<L.LayerGroup | null>(null);
  const rutasRef = useRef<L.Path[]>([]); // líneas de ruta vivas (grosor constante en zoom)
  const panRef = useRef(0); // desplazamiento ya aplicado (para recalcular sin acumular)
  const suprimirZoomRef = useRef(false); // true durante un setZoom/setView programático (no es exploración)
  const onExplorarRef = useRef(onExplorar);
  useEffect(() => { onExplorarRef.current = onExplorar; }, [onExplorar]);

  /* ===== Centro establecido de la zona libre (calibrable) =====
     El pin se coloca en el punto medio de la franja entre el margen superior
     (padTop) y el panel inferior (padBottomFrac del alto del mapa), más un
     ajuste fino en píxeles (fineTune). Positivo = más abajo. */
  const aplicarOffset = () => {
    const map = mapRef.current;
    if (!map || !pinOffset) return;
    const H = map.getSize().y;
    const pb = padBottomFrac != null ? Math.round(H * padBottomFrac) : (padBottom ?? 280);
    const midY = padTop + (H - padTop - pb) / 2 + fineTune;
    const objetivo = Math.round(H / 2 - midY);
    const delta = objetivo - panRef.current;
    if (delta !== 0) map.panBy([0, delta], { animate: false });
    panRef.current = objetivo;
  };

  useEffect(() => {
    if (!ref.current || mapRef.current) return;
    const manipulable = interactivo && !bloqueado; // bloqueado (navegación, seguridad): NINGÚN gesto directo
    const map = L.map(ref.current, {
      zoomControl: false, attributionControl: false,
      zoomSnap: 0.5, zoomDelta: 0.5, // zoom fraccionario (navegación a 17.5, estilo Google Maps)
      wheelPxPerZoomLevel: 120,
      dragging: manipulable, scrollWheelZoom: manipulable, doubleClickZoom: manipulable,
      touchZoom: manipulable, boxZoom: manipulable, keyboard: manipulable,
    }).setView(center, zoom);
    // Tiles centralizadas (mapConfig.ts): TODAS las pantallas usan TILE_URL.
    // v15: el esquema DUOCROMÁTICO cálido (towz-mapa-duocromo, index.css) se
    // aplica SIEMPRE, en TODAS las vistas con mapa (no solo navegación), para
    // que el mapa se vea IDÉNTICO al de la app cliente (misma clase y filtro).
    // La capa "sin etiquetas" de terceros resultó inestable y dejaba el mapa
    // negro; cuando se decida el proveedor definitivo (Google/Mapbox), aquí se
    // cambiará a su estilo sin etiquetas.
    L.tileLayer(TILE_URL, { attribution: TILE_ATRIBUCION, maxZoom: 19 }).addTo(map);
    ref.current.classList.add("towz-mapa-duocromo");
    void sinEtiquetas; // prop conservada por compatibilidad (v15: filtro siempre)
    L.control.attribution({ position: "bottomright", prefix: false }).addTo(map);
    layersRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    // GROSOR CONSTANTE de la línea de ruta: durante la animación de zoom Leaflet
    // ESCALA los vectores con CSS (la línea se ve gruesa/pixelada un momento).
    // Solución: la línea se OCULTA al iniciar el zoom y reaparece al terminar,
    // ya redibujada con su grosor exacto — su grosor nunca cambia.
    map.on("zoomstart", () => {
      rutasRef.current.forEach(p => { const el = p.getElement() as HTMLElement | undefined; if (el) el.style.visibility = "hidden"; });
    });
    map.on("zoomend", () => {
      rutasRef.current.forEach(p => { const el = p.getElement() as HTMLElement | undefined; if (el) el.style.visibility = "visible"; });
    });
    // Reporta el encuadre actual al moverse: la siguiente pantalla hereda esta vista
    map.on("moveend", () => onVista?.([map.getCenter().lat, map.getCenter().lng], map.getZoom()));
    /* EXPLORACIÓN manual (v4): un ARRASTRE del conductor siempre es exploración
       (Leaflet no dispara "dragstart" en los paneos programáticos del follow).
       El ZOOM manual (pellizco/rueda/doble toque) también es exploración, pero
       los setZoom/setView PROGRAMÁTICOS del follow se envuelven con suprimirZoomRef
       (son síncronos con animate:false) para NO confundirlos con un gesto manual. */
    map.on("dragstart", () => onExplorarRef.current?.());
    map.on("zoomstart", () => { if (!suprimirZoomRef.current) onExplorarRef.current?.(); });
    // Pin inicial en el centro en píxeles de la zona libre
    setTimeout(() => { map.invalidateSize(); aplicarOffset(); }, 200);
    // El lienzo overscan cambia de tamaño al rotar la pantalla / redimensionar:
    // Leaflet recalcula su área real y carga tiles en toda la nueva superficie.
    // v7 (cobertura en TODAS las pantallas): ResizeObserver sobre el contenedor
    // real del lienzo (no solo window.resize) + orientationchange — así el mapa
    // cubre toda el área visible también ANTES del viaje (MapaPrincipal) y tras
    // cualquier cambio de layout (crossfade, tarjeta de escritorio, teclado)
    const alRedimensionar = () => { map.invalidateSize(); };
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(alRedimensionar) : null;
    if (ref.current) ro?.observe(ref.current);
    window.addEventListener("resize", alRedimensionar);
    window.addEventListener("orientationchange", alRedimensionar);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", alRedimensionar);
      window.removeEventListener("orientationchange", alRedimensionar);
      map.remove(); mapRef.current = null;
    };
  }, []);

  // Recalibración en vivo (modo ?ajuste=1): el centro se mueve sin recargar
  useEffect(() => { aplicarOffset(); }, [padTop, padBottomFrac, fineTune, pinOffset]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !onTap) return;
    const handler = (e: L.LeafletMouseEvent) => onTap({ lat: e.latlng.lat, lng: e.latlng.lng });
    map.on("click", handler);
    return () => { map.off("click", handler); };
  }, [onTap]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !fly) return;
    let target = L.latLng(fly.center[0], fly.center[1]);
    if (pinOffset) {
      // El vuelo va DIRECTO al centro ajustado: el pin aterriza exactamente en el
      // centro establecido de la zona libre, en una sola animación suave (sin saltos)
      const H = map.getSize().y;
      const pb = padBottomFrac != null ? Math.round(H * padBottomFrac) : (padBottom ?? 280);
      const midY = padTop + (H - padTop - pb) / 2 + fineTune;
      const p = map.project(target, fly.zoom);
      target = map.unproject(L.point(p.x, p.y - midY + H / 2), fly.zoom);
      panRef.current = Math.round(H / 2 - midY);
    }
    map.flyTo(target, fly.zoom, { duration: 2.6 });
  }, [fly, pinOffset, padTop, padBottomFrac, fineTune]);

  // Seguir al conductor: su ubicación es SIEMPRE el centro (se actualiza con cada ping).
  // El nivel de seguimiento es el SEGUNDO ZOOM MÁS CERCANO (18; el máximo es 19) —
  // se explora y define con la píldora de zoom de navegación (zoomFollow)
  const siguiendoRef = useRef(false);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!follow) { siguiendoRef.current = false; return; }
    if (!siguiendoRef.current) {
      siguiendoRef.current = true;
      // Entrada al seguimiento SIN vuelo animado: salto instantáneo (la transición
      // búsqueda → tracking se presenta con un fundido que cubre el corte — el flyTo
      // de 1.2s se veía mal: el mapa volaba y el zoom brincaba por la interfaz)
      suprimirZoomRef.current = true;
      map.setView([follow.lat, follow.lng], zoomFollow, { animate: false });
      suprimirZoomRef.current = false;
    } else {
      // el seguimiento SIEMPRE mantiene su nivel (suprimido: no es exploración manual).
      // El zoom de la PÍLDORA se ancla al vehículo: setView con su posición — el
      // ícono no se sale del centro y el follow NO se pausa (no hay "explorando")
      if (map.getZoom() !== zoomFollow) {
        suprimirZoomRef.current = true;
        map.setView([follow.lat, follow.lng], zoomFollow, { animate: false });
        suprimirZoomRef.current = false;
      }
      // Paneo INSTANTÁNEO en cada ping: el paneo animado de Leaflet peleaba con la
      // transición CSS del marcador (al terminar el paneo, Leaflet recolocaba el
      // marcador y su transición lo lanzaba volando por la interfaz). Así el mapa
      // se queda pegado a la grúa y la transición CSS del icono da la suavidad
      map.panTo([follow.lat, follow.lng], { animate: false });
    }
  }, [follow, zoomFollow]);

  // Zoom MANUAL del conductor (píldora −/+ mientras explora, follow pausado):
  // se aplica al mapa con supresión (la píldora YA marcó la exploración en Home)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || zoomManual == null || follow) return;
    if (map.getZoom() !== zoomManual) {
      suprimirZoomRef.current = true;
      map.setZoom(zoomManual);
      suprimirZoomRef.current = false;
    }
  }, [zoomManual, follow]);

  // Reencuadre manual de la ruta completa (botón de distancia/precio durante el viaje)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !fitTick) return;
    const pts = route && route.length > 1
      ? route
      : (origen && destino ? [origen, destino] : null);
    if (!pts) return;
    const pb = padBottomFrac != null
      ? Math.round(map.getSize().y * padBottomFrac)
      : (padBottom ?? 280);
    map.flyToBounds(L.latLngBounds(pts.map(p => [p.lat, p.lng] as [number, number])), {
      paddingTopLeft: [20, padTop],
      paddingBottomRight: [20, pb],
      maxZoom: 15,
      duration: 1.2,
    });
  }, [fitTick]);

  useEffect(() => {
    const layers = layersRef.current;
    const map = mapRef.current;
    if (!layers || !map) return;
    layers.clearLayers();
    rutasRef.current = [];

    // Verde en confirmación de entrega: todos los iconos del mapa cambian de color
    const ok = truckColor !== "#FF6B00" ? truckColor : null;
    if (origen) L.marker([origen.lat, origen.lng], { icon: pinIcon(ok ?? "#ef4444", radarOrigen || !!ok), interactive: false }).addTo(layers);
    if (destino) L.marker([destino.lat, destino.lng], { icon: pinIcon(ok ?? "#22c55e"), interactive: false }).addTo(layers);

    // Padding inferior medido sobre el tamaño REAL del mapa (no de la ventana):
    // la zona libre es la mitad superior; el trayecto se centra en ella
    const pb = padBottomFrac != null
      ? Math.round(map.getSize().y * padBottomFrac)
      : (padBottom ?? (onTap ? 620 : 280));

    if (route && route.length > 1) {
      // La línea de la ruta SIEMPRE conserva su color establecido (amarillo precaución
      // en tracking) aunque la grúa cambie a verde en movimiento
      rutasRef.current.push(L.polyline(route.map(p => [p.lat, p.lng] as [number, number]), {
        color: routeColor ?? "#FF6B00", weight: 4, dashArray: animarRuta ? "10 10" : undefined,
        opacity: 0.95, className: animarRuta ? "towz-route-anim" : "",
      }).addTo(layers));
      // Segundo tramo PUNTEADO (mismo color, más tenue): en la vista global del camino
      // faltante muestra origen→destino mientras el chofer aún va por el cliente
      if (route2 && route2.length > 1) {
        rutasRef.current.push(L.polyline(route2.map(p => [p.lat, p.lng] as [number, number]), {
          color: route2Color ?? routeColor ?? "#FF6B00", weight: 4, dashArray: "2 10",
          lineCap: "round", opacity: 0.75,
        }).addTo(layers));
      }
      // Zoom out: pines SIEMPRE dentro de la zona libre (margen 20px de bordes y elementos);
      // el encuadre considera AMBOS tramos (sólido + punteado)
      if (autoFit) {
        const todos = route2 && route2.length > 1 ? [...route, ...route2] : route;
        map.fitBounds(L.latLngBounds(todos.map(p => [p.lat, p.lng] as [number, number])), {
          paddingTopLeft: [20, padTop],
          paddingBottomRight: [20, pb],
          maxZoom: fitMaxZoom,
          animate: !fitInstantaneo,
        });
      }
    } else if (origen && destino) {
      rutasRef.current.push(L.polyline([[origen.lat, origen.lng], [destino.lat, destino.lng]], {
        color: "#FF6B00", weight: 3, dashArray: "8 8", opacity: 0.9,
      }).addTo(layers));
      if (autoFit) {
        map.fitBounds(L.latLngBounds([origen.lat, origen.lng], [destino.lat, destino.lng]), {
          paddingTopLeft: [20, padTop],
          paddingBottomRight: [20, pb],
          maxZoom: fitMaxZoom,
        });
      }
    }
    // Al afinar origen/destino el mapa se queda EXACTAMENTE donde el usuario lo posicionó
  }, [origen, destino, route, route2, radarOrigen, animarRuta, truckColor, truckRadar, padBottom, padBottomFrac, padTop, fitMaxZoom, autoFit]);

  // Grúa del conductor: marcador PERSISTENTE (no se recrea en cada ping).
  // En mapas ESTÁTICOS (vista global, compartido) la transición CSS desliza el
  // icono suavemente entre pings. En el mapa de SEGUIMIENTO (follow) la posición
  // ya llega suavizada a ~30fps desde Home — la transición CSS se APAGA ahí porque
  // su rezago fijo de 350ms a altas velocidades lanzaba el icono por la interfaz
  const truckRef = useRef<L.Marker | null>(null);
  const truckEstiloRef = useRef("");
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!truck) { truckRef.current?.remove(); truckRef.current = null; truckEstiloRef.current = ""; return; }
    const estilo = `${truckColor}|${truckRadar}|${flechaNav ? "flecha" : "camion"}|${flechaDoble ? "2x" : "1x"}`;
    // flechaDoble (v5): durante la navegación la flecha se dibuja al 200% (88px)
    const icono = () => flechaNav ? flechaNavIcon(truckColor, flechaDoble ? 88 : 44) : truckIcon(truckColor, truckRadar);
    if (!truckRef.current) {
      truckEstiloRef.current = estilo;
      truckRef.current = L.marker([truck.lat, truck.lng], { icon: icono(), interactive: false, zIndexOffset: 500 }).addTo(map);
    } else {
      truckRef.current.setLatLng([truck.lat, truck.lng]); // posición ya suavizada (30fps) o deslizada por CSS
      if (truckEstiloRef.current !== estilo) { // solo cambia de icono al cambiar color/radar/modo
        truckEstiloRef.current = estilo;
        truckRef.current.setIcon(icono());
      }
    }
    const el = truckRef.current.getElement();
    if (el) el.style.transition = follow ? "none" : ""; // seguimiento: sin transición CSS (llega suavizada)
    // Heading-up: contra-rotar el ícono del camión para que apunte SIEMPRE hacia arriba
    const rot = el?.querySelector(".towz-truck-rot") as HTMLElement | null;
    if (rot) rot.style.transform = `rotate(${truckRotation}deg)`;
  }, [truck, truckColor, truckRadar, follow, truckRotation, flechaNav, flechaDoble]);

  // Grúas de muestra: marcadores persistentes por id (parpadeo una vez, fade suave, avance lento)
  const gruasRef = useRef<globalThis.Map<string, L.Marker>>(new Map());
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const vivos = new Set<string>();
    for (const g of gruas ?? []) {
      vivos.add(g.id);
      let m = gruasRef.current.get(g.id);
      if (!m) {
        m = L.marker([g.lat, g.lng], { icon: gruaFantasmaIcon(), interactive: false }).addTo(map);
        gruasRef.current.set(g.id, m);
      } else {
        m.setLatLng([g.lat, g.lng]); // el CSS transition desliza suave sobre la calle
      }
      const inner = m.getElement()?.firstElementChild as HTMLElement | null;
      if (inner) inner.style.opacity = String(g.opacidad ?? 1);
    }
    gruasRef.current.forEach((m, id) => { if (!vivos.has(id)) { m.remove(); gruasRef.current.delete(id); } });
  }, [gruas]);

  // Fondo oscuro mientras cargan los tiles (coherente con el tema de la app)
  return <div ref={ref} className="w-full h-full" style={{ background: "#16181d" }} />;
}
