"""Testes: catalog."""
from pathlib import Path
from django.test import TestCase
from django.urls import reverse
from review.infrastructure import catalog
from review.models import User
from review.tests.helpers import REVIEW_DIR, SCENARIO, make_user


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
        folder = REVIEW_DIR / "templates" / "review"
        for path in folder.glob("*.html"):
            for style in re.findall(r'style="([^"]*)"', path.read_text(encoding="utf-8")):
                self.assertIn("{", style, f"{path.name}: style fixo '{style}'")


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
        from review.infrastructure import catalog as cat

        big = '{"x": "' + "a" * (cat.CORPO_MAX + 10) + '"}'
        self.assertIsNone(cat._corpo(""))
        cut = cat._corpo("y" * (cat.CORPO_MAX + 5))
        self.assertTrue(cut["truncado"])
        self.assertEqual(cut["formato"], "texto")
        self.assertEqual(len(cut["texto"]), cat.CORPO_MAX)
        self.assertEqual(cat._corpo(big)["formato"], "texto")
