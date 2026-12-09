from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DispositivoPush, Plataforma


class RegistroDispositivoSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)
    plataforma = serializers.ChoiceField(choices=Plataforma.choices)
    app = serializers.ChoiceField(choices=["cliente", "drive", "central"])


class BajaSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)


class RegistrarDispositivoView(APIView):
    """The app sends its push token after sign-in. The same token moves to whoever is signed in now."""

    @extend_schema(request=RegistroDispositivoSerializer, responses={204: None})
    def post(self, request):
        s = RegistroDispositivoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        DispositivoPush.objects.update_or_create(token=d["token"], defaults={"usuario": request.user, "plataforma": d["plataforma"], "app": d["app"], "activo": True})
        return Response(status=status.HTTP_204_NO_CONTENT)


class BajaDispositivoView(APIView):
    """Sign-out: stop pushes to this device for this person. Someone else's token is left alone."""

    @extend_schema(request=BajaSerializer, responses={204: None})
    def post(self, request):
        s = BajaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        DispositivoPush.objects.filter(token=s.validated_data["token"], usuario=request.user).update(activo=False)
        return Response(status=status.HTTP_204_NO_CONTENT)
