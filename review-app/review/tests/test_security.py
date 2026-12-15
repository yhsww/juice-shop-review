"""Testes: security."""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from review.models import AuditEvent, Evaluation, EvaluationRevision, User
from review.tests.helpers import REVIEW_DIR, SCENARIO, make_user, settings_base_dir


class SecurityRegressionTests(TestCase):
    """Regressões dos achados da revisão de segurança de 2026-11-28."""

    def test_f01_production_defaults_are_safe(self):
        import os
        import subprocess
        import sys
        code = ("import os,django;os.environ['DJANGO_SETTINGS_MODULE']='config.settings';"
                "django.setup();from django.conf import settings;print(settings.DEBUG)")
        env = {k: v for k, v in os.environ.items() if not k.startswith("REVIEW_")}
        no_key = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                                cwd=str(settings_base_dir()))
        self.assertIn("Defina REVIEW_SECRET_KEY", no_key.stderr)
        with_key = subprocess.run([sys.executable, "-c", code], env={**env, "REVIEW_SECRET_KEY": "x" * 50},
                                  capture_output=True, text=True, cwd=str(settings_base_dir()))
        self.assertEqual(with_key.stdout.strip(), "False")

    def test_f01_seed_demo_refuses_database_with_real_accounts(self):
        from django.core.management import CommandError, call_command
        make_user("pessoa_real", User.Role.EVALUATOR_A)
        with self.assertRaises(CommandError):
            call_command("seed_demo")

    def _login(self, url, username, password):
        return self.client.post(url, {"username": username, "password": password})

    def test_f02_login_locks_after_repeated_failures(self):
        make_user("alvo", User.Role.EVALUATOR_A)
        make_user("outro", User.Role.EVALUATOR_B)
        for _ in range(10):
            self._login(reverse("login"), "alvo", "errada")
        locked = self._login(reverse("login"), "alvo", "senha-de-teste-123")
        self.assertContains(locked, "Muitas tentativas")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.LOGIN_LOCKED).exists())
        self.assertEqual(AuditEvent.objects.filter(action=AuditEvent.Action.LOGIN_FAILED).count(), 10)
        # outro usuário não é afetado
        self.assertEqual(self._login(reverse("login"), "outro", "senha-de-teste-123").status_code, 302)

    def test_f02_lock_expires_and_success_clears_attempts(self):
        from datetime import timedelta
        from review.models import FailedLogin
        make_user("alvo", User.Role.EVALUATOR_A)
        for _ in range(10):
            self._login(reverse("login"), "alvo", "errada")
        FailedLogin.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self._login(reverse("login"), "alvo", "senha-de-teste-123").status_code, 302)
        self.assertFalse(FailedLogin.objects.filter(username="alvo").exists())

    def test_f02_admin_login_is_not_an_alternative_entry(self):
        # F-11: /admin/login/ não existe para visitantes; o único login é o do app, com bloqueio
        User.objects.create_superuser("admin", password="senha-de-teste-123")
        self.assertEqual(self._login(reverse("admin:login"), "admin", "senha-de-teste-123").status_code, 404)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_f02_unknown_usernames_are_locked_the_same_way(self):
        for _ in range(10):
            self._login(reverse("login"), "nao-existe", "errada")
        self.assertContains(self._login(reverse("login"), "nao-existe", "x"), "Muitas tentativas")

    def test_f03_sqlite_uses_immediate_transactions(self):
        from django.conf import settings
        self.assertEqual(settings.DATABASES["default"]["OPTIONS"]["transaction_mode"], "IMMEDIATE")

    def test_f04_moderator_compares_only_active_accounts(self):
        old_a = make_user("a_antigo", User.Role.EVALUATOR_A)
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=old_a, verdict="nao_conforme", comment="DA-CONTA-ANTIGA")
        old_a.is_active = False
        old_a.save()
        new_a = make_user("a_novo", User.Role.EVALUATOR_A)
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=new_a, verdict="conforme", comment="DA-CONTA-NOVA")
        mod = make_user("moderador", User.Role.MODERATOR)
        self.client.force_login(mod)
        page = self.client.get(reverse("moderator_scenario_detail", args=[SCENARIO])).content.decode()
        self.assertIn("DA-CONTA-NOVA", page)
        self.assertNotIn("DA-CONTA-ANTIGA", page)


