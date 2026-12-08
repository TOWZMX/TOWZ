/* =====================================================================================
   LISTAS ADMINISTRABLES — TOWZ (app CLIENTE)

   ██████████████████████████████████████████████████████████████████████████████████
   █  ESTAS LISTAS SE ADMINISTRAN DESDE TOWZ CENTRAL. Este módulo es el punto de    █
   █  conexión: cuando haya backend, Central servirá estas listas por API y este    █
   █  archivo pasará a ser el respaldo offline del dispositivo.                     █
   ██████████████████████████████████████████████████████████████████████████████████
===================================================================================== */

/* Deduplicación defensiva: aunque Central mande la lista con nombres repetidos,
   la UI nunca muestra duplicados (conserva el primer orden de aparición) */
const dedupe = (lista: string[]): string[] => [...new Set(lista)];

/* Razones de CANCELACIÓN del servicio (v8): MISMA lista en la app cliente, TOWZ
   Drive (src/data/listasCentral.ts) y TOWZ Central. Central la administrará y,
   cuando haya backend, la lista remota será la ÚNICA fuente — esta copia local
   pasará a ser el respaldo offline del dispositivo */
export const RAZONES_CANCELACION: string[] = dedupe([
  "Ya no se necesita el servicio",
  "Tiempo de espera excesivo",
  "Error en la solicitud (dirección/datos)",
  "Vehículo o servicio incorrecto",
  "Acordado con la otra parte",
  "Problema de seguridad",
  "Otra",
]);
