"""Settings Central's Control Panel edits: rates, surcharge rules, holidays and the address book.

Everything the price calculation reads lives here, so a change in Central shows in the next quote.
Reading is open to admins; changing is for the superuser only (the Panel is superuser-only)."""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsAdminOSuperior, EsStaff, EsSuperusuario
from apps.audit.service import registrar
from apps.core.validators import clabe_validator, rfc_validator

from .models import (
    CAMPOS_AGENDA, ConfiguracionGlobal, DiaFestivo, EntradaAgenda, Segmento, TipoAgenda, TipoVentana, UnidadTarifa, VehiculoMaestro,
    VentanaRecargo,
)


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
    payout_dia_semana = serializers.IntegerField(min_value=0, max_value=6, required=False)  # weekly owner payouts, Monday = 0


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
        "payout_dia_semana": c.payout_dia_semana,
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
        if "payout_dia_semana" in d:
            cfg.payout_dia_semana = d["payout_dia_semana"]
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


# ---------------------------------------------------------------- address book
def _limpiar_extra(tipo: str, extra) -> tuple[dict, str]:
    """Keep only the fields of this kind of entry; returns (cleaned, error). Empty values are dropped."""
    if extra in (None, ""):
        return {}, ""
    if not isinstance(extra, dict):
        return {}, "extra_invalido"
    permitidos = CAMPOS_AGENDA[tipo]
    limpio = {}
    for k, v in extra.items():
        if k not in permitidos:
            return {}, "campo_no_permitido"
        v = str(v).strip()
        if not v:
            continue
        if len(v) > 150:
            return {}, "campo_muy_largo"
        if k == "RFC":
            v = v.upper()
            try:
                rfc_validator(v)
            except DjangoValidationError:
                return {}, "rfc_invalido"
        if k == "CLABE":
            try:
                clabe_validator(v)
            except DjangoValidationError:
                return {}, "clabe_invalida"
        if k == "Tipo" and v.upper() not in ("A", "B", "C", "D"):
            return {}, "tipo_de_grua_invalido"
        if k == "Tipo":
            v = v.upper()
        limpio[k] = v
    return limpio, ""


def _agenda_json(e: EntradaAgenda):
    return {"id": str(e.pk), "tipo": e.tipo, "nombre": e.nombre, "contacto": e.contacto, "extra": e.extra,
            "contactos": e.contactos, "creado": timezone.localtime(e.creado_en).date().isoformat()}


class AgendaSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=150)
    contacto = serializers.CharField(max_length=40)
    extra = serializers.JSONField(required=False)


def _validar_entrada(tipo: str, datos) -> tuple[dict | None, str]:
    s = AgendaSerializer(data=datos)
    if not s.is_valid():
        return None, "datos_invalidos"
    d = s.validated_data
    nombre, contacto = d["nombre"].strip(), d["contacto"].strip()
    if not nombre or not contacto:
        return None, "datos_invalidos"
    extra, err = _limpiar_extra(tipo, d.get("extra"))
    if err:
        return None, err
    return {"nombre": nombre, "contacto": contacto, "extra": extra}, ""


