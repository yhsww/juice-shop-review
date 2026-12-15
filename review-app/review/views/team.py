"""Equipe de avaliação gerida pelo moderador.

O moderador define quem ocupa as vagas de Avaliador A e B: gera o convite
(link de uso único, mostrado uma vez), cancela convites pendentes, gera link
de redefinição de senha e suspende ou reativa o acesso. Não cria moderadores
nem administradores e não altera avaliações: uma conta suspensa sai da
comparação (ver views.shared.evaluations_by_role), mas o histórico fica no banco.
"""
from __future__ import annotations

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from review.services.audit import record, require_role
from review.services.invites import invite_url, reset_url, role_taken
from review.models import AuditEvent, Invite, User

SLOTS = ((User.Role.EVALUATOR_A, "A"), (User.Role.EVALUATOR_B, "B"))
ROLES = {role for role, _ in SLOTS}
SESSION_KEY = "team_link"


@login_required
@require_role(User.Role.MODERATOR)
def team(request):
    slots = []
    for role, letter in SLOTS:
        active = (User.objects.filter(role=role, is_active=True)
                  .annotate(done=Count("evaluations")).first())
        slots.append({
            "role": role,
            "letter": letter,
            "label": User.Role(role).label,
            "user": active,
            "former": User.objects.filter(role=role, is_active=False).order_by("-last_login"),
            "invites": [i for i in Invite.objects.filter(role=role, used_at__isnull=True) if i.is_usable],
        })
    link = request.session.pop(SESSION_KEY, None)
    return render(request, "review/moderator_team.html", {"slots": slots, "link": link})


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def team_invite(request):
    role = request.POST.get("role", "")
    if role not in ROLES:
        flash.error(request, "Vaga inválida.")
    elif role_taken(role):
        flash.error(request, "Esta vaga já tem um avaliador com acesso ativo.")
    else:
        invite, token = Invite.issue(role, created_by=request.user)
        record(request, AuditEvent.Action.INVITE_CREATED, role=role, invite=invite.pk)
        request.session[SESSION_KEY] = {"kind": "convite", "label": User.Role(role).label,
                                        "url": invite_url(request, token)}
    return redirect("moderator_team")


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def team_cancel_invite(request, pk: int):
    invite = get_object_or_404(Invite, pk=pk, role__in=ROLES, used_at__isnull=True)
    record(request, AuditEvent.Action.INVITE_CANCELLED, role=invite.role, invite=invite.pk)
    invite.delete()
    flash.success(request, "Convite cancelado.")
    return redirect("moderator_team")


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def team_reset(request, pk: int):
    user = get_object_or_404(User, pk=pk, role__in=ROLES, is_active=True)
    record(request, AuditEvent.Action.INVITE_CREATED, reset_for=user.username)
    request.session[SESSION_KEY] = {"kind": "senha", "label": user.get_full_name() or user.username,
                                    "url": reset_url(request, user)}
    return redirect("moderator_team")


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def team_access(request, pk: int):
    user = get_object_or_404(User, pk=pk, role__in=ROLES)
    if request.POST.get("action") == "suspender" and user.is_active:
        if request.POST.get("confirm") != "1":
            flash.error(request, "Marque a confirmação para suspender o acesso.")
            return redirect("moderator_team")
        user.is_active = False
        user.save(update_fields=["is_active"])
        record(request, AuditEvent.Action.ACCESS_CHANGED, role=user.role, user=user.username, active=False)
        flash.success(request, f"Acesso de {user.username} suspenso.")
    elif request.POST.get("action") == "reativar" and not user.is_active:
        if role_taken(user.role):
            flash.error(request, "A vaga já está ocupada. Suspenda o avaliador atual antes.")
            return redirect("moderator_team")
        user.is_active = True
        user.save(update_fields=["is_active"])
        record(request, AuditEvent.Action.ACCESS_CHANGED, role=user.role, user=user.username, active=True)
        flash.success(request, f"Acesso de {user.username} reativado.")
    return redirect("moderator_team")
