"""Recusa pedidos vindos de outros sites (Fetch Metadata, "resource isolation").

Navegadores atuais enviam `Sec-Fetch-Site` em todo pedido, e o site de origem
não consegue forjá-lo. Aqui só passam:

- pedidos do próprio site (`same-origin`) ou digitados/favoritos (`none`);
- a abertura normal de um link vindo de fora: navegação GET/HEAD de página.

Com isso, outro site não consegue enviar formulários, chamar endpoints, embutir
capturas/HAR nem medir respostas do app (CSRF, XS-Leaks, XSSI), mesmo que uma
outra proteção falhe. Pedidos sem o cabeçalho (navegadores antigos, ferramentas)
seguem para as defesas existentes (CSRF, login, CSP).
"""
import logging

from django.http import HttpResponseForbidden

logger = logging.getLogger("review.security")

SAFE_SITES = frozenset({"same-origin", "none"})
NAVIGATION_DESTS = frozenset({"document"})


class CrossSiteRequestGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        site = request.headers.get("Sec-Fetch-Site")
        if site is None or site in SAFE_SITES:
            return self.get_response(request)
        is_navigation = (request.method in ("GET", "HEAD")
                         and request.headers.get("Sec-Fetch-Mode") == "navigate"
                         and request.headers.get("Sec-Fetch-Dest") in NAVIGATION_DESTS)
        if is_navigation:
            return self.get_response(request)
        logger.warning("Pedido de outro site recusado: %s %s (Sec-Fetch-Site=%s, Mode=%s, Dest=%s)",
                     request.method, request.path[:200], site,
                     request.headers.get("Sec-Fetch-Mode", "")[:20], request.headers.get("Sec-Fetch-Dest", "")[:20])
        return HttpResponseForbidden()
