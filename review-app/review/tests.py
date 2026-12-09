import os
import sqlite3
import tempfile
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest import mock, skipIf

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.db import DatabaseError, IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from . import catalog
from .models import AuditEvent, Evaluation, EvaluationRevision, Invite, User

SCENARIO = "CEN-CAR-12"


class InterfaceMotionTests(SimpleTestCase):
    def test_interface_motion_is_subtle_and_respects_reduced_motion(self):
        css_path = Path(__file__).parent / "static" / "review" / "app.css"
        css = css_path.read_text(encoding="utf-8")

        self.assertIn("@keyframes status-arrive", css)
        self.assertIn("transition: border-color .16s ease", css)
        self.assertIn(".brand:hover .brand-mark", css)
        reduced_motion = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]
        self.assertIn("animation: none !important", reduced_motion)
        self.assertIn("transition: none !important", reduced_motion)
        self.assertIn("transform: none !important", reduced_motion)

    def test_interface_uses_orange_as_the_brand_color_with_bluegrey_support(self):
        css_path = Path(__file__).parent / "static" / "review" / "app.css"
        css = css_path.read_text(encoding="utf-8").lower()
        light_theme = css.split(":root[data-theme=\"dark\"]", 1)[0]

        self.assertIn("--fill-accent: #f57c00", light_theme)
        self.assertIn("--accent: #a35300", light_theme)
        self.assertIn("--accent-soft: #fff1e5", light_theme)
        self.assertIn("--top-bg: #37474f", light_theme)
        self.assertIn("--fill-accent: #ff9800", css.split(':root[data-theme="dark"]', 1)[1])
        self.assertIn(".chip.on { background: var(--fill-accent); color: var(--on-accent)", css)
        self.assertIn("width: 180px", css)
        self.assertIn(".page-head h1::before", css)

    def test_interface_interactions_remain_reduced_motion_aware(self):
        css_path = Path(__file__).parent / "static" / "review" / "app.css"
        css = css_path.read_text(encoding="utf-8")
        reduced_motion = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]

        self.assertIn(".auth-brand:hover .auth-scene", css)
        self.assertIn(".chip:hover", css)
        self.assertIn(".btn:not(.secondary):not(.ghost):hover", css)
        self.assertIn(".page-head:hover h1::before", css)
        self.assertIn("transform: none !important", reduced_motion)


class D7IdentityAndMotionTests(SimpleTestCase):
    def setUp(self):
        self.static = Path(__file__).parent / "static" / "review"
        self.css = (self.static / "app.css").read_text(encoding="utf-8")

    def test_entry_integrates_brand_theme_control_and_responsive_split(self):
        templates = Path(__file__).parent / "templates" / "review"
        layout = (templates / "_auth_layout.html").read_text(encoding="utf-8")

        self.assertNotIn('class="auth-brand-link"', layout)  # versão preferida: sem nome no painel laranja
        self.assertIn('class="btn ghost theme-toggle auth-theme-toggle" data-theme-toggle', layout)
        self.assertIn("body:has(.auth-split) .topbar { display: none; }", self.css)
        self.assertIn(".auth-split {\n  grid-template-columns:", self.css)
        # Formulário alto (convite) não pode esticar o painel da laranja.
        self.assertIn(".auth-brand { position: sticky; top: 0; align-self: start; height: 100vh; height: 100svh;", self.css)
        self.assertIn('class="auth-wide"', (templates / "accept_invite.html").read_text(encoding="utf-8"))
        self.assertIn("@media (max-width: 980px)", self.css)
        self.assertIn("@media (max-width: 520px)", self.css)

    def test_mobile_navigation_has_four_slots_and_accessible_account_menu(self):
        templates = Path(__file__).parent / "templates" / "review"
        layout = (templates / "base.html").read_text(encoding="utf-8")
        script = (self.static / "app.js").read_text(encoding="utf-8")
        mobile = self.css.split("/* D2 — navegação inferior e conta no celular. */", 1)[1]

        self.assertIn('data-mobile-page-title data-fallback="{{ app_name }}"', layout)
        self.assertIn('class="account-menu"', layout)
        self.assertIn('class="nav-link nav-secondary', layout)
        self.assertIn('aria-current="page"', layout)
        self.assertIn("grid-template-columns: repeat(4, minmax(0, 1fr))", mobile)
        self.assertIn("position: fixed", mobile)
        self.assertIn(".topbar .nav .nav-secondary { display: none; }", self.css)
        self.assertIn("padding-bottom: calc(82px + env(safe-area-inset-bottom, 0px))", mobile)
        self.assertIn("mobilePageTitle.textContent", script)
        self.assertNotIn("mobilePageTitle.innerHTML", script)

    def test_moderator_phone_layout_has_sheets_and_stacked_steps(self):
        templates = Path(__file__).parent / "templates" / "review"
        page = (templates / "moderator_scenario_detail.html").read_text(encoding="utf-8")
        layout = (templates / "base.html").read_text(encoding="utf-8")
        history = (templates / "moderator_history.html").read_text(encoding="utf-8")
        script = (self.static / "app.js").read_text(encoding="utf-8")
        theme = (self.static / "theme.js").read_text(encoding="utf-8")

        for marker in ('class="mr-viewbar"', 'data-sheet-open="nav"', 'data-sheet-open="tools"', "data-sheet-close"):
            self.assertIn(marker, page)
        self.assertIn('root.classList.add("js")', theme)  # sem script, os painéis continuam visíveis
        self.assertIn('html.js .mod-review[data-sheet="tools"] .mr-tools', self.css)
        self.assertIn("openSheetForHash", script)
        self.assertIn("part.inert = !!name", script)
        self.assertIn("stack-mobile", history)
        account = layout.split('class="account-menu-panel"', 1)[1].split("</details>", 1)[0]
        for name in ("moderator_team", "moderator_history", "inbox"):  # fora do rodapé, dentro de Conta
            self.assertIn(f"{{% url '{name}' %}}", account)

    def test_light_theme_uses_the_d7_darker_gray_tokens(self):
        light = self.css.split(':root[data-theme="dark"]', 1)[0]
        self.assertIn("--muted: #3f535b", light)
        self.assertIn("--line: #cdd6da", light)
        self.assertIn("--surface-2: #e3e8eb", light)
        self.assertIn("--top-bg: #37474f", light)

    def test_fruit_assets_use_flat_d7_palette(self):
        palette = {
            # mark.svg voltou ao ícone original a pedido da usuária (29/11).
            "juice-scene.svg": ("#f57c00", "#e65100", "#ffb74d", "#ffe0b2", "#fff3e0", "#43a047", "#2e7d32", "#6d4c41", "#e53935"),
            "juice-glass.svg": ("#f57c00", "#e65100", "#ffe0b2", "#6d4c41", "#e53935"),
            "juice-fruits.svg": ("#f57c00", "#e65100", "#ffb74d", "#ffe0b2", "#fff3e0", "#43a047", "#2e7d32", "#6d4c41", "#e53935"),
            "juice-message.svg": ("#f57c00", "#e65100", "#ffb74d", "#fff3e0", "#43a047", "#2e7d32", "#6d4c41", "#e53935"),
            "citrus-segment.svg": ("#ffb74d", "#e65100", "#fff3e0"),
        }
        for filename, expected_colors in palette.items():
            svg = (self.static / filename).read_text(encoding="utf-8").lower()
            with self.subTest(asset=filename):
                for color in expected_colors:
                    self.assertIn(color, svg)
                self.assertNotIn("gradient", svg)

    def test_progress_bars_are_plain_without_decorative_knobs(self):
        # Simplificação da interface: a barra de progresso é só a barra, sem marcador decorativo.
        self.assertNotIn('data-progress="100"]::after', self.css)
        self.assertNotIn('url("juice-glass.svg")', self.css)
        # O cabeçalho mostra só o texto "X de Y avaliados"; as barras ficam nos painéis.
        header = (Path(__file__).parent / "templates" / "review" / "_progress.html").read_text(encoding="utf-8")
        self.assertIn("progress-text", header)
        self.assertNotIn("progress-pill", header)
        for template in ("moderator_home.html", "scenario_list.html", "moderator_dashboards.html"):
            source = (Path(__file__).parent / "templates" / "review" / template).read_text(encoding="utf-8")
            self.assertIn("data-progress=", source, template)

    def test_section_headers_have_no_decorative_illustrations(self):
        # Pedido da usuária (29/11): a fruta fica só no logo, na entrada e nos estados vazios.
        templates = Path(__file__).parent / "templates" / "review"
        for template in ("moderator_home.html", "scenario_list.html", "moderator_scenario_list.html",
                         "moderator_dashboards.html", "inbox.html"):
            with self.subTest(template=template):
                self.assertNotIn("page-illustration", (templates / template).read_text(encoding="utf-8"))

    def test_d7_animations_are_bounded_and_disabled_for_reduced_motion(self):
        for keyframe, duration in (("page-enter", ".2s"), ("progress-fill", ".5s"), ("citrus-turn", ".6s"), ("bubble-rise", ".6s")):
            with self.subTest(animation=keyframe):
                self.assertIn(f"@keyframes {keyframe}", self.css)
                self.assertIn(f"{keyframe} {duration}", self.css)
        self.assertIn("@keyframes citrus-float", self.css)
        self.assertIn("animation: citrus-float 4s", self.css)
        reduced_motion = self.css.rsplit("@media (prefers-reduced-motion: reduce)", 1)[1]
        self.assertIn("animation: none !important", reduced_motion)
        self.assertIn("transition: none !important", reduced_motion)
        self.assertIn("transform: none !important", reduced_motion)
        self.assertNotIn('url("citrus-segment.svg")', self.css)  # o marcador da navegação saiu
        self.assertIn(".nav a.on { box-shadow: none;", self.css)

