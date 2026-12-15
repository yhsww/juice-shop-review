"""Esconde o /admin/ de quem não é administrador (auditoria F-11).

Sem isto, qualquer visitante que digitasse /admin/ via a tela de login do
Django: confirmava que o painel existe e ganhava um segundo ponto de ataque.
Agora toda URL do admin, inclusive /admin/login/, responde 404 para quem não
estiver logado como superusuário ativo. O administrador entra pelo login do
app (/entrar/, com bloqueio por tentativas) e é levado ao painel.
"""
from django.conf import settings
from django.http import Http404
from django.views.defaults import page_not_found


class HideAdminMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = "/" + settings.REVIEW_ADMIN_PATH

    def __call__(self, request):
        if request.path.startswith(self.prefix):
            user = getattr(request, "user", None)
            if not (user is not None and user.is_authenticated and user.is_active and user.is_superuser):
                return page_not_found(request, Http404())
        return self.get_response(request)
