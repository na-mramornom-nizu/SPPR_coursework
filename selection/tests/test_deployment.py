import os
from pathlib import Path
import runpy
from unittest.mock import patch

from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.test import Client, SimpleTestCase
from django.urls import path


def deployment_probe(request):
    request.session["deployment_probe"] = True
    get_token(request)
    return JsonResponse({"secure": request.is_secure(), "host": request.get_host()})


urlpatterns = [path("probe/", deployment_probe)]


class RenderDeploymentTests(SimpleTestCase):
    hostname = "pvz-deployment-test.onrender.com"
    settings_path = Path(__file__).resolve().parents[2] / "config" / "settings.py"

    def load_settings(self, **environment):
        test_environment = {
            "DJANGO_SECRET_KEY": "deployment-tests-only-not-a-production-secret",
            **environment,
        }
        # Isolate all deployment inputs and never read the developer's .env.
        with patch.dict(os.environ, test_environment, clear=True), patch("dotenv.load_dotenv"):
            return runpy.run_path(str(self.settings_path))

    def web_settings(self, configuration):
        names = (
            "DEBUG",
            "ALLOWED_HOSTS",
            "CSRF_TRUSTED_ORIGINS",
            "SESSION_COOKIE_SECURE",
            "CSRF_COOKIE_SECURE",
            "SECURE_SSL_REDIRECT",
            "SECURE_PROXY_SSL_HEADER",
        )
        return {
            **{name: configuration[name] for name in names},
            "ROOT_URLCONF": __name__,
            "MIDDLEWARE": [
                "django.middleware.security.SecurityMiddleware",
                "django.contrib.sessions.middleware.SessionMiddleware",
                "django.middleware.csrf.CsrfViewMiddleware",
            ],
            "SESSION_ENGINE": "django.contrib.sessions.backends.signed_cookies",
        }

    def test_render_adds_only_its_exact_host_and_origin_and_enforces_security(self):
        configuration = self.load_settings(
            RENDER="true",
            RENDER_EXTERNAL_HOSTNAME=self.hostname,
            DJANGO_ALLOWED_HOSTS="custom.example, 127.0.0.1",
            DJANGO_CSRF_TRUSTED_ORIGINS=" https://custom.example ",
            DJANGO_DEBUG="True",
            DJANGO_SECURE_COOKIES="False",
            DJANGO_HTTPS_ONLY="False",
        )
        self.assertEqual(
            configuration["ALLOWED_HOSTS"], ["custom.example", "127.0.0.1", self.hostname]
        )
        self.assertEqual(
            configuration["CSRF_TRUSTED_ORIGINS"],
            ["https://custom.example", f"https://{self.hostname}"],
        )
        self.assertFalse(configuration["DEBUG"])
        self.assertTrue(configuration["SESSION_COOKIE_SECURE"])
        self.assertTrue(configuration["CSRF_COOKIE_SECURE"])
        self.assertTrue(configuration["SECURE_SSL_REDIRECT"])
        self.assertEqual(
            configuration["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https")
        )

    def test_render_hostname_is_optional_at_build_time_and_is_not_duplicated(self):
        no_hostname = self.load_settings(RENDER="true")
        self.assertEqual(no_hostname["ALLOWED_HOSTS"], ["localhost", "127.0.0.1"])
        self.assertEqual(no_hostname["CSRF_TRUSTED_ORIGINS"], [])
        existing = self.load_settings(
            RENDER="true",
            RENDER_EXTERNAL_HOSTNAME=self.hostname,
            DJANGO_ALLOWED_HOSTS=self.hostname,
            DJANGO_CSRF_TRUSTED_ORIGINS=f"https://{self.hostname}",
        )
        self.assertEqual(existing["ALLOWED_HOSTS"], [self.hostname])
        self.assertEqual(existing["CSRF_TRUSTED_ORIGINS"], [f"https://{self.hostname}"])

    def test_local_environment_keeps_its_existing_behavior(self):
        for render_value in ("", "false"):
            with self.subTest(render=render_value):
                configuration = self.load_settings(
                    RENDER=render_value,
                    RENDER_EXTERNAL_HOSTNAME=self.hostname,
                    DJANGO_DEBUG="True",
                )
                self.assertEqual(configuration["ALLOWED_HOSTS"], ["localhost", "127.0.0.1"])
                self.assertEqual(configuration["CSRF_TRUSTED_ORIGINS"], [])
                self.assertTrue(configuration["DEBUG"])
                self.assertFalse(configuration["SESSION_COOKIE_SECURE"])
                self.assertFalse(configuration["CSRF_COOKIE_SECURE"])
                self.assertFalse(configuration["SECURE_SSL_REDIRECT"])
                self.assertIsNone(configuration["SECURE_PROXY_SSL_HEADER"])
        explicit = self.load_settings(
            DJANGO_ALLOWED_HOSTS="local.example",
            DJANGO_CSRF_TRUSTED_ORIGINS="https://local.example",
            DJANGO_SECURE_COOKIES="True",
            DJANGO_HTTPS_ONLY="True",
        )
        self.assertTrue(explicit["SESSION_COOKIE_SECURE"])
        self.assertTrue(explicit["CSRF_COOKIE_SECURE"])
        self.assertTrue(explicit["SECURE_SSL_REDIRECT"])
        self.assertEqual(explicit["ALLOWED_HOSTS"], ["local.example"])
        self.assertEqual(explicit["CSRF_TRUSTED_ORIGINS"], ["https://local.example"])
        self.assertIsNone(explicit["SECURE_PROXY_SSL_HEADER"])

    def test_https_forwarded_by_render_has_no_redirect_loop_and_sets_secure_cookies(self):
        configuration = self.load_settings(RENDER="true", RENDER_EXTERNAL_HOSTNAME=self.hostname)
        with self.settings(**self.web_settings(configuration)):
            response = Client().get(
                "/probe/", HTTP_HOST=self.hostname, HTTP_X_FORWARDED_PROTO="https"
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"secure": True, "host": self.hostname})
            self.assertTrue(response.cookies["sessionid"]["secure"])
            self.assertTrue(response.cookies["csrftoken"]["secure"])
            insecure = Client().get("/probe/?check=1", HTTP_HOST=self.hostname)
            self.assertEqual(insecure.status_code, 301)
            self.assertEqual(insecure["Location"], f"https://{self.hostname}/probe/?check=1")
            foreign = Client().get(
                "/probe/", HTTP_HOST="different.onrender.com", HTTP_X_FORWARDED_PROTO="https"
            )
            self.assertEqual(foreign.status_code, 400)

    def test_render_accepts_same_origin_csrf_post_and_rejects_foreign_origin(self):
        configuration = self.load_settings(RENDER="true", RENDER_EXTERNAL_HOSTNAME=self.hostname)
        with self.settings(**self.web_settings(configuration)):
            client = Client(enforce_csrf_checks=True)
            client.get("/probe/", HTTP_HOST=self.hostname, HTTP_X_FORWARDED_PROTO="https")
            token = client.cookies["csrftoken"].value
            accepted = client.post(
                "/probe/",
                HTTP_HOST=self.hostname,
                HTTP_X_FORWARDED_PROTO="https",
                HTTP_ORIGIN=f"https://{self.hostname}",
                HTTP_X_CSRFTOKEN=token,
            )
            self.assertEqual(accepted.status_code, 200)
            rejected = client.post(
                "/probe/",
                HTTP_HOST=self.hostname,
                HTTP_X_FORWARDED_PROTO="https",
                HTTP_ORIGIN="https://different.onrender.com",
                HTTP_X_CSRFTOKEN=token,
            )
            self.assertEqual(rejected.status_code, 403)

    def test_local_http_does_not_trust_forwarded_proto(self):
        configuration = self.load_settings()
        with self.settings(**self.web_settings(configuration)):
            response = Client().get(
                "/probe/", HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https"
            )
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["secure"])
            self.assertFalse(response.cookies["sessionid"]["secure"])
            self.assertFalse(response.cookies["csrftoken"]["secure"])
        https_only = self.load_settings(DJANGO_HTTPS_ONLY="True")
        with self.settings(**self.web_settings(https_only)):
            response = Client().get(
                "/probe/", HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https"
            )
            self.assertEqual(response.status_code, 301)
