/* =====================================================================================
   LISTAS ADMINISTRABLES — TOWZ Drive

   ██████████████████████████████████████████████████████████████████████████████████
   █  ESTAS LISTAS SE ADMINISTRAN DESDE TOWZ CENTRAL (agregar/editar corralones      █
   █  frecuentes, agencias, dependencias, colores, razones). El catálogo de          █
   █  vehículos (vehiculos.json) TAMBIÉN se administrará desde Central.              █
   █  Este módulo es el punto de conexión.                                           █
   ██████████████████████████████████████████████████████████████████████████████████

   En la fase backend, Central servirá estas listas por API y este archivo pasará a
   ser el respaldo offline del dispositivo. Mientras tanto, editarlas aquí equivale
   a "administrarlas desde Central".
===================================================================================== */

/* Deduplicación defensiva: aunque Central mande la lista con nombres repetidos,
   la UI nunca muestra duplicados (conserva el primer orden de aparición) */
const dedupe = (lista: string[]): string[] => [...new Set(lista)];

/* Agencias / distribuidores de NL (ejemplos — ampliable desde Central) */
export const AGENCIAS_NL: string[] = dedupe([
  "BMW Monterrey", "Ford Regia", "Kia Valle Oriente",
  "Nissan Puerta de Hierro", "Toyota Campestre", "Volkswagen Anáhuac",
]);

/* Corralones privados frecuentes de NL (ejemplos — ampliable desde Central) */
export const CORRALONES_PRIVADOS: string[] = dedupe([
  "Corralón El Mirador (Monterrey)",
  "Corralón y Grúas San Nicolás",
  "Patio de Resguardo Apodaca",
  "Corralón Santa Catarina 24 hrs",
]);

/* Municipios del área metropolitana de Monterrey (ampliable desde Central) */
export const MUNICIPIOS_NL: string[] = dedupe([
  "Apodaca", "Escobedo", "García", "Guadalupe", "Juárez", "Monterrey",
  "San Nicolás", "San Pedro", "Santa Catarina", "Santiago",
]);

/* Dependencias de gobierno POR MUNICIPIO (ejemplos — ampliable desde Central) */
export const DEPENDENCIAS_GOBIERNO: Record<string, string[]> = {
  Monterrey: dedupe(["Secretaría de Seguridad Pública", "Tránsito de Monterrey", "Fiscalía General del Estado", "Protección Civil Nuevo León"]),
  "San Nicolás": dedupe(["Dirección de Tránsito San Nicolás", "Policía Municipal San Nicolás", "Protección Civil San Nicolás"]),
  Guadalupe: dedupe(["Tránsito de Guadalupe", "Policía Municipal Guadalupe", "Protección Civil Guadalupe"]),
  Apodaca: dedupe(["Tránsito de Apodaca", "Policía Municipal Apodaca", "Protección Civil Apodaca"]),
  "San Pedro": dedupe(["Policía y Tránsito San Pedro", "Protección Civil San Pedro", "Secretaría de Seguridad San Pedro"]),
  "Santa Catarina": dedupe(["Tránsito de Santa Catarina", "Policía Municipal Santa Catarina", "Protección Civil Santa Catarina"]),
  García: dedupe(["Tránsito de García", "Policía Municipal García", "Protección Civil García"]),
  Escobedo: dedupe(["Tránsito de Escobedo", "Policía Municipal Escobedo", "Protección Civil Escobedo"]),
  Juárez: dedupe(["Tránsito de Juárez", "Policía Municipal Juárez", "Protección Civil Juárez"]),
  Santiago: dedupe(["Tránsito de Santiago", "Policía Municipal Santiago", "Protección Civil Santiago"]),
};

/* Aseguradoras populares en NL (ampliable desde Central) */
export const ASEGURADORAS_NL: string[] = dedupe([
  "AXA", "Chubb", "GNP", "HDI", "Mapfre", "Qualitas", "Zurich",
]);

/* Colores — lista simplificada con muestra (swatch), en orden cromático.
   Los dos últimos (sin hex) piden descripción libre en el formulario */
export const COLORES: { nombre: string; hex: string }[] = [
  { nombre: "Blanco", hex: "#F8F8F8" }, { nombre: "Perla", hex: "#F1EDE4" },
  { nombre: "Gris claro", hex: "#B7BCC2" }, { nombre: "Gris oscuro", hex: "#4A4A4A" },
  { nombre: "Negro", hex: "#101010" }, { nombre: "Negro mate", hex: "#1C1C1E" },
  { nombre: "Rojo", hex: "#D32F2F" }, { nombre: "Vino", hex: "#722F37" },
  { nombre: "Naranja", hex: "#F57C00" }, { nombre: "Amarillo", hex: "#FDD835" }, { nombre: "Dorado", hex: "#C9A227" },
  { nombre: "Verde", hex: "#388E3C" }, { nombre: "Verde olivo", hex: "#6B7C3A" },
  { nombre: "Azul celeste", hex: "#81D4FA" }, { nombre: "Azul marino", hex: "#0D2C54" },
  { nombre: "Morado", hex: "#7B1FA2" }, { nombre: "Rosa", hex: "#EC407A" },
  { nombre: "Café", hex: "#795548" }, { nombre: "Beige", hex: "#E3D7B6" },
  { nombre: "Otro personalizado", hex: "" }, { nombre: "Estampado o rotulado", hex: "" },
];

/* Razones de CANCELACIÓN del servicio (v8): MISMA lista en TOWZ Drive y en la
   app cliente (src/data/listasCentral.ts de cada app). La administrará TOWZ
   Central y, cuando haya backend, esta lista remota será la ÚNICA fuente —
   estas copias locales pasarán a ser el respaldo offline del dispositivo */
export const RAZONES_CANCELACION: string[] = dedupe([
  "Ya no se necesita el servicio",
  "Tiempo de espera excesivo",
  "Error en la solicitud (dirección/datos)",
  "Vehículo o servicio incorrecto",
  "Acordado con la otra parte",
  "Problema de seguridad",
  "Otra",
]);

/* Razones de la maniobra (multi-select del formulario — editables desde Central) */
export const RAZONES: string[] = dedupe([
  "Accidente vial", "Cambio de pensión/taller (traslado)", "Descompostura mecánica",
  "Desperfecto eléctrico", "Falla de frenos", "Infracción vial",
  "Inundación o arrastre de agua", "Neumático ponchado o dañado", "Operación antialcohólica",
  "Vehículo involucrado en delito / recuperación", "Vehículo mal estacionado (por autoridad)", "Otra",
]);
