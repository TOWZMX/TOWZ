from django.urls import path

from . import views

urlpatterns = [
    path("dispositivos/", views.RegistrarDispositivoView.as_view(), name="dispositivos"),
    path("dispositivos/baja/", views.BajaDispositivoView.as_view(), name="dispositivos-baja"),
]