def make_user(username, role):
    return User.objects.create_user(username=username, password="senha-de-teste-123", role=role)


class CatalogTests(TestCase):
    def test_loads_the_140_scenarios_in_domain_and_numeric_order(self):
        scenarios = catalog.all_scenarios()
        self.assertEqual(len(scenarios), 140)
        keys = [(s.domain, s.number) for s in scenarios]
        self.assertEqual(keys, sorted(keys))
        self.assertTrue(all(s.status == "PASSED" for s in scenarios))

    def test_scenario_has_humanized_text_steps_and_screenshots(self):
        scenario = catalog.get_scenario(SCENARIO)
        self.assertTrue(scenario.flow)
        self.assertTrue(scenario.steps)
        self.assertTrue(all(catalog.screenshot_path(step.screenshot) for step in scenario.steps))

    def test_screenshot_names_outside_the_pattern_are_refused(self):
        for name in ("../../.env", "CEN-CAR-12.json", "..\\db.sqlite3", "CEN-CAR-12_step_01.png/../x"):
            self.assertIsNone(catalog.screenshot_path(name))


class EvaluatorFlowTests(TestCase):
    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        self.url = reverse("scenario_detail", args=[SCENARIO])

    def save(self, user, verdict, comment="", **steps):
        self.client.force_login(user)
        data = {"verdict": verdict, "comment": comment, **{f"step_{k}": v for k, v in steps.items()}}
        return self.client.post(self.url, data)

    def test_login_is_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_saving_creates_evaluation_revision_and_audit_event(self):
        response = self.save(self.a, "ressalvas", "texto do passo 2 impreciso", **{"2": "falta citar a mensagem"})
        self.assertEqual(response.status_code, 302)
        evaluation = Evaluation.objects.get(scenario_id=SCENARIO, evaluator=self.a)
        self.assertEqual(evaluation.step_comments, {"2": "falta citar a mensagem"})
        self.assertEqual(evaluation.revisions.count(), 1)
        event = AuditEvent.objects.get(action=AuditEvent.Action.SAVE_EVALUATION)
        self.assertEqual((event.actor, event.scenario_id), (self.a, SCENARIO))
        self.assertEqual(event.detail["verdict_after"], "ressalvas")

    def test_changing_an_evaluation_keeps_history(self):
        self.save(self.a, "conforme")
        self.save(self.a, "nao_conforme", "revisei")
        evaluation = Evaluation.objects.get(scenario_id=SCENARIO, evaluator=self.a)
        self.assertEqual([r.verdict for r in evaluation.revisions.all()], ["conforme", "nao_conforme"])
        last = AuditEvent.objects.filter(action=AuditEvent.Action.SAVE_EVALUATION).first()
        self.assertEqual((last.detail["verdict_before"], last.detail["revision"]), ("conforme", 2))

    def test_evaluator_never_sees_the_other_evaluators_work(self):
        self.save(self.a, "nao_conforme", "COMENTARIO-SECRETO-DE-A", **{"1": "PASSO-SECRETO-DE-A"})
        self.client.force_login(self.b)
        detail = self.client.get(self.url).content.decode()
        listing = self.client.get(reverse("scenario_list")).content.decode()
        for page in (detail, listing):
            self.assertNotIn("COMENTARIO-SECRETO-DE-A", page)
            self.assertNotIn("PASSO-SECRETO-DE-A", page)
        self.assertIn("0 de 140 cenários avaliados", listing)

    def test_evaluator_html_does_not_include_the_other_side(self):
        self.save(self.a, "conforme", "PRIVADO-DO-A", **{"1": "NOTA-PRIVADA-DO-A"})
        self.save(self.b, "nao_conforme", "PRIVADO-DO-B", **{"1": "NOTA-PRIVADA-DO-B"})
        self.client.force_login(self.a)
        html = self.client.get(self.url).content.decode()
        self.assertIn("PRIVADO-DO-A", html)
        self.assertIn("NOTA-PRIVADA-DO-A", html)
        self.assertNotIn("PRIVADO-DO-B", html)
        self.assertNotIn("NOTA-PRIVADA-DO-B", html)

    def test_save_and_next_goes_to_the_following_scenario(self):
        self.client.force_login(self.a)
        response = self.client.post(self.url, {"verdict": "conforme", "save_next": "1"})
        self.assertEqual(response["Location"], reverse("scenario_detail", args=["CEN-CAR-13"]))
        self.assertTrue(Evaluation.objects.filter(scenario_id=SCENARIO, evaluator=self.a).exists())

    def test_plain_save_stays_on_the_scenario(self):
        self.client.force_login(self.a)
        response = self.client.post(self.url, {"verdict": "conforme"})
        self.assertEqual(response["Location"], self.url)

    def test_last_scenario_has_no_next(self):
        last = catalog.all_scenarios()[-1].id
        self.client.force_login(self.a)
        url = reverse("scenario_detail", args=[last])
        page = self.client.get(url).content.decode()
        self.assertNotIn('name="save_next"', page)
        self.assertEqual(self.client.post(url, {"verdict": "conforme", "save_next": "1"})["Location"], url)

    def test_bottom_navigation_points_to_next_pending(self):
        Evaluation.objects.create(scenario_id="CEN-CAR-13", evaluator=self.a, verdict="conforme")
        self.client.force_login(self.a)
        page = self.client.get(self.url).content.decode()
        self.assertIn("próximo pendente: CEN-CAR-14", page)
        self.assertIn("você avaliou 1", page)

    def test_one_evaluation_per_evaluator_per_scenario(self):
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="ressalvas")

    def test_verdict_is_required(self):
        response = self.save(self.a, "")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Evaluation.objects.exists())

    def test_unknown_scenario_is_404(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("scenario_detail", args=["CEN-XXX-99"])).status_code, 404)


