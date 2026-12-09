# Vehicle catalog

The list of makes and models the apps use to fill the evidence form (table 6, `VehiculoMaestro`).

## Data
- Loaded from the designer's CSVs, copied to `apps/catalogs/data/` (`vehiculos_civil.csv`, `vehiculos_industrial.csv`).
  About 870 civil and 229 industrial rows.
- **Civil rows:** make, model, category (Auto, Camioneta / SUV, Deportivo / Exótico, Pickup Ligera / Recreativa,
  Comercial / Chasis / Van) and the years it was sold. A range such as "1981 – 1984" is stored as the list of years.
- **Industrial rows:** make, model, category, rodaje (wheels or tracks) and approximate weight in tons. "12.5 t (Vacío)"
  is stored as 12.5. They have no years.
- The load runs in migration `0005_seed_vehiculos` and by hand with `python manage.py cargar_vehiculos`. It only adds
  rows that are missing (same segment, make, model and category), so rows edited or deactivated in Central stay as they are.

## Endpoints
| Endpoint | Who | What |
|---|---|---|
| `GET /api/catalogos/vehiculos/` | any signed-in user | List. Filters `?segmento=civil\|industrial`, `?marca=`, `?q=` (make or model). Staff can add `?todos=1` to include deactivated rows. |
| `POST /api/central/vehiculos/` | admin, superuser | Add one vehicle. 409 `vehiculo_ya_existe` if it is already there. |
| `PATCH /api/central/vehiculos/<id>/` | admin, superuser | Change make, model, category, rodaje, weight or `activo`. Rows are never deleted: `activo: false` hides them from the apps. |
| `POST /api/central/vehiculos/importar/` | admin, superuser | Bulk add `{"filas": [...]}` (up to 3000). Existing ones are skipped, bad rows are reported by number. |

Each row: `id, segmento, marca, modelo, categoria, desde, hasta, anios, rodaje, peso_ton, activo`.
Every change is written to the audit trail (`vehiculo_agregado`, `vehiculo_modificado`, `vehiculos_importacion`).

## Notes
- The evidence form still stores the vehicle as text on the order (brand, model, year, segment). The catalog is only a
  pick list, so changing or deactivating a row never changes an existing order.
- Central's Vehículos and Industrial tabs read and write through these endpoints when the server is configured.
