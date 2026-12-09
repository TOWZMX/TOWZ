"""Settings Central's Control Panel edits: rates, surcharge rules and holidays.

Everything the price calculation reads lives here, so a change in Central shows in the next quote.
Reading is open to admins; changing is for the superuser only (the Panel is superuser-only)."""
from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsAdminOSuperior, EsSuperusuario
from apps.audit.service import registrar
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import ConfiguracionGlobal, DiaFestivo, TipoVentana, UnidadTarifa, VentanaRecargo


class LecturaAdminEscrituraSuper(BasePermission):
    """Admins and the superuser read; only the superuser changes."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return EsAdminOSuperior().has_permission(request, view)
        return EsSuperusuario().has_permission(request, view)


Dinero = lambda **kw: serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), **kw)  # noqa: E731
Pct = lambda **kw: serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("200"), **kw)  # noqa: E731
CAMPOS_TARIFA = ("banderazo", "por_km", "cargo_minimo", "cancelacion", "maniobra_especial", "hora_espera")


# ---------------------------------------------------------------- rates
class TarifaSerializer(serializers.Serializer):
    banderazo = Dinero()
    por_km = Dinero()
    cargo_minimo = Dinero()
    cancelacion = Dinero()
    maniobra_especial = Dinero()
    hora_espera = Dinero()


def _tarifas_json():
    return {t.clave: {c: str(getattr(t, c)) for c in CAMPOS_TARIFA} for t in UnidadTarifa.objects.filter(activo=True).order_by("clave")}


class CostosView(APIView):
    """GET the rates of every tow-truck type; PUT `{"A": {...}, "B": {...}}` to change some of them."""

    permission_classes = [LecturaAdminEscrituraSuper]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(_tarifas_json())

    @extend_schema(request=None, responses={200: None})
    def put(self, request):
        if not isinstance(request.data, dict) or not request.data:
            return Response({"codigo": "cuerpo_invalido"}, status=400)
        existentes = {t.clave: t for t in UnidadTarifa.objects.filter(activo=True)}
        validados = {}
        for clave, datos in request.data.items():
            if clave not in existentes:
                return Response({"codigo": "tipo_desconocido", "tipo": clave}, status=400)
            s = TarifaSerializer(data=datos, partial=True)
            if not s.is_valid():
                return Response({"codigo": "valor_invalido", "tipo": clave, "campos": list(s.errors)}, status=400)
            validados[clave] = s.validated_data
        for clave, vals in validados.items():
            t = existentes[clave]
            cambios = {c: str(v) for c, v in vals.items() if getattr(t, c) != v}
            for c, v in vals.items():
                setattr(t, c, v)
            if cambios:
                t.save(update_fields=list(vals))
                registrar(request.user, "central", "tarifa_modificada", tipo=clave, cambios=cambios)
        return Response(_tarifas_json())


# ---------------------------------------------------------------- surcharge rules
class VentanaSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    tipo = serializers.ChoiceField(choices=TipoVentana.values)
    desde = serializers.TimeField()
    hasta = serializers.TimeField()
    pct = Pct()
    activo = serializers.BooleanField()

    def validate(self, d):
        if d["desde"] == d["hasta"]:
            raise serializers.ValidationError("La ventana no puede empezar y terminar a la misma hora.")
        return d


class CondicionesSerializer(serializers.Serializer):
    ventanas = VentanaSerializer(many=True, required=False)
    fin_semana = serializers.DictField(required=False)
    festivo = serializers.DictField(required=False)
    recargo_efectivo_pct = Pct(required=False)


class FinSemanaSerializer(serializers.Serializer):
    activo = serializers.BooleanField()
    pct = Pct()
    inicio = serializers.TimeField()
    fin = serializers.TimeField()


class FestivoCfgSerializer(serializers.Serializer):
    activo = serializers.BooleanField()
    pct = Pct()


def _hhmm(t):
    return t.strftime("%H:%M") if hasattr(t, "strftime") else str(t)[:5]


def _condiciones_json():
    c = ConfiguracionGlobal.actual()
    return {
        "ventanas": [{"id": str(v.pk), "tipo": v.tipo, "desde": _hhmm(v.desde), "hasta": _hhmm(v.hasta), "pct": str(v.pct_maximo), "activo": v.activo}
                     for v in VentanaRecargo.objects.order_by("tipo", "desde")],
        "fin_semana": {"activo": c.fin_semana_activo, "pct": str(c.fin_semana_pct), "inicio": _hhmm(c.fin_semana_inicio), "fin": _hhmm(c.fin_semana_fin)},
        "festivo": {"activo": c.festivo_activo, "pct": str(c.festivo_pct)},
        "recargo_efectivo_pct": str(c.recargo_efectivo_pct),
    }


class CondicionesView(APIView):
    """Peak and night windows, the weekend window, the holiday surcharge and the cash surcharge.

    PUT replaces the list of windows when `ventanas` is sent (a window without `id` is new; one left out is removed)."""

    permission_classes = [LecturaAdminEscrituraSuper]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(_condiciones_json())

    @extend_schema(request=CondicionesSerializer, responses={200: None})
    def put(self, request):
        s = CondicionesSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        fin_semana = festivo = None
        if "fin_semana" in d:
            fs = FinSemanaSerializer(data=d["fin_semana"])
            fs.is_valid(raise_exception=True)
            fin_semana = fs.validated_data
        if "festivo" in d:
            fc = FestivoCfgSerializer(data=d["festivo"])
            fc.is_valid(raise_exception=True)
            festivo = fc.validated_data
        cfg = ConfiguracionGlobal.actual()
        antes = _condiciones_json()
        if fin_semana is not None:
            cfg.fin_semana_activo, cfg.fin_semana_pct = fin_semana["activo"], fin_semana["pct"]
            cfg.fin_semana_inicio, cfg.fin_semana_fin = fin_semana["inicio"], fin_semana["fin"]
        if festivo is not None:
            cfg.festivo_activo, cfg.festivo_pct = festivo["activo"], festivo["pct"]
        if "recargo_efectivo_pct" in d:
            cfg.recargo_efectivo_pct = d["recargo_efectivo_pct"]
        cfg.save()
        if "ventanas" in d:
            ids = {v["id"] for v in d["ventanas"] if v.get("id")}
            if len(ids) != len([v for v in d["ventanas"] if v.get("id")]):
                return Response({"codigo": "ventana_repetida"}, status=400)
            existentes = {v.pk: v for v in VentanaRecargo.objects.all()}
            if any(i not in existentes for i in ids):
                return Response({"codigo": "ventana_no_existe"}, status=404)
            VentanaRecargo.objects.exclude(pk__in=ids).delete()
            for v in d["ventanas"]:
                campos = dict(tipo=v["tipo"], desde=v["desde"], hasta=v["hasta"], pct_maximo=v["pct"], activo=v["activo"])
                if v.get("id"):
                    VentanaRecargo.objects.filter(pk=v["id"]).update(**campos)
                else:
                    VentanaRecargo.objects.create(**campos)
        despues = _condiciones_json()
        if antes != despues:
            registrar(request.user, "central", "condiciones_modificadas", antes=antes, despues=despues)
        return Response(despues)


# ---------------------------------------------------------------- holidays
class FestivoSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    conmemoracion = serializers.CharField(max_length=150)


def _festivo_json(f: DiaFestivo):
    return {"id": str(f.pk), "fecha": f.fecha.isoformat(), "conmemoracion": f.conmemoracion, "activo": f.activo}


class FestivosView(APIView):
    permission_classes = [LecturaAdminEscrituraSuper]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response([_festivo_json(f) for f in DiaFestivo.objects.order_by("fecha")])

    @extend_schema(request=FestivoSerializer, responses={201: None})
    def post(self, request):
        s = FestivoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if DiaFestivo.objects.filter(fecha=d["fecha"]).exists():
            return Response({"codigo": "fecha_ya_registrada"}, status=409)
        f = DiaFestivo.objects.create(fecha=d["fecha"], conmemoracion=d["conmemoracion"].strip())
        registrar(request.user, "central", "festivo_agregado", fecha=str(f.fecha), conmemoracion=f.conmemoracion)
        return Response(_festivo_json(f), status=201)


class FestivoDetalleView(APIView):
    permission_classes = [EsSuperusuario]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        f = DiaFestivo.objects.filter(pk=pk).first()
        if not f:
            return Response({"codigo": "festivo_no_existe"}, status=404)
        registrar(request.user, "central", "festivo_eliminado", fecha=str(f.fecha), conmemoracion=f.conmemoracion)
        f.delete()
        return Response(status=204)
