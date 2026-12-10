from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.core.management.commands import tareas_programadas as t


class TareasProgramadasTests(TestCase):
    def run_cmd(self, frecuencia):
        out, err = StringIO(), StringIO()
        call_command("tareas_programadas", frecuencia=frecuencia, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_frequent_runs_pending_payments_and_offer_notices(self):
        out, _ = self.run_cmd("frecuente")
        self.assertIn("pagos_pendientes:", out)
        self.assertIn("avisar_ofertas:", out)

    def test_daily_creates_the_weekly_payouts_and_skips_invoicing_without_a_provider(self):
        with override_settings(CFDI_PROVEEDOR=""):
            out, _ = self.run_cmd("diaria")
        self.assertIn("pagos_semanales: semana", out)
        self.assertRegex(out, r"factura_global: (sin proveedor|fuera de la ventana)")

    def test_global_invoice_only_runs_in_the_first_days_of_the_month(self):
        with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 20)):
            self.assertEqual(t._factura_global(), "fuera de la ventana (dias 1 a 5)")

    def test_global_invoice_runs_early_in_the_month_with_a_provider(self):
        with override_settings(CFDI_PROVEEDOR="falso"), mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 2)), \
                mock.patch("apps.billing.facturas_globales.generar") as g:
            g.return_value = mock.Mock(mes="2026-11", grupos=[])
            self.assertEqual(t._factura_global(), "mes 2026-11: nada que facturar")
            g.assert_called_once()

    def test_one_failing_task_does_not_stop_the_others_and_the_exit_code_shows_it(self):
        with mock.patch.object(t, "_pagos_semanales", side_effect=RuntimeError("boom")), \
                mock.patch.dict(t.TAREAS, {"diaria": [("pagos_semanales", t._pagos_semanales), ("factura_global", lambda: "ok")]}):
            out, err = StringIO(), StringIO()
            with self.assertRaises(SystemExit) as cm:
                call_command("tareas_programadas", frecuencia="diaria", stdout=out, stderr=err)
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("factura_global: ok", out.getvalue())
        self.assertIn("pagos_semanales: FALLO (RuntimeError)", err.getvalue())
