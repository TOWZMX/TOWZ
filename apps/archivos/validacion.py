"""Photo links stored on orders must be our own uploads, by the right person, for the right purpose."""
import re
from urllib.parse import urlparse

from rest_framework import serializers

from apps.accounts.models import RolUsuario

from .models import Archivo

RUTA = re.compile(r"^/api/archivos/(?P<id>[0-9a-f-]{36})/(?P<token>[\w-]{20,40})/$")


def archivo_desde_url(url: str):
    m = RUTA.match(urlparse(url or "").path)
    if not m:
        return None
    try:
        a = Archivo.objects.filter(pk=m["id"]).first()
    except (ValueError, Exception):
        return None
    return a if a and a.token == m["token"] else None


def resolver(url, request, propositos, orden=None) -> str:
    """Return the canonical address of the file behind `url`, or raise a field error."""
    a = archivo_desde_url(url)
    if a is None:
        raise serializers.ValidationError("Usa una foto subida a TOWZ (POST /api/archivos/).")
    u = request.user
    es_admin = u.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
    if a.proposito not in propositos:
        raise serializers.ValidationError("Esta foto se subió para otro uso.")
    if a.subida_por_id != u.pk and not es_admin:
        raise serializers.ValidationError("Esa foto la subió otra persona.")
    if a.orden_id and orden is not None and a.orden_id != orden.pk:
        raise serializers.ValidationError("Esa foto pertenece a otra orden.")
    return request.build_absolute_uri(a.ruta())
