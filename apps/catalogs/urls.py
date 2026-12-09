from django.urls import path

from . import api

urlpatterns = [
    path("central/costos/", api.CostosView.as_view(), name="central-costos"),
    path("central/condiciones/", api.CondicionesView.as_view(), name="central-condiciones"),
    path("central/festivos/", api.FestivosView.as_view(), name="central-festivos"),
    path("central/logs/", api.LogsView.as_view(), name="central-logs"),
    path("central/agenda/<str:tipo>/", api.AgendaView.as_view(), name="central-agenda"),
    path("central/agenda/<str:tipo>/importar/", api.AgendaImportarView.as_view(), name="central-agenda-importar"),
    path("catalogos/vehiculos/", api.VehiculosView.as_view(), name="catalogo-vehiculos"),
    path("central/vehiculos/", api.VehiculosAdminView.as_view(), name="central-vehiculos"),
    path("central/vehiculos/importar/", api.VehiculosImportarView.as_view(), name="central-vehiculos-importar"),
    path("central/vehiculos/<uuid:pk>/", api.VehiculoDetalleView.as_view(), name="central-vehiculo"),
    path("central/festivos/<uuid:pk>/", api.FestivoDetalleView.as_view(), name="central-festivo"),
]
