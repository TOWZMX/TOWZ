/// <reference types="vite/client" />

/* Credenciales del SUPERUSUARIO de verificación (Fase 0), inyectadas en build
   desde `.env`. Producción: lo crea TOWZ Central en el servidor. */
interface ImportMetaEnv {
  readonly VITE_TOWZ_SUPER_CORREO?: string;
  readonly VITE_TOWZ_SUPER_PASSWORD?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
