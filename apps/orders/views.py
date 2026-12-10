from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Organizacion, RolUsuario
from apps.accounts.permissions import rol_requerido
from apps.audit.service import registrar
from apps.catalogs.models import ConfiguracionGlobal
from apps.payments import service as pagos
from apps.payments.errors import PagoError, PagoRechazado, PagosNoDisponibles
from apps.fleet.models import UnidadFlotilla

from . import clientes
from . import serializers as sz
from . import services
from .geo import haversine_km
from .models import CanalOrigen, EstatusOrden, ManiobraEvidencia, MetodoPago, Orden
from .pricing import aplicar_precio_a_orden, calcular_precio, calcular_reparto

EsCliente = rol_requerido(RolUsuario.CLIENTE)
EsOperador = rol_requerido(RolUsuario.OPERADOR, RolUsuario.SOCIO_FLOTILLA)
EsAdmin = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
EsCabina = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO, RolUsuario.SERVICIO_CLIENTE)


class ThrottleRastreo(AnonRateThrottle):
    scope = "login"


def _regla(e: services.ReglaDeNegocio):
    return Response({"codigo": e.codigo}, status=e.http)


def metodos_permitidos(usuario):
    return metodos_permitidos_org(usuario.organizacion)


def metodos_permitidos_org(org):
    cfg = ConfiguracionGlobal.actual()
    if org is None:
        base = {MetodoPago.CONEKTA_TARJETA, MetodoPago.PAYPAL}
        if cfg.efectivo_activo:
            base.add(MetodoPago.EFECTIVO)
        return base
    return {
        "tarjeta_digital": {MetodoPago.CONEKTA_TARJETA, MetodoPago.PAYPAL},
        "efectivo": {MetodoPago.EFECTIVO} if cfg.efectivo_activo else set(),
        "credito_ppd_transferencia": {MetodoPago.CREDITO_PPD},
    }[org.metodo_pago_autorizado]


def distancia_confiable(d):
    """A road route is never shorter than the straight line, so a client cannot quote below it.
    Until a routing service is chosen (Q17) the app supplies the road distance and this is the floor."""
    km = Decimal(d["distancia_km"])
    if all(k in d for k in ("origen_lat", "origen_lng", "destino_lat", "destino_lng")):
        km = max(km, haversine_km(d["origen_lat"], d["origen_lng"], d["destino_lat"], d["destino_lng"]))
    return km


class OrdenViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = Orden.objects.select_related("cliente", "operador", "unidad", "tipo_unidad").order_by("-ts_solicitud")
    serializer_class = sz.OrdenSerializer

    PERMISOS = {
        "create": [EsCliente], "cotizar": [EsCliente], "calificar": [EsCliente],
        "ofertas": [EsOperador], "aceptar": [EsOperador], "avanzar": [EsOperador], "soltar": [EsOperador], "evidencia": [EsOperador],
        "asignar": [EsAdmin], "reembolsar": [EsAdmin],
        "central_cotizar": [EsCabina], "central_crear": [EsCabina],
    }

    def get_permissions(self):
        return [p() for p in self.PERMISOS.get(self.action, [IsAuthenticated])]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request and self.request.user.is_authenticated:
            ctx["vista"] = sz.vista_de(self.request.user)
        return ctx

    def get_queryset(self):
        qs, u = super().get_queryset(), self.request.user
        if u.rol == RolUsuario.CLIENTE:
            return qs.filter(cliente=u)
        if u.rol == RolUsuario.OPERADOR:
            return qs.filter(operador=u)
        if u.rol == RolUsuario.SOCIO_FLOTILLA:
            return qs.filter(Q(organizacion_socio=u.organizacion) | Q(operador=u)) if u.organizacion_id else qs.filter(operador=u)
        if u.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO, RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR):
            estatus = self.request.query_params.get("estatus")
            return qs.filter(estatus=estatus) if estatus else qs
        return qs.none()  # viewers get their own portal later

    # ---- client ----
    @extend_schema(request=sz.CotizarSerializer, responses={200: None})
    @action(detail=False, methods=["post"])
    def cotizar(self, request):
        """The client sees one total, never the surcharge breakdown."""
        s = sz.CotizarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["metodo_pago"] not in metodos_permitidos(request.user):
            return Response({"codigo": "metodo_de_pago_no_permitido"}, status=403)
        p = calcular_precio(d["tipo_unidad"], distancia_confiable(d), efectivo=d["metodo_pago"] == MetodoPago.EFECTIVO)
        return Response({"total_final": p.total_final, "moneda": "MXN"})

    @extend_schema(request=sz.CrearOrdenSerializer, responses={201: sz.OrdenSerializer})
    def create(self, request, *args, **kwargs):
        s = sz.CrearOrdenSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["metodo_pago"] not in metodos_permitidos(request.user):
            return Response({"codigo": "metodo_de_pago_no_permitido"}, status=403)
        orden = Orden(
            canal_origen=CanalOrigen.APP_CLIENTE, categoria_servicio=d["categoria_servicio"], tipo_unidad=d["tipo_unidad"],
            cliente=request.user, organizacion_cliente=request.user.organizacion, metodo_pago=d["metodo_pago"],
            origen_direccion=d["origen_direccion"], origen_lat=d["origen_lat"], origen_lng=d["origen_lng"],
            destino_direccion=d["destino_direccion"], destino_lat=d["destino_lat"], destino_lng=d["destino_lng"],
            destino_tipo=d.get("destino_tipo", ""), destino_detalle=d.get("destino_detalle", ""),
            foto_contexto_cliente_url=d.get("foto_contexto_cliente_url", ""),
        )
        card = orden.metodo_pago == MetodoPago.CONEKTA_TARJETA
        if card:
            if not d.get("token_tarjeta") and not d.get("tarjeta_id"):
                return Response({"codigo": "token_tarjeta_requerido"}, status=400)
            if not pagos.gateway().configurado():
                return Response({"codigo": "pagos_no_configurados"}, status=503)
            tarjeta = None
            if d.get("tarjeta_id"):
                tarjeta = pagos.tarjeta_para_pagar(request.user, d["tarjeta_id"])
                if tarjeta is None:
                    return Response({"codigo": "tarjeta_no_existe"}, status=404)
            elif d.get("guardar_tarjeta"):
                try:
                    tarjeta = pagos.guardar_tarjeta(request.user, d["token_tarjeta"])
                except PagoRechazado as e:
                    return Response({"codigo": e.codigo}, status=402)
                except PagosNoDisponibles as e:
                    return Response({"codigo": e.codigo}, status=503)
                except PagoError as e:
                    return Response({"codigo": e.codigo}, status=409)
        aplicar_precio_a_orden(orden, distancia_confiable(d), guardar=False)
        orden.save()
        services.registrar_estatus(orden, request.user)
        if card:
            try:
                pagos.preautorizar_orden(orden, d.get("token_tarjeta", ""), tarjeta=tarjeta)
            except PagoError as e:
                # Declined, or the processor could not be reached: the order never starts searching.
                orden.estatus, orden.ts_fin = "cancelada", timezone.now()
                orden.cancelacion_regla, orden.cancelacion_razon = "", f"pago:{e.codigo}"
                orden.save(update_fields=["estatus", "ts_fin", "cancelacion_regla", "cancelacion_razon"])
                services.registrar_estatus(orden, request.user)
                if not isinstance(e, PagoRechazado | PagosNoDisponibles):
                    raise
                return Response({"codigo": e.codigo}, status=402 if isinstance(e, PagoRechazado) else 503)
        services.avisar_ofertas_al_confirmar(orden)  # push to the operators the first ring reaches
        return Response(sz.OrdenSerializer(orden, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    # ---- Central: orders taken by phone ----
    def _central_datos(self, request, clase):
        s = clase(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        org = None
        if d.get("organizacion_cliente"):
            org = Organizacion.objects.filter(pk=d["organizacion_cliente"], activo=True).first()
            if org is None:
                return None, None, Response({"codigo": "organizacion_no_existe"}, status=404)
        if d["metodo_pago"] not in metodos_permitidos_org(org):
            return None, None, Response({"codigo": "metodo_de_pago_no_permitido"}, status=403)
        return d, org, None

    @extend_schema(request=sz.CentralCotizarSerializer, responses={200: None})
    @action(detail=False, methods=["post"], url_path="central/cotizar")
    def central_cotizar(self, request):
        """The dispatcher quotes the caller. Only the total the client would see, never the breakdown."""
        d, org, error = self._central_datos(request, sz.CentralCotizarSerializer)
        if error:
            return error
        p = calcular_precio(d["tipo_unidad"], distancia_confiable(d), efectivo=d["metodo_pago"] == MetodoPago.EFECTIVO)
        return Response({"total_final": p.total_final, "moneda": "MXN"})

    @extend_schema(request=sz.CentralCrearOrdenSerializer, responses={201: None})
    @action(detail=False, methods=["post"], url_path="central")
    def central_crear(self, request):
        """Create an order for a caller. Same ring broadcast as the app; the folio still comes at the handshake."""
        d, org, error = self._central_datos(request, sz.CentralCrearOrdenSerializer)
        if error:
            return error
        if org and org.requiere_folio_oficio and not d.get("folio_oficio"):
            return Response({"codigo": "folio_oficio_requerido"}, status=400)
        with transaction.atomic():
            cliente = clientes.buscar_o_crear(d["telefono"], d["nombre_pila"], d.get("apellidos", ""))
            orden = Orden(
                canal_origen=CanalOrigen.CENTRAL_CABINA, categoria_servicio=d["categoria_servicio"], tipo_unidad=d["tipo_unidad"],
                cliente=cliente, organizacion_cliente=org or cliente.organizacion, metodo_pago=d["metodo_pago"],
                origen_direccion=d["origen_direccion"], origen_lat=d["origen_lat"], origen_lng=d["origen_lng"],
                destino_direccion=d["destino_direccion"], destino_lat=d["destino_lat"], destino_lng=d["destino_lng"],
                destino_tipo=d.get("destino_tipo", ""), destino_detalle=d.get("destino_detalle", ""),
                folio_oficio=d.get("folio_oficio", ""),
            )
            aplicar_precio_a_orden(orden, distancia_confiable(d), guardar=False)
            orden.save()
            services.registrar_estatus(orden, request.user)
            registrar(request.user, "central", "orden_creada_por_telefono", cliente_sin_cuenta=cliente.sin_cuenta)
            services.avisar_ofertas_al_confirmar(orden)  # runs once the transaction commits
        datos = sz.OrdenSerializer(orden, context=self.get_serializer_context()).data
        # What the dispatcher needs to tell the caller: the price they will pay and the public tracking link.
        datos["total_final"] = orden.total_final
        datos["url_rastreo"] = f"{settings.URL_APP_CLIENTE}/rastreo/{orden.share_token}"
        return Response(datos, status=status.HTTP_201_CREATED)

    @extend_schema(request=sz.CalificarSerializer, responses={200: None})
    @action(detail=True, methods=["post"])
    def calificar(self, request, pk=None):
        o = self.get_object()
        if o.estatus not in (EstatusOrden.COMPLETADA, EstatusOrden.LIQUIDADA):
            return Response({"codigo": "orden_no_terminada"}, status=409)
        if o.calificacion_estrellas:
            return Response({"codigo": "ya_calificada"}, status=409)
        s = sz.CalificarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        o.calificacion_estrellas, o.calificacion_comentario = s.validated_data["estrellas"], s.validated_data.get("comentario", "")
        o.save(update_fields=["calificacion_estrellas", "calificacion_comentario"])
        return Response({"detalle": "Gracias por calificar."})

    # ---- anyone involved ----
    @extend_schema(request=sz.CancelarSerializer, responses={200: sz.OrdenSerializer})
    @action(detail=True, methods=["post"])
    def cancelar(self, request, pk=None):
        o = self.get_object()
        s = sz.CancelarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            o = services.cancelar(o.pk, request.user, s.validated_data.get("motivo"), s.validated_data.get("razon", ""))
        except services.ReglaDeNegocio as e:
            return _regla(e)
        return Response(sz.OrdenSerializer(o, context=self.get_serializer_context()).data)

    # ---- operator ----
    @extend_schema(responses={200: None})
    @action(detail=False, methods=["get"])
    def ofertas(self, request):
        """Polled by the Drive app. Push notifications (FCM) will announce new offers later."""
        ctx = self.get_serializer_context()
        out = []
        for dist, o, u in services.ofertas_para(request.user):
            item = sz.OrdenSerializer(o, context={**ctx, "vista": "operador"}).data
            # What this driver would earn, from the fleet owner's directive (the real amount is fixed at acceptance)
            org = u.organizacion
            estimado = calcular_reparto(o.total_final, None, org.payout_operador_tipo, org.payout_operador_valor).operador
            item.update({"distancia_a_origen_km": dist, "unidad": str(u.pk), "payout_operador_estimado": str(estimado)})
            out.append(item)
        return Response(out)

    @extend_schema(request=sz.AceptarSerializer, responses={200: sz.OrdenSerializer})
    @action(detail=True, methods=["post"])
    def aceptar(self, request, pk=None):
        s = sz.AceptarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        get_object_or_404(Orden, pk=pk)
        try:
            o = services.aceptar(pk, request.user, s.validated_data["unidad"])
        except UnidadFlotilla.DoesNotExist:
            return Response({"codigo": "unidad_no_existe"}, status=404)
        except services.ReglaDeNegocio as e:
            return _regla(e)
        return Response(sz.OrdenSerializer(o, context={**self.get_serializer_context(), "vista": "operador"}).data)

    @extend_schema(request=sz.AvanzarSerializer, responses={200: sz.OrdenSerializer})
    @action(detail=True, methods=["post"])
    def avanzar(self, request, pk=None):
        s = sz.AvanzarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        get_object_or_404(Orden, pk=pk)
        try:
            o = services.avanzar(pk, request.user, s.validated_data["estatus"], s.validated_data.get("lat"), s.validated_data.get("lng"))
        except services.ReglaDeNegocio as e:
            return _regla(e)
        return Response(sz.OrdenSerializer(o, context={**self.get_serializer_context(), "vista": "operador"}).data)

    @extend_schema(request=None, responses={200: None})
    @action(detail=True, methods=["post"])
    def soltar(self, request, pk=None):
        get_object_or_404(Orden, pk=pk)
        try:
            services.soltar(pk, request.user)
        except services.ReglaDeNegocio as e:
            return _regla(e)
        return Response({"detalle": "La orden volvió a la búsqueda."})

    @extend_schema(request=sz.EvidenciaSerializer, responses={200: sz.EvidenciaSerializer})
    @action(detail=True, methods=["get", "put"])
    def evidencia(self, request, pk=None):
        o = get_object_or_404(Orden, pk=pk, operador=request.user)
        existente = ManiobraEvidencia.objects.filter(orden=o).first()
        if request.method == "GET":
            return Response(sz.EvidenciaSerializer(existente).data if existente else {}, status=200 if existente else 404)
        if o.estatus not in (EstatusOrden.MANIOBRA, EstatusOrden.EN_TRASLADO, EstatusOrden.DESCENSO):
            return Response({"codigo": "estatus_no_permite_evidencia"}, status=409)
        s = sz.EvidenciaSerializer(existente, data=request.data, context={"request": request, "orden": o})
        s.is_valid(raise_exception=True)
        s.save(orden=o)
        return Response(s.data)

    # ---- Central ----
    @extend_schema(request=sz.ReembolsoSerializer, responses={200: None})
    @action(detail=True, methods=["post"])
    def reembolsar(self, request, pk=None):
        """Refund a captured card payment, in full or in part. Admin only; always audited."""
        o = get_object_or_404(Orden, pk=pk)
        s = sz.ReembolsoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            monto = pagos.reembolsar(o, request.user, s.validated_data.get("monto"), s.validated_data["razon"])
        except PagosNoDisponibles as e:
            return Response({"codigo": e.codigo}, status=503)
        except PagoError as e:
            return Response({"codigo": e.codigo}, status=409 if e.codigo != "monto_invalido" else 400)
        return Response({"reembolsado": monto})

    @extend_schema(request=sz.AsignarSerializer, responses={200: sz.OrdenSerializer})
    @action(detail=True, methods=["post"])
    def asignar(self, request, pk=None):
        s = sz.AsignarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        get_object_or_404(Orden, pk=pk)
        try:
            o = services.asignar_manual(pk, request.user, s.validated_data["unidad"])
        except UnidadFlotilla.DoesNotExist:
            return Response({"codigo": "unidad_no_existe"}, status=404)
        except services.ReglaDeNegocio as e:
            return _regla(e)
        return Response(sz.OrdenSerializer(o, context=self.get_serializer_context()).data)


class RastreoView(APIView):
    """Public tracking page data, addressed by the random share token. Never exposes surnames, phone or money."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleRastreo]

    @extend_schema(responses={200: None})
    def get(self, request, token):
        o = get_object_or_404(Orden.objects.select_related("operador", "unidad", "tipo_unidad"), share_token=token)
        u = o.unidad
        return Response({
            "folio_global": o.folio_global, "estatus": o.estatus, "tipo_unidad": o.tipo_unidad_id,
            "origen_direccion": o.origen_direccion, "origen_lat": o.origen_lat, "origen_lng": o.origen_lng,
            "destino_direccion": o.destino_direccion, "destino_lat": o.destino_lat, "destino_lng": o.destino_lng,
            "operador_nombre_pila": o.operador.nombre_pila if o.operador_id else None,
            "unidad": {"placas": u.placas, "marca_modelo_anio": u.marca_modelo_anio, "lat": u.lat, "lng": u.lng, "ultimo_ping_ts": u.ultimo_ping_ts} if u else None,
            "ts_solicitud": o.ts_solicitud, "ts_fin": o.ts_fin,
        })