class PuedeVerAgendaOEditarAdmin(BasePermission):
    """Anyone in Central reads the address book; admins and the superuser add to it."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return EsStaff().has_permission(request, view)
        return EsAdminOSuperior().has_permission(request, view)


def _tipo_valido(tipo: str) -> bool:
    return tipo in TipoAgenda.values


class AgendaView(APIView):
    permission_classes = [PuedeVerAgendaOEditarAdmin]

    @extend_schema(responses={200: None})
    def get(self, request, tipo):
        if not _tipo_valido(tipo):
            return Response({"codigo": "tipo_de_agenda_invalido"}, status=404)
        return Response([_agenda_json(e) for e in EntradaAgenda.objects.filter(tipo=tipo, activo=True).order_by("nombre")])

    @extend_schema(request=AgendaSerializer, responses={201: None})
    def post(self, request, tipo):
        if not _tipo_valido(tipo):
            return Response({"codigo": "tipo_de_agenda_invalido"}, status=404)
        d, err = _validar_entrada(tipo, request.data)
        if err:
            return Response({"codigo": err}, status=400)
        if EntradaAgenda.objects.filter(tipo=tipo, nombre__iexact=d["nombre"], activo=True).exists():
            return Response({"codigo": "ya_existe"}, status=409)
        e = EntradaAgenda.objects.create(tipo=tipo, **d)
        registrar(request.user, "central", "agenda_alta", tipo=tipo, nombre=e.nombre)
        return Response(_agenda_json(e), status=201)


class AgendaImportarView(APIView):
    """Bulk add: body `{"filas": [{nombre, contacto, extra}, ...]}`. Existing names are skipped; bad rows are reported, the rest are saved."""

    permission_classes = [EsAdminOSuperior]
    MAX_FILAS = 2000

    @extend_schema(request=None, responses={200: None})
    def post(self, request, tipo):
        if not _tipo_valido(tipo):
            return Response({"codigo": "tipo_de_agenda_invalido"}, status=404)
        filas = request.data.get("filas") if isinstance(request.data, dict) else None
        if not isinstance(filas, list) or not filas:
            return Response({"codigo": "sin_filas"}, status=400)
        if len(filas) > self.MAX_FILAS:
            return Response({"codigo": "demasiadas_filas", "maximo": self.MAX_FILAS}, status=400)
        existentes = {n.lower() for n in EntradaAgenda.objects.filter(tipo=tipo, activo=True).values_list("nombre", flat=True)}
        nuevas, omitidas, errores = [], 0, []
        for i, fila in enumerate(filas, start=1):
            d, err = _validar_entrada(tipo, fila)
            if err:
                errores.append({"fila": i, "codigo": err})
                continue
            if d["nombre"].lower() in existentes:
                omitidas += 1
                continue
            existentes.add(d["nombre"].lower())
            nuevas.append(EntradaAgenda(tipo=tipo, **d))
        EntradaAgenda.objects.bulk_create(nuevas)
        registrar(request.user, "central", "agenda_importacion", tipo=tipo, agregadas=len(nuevas), omitidas=omitidas, con_error=len(errores))
        return Response({"agregadas": len(nuevas), "omitidas": omitidas, "errores": errores})


# ---------------------------------------------------------------- vehicle catalog
def _vehiculo_json(v):
    a = v.anios_disponibles or []
    return {"id": str(v.pk), "segmento": v.segmento, "marca": v.marca, "modelo": v.modelo, "categoria": v.categoria,
            "desde": min(a) if a else None, "hasta": max(a) if a else None, "anios": a, "rodaje": v.rodaje,
            "peso_ton": str(v.peso_ton) if v.peso_ton is not None else None, "activo": v.activo}


class VehiculosView(APIView):
    """The vehicle catalog the apps fill the evidence form from. Any signed-in user reads it.

    `?segmento=civil|industrial`, `?marca=`, `?q=` (brand or model). Staff may add `?todos=1` to include deactivated rows."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = VehiculoMaestro.objects.order_by("marca", "modelo", "categoria")
        if not (request.query_params.get("todos") == "1" and EsStaff().has_permission(request, self)):
            qs = qs.filter(activo=True)
        seg = request.query_params.get("segmento", "").strip()
        if seg:
            if seg not in Segmento.values:
                return Response({"codigo": "segmento_invalido"}, status=400)
            qs = qs.filter(segmento=seg)
        marca = request.query_params.get("marca", "").strip()
        if marca:
            qs = qs.filter(marca__iexact=marca)
        q = request.query_params.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(marca__icontains=q) | Q(modelo__icontains=q))
        return Response([_vehiculo_json(v) for v in qs])


class VehiculoEntradaSerializer(serializers.Serializer):
    segmento = serializers.ChoiceField(choices=Segmento.choices)
    marca = serializers.CharField(max_length=60)
    modelo = serializers.CharField(max_length=80)
    categoria = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    desde = serializers.IntegerField(required=False, allow_null=True, min_value=1900, max_value=2100)
    hasta = serializers.IntegerField(required=False, allow_null=True, min_value=1900, max_value=2100)
    rodaje = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    peso_ton = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0"))

    def validate(self, d):
        d["marca"], d["modelo"], d["categoria"] = d["marca"].strip(), d["modelo"].strip(), d.get("categoria", "").strip()
        if not d["marca"] or not d["modelo"]:
            raise serializers.ValidationError("marca_y_modelo_obligatorios")
        desde, hasta = d.pop("desde", None), d.pop("hasta", None)
        if desde and not hasta:
            hasta = desde
        if hasta and not desde:
            desde = hasta
        if desde and desde > hasta:
            raise serializers.ValidationError("rango_de_anios_invalido")
        d["anios_disponibles"] = list(range(desde, hasta + 1)) if desde else []
        return d


def _clave(d):
    return (d["segmento"], d["marca"].lower(), d["modelo"].lower(), d["categoria"].lower())


