from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.billing import facturas_globales


class Command(BaseCommand):
    help = (
        "Stamps the monthly global invoice (Factura Global al Publico en General) for the orders nobody invoiced: one per payment form. "
        "Run it every day at the start of the month; the accountant wants it stamped within 24 hours after the month ends. "
        "Safe to run again: an order already in a global invoice is left out. Use --simular to see it without stamping anything."
    )

    def add_arguments(self, parser):
        parser.add_argument("--mes", help="Month to invoice, AAAA-MM. Default: the month that just ended")
        parser.add_argument("--fecha", help="Run as if today were this date (YYYY-MM-DD)")
        parser.add_argument("--simular", action="store_true", help="Show the result without stamping or saving anything")

    def handle(self, *args, mes=None, fecha=None, simular=False, **opts):
        try:
            r = facturas_globales.generar(mes, date.fromisoformat(fecha) if fecha else None, simular=simular)
        except facturas_globales.ErrorGlobal as e:
            raise CommandError(f"{e.codigo}: {e.detalle}" if e.detalle else e.codigo)
        self.stdout.write(f"Mes {r.mes}{' (simulacion)' if simular else ''}")
        if r.fuera_de_plazo:
            self.stdout.write(self.style.WARNING(f"AVISO: han pasado {r.dias_desde_cierre} dias desde el cierre del mes; el plazo de 24 horas ya se paso."))
        if r.en_revision:
            self.stdout.write(f"  {r.en_revision} ordenes con reembolso quedan fuera: hay que revisarlas")
        if not r.grupos:
            self.stdout.write("  Nada que facturar.")
        for g in r.grupos:
            self.stdout.write(f"  forma {g.forma_pago}: {g.resultado}, ordenes {g.ordenes}, total {g.total}" + (f", error {g.error}" if g.error else ""))
