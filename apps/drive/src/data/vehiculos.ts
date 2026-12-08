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
import catalogoCivil from "./vehiculos.json";
import catalogoIndustrial from "./vehiculosIndustrial.json";

export type Vehiculo = { marca: string; modelo: string; categoria: string; desde: number; hasta: number; tipo?: string };
export type VehiculoIndustrial = { marca: string; modelo: string; categoria: string; tipoDetallado: string; rodaje: string; peso: string };
/* Tipo de grúa asignada al viaje (lo define Central): A/B = plataforma/arrastre
   ligero (catálogo CIVIL); C/D = unidad industrial (catálogo INDUSTRIAL) */
export type TipoGrua = "A" | "B" | "C" | "D";

const CIVIL = catalogoCivil as Vehiculo[];
const INDUSTRIAL = catalogoIndustrial as VehiculoIndustrial[];

const cmp = (a: string, b: string) => a.localeCompare(b, "es");

/* REGLA A/B vs C/D: true si el viaje usa el catálogo INDUSTRIAL (grúas C y D) */
export const esCatalogoIndustrial = (tipoGrua: string | undefined): boolean =>
  tipoGrua === "C" || tipoGrua === "D";

/* ================= CIVIL (grúas A/B) ================= */

/* TODAS las marcas del catálogo civil, en orden alfabético (español) */
export const MARCAS: string[] = [...new Set(CIVIL.map(v => v.marca))].sort(cmp);

/* Categorías que EXISTEN para la marca seleccionada (alfabético) */
export const categoriasDe = (marca: string): string[] =>
  [...new Set(CIVIL.filter(v => v.marca === marca).map(v => v.categoria))].sort(cmp);

/* Modelos de esa marca + categoría (alfabético) */
export const modelosDe = (marca: string, categoria: string): string[] =>
  [...new Set(CIVIL.filter(v => v.marca === marca && v.categoria === categoria).map(v => v.modelo))].sort(cmp);

/* Años en que ese modelo estuvo disponible: UNIÓN de los rangos `desde..hasta`
   de todas las filas que coincidan marca+categoría+modelo, descendente (más nuevo
   primero). `hasta = 2026` significa "a la fecha". SOLO catálogo civil. */
export const aniosDe = (marca: string, categoria: string, modelo: string): number[] => {
  const anios = new Set<number>();
  for (const v of CIVIL) {
    if (v.marca !== marca || v.categoria !== categoria || v.modelo !== modelo) continue;
    for (let a = v.desde; a <= v.hasta; a++) anios.add(a);
  }
  return [...anios].sort((a, b) => b - a);
};

/* ================= INDUSTRIAL (grúas C/D) ================= */

/* Marcas del catálogo industrial (alfabético) */
export const MARCAS_INDUSTRIAL: string[] = [...new Set(INDUSTRIAL.map(v => v.marca))].sort(cmp);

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
