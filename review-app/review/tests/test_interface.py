"""Testes: interface."""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from review.models import User
from review.tests.helpers import REVIEW_DIR, SCENARIO, make_user


class InterfaceMotionTests(SimpleTestCase):
    def test_interface_motion_is_subtle_and_respects_reduced_motion(self):
        css_path = REVIEW_DIR / "static" / "review" / "app.css"
        css = css_path.read_text(encoding="utf-8")

        self.assertIn("@keyframes status-arrive", css)
        self.assertIn("transition: border-color .16s ease", css)
        self.assertIn(".brand:hover .brand-mark", css)
        reduced_motion = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]
        self.assertIn("animation: none !important", reduced_motion)
        self.assertIn("transition: none !important", reduced_motion)
        self.assertIn("transform: none !important", reduced_motion)

    def test_interface_uses_orange_as_the_brand_color_with_bluegrey_support(self):
        css_path = REVIEW_DIR / "static" / "review" / "app.css"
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
        css_path = REVIEW_DIR / "static" / "review" / "app.css"
        css = css_path.read_text(encoding="utf-8")
        reduced_motion = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]

        self.assertIn(".auth-brand:hover .auth-scene", css)
        self.assertIn(".chip:hover", css)
        self.assertIn(".btn:not(.secondary):not(.ghost):hover", css)
        self.assertIn(".page-head:hover h1::before", css)
        self.assertIn("transform: none !important", reduced_motion)


class D7IdentityAndMotionTests(SimpleTestCase):
    def setUp(self):
        self.static = REVIEW_DIR / "static" / "review"
        self.css = (self.static / "app.css").read_text(encoding="utf-8")

    def test_entry_integrates_brand_theme_control_and_responsive_split(self):
        templates = REVIEW_DIR / "templates" / "review"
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
        templates = REVIEW_DIR / "templates" / "review"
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
        templates = REVIEW_DIR / "templates" / "review"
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
        header = (REVIEW_DIR / "templates" / "review" / "_progress.html").read_text(encoding="utf-8")
        self.assertIn("progress-text", header)
        self.assertNotIn("progress-pill", header)
        for template in ("moderator_home.html", "scenario_list.html", "moderator_dashboards.html"):
            source = (REVIEW_DIR / "templates" / "review" / template).read_text(encoding="utf-8")
            self.assertIn("data-progress=", source, template)

    def test_section_headers_have_no_decorative_illustrations(self):
        # Pedido da usuária (29/11): a fruta fica só no logo, na entrada e nos estados vazios.
        templates = REVIEW_DIR / "templates" / "review"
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
        source = (REVIEW_DIR.parent / "manage.py").read_text(encoding="utf-8")
        self.assertIn("if 'REVIEW_SECRET_KEY' not in os.environ:", source)
