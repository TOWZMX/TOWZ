"""Rate limits for the endpoints that are expensive, sensitive or open to anyone. Rates are environment settings (THROTTLE_*)."""
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class ThrottleFactura(UserRateThrottle):
    scope = "factura"


class ThrottlePortal(UserRateThrottle):
    scope = "portal"


class ThrottleExportar(UserRateThrottle):
    scope = "exportar"


class ThrottleWebhook(AnonRateThrottle):
    scope = "webhook"


class ThrottleTarjetas(UserRateThrottle):
    scope = "tarjetas"


class ThrottleSugerencias(UserRateThrottle):
    scope = "sugerencias"
