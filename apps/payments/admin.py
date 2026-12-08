from django.contrib import admin

from .models import ConektaEvento


@admin.register(ConektaEvento)
class ConektaEventoAdmin(admin.ModelAdmin):
    list_display = ("recibido_en", "tipo", "conekta_order_id", "resultado")
    list_filter = ("tipo", "resultado")
