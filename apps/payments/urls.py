from django.urls import path

from . import views

urlpatterns = [
    path("pagos/config/", views.ConfigView.as_view(), name="pagos-config"),
    path("pagos/tarjetas/", views.TarjetasView.as_view(), name="pagos-tarjetas"),
    path("pagos/tarjetas/<int:pk>/", views.TarjetaDetalleView.as_view(), name="pagos-tarjeta"),
    path("pagos/conekta/webhook/", views.WebhookView.as_view(), name="pagos-webhook"),
    path("pagos/prueba/", views.PruebaView.as_view(), name="pagos-prueba"),
]
