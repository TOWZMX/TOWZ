"""Organizations that use the viewer portal (government, authorities, insurers, companies), for Central.

Central needs one thing from them: the authorized email domains of a company or insurer (`dominios_correo`), which decide
which clients' orders its viewers see (see apps/orders/portal.py). A company with no valid domain sees nothing.
Admins and superusers read and edit them. Every change is written to the audit log.
"""
import re

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.service import registrar

from .models import Organizacion, TipoEntidad
from .permissions import EsAdminOSuperior

# The same shape the portal accepts: "@company.com.mx". A loose entry such as "@" or ".com" would match everyone.
DOMINIO = re.compile(r"@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}")
MAX_DOMINIOS = 20
TIPOS_PORTAL = [TipoEntidad.GOBIERNO, TipoEntidad.AUTORIDAD, TipoEntidad.ASEGURADORA, TipoEntidad.EMPRESA]


def normalizar_dominios(valores) -> list[str]:
    """Trim, lowercase, add the leading @ and drop repeats. Raises a ValidationError naming the entries that are not a domain."""
    limpios, malos = [], []
    for v in valores:
        d = str(v).strip().lower()
        if not d:
            continue
        if not d.startswith("@"):
            d = "@" + d
        if DOMINIO.fullmatch(d):
            if d not in limpios:
                limpios.append(d)
        else:
            malos.append(str(v).strip())
    if malos:
        raise serializers.ValidationError({"dominios_correo": f"No son dominios válidos: {', '.join(malos)}"})
    if len(limpios) > MAX_DOMINIOS:
        raise serializers.ValidationError({"dominios_correo": f"Máximo {MAX_DOMINIOS} dominios."})
    return limpios


class EntradaOrg(serializers.Serializer):
    dominios_correo = serializers.ListField(child=serializers.CharField(max_length=120, allow_blank=True), max_length=50)

    def validate_dominios_correo(self, v):
        return normalizar_dominios(v)


def _json(o: Organizacion) -> dict:
    return {
        "id": str(o.pk), "nombre": o.nombre_comercial, "tipo": o.tipo_entidad, "dominios_correo": list(o.dominios_correo or []),
        "municipio_jurisdiccion": o.municipio_jurisdiccion, "requiere_folio_oficio": o.requiere_folio_oficio, "activo": o.activo,
    }


class OrganizacionesPortalView(APIView):
    """GET: the organizations that use the portal, with their authorized email domains."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = Organizacion.objects.filter(tipo_entidad__in=TIPOS_PORTAL).order_by("nombre_comercial")
        return Response([_json(o) for o in qs])


class OrganizacionDominiosView(APIView):
    """PATCH {dominios_correo: [...]}: replace the authorized email domains of an organization."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=EntradaOrg, responses={200: None})
    def patch(self, request, pk):
        org = get_object_or_404(Organizacion, pk=pk, tipo_entidad__in=TIPOS_PORTAL)
        s = EntradaOrg(data=request.data)
        s.is_valid(raise_exception=True)
        antes, despues = list(org.dominios_correo or []), s.validated_data["dominios_correo"]
        org.dominios_correo = despues
        org.save(update_fields=["dominios_correo"])
        registrar(request.user, "central", "organizacion_dominios_actualizados", organizacion=str(org.pk), antes=antes, despues=despues)
        return Response(_json(org))
