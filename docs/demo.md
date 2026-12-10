# Demo on Railway (staging)

Runbook for the screen recording. Everything here is staging only. Remove the demo variables afterwards.

## What runs where

| Service | Repo / root directory | Public variable (build time) |
|---|---|---|
| Backend | `rzc96/towz-backend` | see below |
| Cliente | `rzc96/towz-frontend`, `apps/cliente` | `VITE_API_URL` = backend address |
| Drive | `rzc96/towz-frontend`, `apps/drive` | `VITE_API_URL` = backend address |
| Central | `rzc96/towz-frontend`, `apps/central` | `VITE_API_URL` = backend address, `VITE_CLIENTE_URL` = Cliente address |

Frontend variables are baked into the build: after changing one, redeploy that service.

## Backend variables for the demo

- `CORS_ALLOWED_ORIGINS`: the three app addresses, comma separated, no trailing slash, no spaces.
- `URL_APP_CLIENTE`: the Cliente address. It builds the tracking link Central gives to phone callers and the email confirmation link.
- `DEMO_SEED=true` and `DEMO_PASSWORD`: with both set, every start creates or refreshes the demo accounts (`seed_demo`). Remove both when the demo is over.
- `ARCHIVOS_*`: the five bucket variables (photo upload). Without them Drive cannot finish a trip.

## Demo accounts (all share `DEMO_PASSWORD`)

| Account | App | Role |
|---|---|---|
| `cliente@demo.towz` | Cliente | client |
| `operador@demo.towz` | Drive | driver of unit D01 (type A) |
| `socio@demo.towz` | Drive | fleet owner "Grúas Demo MTY" (pays its driver 40% of the owner share) |
| `admin@demo.towz` | Central | admin |
| `cabina@demo.towz` | Central | call center |
| `gobierno@demo.towz` | Central | government viewer of "Municipio Demo" (jurisdiction Monterrey). Sees 3 completed credit orders with their dossier (vehicle, 5 placeholder photos, timeline). Needs an official folio to open a dossier or export: use `OFICIO-DEMO-001`, `-002` or `-003` |
| `empresa@demo.towz` | Central | company viewer of "Empresa Demo". Sees 2 completed credit orders placed by the company's employee `compras@empresa-demo.towz` (the company matches orders by the client's email domain `@empresa-demo.towz`) |

The viewer orders are credit trips, so they never enter the weekly payout (card only) or the owner's cash account (cash only). The dossier photos are placeholder images from placehold.co, not real photos.

The demo unit D01 has its insurance policy expiring in 10 days (refreshed every time the seed runs): Central's Documentos tab shows one "por vencer" row, Drive shows the amber warning, and the unit can still go available. To see the block instead, set an earlier date in Django admin (Flotilla → Unidades). `reset_demo` deletes the viewer orders along with the rest and reloads them; organizations and accounts stay.

## Before recording (10 Dec 2026 update)

1. **Reset the data** so the story starts clean: on the backend service set `DEMO_RESET=true` (with `DEMO_SEED=true` and `DEMO_PASSWORD`), let it redeploy, check the deploy log says the demo is loaded, then **delete `DEMO_RESET`** so the next restart does not wipe again.
2. Backend variable `CFDI_PROVEEDOR=falso` (or `facturapi` with the test key) if you will show invoicing. Test mode only.
3. Drive service has `VITE_DEMO_GPS=true`. Log in once per app in the same browser: Cliente (`cliente@demo.towz`), Drive (`operador@demo.towz`), Central (`admin@demo.towz` or the superuser; Central keeps one login per browser).
4. Open each app once before the take so its first load is warm.

## The story (about 8 minutes)

1. **Cliente**: pick the destination, show the price (cash $990 or card $900), request.
2. **Drive**: the offer appears with the driver's pay. Accept. The amber document warning is the unit's policy expiring in 10 days; the unit can still work.
3. **Cliente**: the unit approaching with the folio.
4. **Drive**: arrive, maneuver form (vehicle catalog lists), 5 photos, signature, start trip, arrive, lower the vehicle, conclude. Move the truck with `towzDemoGps` (see below).
5. **Cliente**: rate the service.
6. **Central, Órdenes**: the trip with the 75/23/2 split; the invoice section (stamp a test invoice, download PDF/XML); **Efectivo**: what the owner owes TOWZ.
7. **Central, Pagos**: Calcular semana, Crear pagos, Marcar como pagado: the owner's weekly payout netted against the cash debt.
8. **Central, Orden por teléfono**: a caller without an account; open the tracking link in another window.
9. **Central, Documentos**: the expiring policy; **Panel de Control**: the pricing and festive-day tabs, Facturas Globales, Portal.
10. **Viewer portal** (log in as `gobierno@demo.towz` in another browser): the three credit orders and a dossier with the official-folio prompt (`OFICIO-DEMO-001`).
11. Optional: **Drive as fleet owner** (`socio@demo.towz`): the document banner.

## Known limits of this build