class RoleTests(TestCase):
    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.mod = make_user("moderador", User.Role.MODERATOR)

    def test_evaluator_cannot_open_moderation_and_attempt_is_logged(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("moderator_home")).status_code, 403)
        self.assertTrue(AuditEvent.objects.filter(actor=self.a, action=AuditEvent.Action.DENIED).exists())

    def test_moderator_does_not_evaluate(self):
        self.client.force_login(self.mod)
        response = self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "conforme"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Evaluation.objects.exists())

    def test_moderator_history_shows_only_evaluators_scenario_work(self):
        admin = User.objects.create_superuser("admin", password="senha-de-teste-123")
        AuditEvent.objects.create(actor=self.a, action=AuditEvent.Action.SAVE_EVALUATION, scenario_id=SCENARIO,
                                  detail={"verdict_after": "conforme", "revision": 1})
        AuditEvent.objects.create(actor=self.a, action=AuditEvent.Action.VIEW_SCENARIO, scenario_id="CEN-ADM-01")
        for actor, action in ((self.a, "login"), (self.a, "password_changed"), (self.mod, "view_scenario"),
                              (admin, "invite_created"), (None, "login_failed")):
            AuditEvent.objects.create(actor=actor, action=action, scenario_id="CEN-PER-01" if action == "view_scenario" else "")
        self.client.force_login(self.mod)
        url = reverse("moderator_history")
        page = self.client.get(url).content.decode()
        self.assertIn("2 registros", page)
        for hidden in ("Entrou", "Trocou a senha", "Gerou convite", "Senha incorreta", "CEN-PER-01"):
            self.assertNotIn(hidden, page.split("<tbody>")[1], hidden)
        only_saves = self.client.get(url, {"acao": "save_evaluation"}).content.decode()
        self.assertIn("1 registro", only_saves)
        self.assertIn("1 registro", self.client.get(url, {"cenario": "cen-adm-01"}).content.decode())
        bogus = self.client.get(url, {"acao": "login", "cenario": "../x", "pessoa": str(admin.pk)})
        self.assertIn("2 registros", bogus.content.decode())  # filtros fora do escopo são ignorados
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_moderator_sees_progress_of_evaluators(self):
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme")
        self.client.force_login(self.mod)
        page = self.client.get(reverse("moderator_home")).content.decode()
        self.assertIn("1<small> de 140</small>", page)

    def test_admin_account_without_role_goes_to_admin(self):
        admin = User.objects.create_superuser("admin", password="senha-de-teste-123")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("home"))["Location"], reverse("admin:index"))
        self.assertEqual(self.client.get(reverse("scenario_list")).status_code, 403)

    def test_visitor_lands_on_entry_page_without_private_data(self):
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme", comment="SEGREDO")
        landing = self.client.get(reverse("home"))
        self.assertEqual(landing.status_code, 200)
        self.assertIn(reverse("login"), landing.content.decode())
        self.assertNotIn("SEGREDO", landing.content.decode())
        html = self.client.get(reverse("login")).content.decode()
        self.assertIn("Avaliação independente dos cenários de teste", html)
        self.assertIn("Revisão de Cenários", html)  # nome do app não é sobrescrito pelo site_name do Django
        self.assertIn("140 cenários", html)
        for private in ("SEGREDO", "avaliador_a", "CEN-CAR-12"):
            self.assertNotIn(private, html)

    def test_admin_signs_in_through_the_app_login(self):
        User.objects.create_superuser("admin", password="senha-de-teste-123")
        response = self.client.post(reverse("login"), {"username": "admin", "password": "senha-de-teste-123"}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(self.client.get(reverse("admin:index")), reverse("admin:review_invite_changelist"))

    def test_home_redirects_by_role(self):
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("home"))["Location"], reverse("moderator_home"))
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("home"))["Location"], reverse("scenario_list"))


class AuditImmutabilityTests(TestCase):
    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.event = AuditEvent.objects.create(actor=self.a, action=AuditEvent.Action.LOGIN)

    def test_model_refuses_update_and_delete(self):
        self.event.action = AuditEvent.Action.LOGOUT
        with self.assertRaises(PermissionDenied):
            self.event.save()
        with self.assertRaises(PermissionDenied):
            self.event.delete()

    def test_database_refuses_bulk_update_and_delete(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditEvent.objects.update(action="logout")
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditEvent.objects.all().delete()
        evaluation = Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme")
        EvaluationRevision.objects.create(evaluation=evaluation, number=1, verdict="conforme")
        with self.assertRaises(DatabaseError), transaction.atomic():
            EvaluationRevision.objects.update(verdict="nao_conforme")

    def test_login_is_logged(self):
        self.client.post(reverse("login"), {"username": "avaliador_a", "password": "senha-de-teste-123"})
        self.assertEqual(AuditEvent.objects.filter(actor=self.a, action=AuditEvent.Action.LOGIN).count(), 2)


class InviteTests(TestCase):
    """O admin só gera o convite; a pessoa escolhe usuário e senha."""

    PASSWORD = "Laranja-Kiwi-2026!"

    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="senha-de-teste-123")

    def issue(self, role=User.Role.EVALUATOR_A):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("admin:review_invite_add"), {"role": role}, follow=True)
        self.client.logout()
        texts = [str(m) for m in response.context["messages"]]
        return next(t.rsplit(": ", 1)[1] for t in texts if "Convite de" in t)

    def signup(self, link, username="ana", password=PASSWORD):
        return self.client.post(link, {
            "username": username, "first_name": "Ana",
            "password1": password, "password2": password,
        }, follow=True)

    def test_admin_issues_invite_without_knowing_username_or_password(self):
        link = self.issue()
        invite = Invite.objects.get()
        self.assertEqual((invite.role, invite.status), (User.Role.EVALUATOR_A, "pendente"))
        self.assertNotIn(link.rstrip("/").rsplit("/", 1)[1], invite.token_hash)  # só o hash fica no banco
        self.assertEqual(User.objects.count(), 1)  # nenhuma conta criada ainda
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.INVITE_CREATED, actor=self.admin).exists())

    def test_participant_chooses_username_and_password(self):
        self.signup(self.issue(), username="ana.avaliadora")
        user = User.objects.get(username="ana.avaliadora")
        self.assertEqual(user.role, User.Role.EVALUATOR_A)
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertEqual(Invite.objects.get().used_by, user)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.INVITE_ACCEPTED, actor=user).exists())
        self.assertTrue(self.client.login(username="ana.avaliadora", password=self.PASSWORD))

    def test_invite_works_only_once(self):
        link = self.issue()
        self.signup(link)
        second = self.signup(link, username="intruso")
        self.assertEqual(second.status_code, 410)
        self.assertFalse(User.objects.filter(username="intruso").exists())

    def test_expired_invite_is_refused(self):
        link = self.issue()
        Invite.objects.update(expires_at=timezone.now())
        self.assertEqual(self.signup(link).status_code, 410)

    def test_unknown_token_is_refused(self):
        self.assertEqual(self.client.get(reverse("accept_invite", args=["nao-existe"])).status_code, 410)

    def test_weak_password_is_refused(self):
        self.signup(self.issue(), password="123")
        self.assertFalse(User.objects.filter(username="ana").exists())
        self.assertEqual(Invite.objects.get().status, "pendente")

    def test_one_account_per_role(self):
        first, second = self.issue(), self.issue()
        self.signup(first)
        self.assertEqual(self.signup(second, username="outra").status_code, 410)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("admin:review_invite_add"), {"role": User.Role.EVALUATOR_A})
        self.assertContains(response, "Já existe uma conta ativa com este papel")

    def test_admin_cannot_create_accounts_directly(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("admin:review_user_add")).status_code, 403)

    def test_reset_link_lets_user_choose_new_password(self):
        self.signup(self.issue())
        user = User.objects.get(username="ana")
        self.client.force_login(self.admin)
        response = self.client.post(reverse("admin:review_user_changelist"), {
            "action": "generate_reset_link", "_selected_action": [user.pk]}, follow=True)
        self.client.logout()
        link = next(str(m).rsplit(": ", 1)[1] for m in response.context["messages"] if "redefinir" in str(m))
        page = self.client.get(link, follow=True)
        reset_path = page.redirect_chain[-1][0]
        first_password = "Abacaxi-Manga-2026!"
        second_password = "Pitanga-Uva-2026!"
        self.client.post(reset_path, {"new_password1": first_password, "new_password2": first_password})
        user.refresh_from_db()
        self.assertTrue(user.check_password(first_password))
        self.assertEqual(AuditEvent.objects.filter(actor=user, action=AuditEvent.Action.PASSWORD_SET).count(), 1)

        self.client.post(reset_path, {"new_password1": second_password, "new_password2": second_password})
        user.refresh_from_db()
        self.assertFalse(user.check_password(second_password))
        self.assertEqual(AuditEvent.objects.filter(actor=user, action=AuditEvent.Action.PASSWORD_SET).count(), 1)

    def test_login_failure_is_indistinguishable_for_unknown_user_and_wrong_password(self):
        make_user("conta_existente", User.Role.EVALUATOR_A)
        known = self.client.post(reverse("login"), {
            "username": "conta_existente", "password": "senha-errada",
        })
        unknown = self.client.post(reverse("login"), {
            "username": "conta_inexistente", "password": "senha-errada",
        })

        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(
            list(known.context["form"].non_field_errors()),
            list(unknown.context["form"].non_field_errors()),
        )

    def test_logged_user_can_change_password(self):
        self.signup(self.issue())
        self.client.login(username="ana", password=self.PASSWORD)
        self.client.post(reverse("change_password"), {
            "old_password": self.PASSWORD,
            "new_password1": "Abacaxi-Manga-2026!",
            "new_password2": "Abacaxi-Manga-2026!",
        })
        user = User.objects.get(username="ana")
        self.assertTrue(user.check_password("Abacaxi-Manga-2026!"))
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.PASSWORD_CHANGED, actor=user).exists())


