from django.test import TestCase, override_settings

ORIGEN = "https://towz-cliente.up.railway.app"


@override_settings(CORS_ALLOWED_ORIGINS=[ORIGEN])
class Cors(TestCase):
    def preflight(self, origen):
        return self.client.options("/api/auth/login/", HTTP_ORIGIN=origen, HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                                   HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type")

    def test_listed_app_may_call_the_api_with_a_bearer_token(self):
        r = self.preflight(ORIGEN)
        self.assertEqual(r["Access-Control-Allow-Origin"], ORIGEN)
        self.assertIn("authorization", r["Access-Control-Allow-Headers"])
        self.assertNotIn("Access-Control-Allow-Credentials", r)

    def test_other_sites_get_no_permission(self):
        self.assertNotIn("Access-Control-Allow-Origin", self.preflight("https://evil.example"))