class VehiculosAdminView(APIView):
    """POST adds one vehicle (admin or superuser)."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=VehiculoEntradaSerializer, responses={201: None})
    def post(self, request):
        s = VehiculoEntradaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if any(_clave({"segmento": a, "marca": b, "modelo": c, "categoria": e}) == _clave(d)
               for a, b, c, e in VehiculoMaestro.objects.filter(segmento=d["segmento"]).values_list("segmento", "marca", "modelo", "categoria")):
            return Response({"codigo": "vehiculo_ya_existe"}, status=409)
        v = VehiculoMaestro.objects.create(**d)
        registrar(request.user, "central", "vehiculo_agregado", segmento=v.segmento, marca=v.marca, modelo=v.modelo)
        return Response(_vehiculo_json(v), status=201)


class VehiculoDetalleView(APIView):
    """PATCH changes or deactivates one vehicle. Rows are never deleted; `activo: false` hides them from the apps."""

    permission_classes = [EsAdminOSuperior]
    CAMBIABLES = ("marca", "modelo", "categoria", "rodaje", "peso_ton", "activo")

    @extend_schema(request=None, responses={200: None})
    def patch(self, request, pk):
        v = VehiculoMaestro.objects.filter(pk=pk).first()
        if not v:
            return Response({"codigo": "no_encontrado"}, status=404)
        d = request.data if isinstance(request.data, dict) else {}
        if "activo" in d and not isinstance(d["activo"], bool):
            return Response({"codigo": "activo_invalido"}, status=400)
        cambios = {}
        for campo in self.CAMBIABLES:
            if campo in d:
                cambios[campo] = d[campo]
        for campo in ("marca", "modelo"):
            if campo in cambios and not str(cambios[campo]).strip():
                return Response({"codigo": "marca_y_modelo_obligatorios"}, status=400)
        if "peso_ton" in cambios and cambios["peso_ton"] in ("", None):
            cambios["peso_ton"] = None
        try:
            for campo, valor in cambios.items():
                setattr(v, campo, valor.strip() if isinstance(valor, str) else valor)
            v.full_clean(exclude=["anios_disponibles"])  # industrial rows have no years
            v.save()
        except DjangoValidationError:
            return Response({"codigo": "datos_invalidos"}, status=400)
        registrar(request.user, "central", "vehiculo_modificado", id=str(v.pk), campos=sorted(cambios))
        return Response(_vehiculo_json(v))


class VehiculosImportarView(APIView):
    """Bulk add: body `{"filas": [{segmento, marca, modelo, categoria, desde, hasta, rodaje, peso_ton}, ...]}`.
    Vehicles that already exist are skipped; bad rows are reported and the rest are saved."""

    permission_classes = [EsAdminOSuperior]
    MAX_FILAS = 3000

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        filas = request.data.get("filas") if isinstance(request.data, dict) else None
        if not isinstance(filas, list) or not filas:
            return Response({"codigo": "sin_filas"}, status=400)
        if len(filas) > self.MAX_FILAS:
            return Response({"codigo": "demasiadas_filas", "maximo": self.MAX_FILAS}, status=400)
        existentes = {_clave({"segmento": a, "marca": b, "modelo": c, "categoria": e})
                      for a, b, c, e in VehiculoMaestro.objects.values_list("segmento", "marca", "modelo", "categoria")}
        nuevos, omitidos, errores = [], 0, []
        for i, fila in enumerate(filas, start=1):
            s = VehiculoEntradaSerializer(data=fila if isinstance(fila, dict) else {})
            if not s.is_valid():
                errores.append({"fila": i, "codigo": "fila_invalida"})
                continue
            d = s.validated_data
            if _clave(d) in existentes:
                omitidos += 1
                continue
            existentes.add(_clave(d))
            nuevos.append(VehiculoMaestro(**d))
        VehiculoMaestro.objects.bulk_create(nuevos, batch_size=500)
        registrar(request.user, "central", "vehiculos_importacion", agregados=len(nuevos), omitidos=omitidos, con_error=len(errores))
        return Response({"agregados": len(nuevos), "omitidos": omitidos, "errores": errores})


# ---------------------------------------------------------------- audit trail
class LogsView(APIView):
    """Latest entries of the audit trail, newest first. Superuser only. `?q=` filters by action, user or folio; `?limit=` (default 300, max 1000)."""

    permission_classes = [EsSuperusuario]

    @extend_schema(responses={200: None})
    def get(self, request):
        from django.db.models import Q

        from apps.audit.models import AuditoriaLog

        try:
            limite = max(1, min(int(request.query_params.get("limit", 300)), 1000))
        except ValueError:
            limite = 300
        qs = AuditoriaLog.objects.select_related("usuario").order_by("-ts", "-id")
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(accion__icontains=q) | Q(usuario__correo__icontains=q) | Q(folio_relacionado__icontains=q) | Q(usuario_rol__icontains=q) | Q(app_origen__icontains=q))
        return Response([
            {"id": a.pk, "ts": a.ts.isoformat(), "usuario": a.usuario.correo if a.usuario else "", "rol": a.usuario_rol, "app": a.app_origen,
             "accion": a.accion, "folio": a.folio_relacionado, "placa": a.placa_consultada, "detalle": a.detalle}
            for a in qs[:limite]
        ])
