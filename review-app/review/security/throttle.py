"""Limite de gravações por usuário (auditoria F-10).

Mensagens, notas, pedidos de revisão e revisões de avaliação são só inclusão:
nada pode ser apagado depois. Sem limite, um script com uma sessão válida
encheria essas tabelas de forma permanente. A contagem usa os próprios
registros de auditoria de cada ação, sem tabela extra.
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from review.models import AuditEvent

LIMIT_MESSAGE = "Muitas ações em pouco tempo. Aguarde alguns minutos e tente novamente."


def exceeded(user, action: str) -> bool:
    """True se o usuário já fez `action` o máximo de vezes permitido na janela."""
    limit = settings.REVIEW_RATE_LIMITS.get(action)
    if limit is None or user is None or not user.is_authenticated:
        return False
    since = timezone.now() - timedelta(minutes=settings.REVIEW_RATE_WINDOW_MINUTES)
    return AuditEvent.objects.filter(actor=user, action=action, created_at__gte=since).count() >= limit
