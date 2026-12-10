from django.urls import path

from . import views, views_cfdi, views_credito, views_fiscal, views_rep

urlpatterns = [
    path("pagos-socios/", views.PagosSocioView.as_view(), name="pagos-socios"),
    path("pagos-socios/generar/", views.GenerarPagosView.as_view(), name="pagos-socios-generar"),
    path("pagos-socios/<uuid:pk>/dispersado/", views.MarcarDispersadoView.as_view(), name="pagos-socios-dispersado"),
    path("pagos-socios/<uuid:pk>/fallido/", views.MarcarFallidoView.as_view(), name="pagos-socios-fallido"),
    path("central/cuentas-efectivo/liquidar/", views.LiquidarEfectivoView.as_view(), name="cuentas-efectivo-liquidar"),
    path("central/cuentas-efectivo/bloqueo/", views.BloqueoEfectivoView.as_view(), name="cuentas-efectivo-bloqueo"),
    path("ordenes/<uuid:pk>/factura/", views_cfdi.FacturarOrdenView.as_view(), name="orden-factura"),
    path("ordenes/<uuid:pk>/facturas/", views_cfdi.FacturasDeOrdenView.as_view(), name="orden-facturas"),
    path("facturas/<uuid:pk>/archivo/<str:tipo>/", views_cfdi.ArchivoFacturaView.as_view(), name="factura-archivo"),
    path("central/fiscal/", views_fiscal.FiscalView.as_view(), name="central-fiscal"),
    path("facturas/<uuid:pk>/actualizar/", views_cfdi.ActualizarFacturaView.as_view(), name="factura-actualizar"),
    path("facturas/<uuid:pk>/cancelar/", views_cfdi.CancelarFacturaView.as_view(), name="factura-cancelar"),
    path("facturas/<uuid:pk>/pagos/", views_rep.PagosDeFacturaView.as_view(), name="factura-pagos"),
    path("complementos/<uuid:pk>/archivo/<str:tipo>/", views_rep.ArchivoComplementoView.as_view(), name="complemento-archivo"),
    path("complementos/<uuid:pk>/cancelar/", views_rep.CancelarComplementoView.as_view(), name="complemento-cancelar"),
    path("ordenes/<uuid:pk>/pagos-credito/", views_credito.PagoCreditoView.as_view(), name="orden-pagos-credito"),
    path("central/facturas-globales/", views_rep.FacturasGlobalesView.as_view(), name="facturas-globales"),
]