class ModeratorViewTests(TestCase):
    """O moderador vê cenários, evidências e as duas avaliações; não avalia nem administra."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        self.mod = make_user("moderador", User.Role.MODERATOR)
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme",
                                  comment="COMENTARIO-DE-A", step_comments={"2": "PASSO-DE-A"})
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.b, verdict="nao_conforme",
                                  comment="COMENTARIO-DE-B")
        self.detail = reverse("moderator_scenario_detail", args=[SCENARIO])

    def test_moderator_sees_scenario_endpoints_and_both_evaluations(self):
        self.client.force_login(self.mod)
        page = self.client.get(self.detail).content.decode()
        for expected in ("COMENTARIO-DE-A", "COMENTARIO-DE-B", "PASSO-DE-A",
                         "Vereditos diferentes", "/api/BasketItems/", "CEN-CAR-12.har",
                         "CEN-CAR-12_step_01.png"):
            self.assertIn(expected, page)
        self.assertNotIn('name="verdict"', page)  # não há formulário de avaliação
        self.assertTrue(AuditEvent.objects.filter(actor=self.mod, action=AuditEvent.Action.VIEW_SCENARIO,
                                                  scenario_id=SCENARIO).exists())

    def test_moderator_list_shows_verdicts_of_a_and_b(self):
        self.client.force_login(self.mod)
        page = self.client.get(reverse("moderator_scenario_list")).content.decode()
        self.assertIn("Conforme", page)
        self.assertIn("Não conforme", page)
        self.assertEqual(page.count("data-row="), 140)

    def test_moderator_downloads_har(self):
        self.client.force_login(self.mod)
        response = self.client.get(reverse("har_download", args=[SCENARIO]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        for bad in ("..db", "CEN-CAR-12.json", "db.sqlite3", "CEN-XXX-99"):
            self.assertEqual(self.client.get(reverse("har_download", args=[bad])).status_code, 404, bad)

    def test_evaluators_cannot_open_moderator_pages(self):
        self.client.force_login(self.a)
        for url in (self.detail, reverse("moderator_scenario_list"), reverse("har_download", args=[SCENARIO])):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_moderator_has_no_admin_access_even_if_staff(self):
        self.mod.is_staff = True
        self.mod.save()
        self.client.force_login(self.mod)
        for url in (reverse("admin:index"), reverse("admin:review_invite_add"), reverse("admin:review_user_changelist")):
            # F-11: nem o login do admin aparece; o painel responde como inexistente
            self.assertEqual(self.client.get(url).status_code, 404, url)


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
        from .models import FailedLogin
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


def settings_base_dir():
    from django.conf import settings
    return settings.BASE_DIR


class ChatTests(TestCase):
    """Moderador conversa com cada avaliador; avaliadores nunca entre si."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        self.mod = make_user("moderador", User.Role.MODERATOR)

    def post(self, user, url, body):
        self.client.force_login(user)
        return self.client.post(url, {"body": body})

    def test_moderator_message_reaches_only_that_evaluator(self):
        self.post(self.mod, reverse("moderator_send", args=[SCENARIO, "a"]), "MSG-PARA-A")
        self.client.force_login(self.a)
        self.assertIn("MSG-PARA-A", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())
        self.assertIn("MSG-PARA-A", self.client.get(reverse("inbox")).content.decode())
        self.client.force_login(self.b)
        for url in (reverse("scenario_detail", args=[SCENARIO]), reverse("inbox")):
            self.assertNotIn("MSG-PARA-A", self.client.get(url).content.decode())

    def test_evaluator_reply_goes_to_own_conversation(self):
        from .models import Conversation
        self.post(self.a, reverse("evaluator_send", args=[SCENARIO]), "RESPOSTA-DE-A")
        conversation = Conversation.objects.get()
        self.assertEqual(conversation.evaluator, self.a)
        self.client.force_login(self.mod)
        page = self.client.get(reverse("moderator_scenario_detail", args=[SCENARIO])).content.decode()
        self.assertIn("RESPOSTA-DE-A", page)
        self.client.force_login(self.b)
        self.assertNotIn("RESPOSTA-DE-A", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())

    def test_evaluators_cannot_message_each_other_or_use_moderator_routes(self):
        for letter in ("a", "b"):
            response = self.post(self.a, reverse("moderator_send", args=[SCENARIO, letter]), "TENTATIVA")
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.post(self.a, reverse("moderator_note", args=[SCENARIO]), "x").status_code, 403)
        from .models import Message
        self.assertFalse(Message.objects.exists())

    def test_unread_badge_and_mark_read(self):
        self.post(self.mod, reverse("moderator_send", args=[SCENARIO, "a"]), "oi")
        self.client.force_login(self.a)
        self.assertIn('aria-label="1 não lidas"', self.client.get(reverse("scenario_list")).content.decode())
        self.client.get(reverse("scenario_detail", args=[SCENARIO]))  # lê a conversa
        self.assertNotIn("não lidas", self.client.get(reverse("scenario_list")).content.decode())

    def test_moderator_notes_are_private_and_append_only(self):
        from django.core.exceptions import PermissionDenied
        from .models import ModeratorNote, Message, Conversation
        self.post(self.mod, reverse("moderator_note", args=[SCENARIO]), "NOTA-PRIVADA")
        note = ModeratorNote.objects.get()
        self.client.force_login(self.a)
        self.assertNotIn("NOTA-PRIVADA", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())
        with self.assertRaises(PermissionDenied):
            note.delete()
        self.post(self.mod, reverse("moderator_send", args=[SCENARIO, "b"]), "x")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Message.objects.update(body="alterada")
        with self.assertRaises(DatabaseError), transaction.atomic():
            ModeratorNote.objects.all().delete()
        self.assertEqual(Conversation.objects.get().evaluator, self.b)

    def test_empty_or_get_requests_do_not_create_messages(self):
        from .models import Message
        self.post(self.a, reverse("evaluator_send", args=[SCENARIO]), "   ")
        self.assertEqual(self.client.get(reverse("evaluator_send", args=[SCENARIO])).status_code, 405)
        self.assertFalse(Message.objects.exists())


