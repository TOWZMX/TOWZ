"""Push senders. The rest of the code uses `notificar()` in servicio.py and never talks to a provider directly.

PUSH_PROVEEDOR: "" = off (nothing is sent, nothing fails), "falso" = in memory for tests and demos, "fcm" = Firebase Cloud
Messaging HTTP v1, written from its public documentation and NOT yet run against a real project (see docs/integrations.md).
"""
import json
from dataclasses import dataclass, field
from typing import Protocol

import requests
from django.conf import settings


@dataclass
class ResultadoToken:
    token: str
    ok: bool
    invalido: bool = False  # the provider says this token is gone for good: stop using it


class Sender(Protocol):
    def enviar(self, tokens: list[str], titulo: str, cuerpo: str, datos: dict) -> list[ResultadoToken]: ...


@dataclass
class SenderFalso:
    enviados: list = field(default_factory=list)
    invalidos: set = field(default_factory=set)  # tokens to report as invalid

    def enviar(self, tokens, titulo, cuerpo, datos):
        out = []
        for t in tokens:
            malo = t in self.invalidos
            if not malo:
                self.enviados.append({"token": t, "titulo": titulo, "cuerpo": cuerpo, "datos": datos})
            out.append(ResultadoToken(t, not malo, malo))
        return out


class SenderFCM:
    URL = "https://fcm.googleapis.com/v1/projects/{proyecto}/messages:send"
    ALCANCE = ["https://www.googleapis.com/auth/firebase.messaging"]

    def __init__(self, proyecto: str, credenciales_json: str):
        self.proyecto, self.credenciales_json = proyecto, credenciales_json
        self._sesion = None

    def _autorizada(self):
        if self._sesion is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account

            cred = service_account.Credentials.from_service_account_info(json.loads(self.credenciales_json), scopes=self.ALCANCE)
            self._sesion = AuthorizedSession(cred)
        return self._sesion

    def enviar(self, tokens, titulo, cuerpo, datos):
        out = []
        for t in tokens:
            msg = {"message": {"token": t, "notification": {"title": titulo, "body": cuerpo}, "data": {k: str(v) for k, v in datos.items()}}}
            try:
                r = self._autorizada().post(self.URL.format(proyecto=self.proyecto), json=msg, timeout=10)
            except (requests.RequestException, ValueError):
                out.append(ResultadoToken(t, False))
                continue
            if r.status_code == 200:
                out.append(ResultadoToken(t, True))
            else:
                # 404 UNREGISTERED and 400 INVALID_ARGUMENT mean the token will never work again.
                out.append(ResultadoToken(t, False, invalido=r.status_code in (400, 404)))
        return out


_falso = SenderFalso()


def obtener_sender() -> Sender | None:
    nombre = settings.PUSH_PROVEEDOR
    if nombre == "falso":
        return _falso
    if nombre == "fcm" and settings.FCM_PROJECT_ID and settings.FCM_CREDENCIALES_JSON:
        return SenderFCM(settings.FCM_PROJECT_ID, settings.FCM_CREDENCIALES_JSON)
    return None
