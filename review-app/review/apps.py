from django.apps import AppConfig


class ReviewConfig(AppConfig):
    name = "review"
    verbose_name = "Avaliação dos cenários"

    def ready(self):
        from review.services import audit  # noqa: F401  (registra os sinais de login/logout)
        from review.security import login_lockout  # noqa: F401  (bloqueio por tentativas de login)
        from review.security import session_security  # noqa: F401  (registra o início absoluto da sessão)