class MetricsTests(TestCase):
    def test_agreement_matches_reference_example(self):
        from . import metrics
        # 20 sim/sim, 5 sim/não, 10 não/sim, 15 não/não → 70% de concordância
        pairs = [("s", "s")] * 20 + [("s", "n")] * 5 + [("n", "s")] * 10 + [("n", "n")] * 15
        self.assertAlmostEqual(metrics.agreement(pairs), 0.70)

    def test_confusion_matrix(self):
        from . import metrics
        m = metrics.confusion([("a", "a"), ("a", "b"), ("b", "b")], ["a", "b"])
        self.assertEqual(m, [[1, 1], [0, 1]])

    def test_dashboards_page_for_moderator_only(self):
        a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        mod = make_user("moderador", User.Role.MODERATOR)
        for user, verdict in ((a, "conforme"), (b, "ressalvas")):
            self.client.force_login(user)
            self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": verdict})
        self.client.force_login(mod)
        page = self.client.get(reverse("moderator_dashboards")).content.decode()
        self.assertNotIn("Kappa", page)
        scenarios_page = self.client.get(reverse("moderator_dashboards_section", args=["cenarios"])).content.decode()
        self.assertEqual(self.client.get(reverse("moderator_dashboards_section", args=["nada"])).status_code, 404)
        self.assertIn("0%", page)  # 1 par, vereditos diferentes
        self.assertEqual(scenarios_page.count('class="id" href="/moderacao/cenarios/'), 140)
        self.assertIn("Progresso ao longo do tempo", page)
        self.assertIn('class="line-chart"', page)
        import re
        self.assertFalse(re.search(r'(?:x|y|cx|cy|x1|x2|y1|y2)="-?\d+,\d', page))  # SVG sem vírgula decimal
        self.assertEqual(self.client.get(reverse("moderator_dashboards_section", args=["cenarios"]), {"dominio": "CAR"}).content.decode().count('class="id" href="/moderacao/cenarios/'), 15)
        self.client.force_login(a)
        self.assertEqual(self.client.get(reverse("moderator_dashboards")).status_code, 403)


class TimelineTests(TestCase):
    def test_agreement_uses_verdicts_valid_on_each_day(self):
        from datetime import timedelta
        from . import views
        a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        ea = Evaluation.objects.create(scenario_id=SCENARIO, evaluator=a, verdict="nao_conforme")
        eb = Evaluation.objects.create(scenario_id=SCENARIO, evaluator=b, verdict="conforme")
        two_days_ago = timezone.now() - timedelta(days=2)
        r1 = EvaluationRevision.objects.create(evaluation=ea, number=1, verdict="conforme")
        r2 = EvaluationRevision.objects.create(evaluation=eb, number=1, verdict="conforme")
        r3 = EvaluationRevision.objects.create(evaluation=ea, number=2, verdict="nao_conforme")
        # created_at é auto_now_add e a tabela é só inclusão: ajusta a data via SQL do teste
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("DROP TRIGGER review_evaluationrevision_no_update")
            EvaluationRevision.objects.filter(pk__in=[r1.pk, r2.pk]).update(created_at=two_days_ago)
        timeline = views._timeline([SCENARIO], ["conforme", "ressalvas", "nao_conforme"])
        agree = timeline["agreement"]["series"][0]
        values = [d["tip"].rsplit(": ", 1)[1] for d in agree.dots]
        self.assertEqual(values[0], "100%")   # há dois dias ambos diziam "conforme"
        self.assertEqual(values[-1], "0%")    # hoje A mudou para "não conforme"
        progress = timeline["progress"]["series"]
        self.assertEqual([s.end_value for s in progress], ["1", "1"])
        self.assertTrue(r3.pk)


