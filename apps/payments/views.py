import hmac

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsSuperusuario
from apps.accounts.models import RolUsuario
from apps.core.throttles import ThrottleTarjetas, ThrottleWebhook

from . import service
from .errors import PagoError, PagoRechazado, PagosNoDisponibles, TarjetaError
from .models import ConektaEvento


class ConfigView(APIView):
    """The public key the apps use to turn a card into a token. The card number never reaches our server."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request):
        gw = service.gateway()
        return Response({"proveedor": "conekta", "configurado": gw.configurado(), "public_key": settings.CONEKTA_PUBLIC_KEY if gw.configurado() else ""})


class TarjetaSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    marca = serializers.CharField(read_only=True)
    ultimos4 = serializers.CharField(read_only=True)
    exp_mes = serializers.IntegerField(read_only=True)
    exp_anio = serializers.IntegerField(read_only=True)


class GuardarTarjetaSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=120)


class SoloCliente(IsAuthenticated):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.rol == RolUsuario.CLIENTE and not request.user.sin_cuenta


def _error_tarjeta(e):
    if isinstance(e, PagoRechazado):
        return Response({"codigo": e.codigo}, status=status.HTTP_402_PAYMENT_REQUIRED)
    if isinstance(e, PagosNoDisponibles):
        return Response({"codigo": e.codigo}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({"codigo": e.codigo}, status=status.HTTP_404_NOT_FOUND if e.codigo == "tarjeta_no_existe" else status.HTTP_409_CONFLICT)


class TarjetasView(APIView):
    """The client's saved cards: brand, last four digits and expiry. The card number never reaches us."""

    permission_classes = [SoloCliente]
    throttle_classes = [ThrottleTarjetas]

    @extend_schema(responses={200: TarjetaSerializer(many=True)})
    def get(self, request):
        return Response(TarjetaSerializer(service.tarjetas_de(request.user), many=True).data)

    @extend_schema(request=GuardarTarjetaSerializer, responses={201: TarjetaSerializer})
    def post(self, request):
        s = GuardarTarjetaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not service.gateway().configurado():
            return Response({"codigo": "pagos_no_configurados"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            tarjeta = service.guardar_tarjeta(request.user, s.validated_data["token"])
        except PagoError as e:
            return _error_tarjeta(e)
        return Response(TarjetaSerializer(tarjeta).data, status=status.HTTP_201_CREATED)


class TarjetaDetalleView(APIView):
    permission_classes = [SoloCliente]
    throttle_classes = [ThrottleTarjetas]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        try:
            service.borrar_tarjeta(request.user, pk)
        except PagoError as e:
            return _error_tarjeta(e)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WebhookView(APIView):
    """Conekta notifications. Only the order id is taken from the body; the state is re-read from Conekta."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleWebhook]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        token = settings.CONEKTA_WEBHOOK_TOKEN
        if token and not hmac.compare_digest(request.query_params.get("t", ""), token):
            return Response(status=status.HTTP_403_FORBIDDEN)
        cuerpo = request.data if isinstance(request.data, dict) else {}
        tipo = str(cuerpo.get("type", ""))[:60]
        obj = (cuerpo.get("data") or {}).get("object") or {}
        order_id = obj.get("id") if tipo.startswith("order.") else obj.get("order_id")
        if not isinstance(order_id, str) or not order_id:
            ConektaEvento.objects.create(tipo=tipo, resultado="ping" if tipo == "webhook_ping" else "sin_orden")
            return Response({"ok": True})
        try:
            resultado = service.sincronizar(order_id[:80])
        except PagoError:
            return Response(status=status.HTTP_503_SERVICE_UNAVAILABLE)  # Conekta will retry
        ConektaEvento.objects.create(tipo=tipo, conekta_order_id=order_id[:80], resultado=resultado)
        return Response({"ok": True})


class PruebaSerializer(serializers.Serializer):
    token = serializers.CharField(required=False, default="tok_test_visa_4242")


class PruebaView(APIView):
    """Staging smoke test, superusuario only and only while CONEKTA_SMOKE_TEST=true. Runs the real calls with a
    test token: pre-authorize $10, capture $5 and refund $1, then pre-authorize $10 and release it. Returns each step."""

    permission_classes = [EsSuperusuario]

    @extend_schema(request=PruebaSerializer, responses={200: None})
    def post(self, request):
        if not settings.CONEKTA_SMOKE_TEST:
            return Response({"codigo": "prueba_desactivada"}, status=status.HTTP_404_NOT_FOUND)
        token = PruebaSerializer(data=request.data)
        token.is_valid(raise_exception=True)
        token = token.validated_data["token"]
        gw, pasos = service.gateway(), []

        def paso(nombre, f):
            try:
                r = f()
                pasos.append({"paso": nombre, "ok": True, "resultado": r})
                return r
            except PagoError as e:
                pasos.append({"paso": nombre, "ok": False, "codigo": e.codigo, "detalle": e.detalle})
                return None

        a = paso("preautorizar_1000_centavos", lambda: gw.preautorizar("prueba-captura", 1000, token, request.user))
        if a:
            paso("capturar_500_centavos", lambda: gw.capturar(a["id"], 500) and "ok")
            paso("leer_estado_tras_captura", lambda: gw.obtener(a["id"]).get("payment_status"))
            def reembolsar_probando():
                from .conekta import RAZONES_REEMBOLSO, RAZON_REEMBOLSO_DEFAULT
                ultimo = None
                for razon in [RAZON_REEMBOLSO_DEFAULT, *sorted(RAZONES_REEMBOLSO - {RAZON_REEMBOLSO_DEFAULT})]:
                    try:
                        gw.reembolsar(a["id"], 100, razon)
                        return f"ok con reason={razon}"
                    except PagoError as e:
                        ultimo = f"{razon}: {e}"
                        if "reason" not in str(e):
                            break
                raise PagoError(ultimo)
            paso("reembolsar_100_centavos", reembolsar_probando)
            paso("leer_estado_tras_reembolso", lambda: {k: v for k, v in gw.obtener(a["id"]).items() if k in ("payment_status", "amount", "amount_refunded")})
        b = paso("preautorizar_1000_centavos_para_liberar", lambda: gw.preautorizar("prueba-liberar", 1000, token, request.user))
        if b:
            paso("liberar", lambda: gw.liberar(b["id"]) and "ok")
            paso("leer_estado_tras_liberar", lambda: gw.obtener(b["id"]).get("payment_status"))
        return Response({"todo_ok": all(p["ok"] for p in pasos), "pasos": pasos})