class HardeningTests(TestCase):
    """Auditoria de 28/11 (2ª rodada): CSP, cache, sessão e ausência de scripts inline."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.mod = make_user("moderador", User.Role.MODERATOR)

    def test_csp_header_is_strict(self):
        self.client.force_login(self.mod)
        csp = self.client.get(reverse("moderator_home"))["Content-Security-Policy"]
        for directive in ("default-src 'self'", "script-src 'self'", "object-src 'none'",
                          "frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'"):
            self.assertIn(directive, csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("Content-Security-Policy", self.client.get(reverse("login")))

    def test_templates_have_no_inline_scripts_or_handlers(self):
        import re
        folder = REVIEW_DIR / "templates" / "review"
        for path in folder.glob("*.html"):
            html = path.read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html), [], path.name)
            self.assertEqual(re.findall(r"\son[a-z]+=", html), [], path.name)

    def test_authenticated_pages_are_not_cached(self):
        self.client.force_login(self.a)
        response = self.client.get(reverse("scenario_detail", args=[SCENARIO]))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])

    def test_session_expires_when_idle(self):
        from django.conf import settings
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 24 * 3600)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)

    def test_absolute_session_limit_defaults_to_twelve_hours(self):
        from django.conf import settings
        self.assertEqual(settings.REVIEW_SESSION_MAX_AGE, 12 * 3600)

    def test_absolute_session_limit_is_measured_from_login(self):
        from unittest.mock import patch
        from django.test import override_settings
        from review.security.session_security import SESSION_STARTED_AT

        self.client.force_login(self.a)
        started_at = self.client.session[SESSION_STARTED_AT]

        with override_settings(REVIEW_SESSION_MAX_AGE=60, SESSION_COOKIE_AGE=8 * 3600):
            with patch("review.security.session_security.time.time", return_value=started_at + 59):
                active = self.client.get(reverse("scenario_list"))
            self.assertEqual(active.status_code, 200)
            self.assertEqual(self.client.session[SESSION_STARTED_AT], started_at)

            with patch("review.security.session_security.time.time", return_value=started_at + 60):
                expired = self.client.get(reverse("scenario_list"))

        self.assertRedirects(expired, reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)


class UnusedHttpMethodsTests(TestCase):
    """Métodos HTTP que a aplicação não usa não podem ser tratados como GET."""

    METHODS = ("PUT", "PATCH", "DELETE", "TRACE")

    def setUp(self):
        self.a = make_user("metodo_avaliador", User.Role.EVALUATOR_A)
        self.mod = make_user("metodo_moderador", User.Role.MODERATOR)

    def test_unsupported_methods_return_405_on_read_and_edit_views(self):
        from review.models import ModeratorNote

        self.client.force_login(self.a)
        read_urls = (reverse("scenario_list"), reverse("scenario_detail", args=[SCENARIO]))
        for url in read_urls:
            for method in self.METHODS:
                with self.subTest(url=url, method=method):
                    response = self.client.generic(method, url)
                    self.assertEqual(response.status_code, 405)
                    expected_allow = "GET, HEAD" if url == read_urls[0] else "GET, HEAD, POST"
                    self.assertEqual(response["Allow"], expected_allow)

        self.client.force_login(self.mod)
        note_url = reverse("moderator_note", args=[SCENARIO])
        for method in self.METHODS:
            with self.subTest(url=note_url, method=method):
                response = self.client.generic(method, note_url)
                self.assertEqual(response.status_code, 405)
                self.assertEqual(response["Allow"], "POST")

        self.assertFalse(ModeratorNote.objects.exists())

    def test_rejection_preserves_class_view_methods_and_hidden_admin(self):
        login_response = self.client.put(reverse("login"))
        self.assertEqual(login_response.status_code, 405)
        self.assertEqual(set(login_response["Allow"].split(", ")), {"GET", "HEAD", "POST", "OPTIONS"})
        self.assertEqual(self.client.put(reverse("admin:index")).status_code, 404)
        self.assertEqual(self.client.put("/nao-existe/").status_code, 404)

    def test_unsupported_methods_are_rejected_before_csrf_validation(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.a)
        response = client.put(reverse("scenario_list"))
        self.assertEqual(response.status_code, 405)


class AdditionalHardeningTests(TestCase):
    """Limites pendentes de segurança e controle da cadeia de dependências."""

    def test_csp_reports_are_rate_limited_per_client_ip(self):
        import json
        from django.core.cache import cache
        from django.test import override_settings

        cache.clear()
        self.addCleanup(cache.clear)
        report = json.dumps({"csp-report": {"violated-directive": "script-src"}})
        with override_settings(REVIEW_CSP_REPORT_RATE_LIMIT=2, REVIEW_CSP_REPORT_RATE_WINDOW=60,
                               REVIEW_CLIENT_IP_HEADER=""):
            with self.assertLogs("review.security", level="WARNING") as logs:
                responses = [
                    self.client.post(reverse("csp_report"), report, content_type="application/csp-report")
                    for _ in range(3)
                ]
                other_ip = self.client.post(
                    reverse("csp_report"), report, content_type="application/csp-report",
                    REMOTE_ADDR="192.0.2.10",
                )

        self.assertEqual([response.status_code for response in responses], [204, 204, 429])
        self.assertEqual(responses[-1]["Retry-After"], "60")
        self.assertEqual(other_ip.status_code, 204)
        self.assertEqual(len(logs.records), 3)

    def test_passwords_must_be_at_least_twelve_characters(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            validate_password("Abc!12345xy")
        validate_password("Abc!12345xyz")

    def test_password_reset_timeout_is_explicitly_seven_days(self):
        from django.conf import settings

        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 7 * 24 * 60 * 60)

    def test_every_direct_dependency_is_exactly_pinned(self):
        from pathlib import Path
        from django.conf import settings

        requirements = (Path(settings.BASE_DIR) / "requirements.txt").read_text(encoding="utf-8")
        dependencies = [line.strip() for line in requirements.splitlines()
                        if line.strip() and not line.lstrip().startswith("#")]
        self.assertTrue(dependencies)
        self.assertTrue(all("==" in dependency for dependency in dependencies), dependencies)
        self.assertIn("Django==6.1.3", dependencies)


class ThrottleAndProxyTests(TestCase):
    """Auditoria de 28/11 (3ª rodada): limite de gravações, IP atrás do proxy e cabeçalhos."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.mod = make_user("moderador", User.Role.MODERATOR)

    def test_messages_are_limited_per_window(self):
        from django.test import override_settings
        from review.models import Message
        limits = {"message_sent": 3, "note_added": 60, "revision_requested": 30, "save_evaluation": 120}
        with override_settings(REVIEW_RATE_LIMITS=limits):
            self.client.force_login(self.a)
            for i in range(5):
                self.client.post(reverse("evaluator_send", args=[SCENARIO]), {"body": f"msg {i}"})
        self.assertEqual(Message.objects.count(), 3)

    def test_notes_and_revision_requests_are_limited(self):
        from django.test import override_settings
        from review.models import ModeratorNote, RevisionRequest
        limits = {"message_sent": 30, "note_added": 2, "revision_requested": 1, "save_evaluation": 120}
        make_user("avaliador_b", User.Role.EVALUATOR_B)
        with override_settings(REVIEW_RATE_LIMITS=limits):
            self.client.force_login(self.mod)
            for i in range(4):
                self.client.post(reverse("moderator_note", args=[SCENARIO]), {"body": f"nota {i}"})
            self.client.post(reverse("request_revision", args=[SCENARIO, "a"]), {"reason": "um"})
            self.client.post(reverse("request_revision", args=["CEN-CAR-01", "b"]), {"reason": "dois"})
        self.assertEqual(ModeratorNote.objects.count(), 2)
        self.assertEqual(RevisionRequest.objects.count(), 1)

    def test_throttled_evaluation_keeps_typed_text(self):
        from django.test import override_settings
        limits = {"message_sent": 30, "note_added": 60, "revision_requested": 30, "save_evaluation": 1}
        self.client.force_login(self.a)
        with override_settings(REVIEW_RATE_LIMITS=limits):
            self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "conforme"})
            response = self.client.post(reverse("scenario_detail", args=[SCENARIO]),
                                        {"verdict": "ressalvas", "comment": "TEXTO-PRESERVADO"})
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Muitas ações em pouco tempo", html)
        self.assertIn("TEXTO-PRESERVADO", html)
        self.assertEqual(EvaluationRevision.objects.count(), 1)

    def test_client_ip_uses_trusted_proxy_header_only_when_configured(self):
        from django.test import RequestFactory, override_settings
        from review.services.audit import client_ip
        request = RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_REAL_IP="203.0.113.7")
        self.assertEqual(client_ip(request), "10.0.0.1")
        with override_settings(REVIEW_CLIENT_IP_HEADER="HTTP_X_REAL_IP"):
            self.assertEqual(client_ip(request), "203.0.113.7")
            forged = RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_REAL_IP="<script>")
            self.assertEqual(client_ip(forged), "10.0.0.1")

    def test_extra_security_headers(self):
        response = self.client.get(reverse("login"))
        self.assertIn("camera=()", response["Permissions-Policy"])
        self.assertEqual(response["Cross-Origin-Resource-Policy"], "same-origin")


