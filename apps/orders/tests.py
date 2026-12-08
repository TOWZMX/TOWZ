from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import Organizacion, RolUsuario, Usuario
from apps.catalogs.models import ConfiguracionGlobal, UnidadTarifa
from apps.orders.models import EstatusOrden, Orden, siguiente_folio


class FolioTests(TestCase):
    def test_format_and_sequence(self):
        t = datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("America/Monterrey"))
        self.assertEqual(siguiente_folio("particular", t), "TWZ-261208-00001")
        self.assertEqual(siguiente_folio("central", t), "TWC-261208-00002")
        self.assertEqual(siguiente_folio("gobierno", t), "TWG-261208-00003")

    def test_counter_resets_next_day(self):
        tz = ZoneInfo("America/Monterrey")
        siguiente_folio("particular", datetime(2026, 12, 8, 23, 59, tzinfo=tz))
        self.assertEqual(siguiente_folio("particular", datetime(2026, 12, 9, 0, 1, tzinfo=tz)), "TWZ-261209-00001")

    def test_prefix_is_editable(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.folio_prefijo_particular = "ABC"
        cfg.save()
        self.assertTrue(siguiente_folio("particular").startswith("ABC-"))

    def test_bad_type(self):
        with self.assertRaises(ValueError):
            siguiente_folio("otro")


class OrdenTests(TestCase):
    def setUp(self):
        self.cliente = Usuario.objects.create_user("c@x.com", "contraseña-larga-1", nombre_pila="C")
        self.op = Usuario.objects.create_user("o@x.com", "contraseña-larga-1", nombre_pila="O", rol=RolUsuario.OPERADOR)

    def _orden(self, **kw):
        return Orden.objects.create(
            canal_origen="app_cliente", tipo_unidad=UnidadTarifa.objects.get(clave="A"), cliente=self.cliente,
            origen_direccion="a", destino_direccion="b", **kw)

    def test_searching_order_has_no_folio_but_has_share_token(self):
        o = self._orden()
        self.assertIsNone(o.folio_global)
        self.assertGreater(len(o.share_token), 20)

    def test_assigned_requires_folio_and_operator(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._orden(estatus=EstatusOrden.ASIGNADA)
        o = self._orden(estatus=EstatusOrden.ASIGNADA, folio_global="TWZ-261208-00009", operador=self.op)
        self.assertEqual(o.estatus, "asignada")

    def test_rating_range(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._orden(calificacion_estrellas=6)

    def test_money_is_decimal(self):
        o = self._orden(total_final=Decimal("1234.50"))
        o.refresh_from_db()
        self.assertEqual(o.total_final, Decimal("1234.50"))


class SeedAndConfigTests(TestCase):
    def test_official_tariffs_seeded(self):
        a, f = UnidadTarifa.objects.get(clave="A"), UnidadTarifa.objects.get(clave="F")
        self.assertEqual((a.banderazo, a.por_km), (450, 38))
        self.assertEqual((f.banderazo, f.por_km), (650, 45))
        self.assertEqual(UnidadTarifa.objects.count(), 6)

    def test_default_split_is_75_23_2(self):
        c = ConfiguracionGlobal.actual()
        self.assertEqual((c.split_socio_pct, c.split_towz_pct, c.split_api_pct), (75, 23, 2))

    def test_split_must_add_to_100(self):
        c = ConfiguracionGlobal.actual()
        c.split_towz_pct = 30
        with self.assertRaises(ValidationError):
            c.save()

    def test_split_is_editable(self):
        c = ConfiguracionGlobal.actual()
        c.split_socio_pct, c.split_towz_pct, c.split_api_pct = 70, 28, 2
        c.save()
        self.assertEqual(ConfiguracionGlobal.objects.get().split_socio_pct, 70)

    def test_single_config_row(self):
        with self.assertRaises(Exception):
            ConfiguracionGlobal.objects.create(id=2)


class UsuarioTests(TestCase):
    def test_superuser_limit_is_configurable(self):
        for i in range(2):
            Usuario.objects.create_superuser(f"s{i}@x.com", "contraseña-larga-1")
        with self.assertRaises(ValidationError):
            Usuario.objects.create_superuser("s3@x.com", "contraseña-larga-1")
        cfg = ConfiguracionGlobal.actual()
        cfg.max_superusuarios = 3
        cfg.save()
        Usuario.objects.create_superuser("s3@x.com", "contraseña-larga-1")

    def test_email_is_lowercased_and_unique(self):
        Usuario.objects.create_user("A@X.com", "contraseña-larga-1", nombre_pila="A")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.create_user("a@x.com", "contraseña-larga-1", nombre_pila="B")

    def test_parent_socio_only_for_operators(self):
        socio = Usuario.objects.create_user("s@x.com", "contraseña-larga-1", nombre_pila="S", rol=RolUsuario.SOCIO_FLOTILLA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.create_user("c@x.com", "contraseña-larga-1", nombre_pila="C", parent_socio=socio)

    def test_government_requires_jurisdiction(self):
        org = Organizacion(tipo_entidad="gobierno", nombre_comercial="M", razon_social="M", rfc="ABC010101AB1")
        with self.assertRaises(ValidationError):
            org.full_clean()
