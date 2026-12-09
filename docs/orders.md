# Order flow

Code: `apps/orders/services.py` (rules), `views.py` (endpoints), `pricing.py` (money). Tests: `apps/orders/test_flow.py`, `test_pricing.py`.

## Endpoints (`/api/`)

| Endpoint | Who | What |
|---|---|---|
| `POST ordenes/cotizar/` | client | One total only, never the surcharge breakdown. |
| `POST ordenes/` | client | Creates the order in `buscando`, priced, no folio yet. |
| `GET ordenes/`, `GET ordenes/:id/` | everyone involved | Scoped by role; each role gets only its columns (see below). |
| `POST ordenes/:id/cancelar/` | client, operator, admin | Applies the cancellation rules. |
| `POST ordenes/:id/calificar/` | client | One rating after completion. |
| `GET ordenes/ofertas/` | operator, owner | Searching orders whose current ring reaches the operator's available unit, nearest first. Polled for now. |
| `POST ordenes/:id/aceptar/` | operator, owner | The handshake. |
| `POST ordenes/:id/soltar/` | operator | Gives the order back before pickup; it re-enters the search skipping that operator. |
| `POST ordenes/:id/avanzar/` | operator | `en_origen`, `maniobra`, `en_traslado`, `descenso`, `completada`, in that order only. |
| `GET PUT ordenes/:id/evidencia/` | operator | Photos, signature and report. Required before `completada`. Photo links must come from `POST archivos/` (see `docs/files.md`). |
| `POST ordenes/:id/asignar/` | admin | Central's manual assignment; skips the distance ring. |
| `POST ordenes/central/cotizar/` | admin, servicio_cliente | The dispatcher quotes a caller: only the total, never the breakdown. |
| `POST ordenes/central/` | admin, servicio_cliente | Creates an order taken by phone (below). Returns the total and the public tracking link to give the caller. |
| `GET rastreo/:share_token/` | public | Tracking page data. The folio is not the key, a random token is. |
| `GET unidades/mis-unidades/`, `POST unidades/ubicacion/`, `POST unidades/estatus/` | operator, owner | Units, GPS batches (offline queue safe), go online, offline or pause. |

## Orders taken by phone (Central)

- The dispatcher sends the caller's first name, phone, addresses with coordinates, unit type, distance, and a payment method (`efectivo`, or `credito_ppd` for an organization on credit).
- The caller needs no email and no account. A phone-only client is created: `Usuario` with `sin_cuenta = true`, a placeholder email on the reserved `.invalid` domain, an unusable password, no sign-in and no emails. The phone is stored as 10 digits (a leading 52 and spaces or dashes are dropped).
- The same phone reuses the same client, so history stays in one place. A registered, email-verified account with that exact phone wins over a phone-only record.
- The order then follows the normal flow: same ring broadcast from the pickup, folio `TWC-...` at the handshake, same cancellation, payment and payout rules. `canal_origen` is `central_cabina`.
- If the order belongs to an organization (insurer, company), pass `organizacion_cliente`; its authorized payment method is enforced, and `folio_oficio` is required when the organization asks for it.
- Every creation is written to the audit log.

## Rules implemented

- **Dispatch rings:** ring `i` is active for `segundos_por_anillo` seconds, the last ring stays. After `busqueda_extendida_min` the order is flagged `busqueda_agotada` so the app asks the client to wait or cancel free. At `alerta_central_min` Central sees `alerta_central`. All of these are editable settings.
- **Handshake:** the order row is locked, so the first accept wins and the rest get `orden_ya_tomada`. It checks unit, type, range, operator validation and cash suspension, issues the folio (prefix by channel and client type), snapshots the 75/23/2 split, and moves the unit to `en_ruta_origen`. A test fires four accepts at once and exactly one wins.
- **Release:** the folio is kept, the rings restart from the smallest, and the releasing operator is skipped.
- **Completion:** needs the evidence record. Frees the unit and stamps `ts_fin`.
- **Cash:** the owner holds the money, so a completed cash trip adds a debt to the fleet's running account equal to TOWZ's 23% plus the 2% reserve. When the balance passes the fleet's limit (or the global one) cash trips are suspended for that fleet and the event is audited.
- **Cancellation:** free while searching; before pickup the unit's fee plus per-km rate times the kilometers actually driven (summed from the unit's GPS fixes); after pickup the full total. The client cannot cancel once loaded; the operator or Central does. An operator before pickup must use release.
- **Who sees what:** client, operator, owner, admin and restricted staff each get their own column set. Money columns are absent, not blank, for roles that must not see them. The operator never receives the client's surname or phone.

## Assumptions and gaps to confirm

- **Simultaneous accepts:** the manager said a tie goes to the shortest road distance. We resolve by who reaches the database lock first, which is the practical meaning of "first to accept". A literal tie-breaker would need a short waiting window; not built.
- **Distance:** straight-line distance between points is used for the rings and as a floor for quotes until a routing service is chosen (Q17). It underestimates road distance.
- **Card orders** are offered to operators only while the amount is held on the card. See `docs/payments.md`.
- **Cash debt** is TOWZ 23% plus the 2% reserve. Confirm that the reserve is owed by the owner too.
- **Lifting a cash suspension** is manual for now (edit the fleet in admin). No automatic lift and no settlement endpoint yet.
- **Cancellation charges:** for card orders they are captured automatically (`docs/payments.md`). For cash orders they are recorded on the order but not collected: no cash debt for them yet.
- **Phone orders, assumptions to confirm:** `servicio_cliente` (the call center) may create and quote them and sees the total; cards are not taken by phone (no secure way to take a card number; a payment link is the future option); a phone-only client is not merged into an account automatically when the person registers later (needs a verified phone); the phone match is exact, so a registered account whose phone was saved with spaces will not match; only admins can use manual assignment today (`asignar`), so a `servicio_cliente` dispatcher cannot, which may need to change.
- **Built since:** license and unit-document expiry blocking and the viewer portal's data (`docs/documents-and-portal.md`), and the weekly payouts (`docs/payouts.md`).
- **Not built yet:** push notifications (FCM).

## Offers show the driver's estimated pay

`GET /api/ordenes/ofertas/` adds `payout_operador_estimado`: the order total split with the platform rules, then the fleet owner's directive for the driver (percentage or fixed fee). The real amount is fixed at acceptance. Drive shows it as "Pago estimado".

## Read-only views for Central

- `GET /api/central/unidades/`: every active unit with its last position, status, fleet and driver first name.
- `GET /api/central/cuentas-efectivo/`: per fleet owner, cash balance, limit, percentage used, suspension flag and the five latest movements.

Both are for admin, superusuario, servicio_cliente and consultor. Other roles get 403.
