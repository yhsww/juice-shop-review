"""Testes: accounts."""
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from review.models import AuditEvent, Evaluation, EvaluationRevision, Invite, User
from review.tests.helpers import SCENARIO, make_user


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
