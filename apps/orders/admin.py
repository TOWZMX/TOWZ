from django.contrib import admin, messages

from .models import ChatMensaje, FolioContador, ManiobraEvidencia, Orden, OrdenEstatusHistorial


class HistorialInline(admin.TabularInline):
    model = OrdenEstatusHistorial
    extra = 0


@admin.register(Orden)
class OrdenAdmin(admin.ModelAdmin):
    list_display = ("folio_global", "estatus", "canal_origen", "tipo_unidad", "total_final", "metodo_pago", "ts_solicitud")
    list_filter = ("estatus", "canal_origen", "metodo_pago", "estatus_pago")
    search_fields = ("folio_global", "origen_direccion", "destino_direccion")
    raw_id_fields = ("cliente", "operador", "unidad", "organizacion_cliente", "organizacion_socio", "cancelado_por")
    readonly_fields = ("share_token",)
    inlines = [HistorialInline]
    actions = ["reintentar_pago_pendiente"]

    @admin.action(description="Reintentar cobro o liberación pendiente de tarjeta")
    def reintentar_pago_pendiente(self, request, queryset):
        from apps.payments.service import procesar_pendiente

        hechos = sum(procesar_pendiente(o.pk) for o in queryset.filter(pago_pendiente__isnull=False))
        self.message_user(request, f"Pagos completados: {hechos}", messages.INFO)


admin.site.register(ManiobraEvidencia)
admin.site.register(ChatMensaje)
admin.site.register(FolioContador)
