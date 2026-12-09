from django.contrib import admin

from . import models


@admin.register(models.ConfiguracionGlobal)
class ConfiguracionGlobalAdmin(admin.ModelAdmin):
    """Single row. Every percentage, limit and switch is editable at any time; Django logs each change."""

    def has_add_permission(self, request):
        return not models.ConfiguracionGlobal.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.UnidadTarifa)
class UnidadTarifaAdmin(admin.ModelAdmin):
    list_display = ("clave", "nombre_corto", "banderazo", "por_km", "cargo_minimo", "activo")
    list_editable = ("banderazo", "por_km", "activo")


@admin.register(models.VentanaRecargo)
class VentanaRecargoAdmin(admin.ModelAdmin):
    list_display = ("tipo", "desde", "hasta", "pct_maximo", "activo")
    list_editable = ("desde", "hasta", "pct_maximo", "activo")


@admin.register(models.DiaFestivo)
class DiaFestivoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "conmemoracion", "ambito", "activo")
    list_filter = ("activo", "ambito")
    date_hierarchy = "fecha"


@admin.register(models.MotivoCancelacion)
class MotivoCancelacionAdmin(admin.ModelAdmin):
    list_display = ("texto", "posicion", "pide_texto_libre", "activo")
    list_editable = ("posicion", "activo")


@admin.register(models.RazonManiobra)
class RazonManiobraAdmin(admin.ModelAdmin):
    list_display = ("texto", "posicion", "activo")
    list_editable = ("posicion", "activo")


@admin.register(models.ConceptoAuxilioVial)
class ConceptoAuxilioVialAdmin(admin.ModelAdmin):
    list_display = ("concepto", "costo_base", "aplica_condiciones", "activo")
    list_editable = ("costo_base", "activo")


@admin.register(models.VehiculoMaestro)
class VehiculoMaestroAdmin(admin.ModelAdmin):
    list_display = ("marca", "modelo", "segmento", "categoria", "activo")
    list_filter = ("segmento", "activo")
    search_fields = ("marca", "modelo")


@admin.register(models.EntradaAgenda)
class EntradaAgendaAdmin(admin.ModelAdmin):
    list_display = ("tipo", "nombre", "contacto", "activo")
    list_filter = ("tipo", "activo")
    search_fields = ("nombre", "contacto")
