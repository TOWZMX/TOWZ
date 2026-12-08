/* ================================================================================
   VALIDADOR OFICIAL DE RFC (SAT, México) — COMPARTIDO POR TODAS LAS APPS TOWZ
   (Cliente · Operador · Central · Autoridades) y para cualquier cliente futuro.
   --------------------------------------------------------------------------------
   El Registro Federal de Contribuyentes es una clave única obligatoria emitida
   por el SAT, integrada por letras del nombre o razón social, fecha y homoclave.

   PERSONA FÍSICA (13 caracteres)
   · Posiciones 1-4 (letras):  1ª letra y 1ª vocal del apellido paterno,
                               1ª letra del apellido materno, 1ª letra del nombre.
   · Posiciones 5-10 (números): fecha de nacimiento AAMMDD.
   · Posiciones 11-13:          homoclave asignada por el SAT (evita homónimos).

   PERSONA MORAL / EMPRESA (12 caracteres)
   · Posiciones 1-3 (letras):   sigla, nombre o razón social.
   · Posiciones 4-9 (números):  fecha de constitución/registro AAMMDD.
   · Posiciones 10-12:          homoclave alfanumérica asignada por el SAT.
   ================================================================================ */

export type TipoRFC = "fisica" | "moral" | null;

export function validarRFC(rfc: string): { valido: boolean; tipo: TipoRFC } {
  const v = rfc.trim().toUpperCase();

  // Persona física: letra + vocal + 2 letras + AAMMDD + homoclave de 3
  const RE_FISICA = /^[A-ZÑ&][AEIOU][A-ZÑ&]{2}\d{6}[A-Z0-9]{3}$/;
  // Persona moral: 3 letras + AAMMDD + homoclave alfanumérica de 3
  const RE_MORAL = /^[A-ZÑ&]{3}\d{6}[A-Z0-9]{3}$/;

  let tipo: TipoRFC = null;
  if (v.length === 13 && RE_FISICA.test(v)) tipo = "fisica";
  else if (v.length === 12 && RE_MORAL.test(v)) tipo = "moral";
  if (!tipo) return { valido: false, tipo: null };

  // La fecha AAMMDD debe ser coherente (mes 01-12 · día 01-31)
  const i = tipo === "fisica" ? 4 : 3;
  const mes = Number(v.slice(i + 2, i + 4));
  const dia = Number(v.slice(i + 4, i + 6));
  if (mes < 1 || mes > 12 || dia < 1 || dia > 31) return { valido: false, tipo: null };

  return { valido: true, tipo };
}
