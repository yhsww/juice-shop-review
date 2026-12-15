"""Conversas moderador ↔ avaliador e notas da moderação.

Regras de isolamento (aplicadas no servidor):
- uma conversa pertence a um único avaliador e a um cenário;
- o avaliador só lê e escreve nas próprias conversas;
- não há conversa entre avaliadores (nenhuma rota recebe outro avaliador);
- notas da moderação só são lidas e escritas pelo moderador;
- mensagens e notas são só inclusão (modelo + gatilhos no banco).
"""
from __future__ import annotations

from django import forms
from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from review.infrastructure import catalog
from review.security import throttle
from review.services.audit import record, require_role
from review.models import AuditEvent, Conversation, Message, ModeratorNote, User

EVALUATORS = (User.Role.EVALUATOR_A, User.Role.EVALUATOR_B)
LETTER_TO_ROLE = {"a": User.Role.EVALUATOR_A, "b": User.Role.EVALUATOR_B}


class MessageForm(forms.Form):
    body = forms.CharField(
        label="Mensagem",
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Escreva uma mensagem…"}),
    )


def _scenario_or_404(scenario_id: str):
    scenario = catalog.get_scenario(scenario_id)
    if scenario is None:
        raise Http404("Cenário não encontrado.")
    return scenario


def thread(scenario_id: str, evaluator) -> dict:
    """Conversa (pode não existir ainda) e suas mensagens, para os templates."""
    conversation = Conversation.objects.filter(scenario_id=scenario_id, evaluator=evaluator).first()
    return {
        "conversation": conversation,
        "messages": list(conversation.messages.select_related("author")) if conversation else [],
    }


def mark_read(conversation, user) -> None:
    if conversation is None:
        return
    field = "moderator_read_at" if user.is_moderator else "evaluator_read_at"
    setattr(conversation, field, timezone.now())
    conversation.save(update_fields=[field])


def unread_total(user) -> int:
    if not user.is_authenticated or not (user.is_moderator or user.is_evaluator):
        return 0
    conversations = Conversation.objects.all() if user.is_moderator else Conversation.objects.filter(evaluator=user)
    return sum(c.unread_for(user) for c in conversations)


def _send(request, conversation_kwargs, from_moderator: bool, back: str):
    if throttle.exceeded(request.user, AuditEvent.Action.MESSAGE_SENT):
        flash.error(request, throttle.LIMIT_MESSAGE)
        return redirect(back)
    form = MessageForm(request.POST)
    if not form.is_valid():
        flash.error(request, "A mensagem está vazia ou passou de 4.000 caracteres.")
        return redirect(back)
    conversation, _ = Conversation.objects.get_or_create(**conversation_kwargs)
    Message.objects.create(
        conversation=conversation,
        author=request.user,
        from_moderator=from_moderator,
        body=form.cleaned_data["body"].strip(),
    )
    mark_read(conversation, request.user)  # quem escreve leu tudo até aqui
    record(
        request,
        AuditEvent.Action.MESSAGE_SENT,
        conversation.scenario_id,
        to="avaliador" if from_moderator else "moderador",
        evaluator_role=conversation.evaluator.role,
    )
    return redirect(back)


@login_required
@require_role(*EVALUATORS)
@require_POST
def evaluator_send(request, scenario_id: str):
    scenario = _scenario_or_404(scenario_id)
    back = reverse("scenario_detail", args=[scenario.id]) + "#conversa"
    return _send(request, {"scenario_id": scenario.id, "evaluator": request.user}, False, back)


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def moderator_send(request, scenario_id: str, letter: str):
    scenario = _scenario_or_404(scenario_id)
    role = LETTER_TO_ROLE.get(letter)
    evaluator = User.objects.filter(role=role, is_active=True).first() if role else None
    if evaluator is None:
        raise Http404("Avaliador não encontrado.")
    back = reverse("moderator_scenario_detail", args=[scenario.id]) + f"#conversa-{letter}"
    return _send(request, {"scenario_id": scenario.id, "evaluator": evaluator}, True, back)


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def moderator_note(request, scenario_id: str):
    scenario = _scenario_or_404(scenario_id)
    form = MessageForm(request.POST)
    step = request.POST.get("step", "")
    steps = {s.number: s for s in scenario.steps}
    if step and step not in steps:
        step = ""
    # Nota de passo: sobre a resposta do avaliador A ou B naquele passo.
    target = request.POST.get("target", "")
    if target not in ("a", "b") or not step:
        target = ""
    back = reverse("moderator_scenario_detail", args=[scenario.id]) + "#notas"
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        back = next_url
    if throttle.exceeded(request.user, AuditEvent.Action.NOTE_ADDED):
        flash.error(request, throttle.LIMIT_MESSAGE)
        return redirect(back)
    if not form.is_valid():
        flash.error(request, "A nota está vazia ou passou de 4.000 caracteres.")
        return redirect(back)
    ModeratorNote.objects.create(scenario_id=scenario.id, step=step, target=target, author=request.user,
                                 body=form.cleaned_data["body"].strip())
    record(request, AuditEvent.Action.NOTE_ADDED, scenario.id)
    return redirect(back)


@login_required
@require_role(User.Role.MODERATOR, *EVALUATORS)
def inbox(request):
    """Caixa de mensagens: o avaliador vê só as próprias conversas."""
    conversations = Conversation.objects.select_related("evaluator").annotate(last=Max("messages__created_at"))
    if not request.user.is_moderator:
        conversations = conversations.filter(evaluator=request.user)
    rows = []
    for conversation in conversations.order_by("-last"):
        if conversation.last is None:
            continue
        last = conversation.messages.order_by("-created_at", "-pk").first()
        rows.append({
            "conversation": conversation,
            "scenario": catalog.get_scenario(conversation.scenario_id),
            "last": last,
            "unread": conversation.unread_for(request.user),
            "letter": "A" if conversation.evaluator.role == User.Role.EVALUATOR_A else "B",
        })
    return render(request, "review/inbox.html", {"rows": rows})


def unread_messages(request):
    """Context processor: número de mensagens não lidas para o topo."""
    user = getattr(request, "user", None)
    return {"unread_messages": unread_total(user) if user is not None else 0}
