"""Testes: evaluation."""
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from review.infrastructure import catalog
from review.models import AuditEvent, Evaluation, User
from review.tests.helpers import SCENARIO, make_user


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


class EvaluatorRevisionNoticeTests(TestCase):
    """O avaliador vê no topo quantas revisões a moderação pediu; o outro avaliador não."""

    def test_notice_only_for_the_requested_evaluator(self):
        from review.models import RevisionRequest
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
        from review.views import evaluator
        self.assertTrue(hasattr(evaluator._save_evaluation, "__wrapped__"),
                        "_save_evaluation perdeu o @transaction.atomic: salvamentos simultâneos geram erro 500")
        self.assertFalse(hasattr(evaluator._plural, "__wrapped__"))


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
