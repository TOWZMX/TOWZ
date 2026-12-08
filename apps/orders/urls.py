from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("ordenes", views.OrdenViewSet, basename="orden")

urlpatterns = [
    path("rastreo/<str:token>/", views.RastreoView.as_view(), name="rastreo"),
    path("", include(router.urls)),
]
