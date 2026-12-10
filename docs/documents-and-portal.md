# License and document expiry, and the viewer portal

Two features that keep operators legal and let government, insurers and companies see their own services.

## 1. License and document expiry

**What is checked** (each can be switched off): the operator's license (`licencia_vigencia`), and the unit's insurance policy (`poliza_vigencia`) and circulation card (`tarjeta_circulacion_vigencia`). The two unit dates are new columns on the unit; set them in Django admin (Fleet → Units).

**States.** A document is valid *through* its expiry date.
- `vigente`: more than `aviso_dias` days left.
- `por_vencer`: `aviso_dias` days or fewer left. Warning only.
- `vencido`: the day after the expiry date. **Blocks.**
- `sin_fecha`: no date on file. Warning only, unless `exigir_fecha` is on, then it blocks.

**What a block does** (an operator and unit with any blocking document):
- Cannot go **Disponible**: `POST /api/unidades/estatus/` answers 403 `documentos_vencidos` with the list of documents.
- Leaves the **rings**: `GET /api/ordenes/ofertas/` no longer lists offers for that unit, even if it was already available.
- Cannot **accept** an offer: `POST /api/ordenes/:id/aceptar/` answers 403 `documentos_vencidos`.
- A trip already in progress is never interrupted. An admin's manual assignment (`asignar`) is not blocked: it is the admin's decision.

**Settings** (one row, Django admin → Fleet → Configuración de documentos; kept apart from the pricing settings):

| Setting | Default | Meaning |
|---|---|---|
| `bloqueo_activo` | on | Master switch. Off: documents are listed and warned about, nobody is blocked. |
| `aviso_dias` | 30 | Days before expiry that count as "por_vencer". |
| `exigir_fecha` | off | A missing date also blocks. Turn on once every date has been loaded. |
| `revisar_licencia`, `revisar_poliza`, `revisar_tarjeta_circulacion` | on | Which documents are checked. |

**For Drive.** `GET /api/unidades/mis-unidades/` and the status response now include, per unit: `documentos` (the warnings: `documento`, `etiqueta`, `vence`, `dias`, `estado`) and `bloqueada_por_documentos`. Drive should show the warnings and disable the availability switch when `bloqueada_por_documentos` is true.

**For Central.** `GET /api/central/documentos/` lists the documents, worst first, with the subject (operator or unit) and fleet. `?estado=` takes a comma list of `vencido,por_vencer,sin_fecha,vigente` (default `vencido,por_vencer`). Response: `{aviso_dias, bloqueo_activo, documentos: [...]}`. Admin and superusuario see surnames; `servicio_cliente` and `consultor` see first names only. Other roles get 403.

## 2. Viewer portal data

For `viewer_gobierno` and `viewer_empresa` with `acceso_portal_viewer` on and an organization. Nobody else may use these endpoints (403).

**Who sees which orders**
- `viewer_gobierno`: orders placed by any **government or authority** organization with the same `municipio_jurisdiccion` as the viewer's organization (case-insensitive). If the viewer's organization has no jurisdiction, the portal is empty.
- `viewer_empresa`: orders placed by the viewer's own organization, **or** by clients whose email ends with one of the organization's `dominios_correo` (for example `@qualitas.com.mx`). Entries that are not a full domain (such as `@` or `.com`) are ignored, so a bad entry never exposes everybody's orders.

**Endpoints**
- `GET /api/portal/ordenes/`: the list. Filters: `estatus` (comma list), `desde` and `hasta` (YYYY-MM-DD, on the request date), `q` (folio, official folio, tow-truck plates or the vehicle's plates), `limite` (default 50, max 200) and `desplazamiento`. Returns `total`, `resumen` (`servicios_concluidos` and `importe_concluido` over the filtered completed orders) and `resultados`.
- `GET /api/portal/ordenes/:id/`: the dossier. The order summary plus coordinates, timeline (`historial`), travelled route, the client's and operator's **first names**, the tow truck, and the evidence: vehicle data (make, model, plates, color, official number, reasons), traffic agent, the five photos plus extra ones, the client's signature and the report notes. `evidencia` is `null` until the operator saves it.
- `GET /api/portal/ordenes/exportar/`: the same filtered list as CSV (UTF-8 with a byte-order mark, up to 5000 rows). Cells that start with `=`, `+`, `-` or `@` get a leading apostrophe so a spreadsheet never runs them as formulas.

**Official folio.** For a government viewer whose organization has `requiere_folio_oficio` on, the dossier and the export need `?folio_oficio=...` or they answer 400 `folio_oficio_requerido`. The list does not need it (it shows no photos or people).

**Audit.** Every list, dossier and export is written to the audit log (`portal_listado`, `portal_consulta_expediente`, `portal_exportacion`) with the viewer, folio, vehicle plates and the official folio given.

**Privacy.** The payout split (owner, TOWZ, reserve, driver), card references, phone numbers and surnames never appear. Money is the total, any cancellation charge and the payment method.

## Assumptions to confirm with the manager
- Documents: the day after the expiry date is the first blocked day; 30 days is the warning window; a missing date does not block until `exigir_fecha` is turned on; an admin may force-assign despite expired documents.
- Which unit documents count (only policy and circulation card; verification sticker, permits and others are not tracked).
- Portal: whether a company sees orders by email domain as well as by organization; whether government needs the official folio only for dossiers and exports (as built) or also for the list; whether viewers should see the order's total and payment method (as built).
- Photo links in dossiers are the unguessable addresses we already use, so a viewer can open them without a separate login. That matches how Cliente and Central show photos today.

## Not built
- Central and Drive screens for these endpoints.
- A viewer account creation flow beyond the Directory (a viewer needs `acceso_portal_viewer` and an organization set in Central).
- Email or push reminders before a document expires.


## 9 Dec answers applied (viewer rules and the suggestion box)

- **Company viewers (`viewer_empresa`).** They see an order only if it belongs to the viewer's organization **and** the client's email ends with one of the organization's authorized `dominios_correo`. Both conditions are required. With no valid domain configured the portal is empty. Edit the domains in Django admin (Organizaciones, field `dominios_correo`, for example `["@empresa.com"]`). There is no Central screen for it yet.
- **No money for viewers.** Neither viewer type sees the total, the payment method, the cancellation charge or the "importe concluido" summary, in the API, the CSV or the Central screens. `resumen` only carries `servicios_concluidos`. Billing questions go to `factura@towz.mx` (text on the portal screen).
- **Government folio.** Unchanged and verified by tests: where `requiere_folio_oficio` is on, a dossier or an export without `folio_oficio` answers 400 `folio_oficio_requerido`, and every lookup is written to the audit log with the folio given.
- **Buzón de sugerencias.** `POST /api/sugerencias/` `{texto}` (any signed-in user, max 2000 characters, 5 per hour per user) is called from Cliente's profile. `GET /api/sugerencias/?leida=false` and `POST /api/sugerencias/:id/leida/` are superuser-only; marking as read is written to the audit log. Central shows it in Panel de control, Buzón de sugerencias, when the server is connected. The text is stored for life with the sender.
