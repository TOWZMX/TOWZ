"""Buzón de sugerencias. Any signed-in user sends one from the profile modal; only superusers read them (9 Dec answers)."""
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.service import registrar
from apps.core.throttles import ThrottleSugerencias

from .models import RolUsuario, Sugerencia


class EsSuperusuario(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.activo and u.rol == RolUsuario.SUPERUSUARIO)


class SugerenciaEntrada(serializers.Serializer):
    texto = serializers.CharField(max_length=2000, trim_whitespace=True)


class SugerenciaSalida(serializers.ModelSerializer):
    usuario = serializers.SerializerMethodField()

    class Meta:
        model = Sugerencia
        fields = ("id", "creado_en", "texto", "leida", "leida_en", "usuario")

    def get_usuario(self, o):
        u = o.usuario
        return {"id": str(u.pk), "correo": u.correo, "nombre": f"{u.nombre_pila} {u.apellidos}".strip(), "rol": u.rol}


class SugerenciasView(APIView):
    """POST: send a suggestion (any signed-in user). GET: list them (superusers only). Filter: ?leida=true|false."""

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "POST" else [EsSuperusuario()]

    def get_throttles(self):
        return [ThrottleSugerencias()] if self.request.method == "POST" else super().get_throttles()

    @extend_schema(request=SugerenciaEntrada, responses={201: None})
    def post(self, request):
        s = SugerenciaEntrada(data=request.data)
        s.is_valid(raise_exception=True)
        obj = Sugerencia.objects.create(usuario=request.user, texto=s.validated_data["texto"])
        return Response({"id": str(obj.pk)}, status=201)

    @extend_schema(responses={200: SugerenciaSalida(many=True)})
    def get(self, request):
        qs = Sugerencia.objects.select_related("usuario")
        leida = request.query_params.get("leida")
        if leida in ("true", "false"):
            qs = qs.filter(leida=(leida == "true"))
        total, no_leidas = qs.count(), Sugerencia.objects.filter(leida=False).count()
        return Response({"total": total, "no_leidas": no_leidas, "resultados": SugerenciaSalida(qs[:200], many=True).data})


class SugerenciaLeidaView(APIView):
    """POST marks one as read (superusers only)."""

    permission_classes = [EsSuperusuario]

    @extend_schema(request=None, responses={200: SugerenciaSalida})
    def post(self, request, pk):
        o = get_object_or_404(Sugerencia.objects.select_related("usuario"), pk=pk)
        if not o.leida:
            o.leida, o.leida_por, o.leida_en = True, request.user, timezone.now()
            o.save(update_fields=["leida", "leida_por", "leida_en"])
            registrar(request.user, "central", "sugerencia_leida", sugerencia=str(o.pk))
        return Response(SugerenciaSalida(o).data)
