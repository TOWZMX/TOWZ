/// <reference types="vite/client" />

/* Dirección del backend (https://...). Se fija al compilar; en Railway es la variable VITE_API_URL del servicio. */
interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
