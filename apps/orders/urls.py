from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import chat, portal, views

router = DefaultRouter()
router.register("ordenes", views.OrdenViewSet, basename="orden")

urlpatterns = [
    path("portal/ordenes/", portal.PortalOrdenesView.as_view(), name="portal-ordenes"),
    path("portal/ordenes/exportar/", portal.PortalExportarView.as_view(), name="portal-exportar"),
    path("portal/ordenes/<uuid:pk>/", portal.PortalExpedienteView.as_view(), name="portal-expediente"),
    path("ordenes/<uuid:pk>/chat/", chat.ChatOrdenView.as_view(), name="orden-chat"),
    path("rastreo/<str:token>/", views.RastreoView.as_view(), name="rastreo"),
    path("", include(router.urls)),
]