class HtmlStructureTests(TestCase):
    """Formulários aninhados quebram o layout e trocam o destino dos botões."""

    def test_pages_have_no_nested_forms(self):
        from html.parser import HTMLParser

        class Depth(HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth = self.worst = 0

            def handle_starttag(self, tag, attrs):
                if tag == "form":
                    self.depth += 1
                    self.worst = max(self.worst, self.depth)

            def handle_endtag(self, tag):
                if tag == "form":
                    self.depth -= 1

        a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        mod = make_user("moderador", User.Role.MODERATOR)
        make_user("avaliador_b", User.Role.EVALUATOR_B)
        pages = [(a, reverse("scenario_detail", args=[SCENARIO])), (a, reverse("scenario_list")),
                 (mod, reverse("moderator_scenario_detail", args=[SCENARIO])), (mod, reverse("moderator_dashboards"))]
        for user, url in pages:
            self.client.force_login(user)
            parser = Depth()
            parser.feed(self.client.get(url).content.decode())
            self.assertEqual(parser.worst, 1, url)

    def test_evaluation_buttons_belong_to_the_evaluation_form(self):
        a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.client.force_login(a)
        html = self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode()
        form = html[html.index("<form method=\"post\" class=\"layout\""):]
        form = form[:form.index("</form>")]
        self.assertIn('name="verdict"', form)
        self.assertIn("Salvar avaliação", form)
        self.assertNotIn('name="body"', form)  # o chat fica fora


class ModerationControlTests(TestCase):
    """Pedidos de revisão, comentários lado a lado e integridade dos gatilhos."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        self.mod = make_user("moderador", User.Role.MODERATOR)

    def test_review_page_has_sidebar_split_panes_and_tools(self):
        self.client.force_login(self.mod)
        html = self.client.get(reverse("moderator_scenario_detail", args=[SCENARIO])).content.decode()
        for marker in ('class="mr-nav"', 'class="mr-tools"', 'id="pane-a"', 'id="pane-b"',
                       '?ver=a', '?dominio=', 'id="notas"', 'id="conversa-a"', 'id="revisao-b"'):
            self.assertIn(marker, html)
        self.assertNotIn("data-sync-scroll", html)  # cada avaliador rola de forma independente
        self.assertIn(reverse("moderator_note", args=[SCENARIO]), html)

    def test_view_choice_is_remembered_and_hides_the_other_side(self):
        self.client.force_login(self.mod)
        url = reverse("moderator_scenario_detail", args=[SCENARIO])
        html = self.client.get(url, {"ver": "a"}).content.decode()
        self.assertIn('id="pane-a"', html)
        self.assertNotIn('id="pane-b"', html)
        html = self.client.get(url).content.decode()  # vale para as próximas páginas
        self.assertNotIn('id="pane-b"', html)
        html = self.client.get(url, {"ver": "invalido"}).content.decode()
        self.assertNotIn('id="pane-b"', html)
        self.assertIn('id="pane-b"', self.client.get(url, {"ver": "ambos"}).content.decode())

    def test_sidebar_lists_scenarios_of_the_chosen_domain(self):
        self.client.force_login(self.mod)
        url = reverse("moderator_scenario_detail", args=[SCENARIO])
        html = self.client.get(url, {"dominio": "ADM"}).content.decode()
        self.assertIn(reverse("moderator_scenario_detail", args=["CEN-ADM-01"]), html)
        html = self.client.get(url, {"dominio": "XYZ"}).content.decode()  # inválido: domínio do cenário
        self.assertIn(reverse("moderator_scenario_detail", args=[SCENARIO]) + '" aria-current="page"', html)

    def test_moderator_comments_on_each_evaluators_step(self):
        from . import catalog
        from .models import ModeratorNote
        scenario = catalog.get_scenario(SCENARIO)
        step = scenario.steps[0].number
        self.client.force_login(self.mod)
        url = reverse("moderator_note", args=[SCENARIO])
        for target, body in (("a", "NOTA-PASSO-A"), ("b", "NOTA-PASSO-B"), ("captura", "NOTA-ANTIGA"), ("api:0", "NOTA-API")):
            self.client.post(url, {"step": step, "target": target, "body": body})
        saved = {n.body: n.target for n in ModeratorNote.objects.all()}
        self.assertEqual(saved, {"NOTA-PASSO-A": "a", "NOTA-PASSO-B": "b", "NOTA-ANTIGA": "", "NOTA-API": ""})
        html = self.client.get(reverse("moderator_scenario_detail", args=[SCENARIO]), {"ver": "a"}).content.decode()
        self.assertIn("NOTA-PASSO-A", html)
        self.assertNotIn("NOTA-PASSO-B", html)
        self.assertIn('name="target" value="a"', html)
        self.client.force_login(self.a)
        self.assertNotIn("NOTA-PASSO-A", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())

    def test_moderator_manages_evaluator_slots(self):
        from .models import Invite
        self.client.force_login(self.mod)
        page = self.client.get(reverse("moderator_team")).content.decode()
        self.assertIn("Avaliador A", page)
        # vaga ocupada: não gera convite
        self.client.post(reverse("moderator_team_invite"), {"role": User.Role.EVALUATOR_A})
        self.assertFalse(Invite.objects.exists())
        # não pode convidar moderador
        self.client.post(reverse("moderator_team_invite"), {"role": User.Role.MODERATOR})
        self.assertFalse(Invite.objects.exists())
        # suspender exige confirmação
        self.client.post(reverse("moderator_team_access", args=[self.a.pk]), {"action": "suspender"})
        self.a.refresh_from_db(); self.assertTrue(self.a.is_active)
        self.client.post(reverse("moderator_team_access", args=[self.a.pk]), {"action": "suspender", "confirm": "1"})
        self.a.refresh_from_db(); self.assertFalse(self.a.is_active)
        # vaga livre: convite gerado e link mostrado uma única vez
        self.client.post(reverse("moderator_team_invite"), {"role": User.Role.EVALUATOR_A})
        self.assertEqual(Invite.objects.filter(role=User.Role.EVALUATOR_A).count(), 1)
        first = self.client.get(reverse("moderator_team")).content.decode()
        self.assertIn('id="team-link-url"', first)
        self.assertNotIn('id="team-link-url"', self.client.get(reverse("moderator_team")).content.decode())
        # avaliador não acessa a tela
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("moderator_team")).status_code, 403)

    def test_append_only_triggers_exist_after_all_migrations(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            names = {row[0] for row in cursor.fetchall()}
        for table in ("review_auditevent", "review_evaluationrevision", "review_message", "review_moderatornote"):
            for op in ("update", "delete"):
                self.assertIn(f"{table}_no_{op}", names)

    def test_revision_request_flow(self):
        from .models import RevisionRequest
        self.client.force_login(self.a)
        self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "conforme"})
        self.client.force_login(self.mod)
        self.client.post(reverse("request_revision", args=[SCENARIO, "a"]), {"reason": "REVER-PASSO-3"})
        item = RevisionRequest.objects.get()
        self.assertEqual((item.evaluator, item.status), (self.a, "open"))
        # duplicado é recusado
        self.client.post(reverse("request_revision", args=[SCENARIO, "a"]), {"reason": "outro"})
        self.assertEqual(RevisionRequest.objects.count(), 1)
        # A vê o pedido; B não
        self.client.force_login(self.a)
        self.assertIn("REVER-PASSO-3", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())
        self.assertIn("Revisão solicitada", self.client.get(reverse("scenario_list")).content.decode())
        self.client.force_login(self.b)
        self.assertNotIn("REVER-PASSO-3", self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode())
        # salvar de novo atende o pedido
        self.client.force_login(self.a)
        self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "ressalvas"})
        item.refresh_from_db()
        self.assertEqual(item.status, "resolved")
        self.assertEqual(item.resolved_by_revision.number, 2)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.REVISION_RESOLVED).exists())

    def test_moderator_can_cancel_and_evaluator_cannot_request(self):
        from .models import RevisionRequest
        self.client.force_login(self.mod)
        self.client.post(reverse("request_revision", args=[SCENARIO, "b"]), {"reason": "x"})
        item = RevisionRequest.objects.get()
        self.client.post(reverse("cancel_request", args=[item.pk]))
        item.refresh_from_db()
        self.assertEqual(item.status, "cancelled")
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse("request_revision", args=[SCENARIO, "b"]), {"reason": "x"}).status_code, 403)

    def test_comments_side_by_side_with_moderator_step_notes(self):
        from .models import ModeratorNote
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.a, verdict="conforme",
                                  comment="GERAL-A", step_comments={"3": "PASSO3-A"})
        Evaluation.objects.create(scenario_id=SCENARIO, evaluator=self.b, verdict="ressalvas",
                                  step_comments={"3": "PASSO3-B"})
        self.client.force_login(self.mod)
        url = reverse("moderator_comments")
        self.client.post(reverse("moderator_note", args=[SCENARIO]), {"body": "NOTA-PASSO3", "step": "3", "next": url})
        self.assertEqual(ModeratorNote.objects.get().step, "3")
        page = self.client.get(url, {"dominio": "CAR"}).content.decode()
        for text in ("GERAL-A", "PASSO3-A", "PASSO3-B", "NOTA-PASSO3", "Passo 3"):
            self.assertIn(text, page)
        self.assertNotIn("Passo 1<", page)  # sem "todos": só passos com comentário
        self.assertIn("Passo 1<", self.client.get(url, {"dominio": "CAR", "todos": "1"}).content.decode())
        # redirecionamento externo é ignorado
        response = self.client.post(reverse("moderator_note", args=[SCENARIO]), {"body": "x", "next": "https://evil.example/"})
        self.assertTrue(response["Location"].startswith("/"))
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(url).status_code, 403)


class TraceabilityTests(TestCase):
    """Trilha Cenário → Ação → Comportamento → Evidência → Veredito e evidência por passo."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.mod = make_user("moderador", User.Role.MODERATOR)
        self.scenario = catalog.get_scenario(SCENARIO)
        self.first_ev = next(s.number for s in self.scenario.steps if s.screenshot or s.api_calls)

    def test_evaluator_page_has_trace_and_step_evidence(self):
        self.client.force_login(self.a)
        html = self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode()
        self.assertIn('class="trace"', html)
        self.assertIn(f'href="#ev-{self.first_ev}"', html)
        self.assertIn(f'id="ev-{self.first_ev}"', html)
        self.assertIn(f"EV-{SCENARIO[4:]}-{self.first_ev}", html)
        for anchor in ("cenario", "passos", "resultado", "avaliacao"):
            self.assertIn(f'id="{anchor}"', html)
        self.assertIn("Pendente", html)
        self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "conforme"})
        html = self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode()
        self.assertIn('<li class="done">', html)
        self.assertNotIn('<li class="open">', html)

    def test_moderator_trace_shows_both_verdicts(self):
        self.client.force_login(self.mod)
        html = self.client.get(reverse("moderator_scenario_detail", args=[SCENARIO])).content.decode()
        self.assertGreaterEqual(html.count('<span class="badge pending">Pendente</span>'), 2)
        self.assertIn(f'id="ev-{self.first_ev}"', html)

    def test_no_fixed_inline_styles_in_templates(self):
        import re
        from pathlib import Path
        folder = Path(__file__).parent / "templates" / "review"
        for path in folder.glob("*.html"):
            for style in re.findall(r'style="([^"]*)"', path.read_text(encoding="utf-8")):
                self.assertIn("{", style, f"{path.name}: style fixo '{style}'")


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
        from pathlib import Path
        folder = Path(__file__).parent / "templates" / "review"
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
        from .session_security import SESSION_STARTED_AT

        self.client.force_login(self.a)
        started_at = self.client.session[SESSION_STARTED_AT]

        with override_settings(REVIEW_SESSION_MAX_AGE=60, SESSION_COOKIE_AGE=8 * 3600):
            with patch("review.session_security.time.time", return_value=started_at + 59):
                active = self.client.get(reverse("scenario_list"))
            self.assertEqual(active.status_code, 200)
            self.assertEqual(self.client.session[SESSION_STARTED_AT], started_at)

            with patch("review.session_security.time.time", return_value=started_at + 60):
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
        from .models import ModeratorNote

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
        from .models import Message
        limits = {"message_sent": 3, "note_added": 60, "revision_requested": 30, "save_evaluation": 120}
        with override_settings(REVIEW_RATE_LIMITS=limits):
            self.client.force_login(self.a)
            for i in range(5):
                self.client.post(reverse("evaluator_send", args=[SCENARIO]), {"body": f"msg {i}"})
        self.assertEqual(Message.objects.count(), 3)

    def test_notes_and_revision_requests_are_limited(self):
        from django.test import override_settings
        from .models import ModeratorNote, RevisionRequest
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
        from .audit import client_ip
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
        from .management.commands import runhttps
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


