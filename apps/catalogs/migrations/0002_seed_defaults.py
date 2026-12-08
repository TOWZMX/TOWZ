"""Official starting values from the manager's answers. Everything here is editable afterwards in the admin."""
import datetime

from django.db import migrations

TARIFAS = [
    # clave, nombre, descripcion, banderazo, por_km, minimo, cancelacion, maniobra, espera, segmento
    ("A", "Ligeros con Rampa", "Grúa tipo A para vehículos ligeros con rampa", 450, 38, 900, 400, 600, 250, "civil"),
    ("B", "Ligeros con Grapa", "Grúa tipo B para vehículos ligeros con grapa", 650, 45, 1200, 500, 800, 300, "civil"),
    ("C", "3.5 a 10T", "Grúa tipo C para vehículos medianos (3.5 a 10 toneladas)", 1500, 50, 3000, 900, 1500, 500, "civil"),
    ("D", "10 a 70T", "Grúa tipo D para vehículos pesados (10 a 70 toneladas)", 1500, 50, 3500, 1200, 2000, 600, "civil"),
    # F and T are seeded from B and C (manager Q1).
    ("F", "Fletes", "Fletes (valores iniciales tomados del tipo B)", 650, 45, 1200, 500, 800, 300, "civil"),
    ("T", "Traslados Especiales", "Traslados especiales (valores iniciales tomados del tipo C)", 1500, 50, 3000, 900, 1500, 500, "industrial"),
]

MOTIVOS = [
    "Ya no se necesita el servicio",
    "Tiempo de espera excesivo",
    "Error en la solicitud (dirección/datos)",
    "Vehículo o servicio incorrecto",
    "Acordado con la otra parte",
    "Problema de seguridad",
    "Otra",
]

RAZONES = [
    "Accidente vial", "Cambio de pensión/taller (traslado)", "Descompostura mecánica",
    "Desperfecto eléctrico", "Falla de frenos", "Infracción vial",
    "Inundación o arrastre de agua", "Neumático ponchado o dañado", "Operación antialcohólica",
    "Vehículo involucrado en delito / recuperación", "Vehículo mal estacionado (por autoridad)", "Otra",
]

VENTANAS = [
    ("pico", "07:00", "09:00", 15),
    ("pico", "17:00", "20:00", 20),
    ("nocturno", "22:00", "06:00", 15),
]

# 2026 only. The 2027 to 2029 calendar is still open with the manager.
FESTIVOS_2026 = [
    ("2026-01-01", "Año Nuevo"), ("2026-02-02", "Día de la Constitución"),
    ("2026-03-16", "Natalicio de Benito Juárez"), ("2026-05-01", "Día del Trabajo"),
    ("2026-09-16", "Día de la Independencia"), ("2026-11-16", "Revolución Mexicana"),
    ("2026-12-25", "Navidad"),
]


def seed(apps, schema_editor):
    get = apps.get_model
    get("catalogs", "ConfiguracionGlobal").objects.get_or_create(id=1)
    Tarifa = get("catalogs", "UnidadTarifa")
    for c, n, d, b, k, m, ca, ma, e, seg in TARIFAS:
        Tarifa.objects.get_or_create(clave=c, defaults=dict(
            nombre_corto=n, descripcion=d, banderazo=b, por_km=k, cargo_minimo=m,
            cancelacion=ca, maniobra_especial=ma, hora_espera=e, segmento_vinculado=seg))
    for i, t in enumerate(MOTIVOS):
        get("catalogs", "MotivoCancelacion").objects.get_or_create(
            texto=t, defaults=dict(posicion=i, pide_texto_libre=(t == "Otra")))
    for i, t in enumerate(RAZONES):
        get("catalogs", "RazonManiobra").objects.get_or_create(texto=t, defaults=dict(posicion=i))
    for tipo, desde, hasta, pct in VENTANAS:
        get("catalogs", "VentanaRecargo").objects.get_or_create(
            tipo=tipo, desde=desde, hasta=hasta, defaults=dict(pct_maximo=pct))
    for f, n in FESTIVOS_2026:
        get("catalogs", "DiaFestivo").objects.get_or_create(
            fecha=datetime.date.fromisoformat(f), defaults=dict(conmemoracion=n, ambito="nacional"))


class Migration(migrations.Migration):
    dependencies = [("catalogs", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
