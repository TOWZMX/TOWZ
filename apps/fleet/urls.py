from django.urls import path

from . import central, views

urlpatterns = [
    path("unidades/mis-unidades/", views.MisUnidadesView.as_view(), name="mis-unidades"),
    path("unidades/documentos-socio/", views.DocumentosSocioView.as_view(), name="documentos-socio"),
    path("unidades/ubicacion/", views.UbicacionView.as_view(), name="unidad-ubicacion"),
    path("unidades/estatus/", views.EstatusUnidadView.as_view(), name="unidad-estatus"),
    path("central/unidades/", central.CentralUnidadesView.as_view(), name="central-unidades"),
    path("central/documentos/", central.CentralDocumentosView.as_view(), name="central-documentos"),
    path("central/cuentas-efectivo/", central.CentralCuentasEfectivoView.as_view(), name="central-cuentas-efectivo"),
]
