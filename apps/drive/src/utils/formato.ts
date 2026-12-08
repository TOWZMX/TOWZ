/** formatTituloTowz("mapa de mi flotilla") → "Mapa de Mi Flotilla"
 *  Primera palabra y toda palabra de 4+ letras (>3) con mayúscula; 1-3 letras minúscula. */
export function formatTituloTowz(texto: string): string {
  return texto
    .toLowerCase()
    .split(" ")
    .map((palabra, i) => {
      if (i === 0 || palabra.length > 3) {
        return palabra.charAt(0).toUpperCase() + palabra.slice(1);
      }
      return palabra;
    })
    .join(" ");
}

/** Formatea número como moneda MXN */
export function formatMoneda(monto: number): string {
  return new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(monto);
}

/** Formatea fecha a string legible en español (México) */
export function formatFecha(fechaStr: string): string {
  const d = new Date(fechaStr);
  return d.toLocaleDateString("es-MX", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Formatea coordenadas lat,lng con 5 decimales */
export function formatCoords(lat: number, lng: number): string {
  return `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
}
