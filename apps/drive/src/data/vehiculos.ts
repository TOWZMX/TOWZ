/* =====================================================================================
   CATÁLOGOS DE VEHÍCULOS — TOWZ Drive (v9)

   ██████████████████████████████████████████████████████████████████████████████████
   █  HAY DOS CATÁLOGOS y la grúa asignada al viaje decide cuál se usa:             █
   █                                                                                 █
   █  · CIVIL (`vehiculos.json`, 871 renglones, México 1981-2026) → grúas TIPO A/B  █
   █    Cascada: marca → categoría → modelo → AÑO.                                   █
   █    5 categorías aprobadas por el cliente: Auto · Camioneta / SUV ·              █
   █    Deportivo / Exótico · Pickup Ligera / Recreativa · Comercial / Chasis / Van. █
   █                                                                                 █
   █  · INDUSTRIAL (`vehiculosIndustrial.json`, 229 renglones) → grúas TIPO C/D     █
   █    Cascada: marca → categoría/familia → modelo (SIN año; el año es texto        █
   █    opcional). Cada modelo trae `rodaje` y `peso` como texto informativo.        █
   █    6 familias: Camión de Carga / Tractocamión · Movimiento de Tierras ·         █
   █    Elevación e Izaje · Elevación de Personal · Pavimentación y Compactación ·   █
   █    Camioneta / Comercial Ligero.                                                █
   █                                                                                 █
   █  El tipo de grúa del viaje llega en `viaje.tipoGrua` ("A" | "B" | "C" | "D")   █
   █  — lo asigna TOWZ Central. REGLA: A/B = civil, C/D = industrial.                █
   █                                                                                 █
   █  ACTUALIZACIÓN: Central subirá los CSV fuente (traspaso/vehiculos_civil_        █
   █  fuente.csv y traspaso/vehiculos_industrial_fuente.csv) y escribirá estos       █
   █  JSON. Se REEMPLAZA el JSON sin tocar este archivo de helpers: la cascada       █
   █  del formulario de maniobra se recalcula sola.                                  █
   ██████████████████████████████████████████████████████████████████████████████████
===================================================================================== */
import { useSyncExternalStore } from "react";
import catalogoCivil from "./vehiculos.json";
import catalogoIndustrial from "./vehiculosIndustrial.json";
import { peticion, hayApi } from "../services/api";

export type Vehiculo = { marca: string; modelo: string; categoria: string; desde: number; hasta: number; tipo?: string };
export type VehiculoIndustrial = { marca: string; modelo: string; categoria: string; tipoDetallado: string; rodaje: string; peso: string };
/* Tipo de grúa asignada al viaje (lo define Central): A/B = plataforma/arrastre
   ligero (catálogo CIVIL); C/D = unidad industrial (catálogo INDUSTRIAL) */
export type TipoGrua = "A" | "B" | "C" | "D";

/* Renglón civil ya con la lista de años expandida (los del servidor pueden no ser consecutivos) */
type FilaCivil = { marca: string; modelo: string; categoria: string; anios: number[]; tipo?: string };
const expandir = (v: Vehiculo): FilaCivil => {
  const anios: number[] = [];
  for (let a = v.desde; a <= v.hasta; a++) anios.push(a);
  return { marca: v.marca, modelo: v.modelo, categoria: v.categoria, anios, tipo: v.tipo };
};

/* Los catálogos EMPOTRADOS (los JSON) son el respaldo: sin servidor, o si el servidor falla, se usan ellos.
   Con servidor, `cargarCatalogoServidor()` los reemplaza por el catálogo que edita Central. */
let CIVIL: FilaCivil[] = (catalogoCivil as Vehiculo[]).map(expandir);
let INDUSTRIAL: VehiculoIndustrial[] = catalogoIndustrial as VehiculoIndustrial[];

const cmp = (a: string, b: string) => a.localeCompare(b, "es");

/* REGLA A/B vs C/D: true si el viaje usa el catálogo INDUSTRIAL (grúas C y D) */
export const esCatalogoIndustrial = (tipoGrua: string | undefined): boolean =>
  tipoGrua === "C" || tipoGrua === "D";

/* ================= CIVIL (grúas A/B) ================= */

/* TODAS las marcas del catálogo civil, en orden alfabético (español).
   `let` exportado: al llegar el catálogo del servidor se recalcula y los importadores ven el valor nuevo */
export let MARCAS: string[] = [...new Set(CIVIL.map(v => v.marca))].sort(cmp);

/* Categorías que EXISTEN para la marca seleccionada (alfabético) */
export const categoriasDe = (marca: string): string[] =>
  [...new Set(CIVIL.filter(v => v.marca === marca).map(v => v.categoria))].sort(cmp);

/* Modelos de esa marca + categoría (alfabético) */
export const modelosDe = (marca: string, categoria: string): string[] =>
  [...new Set(CIVIL.filter(v => v.marca === marca && v.categoria === categoria).map(v => v.modelo))].sort(cmp);

/* Años en que ese modelo estuvo disponible: UNIÓN de los años de todas las filas
   que coincidan marca+categoría+modelo, descendente (más nuevo primero).
   SOLO catálogo civil. */
