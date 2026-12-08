from decimal import Decimal
from math import asin, cos, radians, sin, sqrt


def haversine_km(lat1, lng1, lat2, lng2) -> Decimal:
    """Straight-line distance. A lower bound for road distance, used until a routing service is chosen (Q17)."""
    lat1, lng1, lat2, lng2 = (radians(float(x)) for x in (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return Decimal(str(round(2 * 6371.0088 * asin(sqrt(a)), 3)))
