# TOWZ DRIVE — App del Operador y Portal del Socio de Flotilla

App web (React 19 + Vite 7 + TypeScript + Tailwind 3 + Leaflet) del ecosistema
TOWZ. Cubre dos modos sobre el mismo login:

- **MODO A — Socio de Flotilla** (desktop-first): Mapa de Mi Flotilla,
  Unidades y Operadores, Operaciones y Finanzas, Perfil y Contratos.
- **MODO B — Operador** (móvil): solicitud → navegación → maniobra → fotos →
  firma → reporte → traslado → descenso → conclusión, con chat censurado
  cliente↔operador.

**Contrato de datos:** `TOWZ_ECOSYSTEM_DB` v2.0 (homologado con TOWZ Cliente y
TOWZ Central). Esquema TypeScript en `src/types/towzSchema.ts`; capas de
persistencia en `src/services/towzStorage.ts`. Documentación completa del
contrato y la spec para el programador del backend en `traspaso/`
(docs 27, 28 y 29).

**ZERO-MOCK:** no hay usuarios ficticios, cuentas demo, simuladores ni datos
precargados. Sin backend configurado, la app opera 100% local (IndexedDB +
BroadcastChannel) con altas explícitas; con `VITE_TOWZ_API_URL` el adaptador
trabaja remote-first contra la API del ecosistema.

## Desarrollo

```bash
npm install
npm run dev
```

## Build de producción

```bash
cp .env.example .env   # define VITE_TOWZ_API_URL si hay backend
npm install && npm run build
# Salida: dist/ (sitio estático — SPA)
```

## Despliegue en Amazon (AWS)

Requisito transversal: **HTTPS obligatorio** — GPS (Geolocation), cámara
(`getUserMedia`) y biometría (WebAuthn) solo funcionan en contexto seguro.

### Opción 1 — S3 + CloudFront (recomendada: estática, barata, CDN global)

1. `npm run build` y sube `dist/` a un bucket S3 (bloquea acceso público directo).
2. Crea una distribución **CloudFront** con Origin Access Control apuntando al bucket.
3. En CloudFront → *Error pages*: mapea **403 y 404 → `/index.html` (HTTP 200)**
   — imprescindible para el fallback SPA de las rutas del cliente.
4. Certificado **ACM** (us-east-1) + dominio propio en *Alternate domain names*.
5. Cache: `index.html` con `Cache-Control: no-cache`; assets con hash (`/assets/*`)
   con caché largo inmutable (Vite ya los fingerprintea).

### Opción 2 — AWS Amplify Hosting

1. Conecta el repo; Amplify detecta Vite automáticamente
   (`npm run build`, carpeta `dist`).
2. Define `VITE_TOWZ_API_URL` en *Environment variables* (se hornea en el build).
3. Regla de reescritura SPA: `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json)$)([^.]+$)/`
   → `/index.html` (200).

### Opción 3 — EC2 / ECS (solo si el backend vive en la misma máquina)

Sirve `dist/` con Nginx (`try_files $uri /index.html;`) detrás de un ALB con
certificado ACM. Úsala si el API del ecosistema corre en el mismo host y quieres
evitar CORS con un reverse proxy `/api → backend`.

### Variables de entorno

| Variable | Descripción |
|---|---|
| `VITE_TOWZ_API_URL` | URL base de la API TOWZ (ej. `https://api.towz.mx`). Vacía = modo 100% local/offline. |
| `VITE_TOWZ_BOOTSTRAP_SU_CORREO` | Correo del superusuario de verificación (solo modo local). |
| `VITE_TOWZ_BOOTSTRAP_SU_PASSWORD` | Su contraseña (solo modo local). |

**Superusuario de verificación:** las credenciales se leen de DOS fuentes en
cadena (sin backend): 1) variables `VITE_TOWZ_BOOTSTRAP_SU_*` del `.env`
(horneadas en build), y 2) `public/towz-bootstrap.json` (runtime — fallback por
si la plataforma de deploy/preview no incluye el `.env` en su pipeline). Con
cualquiera de las dos, la app crea **una sola vez** el usuario `superusuario`
y su credencial hasheada (SHA-256 + sal) al arrancar; el login las valida
directo en memoria. Entra al portal desktop (MODO A) como vista de
verificación completa.
⚠ **Ninguna de las dos fuentes es secreta una vez desplegado el build**
(el ENV se hornea en el JS; el JSON se sirve como asset). Úsalas solo en
local/staging y **retira ambas en producción**: allí el superusuario lo
provisiona el backend.

## PWA / Service worker

`public/sw.js` da soporte a notificaciones del sistema y deja preparado el
manejador `push` para cuando el backend exponga Web Push.
