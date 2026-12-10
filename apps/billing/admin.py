from django.contrib import admin

from .models import ComplementoPago, ConfiguracionFiscal, FacturaCfdi, MovimientoCuentaCorriente, PagoSocio

admin.site.register(FacturaCfdi)
admin.site.register(ComplementoPago)
admin.site.register(MovimientoCuentaCorriente)
admin.site.register(PagoSocio)


@admin.register(ConfiguracionFiscal)
class ConfiguracionFiscalAdmin(admin.ModelAdmin):
    list_display = ("clave_prod_serv", "clave_unidad", "precio_incluye_iva")

    def has_add_permission(self, request):
        return not ConfiguracionFiscal.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
