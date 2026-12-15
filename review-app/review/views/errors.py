"""Mostra as páginas de erro do site também em modo de desenvolvimento.

Com REVIEW_DEBUG=true o Django troca 404 e 500 pela página técnica dele
(amarela, em inglês, com detalhes internos). Este middleware, o último da
lista, substitui essas respostas pelas páginas 404.html e 500.html do site. O
erro continua registrado no console do servidor. Para ver a página técnica ao
depurar, use REVIEW_TECHNICAL_ERRORS=true.

Em qualquer modo, respostas de erro sem corpo (405 de um endereço que só aceita
POST, 429, 503) ganham a página do site quando quem pede é um navegador. O
código e os cabeçalhos (Allow, Retry-After) são mantidos.
"""
from django.conf import settings
from django.http import Http404
from django.template.loader import render_to_string
from django.views.defaults import page_not_found, server_error

OWN_PAGE_MARK = b'class="error-page"'
BARE_PAGES = {400: "400.html", 403: "403.html", 405: "405.html", 429: "429.html", 503: "503.html"}


class FriendlyErrorPagesMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (response.status_code in BARE_PAGES and not getattr(response, "streaming", False)
                and not response.content.strip() and "text/html" in request.headers.get("Accept", "")):
            response.content = render_to_string(BARE_PAGES[response.status_code], request=request)
            response["Content-Type"] = "text/html; charset=utf-8"
            return response
        if not settings.DEBUG or getattr(settings, "REVIEW_TECHNICAL_ERRORS", False):
            return response
        if response.status_code not in (404, 500) or getattr(response, "streaming", False):
            return response
        if "text/html" not in response.get("Content-Type", "") or OWN_PAGE_MARK in response.content:
            return response
        if response.status_code == 404:
            return page_not_found(request, Http404())
        return server_error(request)
