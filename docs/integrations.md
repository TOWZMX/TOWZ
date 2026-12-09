# Integrations that wait on an account or a decision

What is built and tested here, what is not, and exactly what each account needs. Nothing in this document was run against a
real provider: every adapter is covered by tests with the network mocked. Each one is switched on by an environment variable on
the backend service in Railway, and is off (or harmless) until then.

## 1. Google and Facebook sign-in

**Backend: done.** `POST /api/auth/social/<google|facebook>/` takes `{token, app}`. The server verifies the token with the
provider, links to an existing account with the same verified email, or creates one. Switches: `login_google` and
`login_facebook` in Central's global settings. New in this pass: `GET /api/auth/social-config/` (public) returns
`{google:{activo,client_id}, facebook:{activo,app_id}}` so an app knows which buttons to draw. A provider is active only when
its switch is on AND its keys are set. The Facebook secret is never returned.

Variables (backend service):

| Variable | Value |
|---|---|
| `GOOGLE_CLIENT_IDS` | comma-separated OAuth client IDs: the Web one first (used for the buttons), then Android/iOS ones |
| `FACEBOOK_APP_ID` | Meta app ID |
| `FACEBOOK_APP_SECRET` | Meta app secret (never in chat or in the repo) |

**Front end: not connected.** Cliente's social buttons are a placeholder window ("las APIs aún no están conectadas"), and
Drive's buttons are links to `${API_URL}/auth/<provider>`, which does not exist: the backend expects a token, not a redirect.
Each app has to load Google Identity Services (and the Facebook SDK), get the ID token or access token in the browser, and
POST it as above. Apple sign-in is in the designer's screens but has no backend; it needs an Apple Developer account and is not
part of this pass.

