from django.urls import path

from . import views

urlpatterns = [
    path("unidades/mis-unidades/", views.MisUnidadesView.as_view(), name="mis-unidades"),
    path("unidades/ubicacion/", views.UbicacionView.as_view(), name="unidad-ubicacion"),
    path("unidades/estatus/", views.EstatusUnidadView.as_view(), name="unidad-estatus"),
]
