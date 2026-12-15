"""Registro de auditoria e controle de acesso por papel."""
from __future__ import annotations

import ipaddress
from functools import wraps

from django.conf import settings

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

from review.models import AuditEvent


def _valid_ip(value: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return None


def client_ip(request) -> str | None:
    """IP do visitante: o cabeçalho do proxy de confiança, se configurado; senão REMOTE_ADDR."""
    if request is None:
        return None
    header = getattr(settings, "REVIEW_CLIENT_IP_HEADER", "")
    if header:
        forwarded = _valid_ip(request.META.get(header))
        if forwarded:
            return forwarded
    return _valid_ip(request.META.get("REMOTE_ADDR"))


_client_ip = client_ip  # nome antigo, usado internamente


def record(request, action: str, scenario_id: str = "", **detail) -> AuditEvent:
    user = getattr(request, "user", None)
    return AuditEvent.objects.create(
        actor=user if user is not None and user.is_authenticated else None,
        action=action,
        scenario_id=scenario_id,
        detail=detail,
        ip_address=_client_ip(request),
    )


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    AuditEvent.objects.create(actor=user, action=AuditEvent.Action.LOGIN, ip_address=_client_ip(request))


@receiver(user_logged_out)
def _on_logout(sender, request, user, **kwargs):
    if user is not None:
        AuditEvent.objects.create(actor=user, action=AuditEvent.Action.LOGOUT, ip_address=_client_ip(request))


def require_role(*roles):
    """Recusa (403) e registra o acesso de quem não tem um dos papéis."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                record(request, AuditEvent.Action.DENIED, kwargs.get("scenario_id", ""), view=view.__name__)
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
