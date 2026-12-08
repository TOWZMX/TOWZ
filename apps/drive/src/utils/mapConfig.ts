/* ================= Configuración de mapas — TOWZ Drive =================
   Proveedor genérico temporal — al decidir Google Maps u otro, cambiar solo
   aquí (y en Central/Cliente). La misma TILE_URL deben usarla TOWZ Cliente
   (src/utils/mapConfig.ts) y TOWZ Central (ver doc 04 del traspaso). */

// Tiles genéricas de OpenStreetMap (sin llave, servicio público de OSM)
export const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

/* Tiles SIN etiquetas (calles sin nombre) para la navegación heading-up.
   OSM estándar trae los nombres horneados en el raster. La capa "sin etiquetas"
   de terceros (wmflabs) resultó INESTABLE (dejaba el mapa negro en navegación),
   así que NO se usa: la navegación muestra TILE_URL con el filtro duocromático
   CSS `towz-mapa-duocromo` (index.css). Se conserva esta constante solo como
   referencia para el proveedor definitivo (Google/Mapbox: estilo navigation
   sin etiquetas). */
export const TILE_URL_SIN_ETIQUETAS = "https://tiles.wmflabs.org/osm-no-labels/{z}/{x}/{y}.png";

// Atribución obligatoria de OpenStreetMap
export const TILE_ATRIBUCION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
