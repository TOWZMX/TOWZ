from django.contrib import admin

from .models import ConfiguracionDocumentos, UbicacionPing, UnidadFlotilla


@admin.register(UnidadFlotilla)
class UnidadFlotillaAdmin(admin.ModelAdmin):
    list_filter = ("estatus_operativo", "tipo_unidad", "activo")
    list_display = ("numero_economico", "placas", "organizacion", "tipo_unidad", "estatus_operativo", "poliza_vigencia", "tarjeta_circulacion_vigencia", "activo")
    search_fields = ("numero_economico", "placas")


@admin.register(UbicacionPing)
class UbicacionPingAdmin(admin.ModelAdmin):
    list_display = ("unidad", "lat", "lng", "ts_dispositivo")
    raw_id_fields = ("unidad", "orden")


@admin.register(ConfiguracionDocumentos)
class ConfiguracionDocumentosAdmin(admin.ModelAdmin):
    """Single row. Controls the license and document expiry blocking."""

    def has_add_permission(self, request):
        return not ConfiguracionDocumentos.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
