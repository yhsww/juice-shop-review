"""Bloqueio temporário de login após senhas erradas (auditoria F-02).

Depois de LOGIN_LOCK_THRESHOLD senhas erradas para o mesmo nome de usuário
dentro de LOGIN_LOCK_WINDOW, o login desse usuário fica recusado até a janela
passar — mesmo com a senha certa. Vale para /entrar/ e para /admin/login/.
Nomes inexistentes são tratados igual, para não revelar quem existe.
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.exceptions import ValidationError
from django.dispatch import receiver
from django.utils import timezone

from review.models import AuditEvent, FailedLogin

LOCK_MESSAGE = "Muitas tentativas com senha incorreta. Aguarde 15 minutos e tente novamente."


def _normalize(username: str | None) -> str:
    return (username or "").strip().casefold()[:150]


def _ip(request) -> str | None:
    from review.services.audit import client_ip
    return client_ip(request)


def is_locked(username: str) -> bool:
    since = timezone.now() - settings.LOGIN_LOCK_WINDOW
    return (
        FailedLogin.objects.filter(username=_normalize(username), created_at__gte=since).count()
        >= settings.LOGIN_LOCK_THRESHOLD
    )


@receiver(user_login_failed)
def _on_login_failed(sender, credentials, request=None, **kwargs):
    username = _normalize(credentials.get("username"))
    FailedLogin.objects.create(username=username, ip_address=_ip(request))
    AuditEvent.objects.create(action=AuditEvent.Action.LOGIN_FAILED, detail={"username": username},
                              ip_address=_ip(request))


@receiver(user_logged_in)
def _on_login_success(sender, request, user, **kwargs):
    FailedLogin.objects.filter(username=_normalize(user.get_username())).delete()


class LockoutMixin:
    """Recusa o login antes de verificar a senha quando o usuário está bloqueado."""

    def clean(self):
        username = self.cleaned_data.get("username")
        if username and is_locked(username):
            AuditEvent.objects.create(action=AuditEvent.Action.LOGIN_LOCKED,
                                      detail={"username": _normalize(username)},
                                      ip_address=_ip(self.request))
            raise ValidationError(LOCK_MESSAGE, code="locked")
        return super().clean()


class LoginForm(LockoutMixin, AuthenticationForm):
    pass


class AdminLoginForm(LockoutMixin, AdminAuthenticationForm):
    pass


def prune(older_than: timedelta = timedelta(days=1)) -> int:
    """Apaga tentativas antigas (fora de qualquer janela de bloqueio)."""
    deleted, _ = FailedLogin.objects.filter(created_at__lt=timezone.now() - older_than).delete()
    return deleted
