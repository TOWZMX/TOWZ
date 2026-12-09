# TOWZ business rules

Official decisions from the manager's answers (document "TOWZ Backend: Questions for the Manager", answered 2026-12-08). Question numbers (Q1, Q2, ...) refer to that document. Where this file conflicts with the designer's older documents or code, this file wins.

Everything in this file that is a percentage, price, window, limit, prefix or list is a setting stored in the database. It can be edited at any time in Django admin and, later, in Central's Control Panel, and the change applies to the next quote or order. Nothing below is hardcoded. Which roles may edit which settings is still to be decided when permissions are built (the manager says superusuario; the development company asked for admins too).

## 1. Price (Q1, Q3, Q4)

- There is no external ×1.30 markup. The client sees one final price:
  `final = base subtotal + active extraordinary percentages`
  where `base subtotal = flag drop + (km × per-km rate)`, respecting the minimum charge.
- If the client pays cash, the cash surcharge (default +10%, editable) is added **on top** of the final price.
- The client only ever sees one total. The percentage breakdown is never shown.
- Official tariffs (all editable in Central, including unit types, flag drops, per-km rates and extra fees):

  | Type | Flag drop | Per km |
  |---|---|---|
  | A | $450 | $38 |
  | B | $650 | $45 |
  | C | $1,500 | $50 |
  | D | $1,500 | $50 |
  | F (Fletes) | $650 (seeded from B) | $45 |
  | T (Traslados Especiales) | $1,500 (seeded from C) | $50 |

  F and T exist from day one in `catalogo_unidades_tarifas`. The $850 / $28 to $44 draft is discarded.
- Central's defaults for minimum charge, special maneuver, waiting hour and cancellation fees are correct as seed values.
- Tolls are not part of the base quote. When a route has toll booths they show as a separate informational line. **Open:** the answer also says they are "billed/reimbursed based on actual route toll rates"; confirm whether the client is charged.

### Surcharges (percentages are added together: `extraPct = p1 + p2 + ...`)

- Central's rules only. The flat ×1.25 in Cliente is removed.
- Peak hours: several configurable windows, e.g. 07:00 to 09:00 up to +15% and 17:00 to 20:00 up to +20%.
- Night shift: one configurable window, default 22:00 to 06:00, up to +15%.
- Peak and night windows use a smooth curve: start at +1% at the window start, peak in the middle, taper back to 0 at the end.
- Weekends (hard rule): from the minute Friday's evening peak begins (e.g. 17:00) until Monday 05:00, default +10%.
- Holidays: a hard +25% for the full 24 hours, from Central's editable holiday calendar, seeded from the official Nuevo León 2026 to 2029 holidays. **Open:** only a 2026 seed is in the delivered files; the 2027 to 2029 data is needed.

## 2. Money split and payouts (Q1, Q2, Q19)

- Split over the final price: **75% fleet owner (`socio_flotilla`), 23% TOWZ, 2% infrastructure and payment API reserve.** The 2% is kept on every trip.
- The 55/25/20 defaults and the 78% figure are discarded.
- Payout percentages and rules are configured in the Payment API key (Conekta) section of Central's Control Panel.
- The owner-to-operator share comes only out of the owner's 75%, set per owner organization by the superuser (`porcentaje`, `cuota_fija` or `manual_efectivo`). It never reduces TOWZ's 23% or the 2%.
- Owners are paid out **weekly by default**, configurable in Central. Conekta's Dispersiones a Terceros via SPEI pays the 75% to the owner's 18-digit CLABE, and optionally to child operators' CLABEs when automated payout is on.
- Cards: Conekta is the processor. The card is **pre-authorized when the client requests** (`Pedir Grúa`) and **captured on completion**: partial capture for `cargo_cancelacion_mas_recorrido`, full capture for `cobro_completo_entrega_parcial`. PayPal is an optional secondary key in Central.

### Cash trips

- The fleet owner (never the individual operator) carries the balance, in a running account (`cuenta corriente`).
- Each cash payment is recorded as a receivable in favor of TOWZ, based on TOWZ's commission over the cash collected.
- The system offsets TOWZ's share against upcoming card payouts to the owner. At the end of each weekly billing cycle the owner must settle any remaining balance owed to TOWZ.
- Central has an adjustable **cash credit limit slider** and negative-balance alerts. If a fleet's negative balance passes the limit, cash trips are suspended for that fleet (card and corporate trips only) until it settles.
- Cash is on by default, with a master switch in Central, plus the automatic per-fleet block above.

### Refunds and chargebacks

