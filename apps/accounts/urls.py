from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import organizaciones, sugerencias, views

router = DefaultRouter()
router.register("usuarios", views.UsuarioViewSet, basename="usuario")

urlpatterns = [
    path("auth/registro/", views.RegistroView.as_view(), name="auth-registro"),
    path("auth/confirmar-correo/", views.ConfirmarCorreoView.as_view(), name="auth-confirmar"),
    path("auth/reenviar-confirmacion/", views.ReenviarConfirmacionView.as_view(), name="auth-reenviar"),
    path("auth/login/", views.LoginView.as_view(), name="auth-login"),
    path("auth/social/<str:proveedor>/", views.SocialLoginView.as_view(), name="auth-social"),
    path("auth/refresh/", views.RefrescarView.as_view(), name="auth-refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", views.MeView.as_view(), name="auth-me"),
    path("auth/cambiar-password/", views.CambiarPasswordView.as_view(), name="auth-cambiar-password"),
    path("auth/olvide-password/", views.OlvidePasswordView.as_view(), name="auth-olvide"),
    path("auth/restablecer-password/", views.RestablecerPasswordView.as_view(), name="auth-restablecer"),
    path("central/organizaciones/", organizaciones.OrganizacionesPortalView.as_view(), name="central-organizaciones"),
    path("central/organizaciones/<uuid:pk>/", organizaciones.OrganizacionDominiosView.as_view(), name="central-organizacion"),
    path("sugerencias/", sugerencias.SugerenciasView.as_view(), name="sugerencias"),
    path("sugerencias/<uuid:pk>/leida/", sugerencias.SugerenciaLeidaView.as_view(), name="sugerencia-leida"),
    path("", include(router.urls)),
]
