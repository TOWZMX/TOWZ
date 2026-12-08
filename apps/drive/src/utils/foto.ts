/* ============================================================================
   FOTO — captura y compresión de fotografías (avatar de usuario, foto de
   unidad). La foto es OBLIGATORIA en el ecosistema TOWZ: socio de flotilla,
   operadores y unidades deben tenerla (decisión de producto 2026-12-08).
   En local se guarda como dataURL JPEG dentro del registro (IndexedDB); con
   backend (VITE_TOWZ_API_URL) el adapter la sube y guarda la URL resultante.
   ========================================================================== */

/** Comprime un File de imagen a dataURL JPEG (máx `lado` px por lado). */
export function archivoADataUrl(file: File, lado = 640, calidad = 0.72): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = () => {
      try {
        const escala = Math.min(1, lado / Math.max(img.width, img.height));
        const w = Math.max(1, Math.round(img.width * escala));
        const h = Math.max(1, Math.round(img.height * escala));
        const canvas = document.createElement("canvas");
        canvas.width = w; canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) throw new Error("canvas no disponible");
        ctx.drawImage(img, 0, 0, w, h);
        URL.revokeObjectURL(url);
        resolve(canvas.toDataURL("image/jpeg", calidad));
      } catch (e) { URL.revokeObjectURL(url); reject(e); }
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("imagen inválida")); };
    img.src = url;
  });
}

/** Abre el selector de archivos y devuelve la foto comprimida (o null si cancela). */
export function seleccionarFoto(lado = 640): Promise<string | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) { resolve(null); return; }
      archivoADataUrl(file, lado).then(resolve).catch(() => resolve(null));
    };
    /* En algunos navegadores el cancelar no dispara evento: resolvemos null
       cuando la ventana recupera el foco sin selección */
    window.addEventListener("focus", () => setTimeout(() => resolve(null), 400), { once: true });
    input.click();
  });
}
