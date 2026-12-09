import os

from django.db import connection
from django.db.utils import Error as DatabaseError
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response


@extend_schema(responses={200: dict, 503: dict}, auth=[])
@api_view(["GET"])
@authentication_classes([])
@permission_classes([])
def health(request):
    """Liveness and database check. Used by Railway and by the tests."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return Response({"status": "error", "database": "unavailable"}, status=503)
    cuerpo = {"status": "ok", "database": "ok"}
    cuerpo.update(_detalle_para_staff(request))
    return Response(cuerpo)


def _detalle_para_staff(request) -> dict:
    """Extra operational detail, only for a signed-in staff member (Bearer token). Anyone else gets the plain answer."""
    try:
        from rest_framework_simplejwt.authentication import JWTAuthentication

        resultado = JWTAuthentication().authenticate(request)
        if not resultado or not getattr(resultado[0], "is_staff", False):
            return {}
        from django.db.migrations.executor import MigrationExecutor

        ejecutor = MigrationExecutor(connection)
        pendientes = ejecutor.migration_plan(ejecutor.loader.graph.leaf_nodes())
        return {
            "migraciones_pendientes": len(pendientes),
            "version": os.environ.get("RAILWAY_GIT_COMMIT_SHA", "")[:7] or "desconocida",
        }
    except Exception:  # noqa: BLE001 - detail is a courtesy; it must never turn a healthy answer into an error
        return {}