export const aniosDe = (marca: string, categoria: string, modelo: string): number[] => {
  const anios = new Set<number>();
  for (const v of CIVIL) {
    if (v.marca !== marca || v.categoria !== categoria || v.modelo !== modelo) continue;
    for (const a of v.anios) anios.add(a);
  }
  return [...anios].sort((a, b) => b - a);
};

/* ================= INDUSTRIAL (grúas C/D) ================= */

/* Marcas del catálogo industrial (alfabético) */
export let MARCAS_INDUSTRIAL: string[] = [...new Set(INDUSTRIAL.map(v => v.marca))].sort(cmp);

/* Familias/categorías que EXISTEN para la marca industrial (alfabético) */
export const categoriasIndustrialDe = (marca: string): string[] =>
  [...new Set(INDUSTRIAL.filter(v => v.marca === marca).map(v => v.categoria))].sort(cmp);

/* Modelos de esa marca + familia (alfabético) */
export const modelosIndustrialDe = (marca: string, categoria: string): string[] =>
  [...new Set(INDUSTRIAL.filter(v => v.marca === marca && v.categoria === categoria).map(v => v.modelo))].sort(cmp);

/* Ficha informativa del modelo industrial elegido: rodaje y peso (texto que se
   muestra al elegir el modelo — el catálogo industrial NO maneja años) */
export const infoIndustrialDe = (marca: string, categoria: string, modelo: string): { rodaje: string; peso: string; tipoDetallado: string } | null => {
  const v = INDUSTRIAL.find(x => x.marca === marca && x.categoria === categoria && x.modelo === modelo);
  return v ? { rodaje: v.rodaje, peso: v.peso, tipoDetallado: v.tipoDetallado } : null;
};

/* ================= Catálogo del servidor (Central lo edita) ================= */

type FilaServidor = {
  segmento: "civil" | "industrial"; marca: string; modelo: string; categoria: string;
  desde?: number | null; hasta?: number | null; anios?: number[]; rodaje?: string; peso_ton?: string | number | null; activo?: boolean;
};

let version = 0;
const oyentes = new Set<() => void>();
const avisar = () => { version++; oyentes.forEach(f => f()); };

function aplicarServidor(filas: FilaServidor[]) {
  const activas = filas.filter(f => f.activo !== false);
  const civil: FilaCivil[] = activas.filter(f => f.segmento === "civil").map(f => ({
    marca: f.marca, modelo: f.modelo, categoria: f.categoria,
    anios: f.anios?.length ? f.anios : (f.desde && f.hasta ? Array.from({ length: f.hasta - f.desde + 1 }, (_, i) => f.desde! + i) : []),
  }));
  const industrial: VehiculoIndustrial[] = activas.filter(f => f.segmento === "industrial").map(f => ({
    marca: f.marca, modelo: f.modelo, categoria: f.categoria, tipoDetallado: f.categoria,
    rodaje: f.rodaje ?? "", peso: f.peso_ton != null && f.peso_ton !== "" ? `${Number(f.peso_ton)} t` : "",
  }));
  /* Un servidor sin renglones de un segmento no borra el respaldo de ese segmento */
  if (civil.length) { CIVIL = civil; MARCAS = [...new Set(CIVIL.map(v => v.marca))].sort(cmp); }
  if (industrial.length) { INDUSTRIAL = industrial; MARCAS_INDUSTRIAL = [...new Set(INDUSTRIAL.map(v => v.marca))].sort(cmp); }
  avisar();
}

let cargando: Promise<boolean> | null = null;
/** Descarga el catálogo del servidor (si hay servidor). true = se usó el del servidor; false = se queda el empotrado */
export function cargarCatalogoServidor(): Promise<boolean> {
  if (!hayApi) return Promise.resolve(false);
  if (cargando) return cargando;
  cargando = peticion<FilaServidor[] | { results: FilaServidor[] }>("/catalogos/vehiculos/")
    .then(r => { const filas = Array.isArray(r) ? r : r?.results ?? []; if (!filas.length) return false; aplicarServidor(filas); return true; })
    .catch(() => false)
    .finally(() => { cargando = null; });
  return cargando;
}

/** Hace que el componente se vuelva a pintar cuando llega el catálogo del servidor */
export function useCatalogoVehiculos(): number {
  return useSyncExternalStore(f => { oyentes.add(f); return () => { oyentes.delete(f); }; }, () => version);
}

/* ================= Comunes ================= */

/* Tipo DETALLADO del modelo elegido (referencia para Central/aseguradoras):
   - civil: el `tipo` del catálogo SOLO si es único para marca+categoría+modelo
     (el JSON civil v9 ya no trae `tipo` por renglón → devuelve null y el reporte
     muestra solo la categoría);
   - industrial: el `tipoDetallado` del renglón */
export const tipoDetalladoDe = (marca: string, categoria: string, modelo: string, tipoGrua?: string): string | null => {
  if (esCatalogoIndustrial(tipoGrua)) return infoIndustrialDe(marca, categoria, modelo)?.tipoDetallado ?? null;
  const tipos = [...new Set(CIVIL.filter(v => v.marca === marca && v.categoria === categoria && v.modelo === modelo && v.tipo).map(v => v.tipo!))];
  if (tipos.length === 1) return tipos[0];
  // Respaldo: si no está en el civil, puede venir del catálogo industrial
  return infoIndustrialDe(marca, categoria, modelo)?.tipoDetallado ?? null;
};
