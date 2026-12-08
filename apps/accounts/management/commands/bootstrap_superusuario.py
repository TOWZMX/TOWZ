import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from apps.accounts.models import RolUsuario, Usuario


class Command(BaseCommand):
    help = (
        "Create the first superusuario from BOOTSTRAP_SUPERUSER_EMAIL and BOOTSTRAP_SUPERUSER_PASSWORD. "
        "Runs on every start and does nothing unless both are set and no active superusuario exists. "
        "Remove the password variable afterwards."
    )

    def handle(self, *args, **opts):
        correo = os.environ.get("BOOTSTRAP_SUPERUSER_EMAIL", "").strip().lower()
        password = os.environ.get("BOOTSTRAP_SUPERUSER_PASSWORD", "")
        if not correo or not password:
            return
        if Usuario.objects.filter(rol=RolUsuario.SUPERUSUARIO, activo=True).exists():
            self.stdout.write("bootstrap_superusuario: ya existe un superusuario; no se hizo nada.")
            return
        try:
            validate_password(password)
        except ValidationError as e:
            self.stderr.write("bootstrap_superusuario: contraseña rechazada: " + " ".join(e.messages))
            return
        nombre = os.environ.get("BOOTSTRAP_SUPERUSER_NAME", "Superusuario")
        Usuario.objects.create_superuser(correo, password, nombre_pila=nombre, correo_verificado=True)
        self.stdout.write(f"bootstrap_superusuario: creado {correo}. Borra BOOTSTRAP_SUPERUSER_PASSWORD de las variables.")
