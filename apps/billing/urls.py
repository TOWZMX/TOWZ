from django.urls import path

from . import views

urlpatterns = [
    path("pagos-socios/", views.PagosSocioView.as_view(), name="pagos-socios"),
    path("pagos-socios/generar/", views.GenerarPagosView.as_view(), name="pagos-socios-generar"),
    path("pagos-socios/<uuid:pk>/dispersado/", views.MarcarDispersadoView.as_view(), name="pagos-socios-dispersado"),
    path("pagos-socios/<uuid:pk>/fallido/", views.MarcarFallidoView.as_view(), name="pagos-socios-fallido"),
    path("central/cuentas-efectivo/liquidar/", views.LiquidarEfectivoView.as_view(), name="cuentas-efectivo-liquidar"),
]
