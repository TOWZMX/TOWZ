from django.contrib import admin

from .models import FacturaCfdi, MovimientoCuentaCorriente, PagoSocio

admin.site.register(FacturaCfdi)
admin.site.register(MovimientoCuentaCorriente)
admin.site.register(PagoSocio)