class HiddenAdminTests(TestCase):
    """F-11: o admin não aparece para quem não é administrador."""

    ADMIN_URLS = ("admin:index", "admin:login", "admin:password_change", "admin:review_invite_changelist")

    def test_anonymous_gets_404_on_every_admin_url(self):
        for name in self.ADMIN_URLS:
            self.assertEqual(self.client.get(reverse(name)).status_code, 404, name)
        response = self.client.post(reverse("admin:login"), {"username": "x", "password": "y"})
        self.assertEqual(response.status_code, 404)

    def test_roles_and_staff_without_superuser_get_404(self):
        staff = User.objects.create_user("equipe", password="senha-de-teste-123", is_staff=True)
        for user in (make_user("moderador", User.Role.MODERATOR), make_user("avaliador_a", User.Role.EVALUATOR_A), staff):
            self.client.force_login(user)
            for name in self.ADMIN_URLS:
                self.assertEqual(self.client.get(reverse(name)).status_code, 404, (user.username, name))

    def test_inactive_superuser_gets_404(self):
        admin = User.objects.create_superuser("admin", password="senha-de-teste-123")
        self.client.force_login(admin)
        User.objects.filter(pk=admin.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 404)

    def test_404_page_does_not_reveal_the_admin(self):
        body = self.client.get(reverse("admin:login")).content.decode().lower()
        for word in ("django", "administração", "admin"):
            self.assertNotIn(word, body)

    def test_superuser_still_reaches_admin_through_app_login(self):
        User.objects.create_superuser("admin", password="senha-de-teste-123")
        response = self.client.post(reverse("login"), {"username": "admin", "password": "senha-de-teste-123"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse("admin:index"))


class ErrorPageTests(TestCase):
    """Páginas de erro próprias, em português, sem detalhes técnicos."""

    LEAKS = ("django", "traceback", "admin", "csrf", "exception")

    def assertCleanErrorPage(self, response, status, heading):
        self.assertEqual(response.status_code, status)
        body = response.content.decode()
        self.assertIn(heading, body)
        self.assertIn('class="error-page"', body)
        for word in self.LEAKS:
            self.assertNotIn(word, body.lower(), word)

    def test_404(self):
        self.assertCleanErrorPage(self.client.get("/nao-existe/"), 404, "Página não encontrada")

    def test_403_for_wrong_role(self):
        self.client.force_login(make_user("avaliador_a", User.Role.EVALUATOR_A))
        self.assertCleanErrorPage(self.client.get(reverse("moderator_home")), 403, "Acesso negado")

    def test_csrf_failure(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(make_user("avaliador_a", User.Role.EVALUATOR_A))
        response = client.post(reverse("evaluator_send", args=[SCENARIO]), {"body": "x"})
        self.assertCleanErrorPage(response, 403, "Formulário expirado")

    def test_400_for_unknown_host(self):
        from django.test import Client
        self.assertCleanErrorPage(Client(HTTP_HOST="ataque.example").get("/"), 400, "Requisição inválida")

    def test_500_renders_without_request_context(self):
        from django.template.loader import render_to_string
        html = render_to_string("500.html")
        self.assertIn("Erro interno", html)
        self.assertNotIn("django", html.lower())


class LocalHttpsTests(TestCase):
    """runhttps: certificado local restrito a localhost e recusa fora do modo de desenvolvimento."""

    def test_certificates_are_limited_to_localhost(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from cryptography import x509
        from review.management.commands import runhttps
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(runhttps, "CERT_DIR", Path(folder)):
            crt, key = runhttps.ensure_certificates(lambda *_: None)
            ca = x509.load_pem_x509_certificate((Path(folder) / "ca.crt").read_bytes())
            server = x509.load_pem_x509_certificate(crt.read_bytes())
            permitted = ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees
            self.assertEqual({str(n.value) for n in permitted}, {"localhost", "127.0.0.1/32", "::1/128"})
            self.assertEqual(ca.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length, 0)
            self.assertFalse(server.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
            server.verify_directly_issued_by(ca)
            names = server.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            self.assertIn("localhost", names.get_values_for_type(x509.DNSName))
            # segunda execução reaproveita o que existe
            before = crt.read_bytes()
            runhttps.ensure_certificates(lambda *_: None)
            self.assertEqual(before, crt.read_bytes())

    def test_refuses_to_run_in_production_or_on_public_interfaces(self):
        from django.core.management import CommandError, call_command
        from django.test import override_settings
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command("runhttps")
        with override_settings(DEBUG=True):
            with self.assertRaises(CommandError):
                call_command("runhttps", "0.0.0.0:8443")


class CrossSiteHardeningTests(TestCase):
    """Proteções contra pedidos de outros sites e dados deixados no navegador."""

    def test_form_post_from_another_site_is_refused(self):
        response = self.client.post(reverse("login"), {"username": "x", "password": "y"},
                                    HTTP_SEC_FETCH_SITE="cross-site", HTTP_SEC_FETCH_MODE="navigate",
                                    HTTP_SEC_FETCH_DEST="document")
        self.assertEqual(response.status_code, 403)

    def test_same_site_subresource_is_refused(self):
        response = self.client.get(reverse("login"), HTTP_SEC_FETCH_SITE="same-site",
                                   HTTP_SEC_FETCH_MODE="cors", HTTP_SEC_FETCH_DEST="empty")
        self.assertEqual(response.status_code, 403)

    def test_link_from_another_site_still_opens(self):
        response = self.client.get(reverse("login"), HTTP_SEC_FETCH_SITE="cross-site",
                                   HTTP_SEC_FETCH_MODE="navigate", HTTP_SEC_FETCH_DEST="document")
        self.assertEqual(response.status_code, 200)

    def test_cross_site_iframe_navigation_is_refused(self):
        response = self.client.get(reverse("login"), HTTP_SEC_FETCH_SITE="cross-site",
                                   HTTP_SEC_FETCH_MODE="navigate", HTTP_SEC_FETCH_DEST="iframe")
        self.assertEqual(response.status_code, 403)

    def test_own_site_and_old_clients_pass(self):
        own = self.client.get(reverse("login"), HTTP_SEC_FETCH_SITE="same-origin",
                              HTTP_SEC_FETCH_MODE="cors", HTTP_SEC_FETCH_DEST="empty")
        self.assertEqual(own.status_code, 200)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_private_site_headers_and_tighter_csp(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow, noarchive")
        csp = response["Content-Security-Policy"]
        for directive in ("frame-src 'none'", "worker-src 'none'", "frame-ancestors 'none'"):
            self.assertIn(directive, csp)

    def test_logout_clears_browser_data(self):
        user = User.objects.create_user("saida", password="senha-longa-de-teste-123", role=User.Role.EVALUATOR_A)
        self.client.force_login(user)
        response = self.client.post(reverse("logout"))
        self.assertIn('"cache"', response["Clear-Site-Data"])
        self.assertIn('"storage"', response["Clear-Site-Data"])
