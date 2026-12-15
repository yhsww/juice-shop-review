"""Entrada no site e contas: página inicial, convites e troca de senha."""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone

from review.forms import InviteSignupForm
from review.models import AuditEvent, Invite
from review.services.audit import client_ip, record
from review.services.invites import role_taken


def home(request):
    """Visitantes veem a página inicial (com o botão Entrar); quem já entrou vai para a sua área."""
    if not request.user.is_authenticated:
        return render(request, "review/landing.html")
    if request.user.is_moderator:
        return redirect("moderator_home")
    if request.user.is_evaluator:
        return redirect("scenario_list")
    # Conta de administração sem papel de avaliação: só gerencia contas.
    if request.user.is_superuser:
        return redirect("admin:index")
    raise PermissionDenied


class SetPasswordFromInviteView(auth_views.PasswordResetConfirmView):
    """Link de redefinição de senha gerado pelo administrador."""

    template_name = "review/set_password.html"
    success_url = reverse_lazy("login")
    post_reset_login = False

    def form_valid(self, form):
        response = super().form_valid(form)
        AuditEvent.objects.create(
            actor=form.user,
            action=AuditEvent.Action.PASSWORD_SET,
            ip_address=client_ip(self.request),
        )
        messages.success(self.request, "Senha redefinida. Entre com seu usuário e a nova senha.")
        return response


class ChangePasswordView(auth_views.PasswordChangeView):
    template_name = "review/change_password.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        response = super().form_valid(form)
        record(self.request, AuditEvent.Action.PASSWORD_CHANGED)
        messages.success(self.request, "Senha alterada.")
        return response


def accept_invite(request, token: str):
    """Quem recebe o convite cria a própria conta (usuário + senha)."""
    invite = Invite.find(token)
    problem = _invite_problem(invite)
    if problem:
        return render(request, "review/accept_invite.html", {"problem": problem}, status=410)

    form = InviteSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            invite = Invite.objects.select_for_update().get(pk=invite.pk)
            problem = _invite_problem(invite)
            if problem:
                return render(request, "review/accept_invite.html", {"problem": problem}, status=410)
            user = form.save(commit=False)
            user.role = invite.role
            user.save()
            invite.used_at = timezone.now()
            invite.used_by = user
            invite.save(update_fields=["used_at", "used_by"])
            AuditEvent.objects.create(
                actor=user,
                action=AuditEvent.Action.INVITE_ACCEPTED,
                detail={"role": invite.role, "invite": invite.pk},
                ip_address=client_ip(request),
            )
        messages.success(request, "Conta criada. Entre com o usuário e a senha que você escolheu.")
        return redirect("login")

    return render(request, "review/accept_invite.html", {"form": form, "invite": invite})


def _invite_problem(invite) -> str:
    if invite is None:
        return "Este link de convite não existe."
    if invite.status == "usado":
        return "Este convite já foi usado."
    if invite.status == "expirado":
        return "Este convite expirou."
    if role_taken(invite.role):
        return f"Já existe uma conta de {invite.get_role_display()}."
    return ""
