"""Fiscal defaults for invoicing, edited by the superuser in Central's Control Panel."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsSuperusuario
from apps.audit.service import registrar

from .models import ConfiguracionFiscal


class FiscalSerializer(serializers.Serializer):
    clave_prod_serv = serializers.RegexField(r"^\d{8}$", required=False, error_messages={"invalid": "La clave de producto o servicio del SAT tiene 8 dígitos."})
    clave_unidad = serializers.RegexField(r"^[A-Za-z0-9]{2,3}$", required=False, error_messages={"invalid": "La clave de unidad del SAT tiene 2 o 3 letras o números (por ejemplo E48)."})
    precio_incluye_iva = serializers.BooleanField(required=False)

    def validate_clave_unidad(self, v):
        return v.upper()


def _json(c: ConfiguracionFiscal) -> dict:
    return {"clave_prod_serv": c.clave_prod_serv, "clave_unidad": c.clave_unidad, "precio_incluye_iva": c.precio_incluye_iva}


class FiscalView(APIView):
    """GET the fiscal defaults; PATCH to change some of them. Superuser only: the product key must be confirmed by the accountant."""

    permission_classes = [EsSuperusuario]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(_json(ConfiguracionFiscal.actual()))

    @extend_schema(request=FiscalSerializer, responses={200: None})
    def patch(self, request):
        s = FiscalSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        c = ConfiguracionFiscal.actual()
        antes = _json(c)
        for campo, valor in s.validated_data.items():
            setattr(c, campo, valor)
        c.save()
        despues = _json(c)
        if antes != despues:
            registrar(request.user, "central", "config_fiscal_modificada", antes=antes, despues=despues)
        return Response(despues)
