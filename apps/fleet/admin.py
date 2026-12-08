from django.contrib import admin

from .models import UbicacionPing, UnidadFlotilla


@admin.register(UnidadFlotilla)
class UnidadFlotillaAdmin(admin.ModelAdmin):
    list_display = ("numero_economico", "placas", "organizacion", "tipo_unidad", "estatus_operativo", "activo")
    list_filter = ("estatus_operativo", "tipo_unidad", "activo")
    search_fields = ("numero_economico", "placas")


@admin.register(UbicacionPing)
class UbicacionPingAdmin(admin.ModelAdmin):
    list_display = ("unidad", "lat", "lng", "ts_dispositivo")
    raw_id_fields = ("unidad", "orden")
