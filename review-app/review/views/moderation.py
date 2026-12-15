"""Controle do moderador sobre as análises: pedidos de revisão e visão de todos os comentários."""
from __future__ import annotations

from django import forms
from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from review.infrastructure import catalog
from review.security import throttle
from review.services.audit import record, require_role
from review.models import AuditEvent, Evaluation, ModeratorNote, RevisionRequest, User

LETTER_TO_ROLE = {"a": User.Role.EVALUATOR_A, "b": User.Role.EVALUATOR_B}
EVALUATORS = tuple(LETTER_TO_ROLE.values())


class RequestForm(forms.Form):
    reason = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


def open_request(scenario_id: str, evaluator) -> RevisionRequest | None:
    if evaluator is None:
        return None
    return RevisionRequest.objects.filter(scenario_id=scenario_id, evaluator=evaluator,
                                          status=RevisionRequest.Status.OPEN).first()


def open_requests_for(evaluator) -> dict[str, RevisionRequest]:
    return {r.scenario_id: r for r in RevisionRequest.objects.filter(evaluator=evaluator, status=RevisionRequest.Status.OPEN)}


def open_revisions(request):
    """Context processor: pedidos de revisão abertos para o avaliador logado (aviso no topo)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not getattr(user, "is_evaluator", False):
        return {"open_revisions": 0}
    return {"open_revisions": RevisionRequest.objects.filter(evaluator=user, status=RevisionRequest.Status.OPEN).count()}


def resolve_on_save(request, evaluation, revision) -> None:
    """Chamado ao salvar uma avaliação: atende o pedido aberto daquele cenário."""
    pending = open_request(evaluation.scenario_id, evaluation.evaluator)
    if pending is None:
        return
    pending.status = RevisionRequest.Status.RESOLVED
    pending.closed_at = timezone.now()
    pending.resolved_by_revision = revision
    pending.save(update_fields=["status", "closed_at", "resolved_by_revision"])
    record(request, AuditEvent.Action.REVISION_RESOLVED, evaluation.scenario_id,
           request_id=pending.pk, revision=revision.number)


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def request_revision(request, scenario_id: str, letter: str):
    scenario = catalog.get_scenario(scenario_id)
    role = LETTER_TO_ROLE.get(letter)
    evaluator = User.objects.filter(role=role, is_active=True).first() if role else None
    if scenario is None or evaluator is None:
        raise Http404
    back = reverse("moderator_scenario_detail", args=[scenario.id]) + f"#pane-{letter}"
    if throttle.exceeded(request.user, AuditEvent.Action.REVISION_REQUESTED):
        flash.error(request, throttle.LIMIT_MESSAGE)
        return redirect(back)
    form = RequestForm(request.POST)
    if not form.is_valid():
        flash.error(request, "Informe o motivo da revisão (até 2.000 caracteres).")
        return redirect(back)
    try:
        with transaction.atomic():
            item = RevisionRequest.objects.create(scenario_id=scenario.id, evaluator=evaluator,
                                                  requested_by=request.user,
                                                  reason=form.cleaned_data["reason"].strip())
    except IntegrityError:
        flash.error(request, "Já existe uma solicitação de revisão aberta para este avaliador.")
        return redirect(back)
    record(request, AuditEvent.Action.REVISION_REQUESTED, scenario.id, request_id=item.pk,
           evaluator_role=evaluator.role)
    flash.success(request, f"Revisão solicitada ao avaliador {letter.upper()}.")
    return redirect(back)


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def cancel_request(request, pk: int):
    item = get_object_or_404(RevisionRequest, pk=pk, status=RevisionRequest.Status.OPEN)
    item.status = RevisionRequest.Status.CANCELLED
    item.closed_at = timezone.now()
    item.save(update_fields=["status", "closed_at"])
    record(request, AuditEvent.Action.REVISION_CANCELLED, item.scenario_id, request_id=item.pk)
    letter = "a" if item.evaluator.role == User.Role.EVALUATOR_A else "b"
    return redirect(reverse("moderator_scenario_detail", args=[item.scenario_id]) + f"#pane-{letter}")


COMMENTS_PAGE_SIZE = 8  # cenários por página


@login_required
@require_role(User.Role.MODERATOR)
def comments(request):
    """Comentários lado a lado (A | B | Moderação), por domínio, cenário e passo."""
    domain = request.GET.get("dominio", "")
    domain = domain if domain in catalog.DOMAIN_NAMES else ""
    show_all = request.GET.get("todos") == "1"

    evaluations = (Evaluation.objects.select_related("evaluator")
                   .filter(evaluator__role__in=EVALUATORS, evaluator__is_active=True))
    by_role = {role: {} for role in EVALUATORS}
    for evaluation in evaluations:
        by_role[evaluation.evaluator.role][evaluation.scenario_id] = evaluation
    notes: dict[str, dict[str, list]] = {}
    for note in ModeratorNote.objects.order_by("created_at", "pk"):
        notes.setdefault(note.scenario_id, {}).setdefault(note.step, []).append(note)

    blocks = []
    for scenario in catalog.all_scenarios():
        if domain and scenario.domain != domain:
            continue
        ea = by_role[User.Role.EVALUATOR_A].get(scenario.id)
        eb = by_role[User.Role.EVALUATOR_B].get(scenario.id)
        scenario_notes = notes.get(scenario.id, {})
        rows = [{
            "step": "", "label": "Geral", "text": "",
            "a": ea.comment if ea else "", "b": eb.comment if eb else "",
            "notes": scenario_notes.get("", []),
        }]
        for step in scenario.steps:
            rows.append({
                "step": step.number, "label": f"Passo {step.number}", "text": step.action,
                "a": (ea.step_comments.get(step.number, "") if ea else ""),
                "b": (eb.step_comments.get(step.number, "") if eb else ""),
                "notes": scenario_notes.get(step.number, []),
            })
        has_content = [r for r in rows if r["a"] or r["b"] or r["notes"]]
        if not show_all and not has_content:
            continue
        blocks.append({
            "scenario": scenario, "a": ea, "b": eb,
            # Sem "todos": só as linhas com algum comentário (a linha Geral sempre aparece)
            "rows": rows if show_all else [rows[0]] + [r for r in rows[1:] if r in has_content],
        })

    page = Paginator(blocks, COMMENTS_PAGE_SIZE).get_page(request.GET.get("pagina"))
    query = "&".join(f"{k}={v}" for k, v in (("dominio", domain), ("todos", "1" if show_all else "")) if v)
    return render(request, "review/moderator_comments.html", {
        "page": page, "domain": domain, "show_all": show_all, "query": query,
        "domains": catalog.DOMAIN_NAMES, "here": request.get_full_path(),
    })
