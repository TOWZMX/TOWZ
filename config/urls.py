from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from apps.accounts.social import _vista as _vista_social
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("api/auth/social-config/", _vista_social().as_view(), name="social-config"),
    path("api/", include("apps.core.urls")),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.orders.urls")),
    path("api/", include("apps.fleet.urls")),
    path("api/", include("apps.payments.urls")),
    path("api/", include("apps.billing.urls")),
    path("api/", include("apps.catalogs.urls")),
    path("api/", include("apps.archivos.urls")),
    path("api/", include("apps.notifications.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
]

# Browsable API reference. On by default in debug; set API_DOCS=true to enable it on staging.
if settings.DEBUG or settings.API_DOCS:
    urlpatterns.append(path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"))
