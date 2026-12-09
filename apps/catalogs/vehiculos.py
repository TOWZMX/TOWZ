"""Loads the vehicle catalog (table 6) from the designer's CSVs. Safe to run many times: it only adds rows that are missing,
so edits made in Central (deactivated or corrected rows) are never overwritten."""
import csv
import re
from pathlib import Path

DATOS = Path(__file__).parent / "data"
RANGO = re.compile(r"^\s*(\d{4})\s*[–-]\s*(\d{4})\s*$")
PESO = re.compile(r"^\s*(\d+(?:\.\d+)?)")


def anios_de(texto):
    """'1981 – 1984' -> [1981, 1982, 1983, 1984]; a single year works too; anything else -> []."""
    texto = (texto or "").strip()
    m = RANGO.match(texto)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return list(range(min(a, b), max(a, b) + 1))
    return [int(texto)] if re.fullmatch(r"\d{4}", texto) else []


def peso_de(texto):
    """'8.8 t' -> 8.8; '12.5 t (Vacío)' -> 12.5; empty or unreadable -> None."""
    m = PESO.match(texto or "")
    return float(m.group(1)) if m else None


def _filas_civil():
    with open(DATOS / "vehiculos_civil.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            yield dict(segmento="civil", marca=r["Marca"].strip(), modelo=r["Modelo"].strip(), categoria=r["Tipo de Vehículo"].strip(),
                       anios_disponibles=anios_de(r["Rango de Años"]), rodaje="", peso_ton=None)


def _filas_industrial():
    with open(DATOS / "vehiculos_industrial.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            yield dict(segmento="industrial", marca=r["Marca"].strip(), modelo=r["Modelo"].strip(),
                       categoria=r["Tipo de Vehículo / Maquinaria"].strip(), anios_disponibles=[],
                       rodaje=r["Rodaje"].strip(), peso_ton=peso_de(r["Peso Aprox. (Ton)"]))


def cargar(modelo=None):
    """Adds the missing rows. Returns how many were created. `modelo` lets a migration pass its historical model."""
    if modelo is None:
        from .models import VehiculoMaestro as modelo
    existentes = set(modelo.objects.values_list("segmento", "marca", "modelo", "categoria"))
    nuevos = []
    for fila in [*_filas_civil(), *_filas_industrial()]:
        clave = (fila["segmento"], fila["marca"], fila["modelo"], fila["categoria"])
        if not fila["marca"] or not fila["modelo"] or clave in existentes:
            continue
        existentes.add(clave)
        nuevos.append(modelo(**fila))
    modelo.objects.bulk_create(nuevos, batch_size=500)
    return len(nuevos)
