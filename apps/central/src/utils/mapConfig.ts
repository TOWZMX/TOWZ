/* ================= Configuración de mapas — TOWZ Cliente =================
   Proveedor genérico temporal — al decidir Google Maps u otro, cambiar solo
   aquí (y en Central/Drive). La misma TILE_URL deben usarla TOWZ Drive
   (src/utils/mapConfig.ts) y TOWZ Central (ver doc 04 del traspaso). */

// Tiles genéricas de OpenStreetMap (sin llave, servicio público de OSM)
export const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

// Atribución obligatoria de OpenStreetMap
export const TILE_ATRIBUCION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
