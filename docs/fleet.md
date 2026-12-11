
## Central: fleets, units and operators (Panel > Flotillas)

- `GET /api/central/flotillas/` lists fleet organizations with units and operators (`?q=`). Restricted staff see first names only, no email or phone.
- `POST /api/central/flotillas/<org>/unidades/` creates a unit; `PATCH /api/central/flotillas/unidades/<id>/` edits it (admin or above).
- Rules: placas and economic number unique (409), one active unit per operator (409 `operador_ya_asignado`), a unit in service cannot change operator or be deactivated (409 `unidad_en_servicio`).
- Operators are created with the normal `POST /api/usuarios/` (`rol: operador`, `organizacion`); the Panel tab calls it.