class ErrorStatesUITests(TestCase):
    """Estados de erro dentro do app: avisos, formulários e páginas em desenvolvimento."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)

    def test_error_flash_is_not_shown_as_success(self):
        self.client.force_login(self.a)
        response = self.client.post(reverse("evaluator_send", args=[SCENARIO]), {"body": ""}, follow=True)
        html = response.content.decode()
        self.assertIn('class="toast-error" role="alert"', html)
        self.assertNotIn("✓</span><span>A mensagem está vazia", html)

    def test_success_flash_keeps_check_mark(self):
        self.client.force_login(self.a)
        response = self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"verdict": "conforme"}, follow=True)
        self.assertIn('class="toast-success" role="status"', response.content.decode())

    def test_evaluation_errors_name_the_field(self):
        self.client.force_login(self.a)
        response = self.client.post(reverse("scenario_detail", args=[SCENARIO]),
                                    {"verdict": "conforme", "comment": "x" * 10001})
        html = response.content.decode()
        self.assertIn("<strong>Comentário geral:</strong>", html)
        self.assertNotIn("Escolha um veredito antes de salvar", html)
        response = self.client.post(reverse("scenario_detail", args=[SCENARIO]), {"comment": "sem veredito"})
        self.assertIn("Escolha um veredito antes de salvar", response.content.decode())

    def test_own_error_pages_in_development_mode(self):
        from django.test import override_settings
        with override_settings(DEBUG=True, REVIEW_TECHNICAL_ERRORS=False):
            for url in ("/nao-existe/", reverse("admin:index")):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404, url)
                self.assertIn('class="error-page"', response.content.decode(), url)
                self.assertIn("Content-Security-Policy", response, url)

    def test_bare_error_responses_get_the_site_page_in_browsers(self):
        from django.template.loader import render_to_string
        response = self.client.get(reverse("csp_report"), HTTP_ACCEPT="text/html")
        self.assertEqual(response.status_code, 405)
        self.assertIn('class="error-page"', response.content.decode())
        self.assertIn("Ação não permitida", response.content.decode())
        self.assertEqual(response["Allow"], "POST")
        api = self.client.get(reverse("csp_report"), HTTP_ACCEPT="application/json")
        self.assertNotIn(b"error-page", api.content)
        for code in (429, 503):
            html = render_to_string(f"{code}.html")
            self.assertIn('class="error-page"', html)
            self.assertIn(str(code), html)

    def test_dead_end_pages_offer_a_way_back(self):
        html = self.client.get(reverse("accept_invite", args=["token-inexistente"])).content.decode()
        self.assertIn("Convite indisponível", html)
        self.assertIn(f'href="{reverse("login")}"', html)

    def test_manage_py_does_not_force_debug_where_production_key_exists(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parent.parent / "manage.py").read_text(encoding="utf-8")
        self.assertIn("if 'REVIEW_SECRET_KEY' not in os.environ:", source)


class EvaluatorRevisionNoticeTests(TestCase):
    """O avaliador vê no topo quantas revisões a moderação pediu; o outro avaliador não."""

    def test_notice_only_for_the_requested_evaluator(self):
        from .models import RevisionRequest
        a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        b = make_user("avaliador_b", User.Role.EVALUATOR_B)
        mod = make_user("moderador", User.Role.MODERATOR)
        RevisionRequest.objects.create(scenario_id=SCENARIO, evaluator=a, requested_by=mod, reason="rever")
        self.client.force_login(a)
        html = self.client.get(reverse("scenario_list")).content.decode()
        self.assertIn("?situacao=revisao", html)
        self.assertIn('aria-label="1 solicitada pela moderação"', html)
        self.client.force_login(b)
        self.assertNotIn("solicitada pela moderação", self.client.get(reverse("scenario_list")).content.decode())


class AtomicSaveRegressionTests(TestCase):
    """Auditoria completa: o salvamento da avaliação precisa ser atômico (corrida de revisões)."""

    def test_save_evaluation_runs_in_a_transaction(self):
        from . import views
        self.assertTrue(hasattr(views._save_evaluation, "__wrapped__"),
                        "_save_evaluation perdeu o @transaction.atomic: salvamentos simultâneos geram erro 500")
        self.assertFalse(hasattr(views._plural, "__wrapped__"))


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


class EvaluatorNameTests(TestCase):
    """A moderação vê o nome de quem ocupa cada vaga; avaliadores não veem o do outro."""

    def setUp(self):
        self.a = User.objects.create_user("ana_avalia", password="senha-de-teste-123", role=User.Role.EVALUATOR_A,
                                          first_name="Ana", last_name="Souza")
        self.b = User.objects.create_user("bruno_avalia", password="senha-de-teste-123", role=User.Role.EVALUATOR_B)
        self.mod = User.objects.create_user("moderacao", password="senha-de-teste-123", role=User.Role.MODERATOR)

    def test_moderator_pages_show_real_names(self):
        self.client.force_login(self.mod)
        for url in (reverse("moderator_home"), reverse("moderator_dashboards"),
                    reverse("moderator_scenario_detail", args=[SCENARIO]), reverse("moderator_team"),
                    reverse("moderator_comments")):
            with self.subTest(url=url):
                html = self.client.get(url, {"todos": "1"}).content.decode()
                self.assertIn("Ana Souza", html)
                self.assertIn("bruno_avalia", html)

    def test_free_slot_keeps_generic_name(self):
        self.b.is_active = False
        self.b.save()
        self.client.force_login(self.mod)
        html = self.client.get(reverse("moderator_dashboards")).content.decode()
        self.assertIn("Avaliador B", html)
        self.assertNotIn("bruno_avalia", html)

    def test_evaluator_never_sees_the_other_name(self):
        self.client.force_login(self.a)
        for url in (reverse("scenario_list"), reverse("scenario_detail", args=[SCENARIO]), reverse("inbox")):
            with self.subTest(url=url):
                self.assertNotIn("bruno_avalia", self.client.get(url).content.decode())


class FinalReportTests(TestCase):
    """Veredito final da moderação, relatório em página e em CSV."""

    def setUp(self):
        self.a = make_user("aval_a", User.Role.EVALUATOR_A)
        self.b = make_user("aval_b", User.Role.EVALUATOR_B)
        self.mod = make_user("moder", User.Role.MODERATOR)
        Evaluation.objects.create(scenario_id="CEN-ADM-01", evaluator=self.a, verdict="conforme", comment="ok A")
        Evaluation.objects.create(scenario_id="CEN-ADM-01", evaluator=self.b, verdict="conforme", comment="ok B")
        Evaluation.objects.create(scenario_id="CEN-ADM-02", evaluator=self.a, verdict="conforme", comment="=HYPERLINK(1)")
        Evaluation.objects.create(scenario_id="CEN-ADM-02", evaluator=self.b, verdict="nao_conforme", comment="falha")

    def decide(self, scenario, verdict, reason=""):
        return self.client.post(reverse("moderator_decide", args=[scenario]), {"final_verdict": verdict, "reason": reason})

    def test_latest_decision_wins_and_history_is_kept(self):
        from .models import FinalDecision
        self.client.force_login(self.mod)
        self.decide("CEN-ADM-02", "conforme", "primeira")
        self.decide("CEN-ADM-02", "ressalvas", "revista")
        self.assertEqual(FinalDecision.objects.count(), 2)
        self.assertEqual(FinalDecision.current()["CEN-ADM-02"].verdict, "ressalvas")
        with self.assertRaises(PermissionDenied):
            FinalDecision.objects.first().delete()
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.DECISION_MADE).exists())

    def test_invalid_verdict_is_refused(self):
        from .models import FinalDecision
        self.client.force_login(self.mod)
        self.decide("CEN-ADM-02", "aprovado")
        self.assertFalse(FinalDecision.objects.exists())

    def test_only_the_moderator_decides_and_sees_the_report(self):
        self.client.force_login(self.a)
        self.assertEqual(self.decide("CEN-ADM-02", "conforme").status_code, 403)
        for name in ("moderator_report", "moderator_report_csv"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("moderator_decide", args=["CEN-ADM-02"])).status_code, 405)

    def test_report_uses_consensus_and_decisions(self):
        self.client.force_login(self.mod)
        self.decide("CEN-ADM-02", "ressalvas", "JUSTIFICATIVA-X")
        html = self.client.get(reverse("moderator_report")).content.decode()
        self.assertIn("Relatório final", html)
        self.assertIn("Consenso de A e B", html)  # CEN-ADM-01: A e B concordam
        self.assertIn("JUSTIFICATIVA-X", html)
        self.assertIn("data-print", html)
        self.assertIn("2 de 140 cenários com veredito final", html)

    def test_csv_is_excel_friendly_and_formula_safe(self):
        self.client.force_login(self.mod)
        self.decide("CEN-ADM-02", "nao_conforme", "decidido")
        response = self.client.get(reverse("moderator_report_csv"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        body = response.content.decode("utf-8")
        self.assertTrue(body.startswith("﻿"))
        lines = body.lstrip("﻿").splitlines()
        self.assertEqual(len(lines), 141)  # cabeçalho + 140 cenários
        self.assertTrue(lines[0].startswith("cenario;dominio;nome"))
        row = next(line for line in lines if line.startswith("CEN-ADM-02;"))
        self.assertIn(";'=HYPERLINK(1);", row)
        self.assertIn("Não conforme;Moderação;decidido", row)

    def test_comparison_page_offers_the_final_verdict(self):
        self.client.force_login(self.mod)
        html = self.client.get(reverse("moderator_scenario_detail", args=["CEN-ADM-01"])).content.decode()
        self.assertIn('id="veredito-final"', html)
        self.assertIn('value="conforme" required checked', html)  # consenso já vem marcado


class BackupCommandTests(SimpleTestCase):
    """A cópia do banco precisa ser restaurável; uma cópia ruim nunca substitui as boas."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source, self.copies = self.root / "site.sqlite3", self.root / "copias"
        self.sql(
            "create table nota(id integer primary key, texto text);"
            "insert into nota(texto) values ('primeira');"
            "create trigger nota_sem_apagar before delete on nota begin select raise(abort, 'não pode'); end;"
        )
        patched = mock.patch.dict(settings.DATABASES["default"], {"NAME": self.source})
        patched.start()
        self.addCleanup(patched.stop)

    def sql(self, script):
        with closing(sqlite3.connect(self.source)) as connection:
            connection.executescript(script)

    def backup(self, **options):
        out = StringIO()
        call_command("backup_db", dir=str(self.copies), stdout=out, **options)
        return out.getvalue()

    def files(self):
        return sorted(p.name for p in self.copies.iterdir())

    def test_copy_restores_data_and_audit_protection(self):
        self.assertIn("Cópia conferida", self.backup())
        [name] = self.files()
        with closing(sqlite3.connect(self.copies / name)) as restored:
            self.assertEqual(restored.execute("select texto from nota").fetchall(), [("primeira",)])
            with self.assertRaises(sqlite3.IntegrityError):
                restored.execute("delete from nota")

    def test_copy_is_complete_while_the_site_is_writing(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("insert into nota(texto) values ('ainda não salva')")  # transação aberta
            self.backup()
        with closing(sqlite3.connect(self.copies / self.files()[0])) as restored:
            self.assertEqual(restored.execute("select count(*) from nota").fetchone(), (1,))

    def test_keeps_only_the_newest_and_ignores_other_files(self):
        self.copies.mkdir()
        (self.copies / "anotacoes.txt").write_text("minhas")
        for _ in range(4):
            self.backup(keep=2)
        self.assertEqual(len(self.files()), 3)  # duas cópias e o arquivo alheio
        self.assertIn("anotacoes.txt", self.files())

    def test_bad_copy_is_refused_and_previous_ones_stay(self):
        self.backup()
        before = self.files()
        self.sql("drop trigger nota_sem_apagar")
        with self.assertRaisesMessage(CommandError, "gatilhos que protegem a auditoria"):
            self.backup(keep=1)
        self.source.write_bytes(b"isto nao e um banco" * 100)
        with self.assertRaises(CommandError):
            self.backup(keep=1)
        self.assertEqual(self.files(), before)

    def test_refuses_public_folder_missing_database_and_keep_zero(self):
        with self.assertRaisesMessage(CommandError, "arquivos públicos"):
            call_command("backup_db", dir=str(Path(settings.STATIC_ROOT) / "copias"))
        with self.assertRaises(CommandError):
            self.backup(keep=0)
        self.source.unlink()
        with self.assertRaisesMessage(CommandError, "não encontrado"):
            self.backup()
        self.assertFalse(self.source.exists())  # não cria um banco vazio no lugar

    @skipIf(os.name == "nt", "permissões POSIX")
    def test_copy_is_readable_only_by_the_owner(self):
        self.backup()
        self.assertEqual((self.copies / self.files()[0]).stat().st_mode & 0o777, 0o600)


class TrafficTests(TestCase):
    """Chamadas de API do cenário: só para avaliadores, sem credenciais e sem avaliações."""

    def setUp(self):
        self.a = make_user("avaliador_a", User.Role.EVALUATOR_A)
        self.mod = make_user("moderador", User.Role.MODERATOR)
        self.url = reverse("scenario_traffic", args=[SCENARIO])

    def test_login_is_required(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_only_evaluators_get_traffic(self):
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_unknown_scenario_is_not_found(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("scenario_traffic", args=["CEN-XXX-99"])).status_code, 404)

    def test_payload_has_calls_without_credentials_or_verdicts(self):
        self.client.force_login(self.a)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["cenario"], SCENARIO)
        self.assertTrue(data["chamadas"])
        first = data["chamadas"][0]
        for key in ("n", "metodo", "url", "caminho", "status", "tempo_ms", "requisicao", "resposta"):
            self.assertIn(key, first)
        names = {h["nome"].lower() for c in data["chamadas"] for part in ("requisicao", "resposta")
                 for h in c[part]["cabecalhos"]}
        self.assertFalse(names & {"authorization", "cookie", "set-cookie", "x-auth-token"}, names)
        body = response.content.decode().lower()
        self.assertNotIn("veredito", body)
        self.assertNotIn("verdict", body)

    def test_detail_page_mounts_the_viewer(self):
        self.client.force_login(self.a)
        html = self.client.get(reverse("scenario_detail", args=[SCENARIO])).content.decode()
        self.assertIn(f'data-traffic-url="{self.url}"', html)
        self.assertIn("review/traffic.js", html)
        self.assertIn("review/traffic.css", html)

    def test_viewer_script_never_uses_innerhtml(self):
        from django.contrib.staticfiles import finders

        source = Path(finders.find("review/traffic.js")).read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)

    def test_large_bodies_are_cut_and_flagged(self):
        from review import catalog as cat

        big = '{"x": "' + "a" * (cat.CORPO_MAX + 10) + '"}'
        self.assertIsNone(cat._corpo(""))
        cut = cat._corpo("y" * (cat.CORPO_MAX + 5))
        self.assertTrue(cut["truncado"])
        self.assertEqual(cut["formato"], "texto")
        self.assertEqual(len(cut["texto"]), cat.CORPO_MAX)
        self.assertEqual(cat._corpo(big)["formato"], "texto")
