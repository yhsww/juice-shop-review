"""Testes: moderation."""
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from review.models import AuditEvent, Evaluation, EvaluationRevision, User
from review.tests.helpers import SCENARIO, make_user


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
        from review.models import Conversation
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
        from review.models import Message
        self.assertFalse(Message.objects.exists())

    def test_unread_badge_and_mark_read(self):
        self.post(self.mod, reverse("moderator_send", args=[SCENARIO, "a"]), "oi")
        self.client.force_login(self.a)
        self.assertIn('aria-label="1 não lidas"', self.client.get(reverse("scenario_list")).content.decode())
        self.client.get(reverse("scenario_detail", args=[SCENARIO]))  # lê a conversa
        self.assertNotIn("não lidas", self.client.get(reverse("scenario_list")).content.decode())

    def test_moderator_notes_are_private_and_append_only(self):
        from django.core.exceptions import PermissionDenied
        from review.models import ModeratorNote, Message, Conversation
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
        from review.models import Message
        self.post(self.a, reverse("evaluator_send", args=[SCENARIO]), "   ")
        self.assertEqual(self.client.get(reverse("evaluator_send", args=[SCENARIO])).status_code, 405)
        self.assertFalse(Message.objects.exists())


class MetricsTests(TestCase):
    def test_agreement_matches_reference_example(self):
        from review.domain import metrics
        # 20 sim/sim, 5 sim/não, 10 não/sim, 15 não/não → 70% de concordância
        pairs = [("s", "s")] * 20 + [("s", "n")] * 5 + [("n", "s")] * 10 + [("n", "n")] * 15
        self.assertAlmostEqual(metrics.agreement(pairs), 0.70)
        self.assertAlmostEqual(metrics.cohen_kappa(pairs, ["s", "n"]), 0.40, places=2)
        self.assertEqual(metrics.kappa_label(0.40), "razoável")
        self.assertIsNone(metrics.cohen_kappa([], ["s"]))
        self.assertIsNone(metrics.cohen_kappa([("s", "s")], ["s", "n"]))  # pₑ = 1

    def test_confusion_matrix(self):
        from review.domain import metrics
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
        self.assertIn("Kappa de Cohen", page)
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
        from review.views import dashboards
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
        timeline = dashboards._timeline([SCENARIO], ["conforme", "ressalvas", "nao_conforme"])
        agree = timeline["agreement"]["series"][0]
        values = [d["tip"].rsplit(": ", 1)[1] for d in agree.dots]
        self.assertEqual(values[0], "100%")   # há dois dias ambos diziam "conforme"
        self.assertEqual(values[-1], "0%")    # hoje A mudou para "não conforme"
        progress = timeline["progress"]["series"]
        self.assertEqual([s.end_value for s in progress], ["1", "1"])
        self.assertTrue(r3.pk)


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
        from review.infrastructure import catalog
        from review.models import ModeratorNote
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
        from review.models import Invite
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
        from review.models import RevisionRequest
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
        from review.models import RevisionRequest
        self.client.force_login(self.mod)
        self.client.post(reverse("request_revision", args=[SCENARIO, "b"]), {"reason": "x"})
        item = RevisionRequest.objects.get()
        self.client.post(reverse("cancel_request", args=[item.pk]))
        item.refresh_from_db()
        self.assertEqual(item.status, "cancelled")
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse("request_revision", args=[SCENARIO, "b"]), {"reason": "x"}).status_code, 403)

    def test_comments_side_by_side_with_moderator_step_notes(self):
        from review.models import ModeratorNote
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
        from review.models import FinalDecision
        self.client.force_login(self.mod)
        self.decide("CEN-ADM-02", "conforme", "primeira")
        self.decide("CEN-ADM-02", "ressalvas", "revista")
        self.assertEqual(FinalDecision.objects.count(), 2)
        self.assertEqual(FinalDecision.current()["CEN-ADM-02"].verdict, "ressalvas")
        with self.assertRaises(PermissionDenied):
            FinalDecision.objects.first().delete()
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.DECISION_MADE).exists())

    def test_invalid_verdict_is_refused(self):
        from review.models import FinalDecision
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
        self.assertIn("Kappa de Cohen", html)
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
