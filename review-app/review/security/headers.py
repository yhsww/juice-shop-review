"""Cabeçalhos de resposta para páginas autenticadas (auditoria F-07).

Páginas de quem está logado trazem avaliações, comentários e mensagens. Com
`Cache-Control: no-store`, nem o navegador nem proxies guardam cópia: num
computador compartilhado, o botão "voltar" depois de sair não mostra mais
o conteúdo da sessão anterior.
"""
from django.conf import settings
from django.urls import reverse
from django.utils.cache import add_never_cache_headers


class NoStoreForAuthenticatedMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            add_never_cache_headers(response)
        return response


class ExtraSecurityHeadersMiddleware:
    """Desliga recursos do navegador que o app não usa e impede que outros sites
    incorporem capturas, HAR e demais respostas (auditoria, 3ª rodada)."""

    PERMISSIONS = ("camera=(), microphone=(), geolocation=(), payment=(), usb=(), "
                   "magnetometer=(), gyroscope=(), accelerometer=()")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Trusted Types em todas as páginas do site; o admin usa a política básica.
        if not request.path.startswith("/" + settings.REVIEW_ADMIN_PATH) and not hasattr(response, "_csp_config"):
            response._csp_config = settings.SECURE_CSP_APP
        response.headers.setdefault("Permissions-Policy", self.PERMISSIONS)
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        # Site privado: fora dos buscadores, inclusive capturas e arquivos.
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow, noarchive")
        # Ao sair, o navegador apaga cache e dados locais do site (computador compartilhado).
        if request.method == "POST" and request.path == reverse("logout"):
            response.headers["Clear-Site-Data"] = '"cache", "storage"'

        return response
