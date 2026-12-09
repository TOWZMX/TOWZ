from django.urls import path

from . import api

urlpatterns = [
    path("central/costos/", api.CostosView.as_view(), name="central-costos"),
    path("central/condiciones/", api.CondicionesView.as_view(), name="central-condiciones"),
    path("central/festivos/", api.FestivosView.as_view(), name="central-festivos"),
    path("central/festivos/<uuid:pk>/", api.FestivoDetalleView.as_view(), name="central-festivo"),
]
