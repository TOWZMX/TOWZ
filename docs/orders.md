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
| `GET PUT ordenes/:id/evidencia/` | operator | Photos, signature and report. Required before `completada`. |
| `POST ordenes/:id/asignar/` | admin | Central's manual assignment; skips the distance ring. |
| `GET rastreo/:share_token/` | public | Tracking page data. The folio is not the key, a random token is. |
| `GET unidades/mis-unidades/`, `POST unidades/ubicacion/`, `POST unidades/estatus/` | operator, owner | Units, GPS batches (offline queue safe), go online, offline or pause. |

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
- **Not built yet:** orders created from Central by phone, the viewer portal's orders, push notifications (FCM), file upload for photos (evidence takes URLs), license-expiry blocking, and the weekly payouts.