Handled by the `admin` role. All actions are logged in `auditoria_logs`.

## 3. Dispatch (Q5)

- App orders: the first operator to accept wins. A tie goes to the operator with the shortest road distance to origin A.
- Phone orders (Central): the same expanding-ring broadcast from origin A, plus a "Direct / Manual Assignment" override button for dispatchers.
- Rings default to 2, 4, 6, 8, 10, 12 km, with 20 to 30 seconds per step. Both are sliders in Central.
- If nobody accepts, the request stays in extended search for **10 minutes** without a "no units" message. Central gets an alert at minute 3. At 10 minutes the client app asks whether to keep waiting or cancel free of charge.
- If the assigned operator cancels before pickup, the backend re-broadcasts from A at once, nearest first, excluding that operator.

## 4. Folios and tracking links (Q6)

- Format `PREFIJO-AAMMDD-XXXXX`, for example `TWZ-261208-00001`. `TWZ-AAAA-NNNNN` is retired.
- Prefixes: `TWZ` for private individuals, insurers and private companies; `TWC` for orders created in Central dispatch; `TWG` only for government and law-enforcement or traffic authorities.
- `XXXXX` is an atomic daily counter from 00001 to 99999, reset at 00:00 Monterrey time.
- Before an operator accepts, the order has an internal UUID and the client sees "Buscando Unidad...". The official `folio_global` is generated at the moment of acceptance (the handshake).
- The public share link uses a cryptographically random token (`/rastreo/:share_token`), not the folio. The folio is shown inside the view, with "Traslado con" and the TOWZ logo at bottom left.

## 5. Statuses and cancellation (Q7)

- Final status list: `buscando`, `asignada`, `en_origen`, `maniobra`, `en_traslado`, `descenso`, `completada`, `liquidada`, `cancelada`.
- Central's filters map to it: Solicitadas = `buscando` through `descenso`; Por Central = `canal_origen = 'central_cabina'`; Completadas; Liquidadas; Canceladas.
- Cancellation rules (the 80% rule is discarded):
  - `buscando`: free.
  - Before pickup (`asignada`, `en_origen`, `maniobra`): `cargo_cancelacion_mas_recorrido`, where `CARGO = unitType.cancelacion + (unitType.porKm × actualKmDrivenToOrigin)`.
  - After pickup (`en_traslado`, `descenso`): `cobro_completo_entrega_parcial` (full charge with partial delivery). Drive's "proportional charge" is the same thing.
- Once loaded (`en_traslado`) the client cannot cancel from the app. The operator on site, or Central, confirms the partial unloading and records the GPS drop-off point.
- Seven default cancellation reasons, the last "Otra" with free text, stored in a table the superuser can edit.

## 6. Roles and access (Q8, Q9, Q13)

- Only three apps: Cliente, Drive, Central.
- Staff roles: `superusuario` (at most 2 accounts), `admin`, `servicio_cliente`, `consultor`. `doc 28_USUARIOS_Y_ROLES.md` is superseded.
- `superusuario`: the only role that reaches the Control Panel (tariffs, unit types, API keys, map theme, cash credit slider, GPS ping intervals, master catalogs).
- `admin`: daily dispatch, sees financial columns, handles refunds and chargebacks, creates lower-tier roles in the Directory (never `admin` or `superusuario`). With `permiso_facturacion = true` it also gets the CFDI invoicing and collections module.
- `servicio_cliente` and `consultor`: see only first name, plates, routes and timestamps. Surnames, personal phones and financial columns are hidden **on the backend**. `consultor` sees only working units on the map and has exclusive write access to the evidence and investigation request log.
- Operators: onboarding and license verification happen in Central. In Drive a `socio_flotilla` can register child operators (`parent_socio_id`), who stay `pendiente_validacion` until Central approves. An owner who is also an operator (`es_operador_activo`) can go online only from a mobile device.
- **Viewer portal is in Release 1:** `viewer_gobierno` and `viewer_empresa` log into Central and get a restricted Orders and Dossiers view (no Live Map, no Control Panel). Row-level security filters by `municipio_jurisdiccion` for government (asking for `folio_oficio` where required, every lookup logged in `auditoria_logs`) and by `organizacion_id` or email domains for insurers and companies. Built: see `docs/documents-and-portal.md`.
- Web layout: `towz.mx` root is a static landing page that redirects to `app`, `drive` and `central` subdomains, with `api` for the backend. Email confirmation links and the public trip page live in Cliente (`app.towz.mx/confirmar?token=...`, `app.towz.mx/rastreo/:share_token`). Legal texts are served from public routes inside `app.towz.mx`.

