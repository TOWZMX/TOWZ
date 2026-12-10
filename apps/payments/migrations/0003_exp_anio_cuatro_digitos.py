from django.db import migrations
from django.db.models import F


def cuatro_digitos(apps, schema_editor):
    """Cards saved while Conekta returned a two-digit year ("30") looked expired; make them four digits."""
    apps.get_model("payments", "TarjetaGuardada").objects.filter(exp_anio__lt=100).update(exp_anio=F("exp_anio") + 2000)


class Migration(migrations.Migration):
    dependencies = [("payments", "0002_tarjetas_guardadas")]
    operations = [migrations.RunPython(cuatro_digitos, migrations.RunPython.noop)]
