import hmac

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import RolUsuario
from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.models import Orden

from . import imagen
from .models import Archivo, Proposito


class ThrottleSubida(UserRateThrottle):
    scope = "archivos"


class ThrottleVer(AnonRateThrottle):
    scope = "archivos_ver"


class SubirSerializer(serializers.Serializer):
    archivo = serializers.FileField()
    proposito = serializers.ChoiceField(choices=Proposito.choices)
    orden = serializers.UUIDField(required=False)


def _permitido(usuario, proposito, orden):
    """Who may upload which kind of photo."""
    admin = usuario.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
    if proposito in (Proposito.EVIDENCIA, Proposito.FIRMA):
        return orden is not None and (admin or orden.operador_id == usuario.pk)
    if proposito == Proposito.CONTEXTO:
        return usuario.rol == RolUsuario.CLIENTE and (orden is None or orden.cliente_id == usuario.pk)
    if proposito == Proposito.CHAT:
        return orden is not None and (admin or usuario.pk in (orden.cliente_id, orden.operador_id))
    return False


class SubirView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]
    throttle_classes = [ThrottleSubida]

    @extend_schema(request=SubirSerializer, responses={201: None})
    def post(self, request):
        s = SubirSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if not settings.ARCHIVOS_DISPONIBLES:
            return Response({"codigo": "almacenamiento_no_configurado"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        orden = None
        if d.get("orden"):
            orden = Orden.objects.filter(pk=d["orden"]).first()
            if orden is None:
                return Response({"codigo": "orden_no_existe"}, status=404)
        if not _permitido(request.user, d["proposito"], orden):
            return Response({"codigo": "no_permitido"}, status=403)
        cfg = ConfiguracionGlobal.actual()
        limite = cfg.foto_max_mb * 1024 * 1024
        crudo = d["archivo"].read(limite + 1)
        if len(crudo) > limite:
            return Response({"codigo": "archivo_demasiado_grande", "max_mb": cfg.foto_max_mb}, status=413)
        try:
            jpeg, ancho, alto = imagen.procesar(crudo, cfg.foto_lado_max_px, cfg.foto_calidad_jpeg)
        except imagen.ImagenInvalida as e:
            return Response({"codigo": e.codigo}, status=400)
        a = Archivo(subida_por=request.user, proposito=d["proposito"], orden=orden, bytes=len(jpeg), ancho=ancho, alto=alto)
        hoy = timezone.localdate()
        a.clave = storages["archivos"].save(f"{d['proposito']}/{hoy:%Y/%m}/{a.id}.jpg", ContentFile(jpeg))
        a.save()
        return Response({"id": a.id, "url": request.build_absolute_uri(a.ruta()), "ancho": ancho, "alto": alto}, status=status.HTTP_201_CREATED)


class VerView(APIView):
    """Public by unguessable address, so an <img> tag works. Redirects to a short-lived bucket link, or streams from local disk."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleVer]

    @extend_schema(responses={200: None})
    def get(self, request, pk, token):
        a = get_object_or_404(Archivo, pk=pk)
        if not hmac.compare_digest(a.token, token):
            raise Http404
        almacen = storages["archivos"]
        if hasattr(almacen, "bucket_name"):
            r = HttpResponseRedirect(almacen.url(a.clave))
            r["Cache-Control"] = "private, max-age=60"
            return r
        r = FileResponse(almacen.open(a.clave, "rb"), content_type="image/jpeg")
        r["Cache-Control"] = "private, max-age=300"
        r["X-Content-Type-Options"] = "nosniff"
        return r
