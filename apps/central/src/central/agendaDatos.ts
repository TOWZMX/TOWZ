/* Agenda de Central: con servidor configurado vive en el servidor; sin él, en el navegador (solo demostración). */
import { ApiError, apiCentral, hayApi } from "../services/api";
import { agregarAgenda, leerAgenda, type EntradaAgenda, type TipoAgenda } from "./datos";

export const CAMPOS_EXTRA: Record<TipoAgenda, string[]> = {
  proveedores: ["Unidad", "Placas", "Tipo", "CLABE"],
  aseguradoras: ["RFC", "Empresa"],
  dependencias: ["RFC", "Titular"],
  municipios: ["Alcalde"],
  corralones: ["Dirección"],
  agencias: ["Marca", "Dirección"],
};

export async function cargarAgenda(tipo: TipoAgenda): Promise<EntradaAgenda[]> {
  if (!hayApi) return leerAgenda(tipo);
  return (await apiCentral.agenda(tipo)).map(e => ({ id: e.id, nombre: e.nombre, contacto: e.contacto, extra: e.extra, creado: e.creado, contactos: e.contactos }));
}

export async function agregarEntrada(tipo: TipoAgenda, e: { nombre: string; contacto: string; extra: Record<string, string> }): Promise<void> {
  if (hayApi) { await apiCentral.agregarAgenda(tipo, e); return; }
  agregarAgenda(tipo, { id: `${tipo.slice(0, 3).toUpperCase()}-${Date.now().toString(36).toUpperCase()}`, ...e, creado: new Date().toISOString().slice(0, 10), contactos: 0 });
}

const ERRORES: Record<string, string> = {
  ya_existe: "Ya hay un registro con ese nombre.", rfc_invalido: "El RFC no es válido (12 o 13 caracteres).", clabe_invalida: "La CLABE debe tener 18 dígitos.",
  tipo_de_grua_invalido: "El tipo de grúa debe ser A, B, C o D.", datos_invalidos: "Escribe el nombre y el teléfono.", campo_no_permitido: "Hay un campo que no corresponde a este tipo de agenda.",
  campo_muy_largo: "Un campo es demasiado largo.", sin_conexion: "Sin conexión con el servidor.", extra_invalido: "Los datos adicionales no son válidos.",
  sin_filas: "El archivo no trae filas.", demasiadas_filas: "El archivo trae demasiadas filas (máximo 2,000).",
};
export function mensajeAgenda(e: unknown): string {
  if (!(e instanceof ApiError)) return "No se pudo guardar.";
  if (e.status === 403) return "Solo un administrador puede agregar a la agenda.";
  return ERRORES[e.codigo] ?? `No se pudo guardar (${e.codigo}).`;
}

/* ---- CSV ---- */
/** Una línea de CSV con comillas ("a,b" y "" dentro de comillas). */
export function parsearLineaCsv(l: string): string[] {
  const out: string[] = [];
  let cur = "", q = false;
  for (let i = 0; i < l.length; i++) {
    const c = l[i];
    if (q) { if (c === '"' && l[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
    else if (c === '"') q = true;
    else if (c === ",") { out.push(cur); cur = ""; }
    else cur += c;
  }
  out.push(cur);
  return out.map(x => x.trim());
}
/** Evita que Excel ejecute como fórmula un texto que empieza con = + - @. */
const seguro = (v: string) => (/^[=+\-@]/.test(v) ? `'${v}` : v);
export const celdaCsv = (v: string) => `"${seguro(v).replace(/"/g, '""')}"`;

export function csvDeAgenda(tipo: TipoAgenda, lista: EntradaAgenda[]): string {
  const campos = CAMPOS_EXTRA[tipo];
  const filas = [["nombre", "contacto", ...campos].join(",")];
  lista.forEach(e => filas.push([e.nombre, e.contacto, ...campos.map(c => e.extra[c] ?? "")].map(celdaCsv).join(",")));
  return filas.join("\n");
}
export function filasDeCsv(tipo: TipoAgenda, txt: string) {
  const campos = CAMPOS_EXTRA[tipo];
  return (txt.charCodeAt(0) === 0xFEFF ? txt.slice(1) : txt).split(/\r?\n/).slice(1).filter(l => l.trim()).map(l => {
    const c = parsearLineaCsv(l);
    return { nombre: c[0] ?? "", contacto: c[1] ?? "", extra: Object.fromEntries(campos.map((k, i) => [k, c[2 + i] ?? ""]).filter(([, v]) => v)) };
  });
}
