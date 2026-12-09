from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.test_flow import HOST_PRUEBA


def pedir():
    return APIClient(SERVER_NAME=HOST_PRUEBA).get("/api/auth/social-config/")


class ConfigSocialTests(TestCase):
    def test_public_and_off_until_keys_are_set(self):
        r = pedir()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"google": {"activo": False, "client_id": ""}, "facebook": {"activo": False, "app_id": ""}})

    @override_settings(GOOGLE_CLIENT_IDS=["g-web.apps.googleusercontent.com", "g-android"], FACEBOOK_APP_ID="123", FACEBOOK_APP_SECRET="s3cret")
    def test_active_with_keys_and_never_leaks_the_secret(self):
        r = pedir()
        j = r.json()
        self.assertEqual((j["google"], j["facebook"]), ({"activo": True, "client_id": "g-web.apps.googleusercontent.com"}, {"activo": True, "app_id": "123"}))
        self.assertNotIn("s3cret", r.content.decode())

    @override_settings(GOOGLE_CLIENT_IDS=["g"], FACEBOOK_APP_ID="1", FACEBOOK_APP_SECRET="s")
    def test_central_switch_turns_a_provider_off(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.login_google = False
        cfg.save()
        j = pedir().json()
        self.assertEqual((j["google"]["activo"], j["facebook"]["activo"]), (False, True))
