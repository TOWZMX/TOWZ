"""Chat between the client and the operator of one order. Text, or a photo uploaded earlier with purpose "chat"; contact numbers
in the text are refused so the conversation stays in the app. Only the order's client and operator can read or write, and writing is open only while the service is in progress."""
import re
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.archivos.models import Proposito
from apps.archivos.validacion import resolver
from apps.notifications.servicio import al_confirmar

from .models import ChatMensaje, EmisorRol, EstatusOrden, Orden

EN_CURSO = (EstatusOrden.ASIGNADA, EstatusOrden.EN_ORIGEN, EstatusOrden.MANIOBRA, EstatusOrden.EN_TRASLADO, EstatusOrden.DESCENSO)
MAX_POR_MINUTO = 20
LIMITE_LISTA = 200


def contiene_numero_de_contacto(texto: str) -> bool:
    """Same rule as the apps: seven or more digits once spaces, dots, dashes, plus signs and parentheses are removed."""
    return bool(re.search(r"\d{7,}", re.sub(r"[\s().\-+]", "", texto)))


def _err(codigo, http=400):
    return Response({"codigo": codigo}, status=http)


class MensajeSerializer(serializers.Serializer):
    texto = serializers.CharField(max_length=500, trim_whitespace=True, required=False, allow_blank=True, default="")
    foto_url = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if not attrs["texto"] and not attrs["foto_url"]:
            raise serializers.ValidationError({"texto": "Escribe un mensaje o adjunta una foto."})
        return attrs


def _json(m: ChatMensaje) -> dict:
    d = {"id": str(m.pk), "de": "cliente" if m.emisor_rol == EmisorRol.CLIENTE else "conductor", "texto": m.texto, "ts": m.ts.isoformat()}
    if m.foto_url:
        d["foto_url"] = m.foto_url
    return d


class ChatOrdenView(APIView):
    """GET `?despues=<ISO time>`: the messages after that moment (all of them, up to 200, without it). POST `{texto}`: send one."""

    def _orden(self, request, pk):
        orden = get_object_or_404(Orden, pk=pk)
        if request.user.pk not in (orden.cliente_id, orden.operador_id):
            return None
        return orden

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        orden = self._orden(request, pk)
        if orden is None:
            return _err("sin_permiso", 403)
        qs = orden.mensajes.all()
        despues = parse_datetime(request.query_params.get("despues", "") or "")
        if despues is not None:
            qs = qs.filter(ts__gt=despues)
        return Response({"activo": orden.estatus in EN_CURSO, "mensajes": [_json(m) for m in qs[:LIMITE_LISTA]]})

    @extend_schema(request=MensajeSerializer, responses={201: None})
    def post(self, request, pk):
        s = MensajeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        texto = s.validated_data["texto"]
        foto = s.validated_data["foto_url"]
        with transaction.atomic():
            orden = get_object_or_404(Orden.objects.select_for_update(), pk=pk)
            if request.user.pk not in (orden.cliente_id, orden.operador_id):
                return _err("sin_permiso", 403)
            if orden.estatus not in EN_CURSO:
                return _err("chat_cerrado", 409)
            if texto and contiene_numero_de_contacto(texto):
                return _err("numero_de_contacto")
            if foto:
                try:
                    foto = resolver(foto, request, (Proposito.CHAT,), orden)
                except serializers.ValidationError as e:
                    return Response({"foto_url": e.detail}, status=400)
            if ChatMensaje.objects.filter(orden=orden, emisor=request.user, ts__gte=timezone.now() - timedelta(minutes=1)).count() >= MAX_POR_MINUTO:
                return _err("demasiados_mensajes", 429)
            es_cliente = request.user.pk == orden.cliente_id
            m = ChatMensaje.objects.create(orden=orden, emisor=request.user, emisor_rol=EmisorRol.CLIENTE if es_cliente else EmisorRol.OPERADOR, texto=texto, foto_url=foto)
            otro = orden.operador if es_cliente else orden.cliente
            if otro is not None:
                al_confirmar("chat_mensaje", [otro], orden=orden)
        return Response(_json(m), status=201)