- No chat between client and driver.
- Drive's driver location comes from the device GPS: use `towzDemoGps` on a laptop.
- Nothing is sent by email or to real phones (no email provider or Firebase yet).
- Invoices are test invoices without fiscal value.
- Saved cards were built but have not been tried against Conekta's test mode yet.
- Google and Facebook sign-in, Google Maps and automated SPEI payouts are not available.

## Moving the truck without a real GPS (demo only)

Set `VITE_DEMO_GPS=true` on the Drive service in Railway and redeploy (the variable is read at build time).
Drive then ignores the browser's GPS and the position is set from the page:

    window.towzDemoGps(lat, lng)

Run it in the browser console, or have an assistant run it. Typical sequence for one trip:

1. Put the truck near the demo unit: `towzDemoGps(25.6740, -100.3092)`, then slide to Disponible.
2. After Aceptar, read the order's `origen_lat/lng` and `destino_lat/lng` from `GET /api/ordenes/` and call
   `towzDemoGps(origen_lat, origen_lng)`: "Iniciar Maniobra" appears at 0 m.
3. After starting the trip, call `towzDemoGps(destino_lat, destino_lng)`: "Iniciar Descenso" appears.

Remove `VITE_DEMO_GPS` after the demo. In production it does not exist and the real GPS is the only source.

Verified on staging on 9 Dec 2026 with a full trip: request, offer ($297 driver pay), accept, maneuver form with
5 photos and signature stored in the private bucket, trip, descent, completion, 5-star rating; Central shows
the order with its split ($742.50 owner, $227.70 TOWZ, $19.80 API reserve of $990.00) and the cash account
($247.50 owed to TOWZ). The photos in that run came from a synthetic test camera, not a real one.

## Card trip (verified on staging, 9 Dec 2026)

In Cliente: profile -> payment method "Credito o Debito" (the option appears only when `GET /api/pagos/config/` says the
server can charge cards). On "Iniciar mi TOWZ" a card window asks for the card; Conekta.js turns it into a single-use
token and only the token reaches our server. Test card: `4242 4242 4242 4242`, any future date, any CVV (Conekta's
published test Visa; staging uses test keys).

Result on staging: the card price is $900 (no cash surcharge; cash is $990), the order was created with payment state
`preautorizado`, the trip ran as usual, and on completion the state became `capturado`. Split of the $900:
$675.00 owner (of which $270 driver), $207.00 TOWZ, $18.00 API reserve. The owner's cash account did not change
(a card trip creates no cash debt).

Not covered: a declined card (use Conekta's decline test card to see the message), saved cards (a token is single-use,
so the card is asked for at each request; the profile's "Agregar" button still shows the old placeholder text), 3-D Secure.

## Weekly payout on staging
`seed_demo` also adds three completed card trips ($900, $1,200, $1,500) inside the last full payout week, and a fake
CLABE for "Grúas Demo MTY". It is safe to run again (fixed folios `TWD-...`). Demo run in Central, tab **Pagos**:
1. **Calcular semana**: shows $2,700.00 of card trips, minus the cash the owner owes, and what will be paid.
2. **Crear pagos**, then **Marcar como pagado** with any tracking key (for example `DEMO-SPEI-001`).
3. Tab **Efectivo**: the cash balance dropped by what was offset.
Staging only picks the trips up after the backend redeploys and the seed runs again (it runs at startup while `DEMO_SEED=true`).

## Central Control Panel on the server (9 Dec 2026)
Connected: Condiciones, Costos, Días festivos, Usuarios, Logs, Agenda (tab and bulk import). Reading is open to admins;
changing is for the superuser (Usuarios and Agenda: admins too). Every change is in the audit trail (tab Logs).
- Weekend surcharge is a fixed window (Friday 17:00 to Monday 05:00 by default) with its own %; hour windows follow a
  smooth curve up to a maximum %. Night windows exist too. This differs from the designer's Panel (day picker, flat %).
- Only 2026 holidays are loaded. 2027 onwards must be added in the Días festivos tab (or by CSV).
- Vehículos and Industrial catalogs: loaded from the designer's CSVs and connected (see `docs/catalogs.md`).
- Not connected: Buzón de sugerencias (no backend design).
- **Staff invitations do not work yet.** The backend creates staff accounts with an emailed link to set a password, but
  no email provider is configured and no app has the `/restablecer` page that link opens. Use the demo accounts
  or `bootstrap_superusuario` until that is built.

## Reloading mid-trip (fixed 10 Dec 2026)

Both apps now resume a service in progress after a reload or a restart, rebuilt from the server order. Drive also keeps its login.
Cliente returns to the search or tracking screen. Drive returns to navigation to the pickup, to the maneuver, to navigation to the
destination or to the descent, depending on the order's status. What the operator had typed in the maneuver form and not yet sent
(vehicle data, photos, signature) is lost on a reload and has to be captured again. Tested on staging on 10 Dec for the search and
navigation-to-pickup stages only.
