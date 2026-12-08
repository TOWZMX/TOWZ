from django.contrib import admin

from .models import Archivo


@admin.register(Archivo)
class ArchivoAdmin(admin.ModelAdmin):
    list_display = ("id", "proposito", "orden", "subida_por", "bytes", "creado_en")
    list_filter = ("proposito",)
    readonly_fields = [f.name for f in Archivo._meta.fields]

    def has_add_permission(self, request):
        return False
