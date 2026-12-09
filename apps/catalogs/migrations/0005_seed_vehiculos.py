from django.db import migrations


def cargar(apps, schema_editor):
    from apps.catalogs.vehiculos import cargar as cargar_vehiculos
    cargar_vehiculos(apps.get_model("catalogs", "VehiculoMaestro"))


class Migration(migrations.Migration):
    dependencies = [("catalogs", "0004_agenda")]
    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