Steps for the user (Google Cloud console, <https://console.cloud.google.com>):
1. Create a project "TOWZ". APIs & Services, OAuth consent screen: user type External, app name, support email, your domain, then publish.
2. Credentials, Create credentials, OAuth client ID, type **Web application**. Authorized JavaScript origins: the three app addresses
   (`https://towz-frontend-cliente-staging.up.railway.app`, `…-drive-staging…`, `…-central-staging…`, and later the production domains).
   No redirect URI is needed for the ID-token button. Copy the client ID.
3. If the Play Store apps use native sign-in, also create an **Android** client (package name and SHA-1 of the signing key) and add its ID to `GOOGLE_CLIENT_IDS`.

Steps for Facebook (<https://developers.facebook.com>):
1. My Apps, Create app, use case "Authenticate and request data from users with Facebook Login".
2. Settings, Basic: copy App ID and App Secret. Add the app domains and a privacy policy URL (required to leave development mode).
3. Facebook Login, Settings: Valid OAuth redirect URIs are not needed for the SDK button, but add the three app addresses under allowed domains for the JS SDK.
4. Permissions: `email` and `public_profile` (both available without review). Switch the app from Development to Live.

Decision for the manager: which providers are wanted at launch (Google, Facebook, Apple), and the privacy policy URL.

## 2. CFDI 4.0 invoicing

**Backend: built, off by default.** `apps/billing/cfdi.py` defines a provider interface, a test provider (`falso`) and a
Facturapi adapter written from its public documentation. Endpoints:

- `POST /api/ordenes/<id>/factura/` body `{rfc?, razon_social, codigo_postal, regimen_fiscal, uso_cfdi?="G03"}`. The client of a finished order (or an organization user with `permiso_facturacion`, or an admin) asks for the CFDI. If `rfc` is omitted the client's saved `rfc_facturacion` is used. One active invoice per order (`ya_facturada`, 409). A failed attempt is stored as `error` and can be retried.
- `GET /api/ordenes/<id>/facturas/`, `GET /api/facturas/<id>/archivo/<pdf|xml>/` (proxied from the PAC), `POST /api/facturas/<id>/cancelar/` (admin, SAT motive 01 to 04).
- SAT mapping: cash is `PUE`/`01`; card is `PUE`/`04`; credit organizations are `PPD`/`99`.

Variables: `CFDI_PROVEEDOR` = `facturapi` (or `falso` for demos: its invoices say `es_prueba: true` and have no fiscal value), `FACTURAPI_API_KEY` (use the **test** key first), `FACTURAPI_URL` (default is the v2 API), `CFDI_CLAVE_PROD_SERV` (default `78101800`), `CFDI_CLAVE_UNIDAD` (default `E48`), `CFDI_PRECIO_INCLUYE_IVA` (default true).

**The three fiscal defaults are now editable (9 Dec 2026).** `CFDI_CLAVE_PROD_SERV`, `CFDI_CLAVE_UNIDAD` and `CFDI_PRECIO_INCLUYE_IVA` only seed the first row of a new single-row table, `ConfiguracionFiscal` (`apps/billing`). From then on the superuser changes them in Central's Panel de Control, tab *Costos*, section *Facturación* (or in Django admin → Billing → Configuración fiscal), and a later change of the environment variable does nothing. It lives in billing, and not in `ConfiguracionGlobal`, because only invoicing uses it. `GET/PATCH /api/central/fiscal/` is superuser-only; a change is written to the audit log with the old and new values. Validation: product key = 8 digits, unit key = 2 or 3 letters or digits (stored in capitals). The accountant must confirm the product key before the first real invoice.

**Not built:** the monthly global invoice for tickets nobody asked to invoice (`es_global`), the payment complement (REP 2.0) for PPD credit orders, emailing the invoice, and any screen in the apps (Cliente has an RFC field in the profile but no "pedir factura" button).

**Needs from the manager or accountant (decisions that change the numbers):**
1. Does the price the client pays already include 16% VAT? (`CFDI_PRECIO_INCLUYE_IVA`.) Is there any VAT-exempt part?
2. The SAT product/service key for the towing service and the unit key. The defaults are placeholders to be confirmed.
3. Whether credit orders (government, insurers, companies) are invoiced per order (PPD plus REP) or monthly.
4. The tax regime of the issuing company, and whether the fleet owners invoice their own part or TOWZ invoices everything (this changes who is the issuer).

**Needs from the user (accounts):**
1. A PAC account. Facturapi is the one coded: <https://www.facturapi.io>, create an organization, then in its dashboard the test key (`sk_test_…`) and later the live key.
2. The issuing company's **RFC, legal name, fiscal postal code and tax regime**, exactly as in its Constancia de Situación Fiscal.
3. The **CSD** (certificate and private key `.cer` and `.key` plus their password) from the SAT. These go into the PAC's dashboard, never into chat, email or this repo.
4. A decision between Facturapi and the other candidate (SW Sapien): changing means writing one more adapter, nothing else.

Before going live, run one real stamping against the PAC sandbox and compare the request fields with `ProveedorFacturapi.timbrar`.

## 3. Push notifications

**Backend: built, off by default.** New app `apps/notifications`:
- `POST /api/dispositivos/` `{token, plataforma: android|ios|web, app: cliente|drive|central}` after sign-in (a token moves to whoever is signed in), `POST /api/dispositivos/baja/` `{token}` at sign-out.
- `notificar(evento, usuarios, orden=…, estatus=…)` in `apps/notifications/servicio.py` sends to every active device, logs each send in `EnvioPush`, switches off tokens the provider says are dead, and never raises. `al_confirmar(...)` does the same after the database transaction commits.
- Events and texts (Spanish, in `TEXTOS` and `ESTATUS_CLIENTE`): `oferta_nueva` (operators), `orden_aceptada`, `estatus_orden` (en_origen, maniobra, en_traslado, descenso, completada) and `busqueda_agotada` (client), `orden_cancelada_cliente` (operator), `orden_cancelada_operador` (client), `efectivo_suspendido` (owner), `pago_dispersado` and `pago_fallido` (owner).
- **Already wired:** `pago_dispersado` and `pago_fallido` in `apps/billing/payouts.py`.
- **Wired in the order flow (9 Dec):** `orden_aceptada` and `estatus_orden` to the client, `orden_cancelada_cliente` to the operator, `orden_cancelada_operador` (operator or Central cancels) to the client, and `efectivo_suspendido` to the fleet owner. Tests in `apps/orders/test_push.py`.
- **Still not wired:** `oferta_nueva` (offers are found by polling; a push needs a query for operators in range at the moment the order is created) and `busqueda_agotada` (it is computed, there is no event to hook).

Variables: `PUSH_PROVEEDOR` = `fcm`, `FCM_PROJECT_ID`, `FCM_CREDENCIALES_JSON` (the whole service-account JSON as one value). `falso` keeps pushes in memory for tests.

**Front end: not built.** The Drive and Cliente apps are web apps; real pushes need the Capacitor wrapper (push plugin plus `google-services.json` on Android, APNs on iOS) and a service worker for the web. Until then the apps keep polling.

Needs from the user:
1. A Firebase project (<https://console.firebase.google.com>), with Cloud Messaging enabled.
2. Project settings, Service accounts, Generate new private key: that JSON goes into `FCM_CREDENCIALES_JSON`. Never in chat.
3. Register the Android apps with their package names (`mx.towz.cliente`, `mx.towz.drive`) and download each `google-services.json` for the Capacitor builds.
4. iOS only if iOS apps are in scope: an Apple Developer account and an APNs key uploaded to Firebase.

## 4. Email

**Backend: ready, no provider chosen.** `config/settings.py` reads everything from the environment; with no `EMAIL_HOST` the backend drops mail silently (and prints it to the console in debug). Nothing in the code is tied to a vendor: any provider with SMTP works.

| Variable | Meaning |
|---|---|
| `EMAIL_HOST`, `EMAIL_PORT` | SMTP server, 587 with STARTTLS by default |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | SMTP credentials (the API key for Resend or Postmark) |
| `EMAIL_USE_TLS` (default true) / `EMAIL_USE_SSL` | STARTTLS on 587, or SSL on 465 (SSL wins if both are set) |
| `EMAIL_TIMEOUT` | seconds, default 10 |
| `DEFAULT_FROM_EMAIL` | default `TOWZ <confirma@towz.mx>` |
| `EMAIL_BACKEND` | only to override, for example the console backend on a test server |
| `URL_APP_CLIENTE`, `URL_APP_DRIVE`, `URL_APP_CENTRAL` | where the links in the emails point; already set on staging |

Typical SMTP settings (check the provider's current page when you sign up): Resend `smtp.resend.com`, user `resend`, password = API key; Postmark `smtp.postmarkapp.com`, user and password = the server token.

What sends email today: sign-up confirmation (3-day link), password reset (1 h), staff invitations (1 h). The apps now have the pages those links open (`/confirmar`, `/restablecer`).

Needs from the user or manager:
1. **A domain** for the sender (the docs assume `towz.mx`; confirm it is theirs) and access to its DNS.
2. A provider account (Resend, Postmark, or the mailbox host they already pay for) and the SMTP credentials.
3. In the provider, add and verify the sending domain; it shows DNS records to create:
   - **SPF**: a TXT record on the domain that authorizes the provider, for example `v=spf1 include:<provider> ~all` (use the exact value the provider gives; only one SPF record per domain).
   - **DKIM**: one or more CNAME or TXT records the provider generates.
   - **DMARC** (recommended): TXT on `_dmarc.towz.mx`, start with `v=DMARC1; p=none; rua=mailto:<an address you read>`.
4. The addresses the docs name: `confirma@` (account emails) and `facturacion@` (invoices; not used by the code until invoicing emails exist). They can be aliases; they only need to exist if people will reply.
5. Set the variables above on the backend, redeploy, then use "Olvidé mi contraseña" on a real address to test.
