from datetime import date

from django.core.management.base import BaseCommand

from apps.billing import payouts


class Command(BaseCommand):
    help = (
        "Creates the weekly payouts to fleet owners for the last full week. Safe to run every day: "
        "a payout is unique per owner and week. Use --simular to see the amounts without creating anything."
    )

    def add_arguments(self, parser):
        parser.add_argument("--fecha", help="Run as if today were this date (YYYY-MM-DD)")
        parser.add_argument("--simular", action="store_true", help="Show the result without saving anything")

    def handle(self, *args, fecha=None, simular=False, **opts):
        r = payouts.generar(date.fromisoformat(fecha) if fecha else None, simular=simular)
        self.stdout.write(f"Periodo {r.periodo_inicio} a {r.periodo_fin}{' (simulacion)' if simular else ''}")
        for o in r.organizaciones:
            self.stdout.write(
                f"  {o.organizacion}: {o.resultado}, ordenes {o.ordenes}, bruto {o.bruto}, compensacion {o.compensacion}, neto {o.neto}"
                + (f", {o.en_revision} en revision por reembolso" if o.en_revision else "")
            )