## 7. Sign-up and communication (Q18, Q21, Q22)

- Phase 1 login: email plus Google and Facebook. Apple later. One account per person, merged across methods. Central turns each social login on or off and sets their order.
- No SMS code at sign-up in Phase 1. Email link verification from `confirma@towz.mx`.
- Masked VoIP calls are **Phase 2**. In Phase 1 chat covers communication, but backend endpoints, webhooks and the `voip_activo` flag stay open so Phase 2 needs only the VoIP key entered in Central. Provider: Telnyx or Twilio.
- Chat photos: client and operator can both send them. All photos are cropped on the device to 1:1 at 1500 × 1500 px, JPEG quality 0.4.

## 8. Invoicing (Q20)

- In Release 1. Provider candidates named: Facturapi or SW Sapien. Management or the development company contracts it and uploads the `.cer`, `.key` and password into Central's Control Panel. The backend must store them encrypted and never log them.
- The platform's operating entity issues the CFDI 4.0 to the client for 100% of the service. Fleet owners invoice the platform for their 75%.
- All payment methods (card, transfer, cash) can be invoiced when the user gives a valid RFC, postal code and tax regime.
- SAT rules: `PUE` invoices are stamped within the same calendar month, plus a monthly global invoice for unbilled public tickets. `PPD` with an automatic payment receipt complement (`REP 2.0`) for government and insurer credit accounts.
- **Open:** confirm whose RFC the PAC account must be under, since the CSD belongs to Grúa Zavala (doc 03) but accounts are registered under the development company.

## 9. Apps and devices (Q11, Q12, Q24)

- Two store apps: `TOWZ` (`mx.towz.cliente`) and `TOWZ Drive` (`mx.towz.drive`). Central is web only. Release 1 is web plus Google Play. iOS is Phase 2.
- Drive is one app for owners and operators, wrapped with Capacitor, with background location through an Android foreground service, FCM push and native biometric login.
- Mandatory offline behavior: GPS fixes and evidence forms queue locally in IndexedDB with timestamps and are sent in order on reconnect. The trip cannot close until synced.
- Location ping default 20 seconds, adjustable 5 to 60 seconds in Central, with an optional random-interval (jitter) mode, e.g. 15 to 35 seconds.
- Expected volume. Launch (months 1 to 3): 15 to 30 active units, 5 to 10 fleets, 500 to 1,500 users, 20 to 50 trips a day. After 12 months: 100 to 200 units, 25 to 40 fleets, 10,000+ users, 150 to 300 trips a day.
- The five camera overlay images (`overlay-placa`, `-frente`, `-izquierdo`, `-trasero`, `-derecho`) come later. Drive references `/public/overlays/overlay-*.png` with built-in SVG fallbacks so it runs from day one.

## 10. Data and legal (Q14, Q23, Q25)

- Retention is permanent for all operational, technical and geospatial data (orders, GPS trails, timestamps, photos, signatures, logs), kept indexed for the executive heatmap and analytics.
- On an account deletion request (LFPDPPP / ARCO), only personal data is erased or anonymized: full name, email, phone, password and profile photo. Dissociated technical records stay.
- Hosting: Railway in US West or US Central (closest to Monterrey), PostgreSQL plus S3-compatible object storage.
- Privacy notice, terms of service and partner contracts are supplied by management and loaded into Central. We supply `contrato_url`.
- All external service accounts are registered under the development company, with `@towz.mx` mailboxes (`confirma`, `facturacion`, `ayuda`, `soporte` and an administrative one). The manager owns the domain and Railway. We own GitHub and Google Play.
- The 12-table TypeScript schema, updated with these decisions, is the single source of truth for the PostgreSQL migrations and APIs. No SQL dump exists.

## 11. Changes this forces on the front ends (approved by the manager on 8 December 2026, Q10)

The approval was relayed by Raquel; keep the manager's written message with the project records. Anything outside this list needs a new approval.

- Cliente: remove the ×1.30 markup and the flat ×1.25 surcharge; use the backend price. Stop creating orders with zero payout amounts.
- Cliente and Drive: photos at 1:1, 1500 × 1500, JPEG 0.4.
- Drive: SVG overlay fallbacks, Capacitor wrapper, background location and the offline queue.
- Central: remove the 55/25/20 defaults and the five-status order filter, and add the cash credit slider, master cash switch and the roles above.
- All apps: replace browser storage with API calls and remove the bootstrap file and the demo seed from production builds.
