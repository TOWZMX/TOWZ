from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Organizacion, Usuario


@admin.register(Organizacion)
class OrganizacionAdmin(admin.ModelAdmin):
    list_display = ("nombre_comercial", "tipo_entidad", "rfc", "metodo_pago_autorizado", "efectivo_suspendido", "bloqueo_manual", "activo")
    list_filter = ("tipo_entidad", "activo", "efectivo_suspendido", "bloqueo_manual")
    search_fields = ("nombre_comercial", "razon_social", "rfc")

    def save_model(self, request, obj, form, change):
        # Switching cash off or on by hand here is a manual block: the balance coming down does not lift it.
        if change and "efectivo_suspendido" in form.changed_data:
            obj.bloqueo_manual = obj.efectivo_suspendido
        super().save_model(request, obj, form, change)


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ("correo",)
    list_display = ("correo", "nombre_pila", "apellidos", "rol", "organizacion", "activo")
    list_filter = ("rol", "activo", "pendiente_validacion")
    search_fields = ("correo", "nombre_pila", "apellidos", "telefono")
    fieldsets = (
        (None, {"fields": ("correo", "password")}),
        ("Persona", {"fields": ("nombre_pila", "apellidos", "telefono", "avatar_url", "rfc_facturacion", "correo_verificado")}),
        ("Rol y organización", {"fields": ("rol", "organizacion", "parent_socio", "pendiente_validacion", "activo")}),
        ("Permisos", {"fields": ("permiso_facturacion", "acceso_app_cliente", "acceso_portal_viewer", "es_operador_activo", "requiere_cambio_password")}),
        ("Operador", {"fields": ("licencia_numero", "licencia_vigencia", "clabe_operador")}),
        ("Django", {"classes": ("collapse",), "fields": ("is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("correo", "nombre_pila", "rol", "password1", "password2")}),)
