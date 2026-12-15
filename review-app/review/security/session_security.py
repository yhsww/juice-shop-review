"""Limite absoluto de duração para sessões autenticadas."""
from __future__ import annotations

import time

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.http import HttpResponseRedirect
from django.urls import reverse


SESSION_STARTED_AT = "_review_session_started_at"


@receiver(user_logged_in)
def _mark_session_start(sender, request, user, **kwargs):
    """Registra o instante do login no armazenamento de sessão do servidor."""
    request.session[SESSION_STARTED_AT] = time.time()


class AbsoluteSessionTimeoutMiddleware:
    """Encerra a sessão após o limite absoluto, mesmo que continue em uso."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = time.time()
            started_at = request.session.get(SESSION_STARTED_AT)
            if not isinstance(started_at, (int, float)) or started_at > now:
                # Inicializa sessões antigas ou incompletas sem interromper o acesso.
                request.session[SESSION_STARTED_AT] = now
            elif now - started_at >= settings.REVIEW_SESSION_MAX_AGE:
                logout(request)
                return HttpResponseRedirect(reverse("login"))

        return self.get_response(request)
