# TOWZ data model

Source of truth: the Django models in `apps/*/models.py` (field names follow the 12-table TypeScript schema, in Spanish). Diagrams are in `docs/diagrams/` (`data-model.png` for the main tables, `config-tables.png` for settings and catalogs; `.mmd` is the editable source).

## Apps and tables

| App | Tables |
|---|---|
| accounts | `Organizacion` (1), `Usuario` (2) |
| fleet | `UnidadFlotilla` (3), `UbicacionPing` (GPS trail, new) |
| orders | `Orden` (4), `ManiobraEvidencia` (5), `ChatMensaje` (10), `OrdenEstatusHistorial` (new), `FolioContador` (new) |
| catalogs | `VehiculoMaestro` (6), `UnidadTarifa` (7), `ConceptoAuxilioVial` (8), `DiaFestivo` (9), plus new `ConfiguracionGlobal`, `VentanaRecargo`, `MotivoCancelacion`, `RazonManiobra` |
| billing | `FacturaCfdi` (11), plus new `MovimientoCuentaCorriente`, `PagoSocio` |
| audit | `AuditoriaLog` (12), append-only |

## Everything is editable

No percentage, price, window, limit, prefix or list is hardcoded. All of them live in tables registered in Django admin (and later in Central's Control Panel): the 75/23/2 split, cash surcharge, weekend and holiday percentages, peak and night windows, dispatch rings and timeouts, cash credit limit, payout day, ping interval, folio prefixes, maximum superusers, tariffs, holidays, cancellation reasons and maneuver reasons. Django admin logs every change. The logic that applies the rules reads these tables on each use. Status lists and role names are fixed in code, since they drive behavior.

## Differences from the TypeScript schema

- `password_hash` is replaced by Django's own password field (hashed). Plain-text passwords are gone.
- Money is `Decimal`, never float. Coordinates are `Decimal(9,6)`.
- `ruta_recorrida_geojson` (string) and `ruta_recorrida_coords` (array) are unified as JSON lists of `[lat, lng]`.
- `Orden.folio_global` is empty until an operator accepts (the handshake). A database rule requires folio and operator on every status past `buscando`, except `cancelada`.
- `Orden.share_token` is the random public tracking token.
- Each order stores its own split amounts, so later setting changes do not rewrite history.
- `ChatMensaje.par_id` is dropped. The pair is the order's client and operator.
- Fields found only in some app copies are merged in: rating, partial delivery point, official economic number, unit photo, last ping, forced password change, billing RFC.
- Unit type is a real foreign key to `UnidadTarifa` instead of a loose key string.

## Assumptions to confirm

- One daily folio counter is shared by all prefixes (the manager's answer does not say per prefix).
- Payout day defaults to Monday.
- Default cash credit limit is $5,000, a placeholder until the manager gives a figure.
- `F` and `T` carry minimum charge, cancellation, maneuver and waiting values copied from `B` and `C`.
- Seeded surcharge windows use the manager's examples as maximums: 07:00 to 09:00 at 15%, 17:00 to 20:00 at 20%, night 22:00 to 06:00 at 15%.

## Pricing code

`apps/orders/pricing.py` holds the price, surcharge, cash, split and cancellation calculations, with tests in `apps/orders/test_pricing.py`. It reads every rate from the tables above on each call, so an edit in the admin applies to the next quote. Assumptions to confirm: the window curve is linear (1% at the start, maximum at the midpoint, 0 at the end); amounts round to the cent, half up; the split is taken over the final total including the cash surcharge, and the API reserve takes any rounding remainder.

## Added with phone orders

- `usuario.sin_cuenta` (bool): a client taken by phone. Only allowed for role `cliente` (database check). Placeholder email `tel-<random>@sin-correo.towz.invalid`, unusable password, no app access.
