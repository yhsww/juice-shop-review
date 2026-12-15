"""Recusa métodos HTTP que o review-app não utiliza."""
from django.http import HttpResponseNotAllowed
from django.urls import Resolver404, resolve


UNSUPPORTED_METHODS = frozenset({"PUT", "PATCH", "DELETE", "TRACE"})
POST_ONLY_URLS = frozenset({
    "evaluator_send",
    "moderator_send",
    "moderator_note",
    "moderator_decide",
    "request_revision",
    "cancel_request",
    "csp_report",
})
READ_AND_WRITE_URLS = frozenset({"scenario_detail", "accept_invite"})


def _allowed_methods(match):
    """Retorna o conjunto de métodos do endpoint para o cabeçalho Allow."""
    view_class = getattr(match.func, "view_class", None)
    if view_class is not None:
        methods = [method for method in ("GET", "HEAD", "POST", "OPTIONS")
                   if callable(getattr(view_class, method.lower(), None))]
        if "GET" in methods and "HEAD" not in methods:
            methods.insert(methods.index("GET") + 1, "HEAD")
        return methods

    if match.url_name in POST_ONLY_URLS:
        return ["POST"]
    if match.url_name in READ_AND_WRITE_URLS:
        return ["GET", "HEAD", "POST"]
    if getattr(match.func, "model_admin", None) is not None:
        return ["GET", "HEAD", "POST"]
    return ["GET", "HEAD"]


class RejectUnusedHttpMethodsMiddleware:
    """Bloqueia PUT, PATCH, DELETE e TRACE antes de executar qualquer view."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in UNSUPPORTED_METHODS:
            return self.get_response(request)

        try:
            match = resolve(request.path_info)
        except Resolver404:
            return self.get_response(request)

        return HttpResponseNotAllowed(_allowed_methods(match))
