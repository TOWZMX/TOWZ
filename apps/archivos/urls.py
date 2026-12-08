from django.urls import path

from . import views

urlpatterns = [
    path("archivos/", views.SubirView.as_view(), name="archivos-subir"),
    path("archivos/<uuid:pk>/<str:token>/", views.VerView.as_view(), name="archivos-ver"),
]
