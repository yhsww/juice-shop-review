"""Telas do avaliador (A e B): lista de cenários, avaliação e tráfego de API.

Isolamento cego: toda consulta de avaliação feita por um avaliador é filtrada
por evaluator=request.user. Não existe rota em que um avaliador receba dados
de outro avaliador.
"""
from __future__ import annotations

from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render

from review.forms import VERDICT_GUIDE, EvaluationForm
from review.infrastructure import catalog
from review.models import AuditEvent, Evaluation, EvaluationRevision
from review.security import throttle
from review.services.audit import record, require_role
from review.views import chat, moderation
from review.views.shared import EVALUATORS, group_by_domain, list_filters

STATUS_FILTERS = {"pendente", "avaliado", "revisao"}


@login_required
@require_role(*EVALUATORS)
def scenario_list(request):
    mine = {e.scenario_id: e for e in Evaluation.objects.filter(evaluator=request.user)}
    requests_open = moderation.open_requests_for(request.user)
    everything = catalog.all_scenarios()
    domain, status = list_filters(request, STATUS_FILTERS)
    scenarios = [
        s for s in everything
        if (not domain or s.domain == domain)
        and (status != "pendente" or s.id not in mine)
        and (status != "avaliado" or s.id in mine)
        and (status != "revisao" or s.id in requests_open)
    ]
    groups = group_by_domain([(s, mine.get(s.id), requests_open.get(s.id)) for s in scenarios])
    domain_done = Counter(s.domain for s in everything if s.id in mine)
    domain_total = Counter(s.domain for s in everything)
    return render(request, "review/scenario_list.html", {
        "groups": [(code, name, rows, domain_done[code], domain_total[code]) for code, name, rows in groups],
        "guide": _guide(),
        "domains": [(code, name, sum(1 for s in everything if s.domain == code))
                    for code, name in catalog.DOMAIN_NAMES.items()],
        "current_domain": domain,
        "current_status": status,
        "done": len(mine),
        "pending": len(everything) - len(mine),
        "first_pending_id": next((s.id for s in everything if s.id not in mine), None),
        "revision_count": len(requests_open),
        "total": len(everything),
        "shown": len(scenarios),
    })


def _guide():
    """[(valor, rótulo, critério)] na ordem dos vereditos."""
    return [(value, label, VERDICT_GUIDE[value]) for value, label in Evaluation.Verdict.choices]


@login_required
@require_role(*EVALUATORS)
def scenario_detail(request, scenario_id: str):
    scenario = catalog.get_scenario(scenario_id)
    if scenario is None:
        raise Http404("Cenário não encontrado.")

    evaluation = Evaluation.objects.filter(scenario_id=scenario.id, evaluator=request.user).first()
    step_numbers = [step.number for step in scenario.steps]
    ids = [s.id for s in catalog.all_scenarios()]
    position = ids.index(scenario.id)
    next_id = ids[position + 1] if position + 1 < len(ids) else None

    if request.method == "POST":
        form = EvaluationForm(request.POST, step_numbers=step_numbers)
        if form.is_valid() and throttle.exceeded(request.user, AuditEvent.Action.SAVE_EVALUATION):
            form.add_error(None, throttle.LIMIT_MESSAGE)  # o texto digitado volta no formulário
        if form.is_valid():
            evaluation = _save_evaluation(request, scenario.id, form)
            messages.success(request, f"Avaliação de {scenario.id} salva.")
            # "Salvar e ir para o próximo": segue direto, sem voltar à lista.
            if "save_next" in request.POST and next_id:
                return redirect("scenario_detail", scenario_id=next_id)
            return redirect("scenario_detail", scenario_id=scenario.id)
    else:
        initial = {}
        if evaluation:
            initial = {"verdict": evaluation.verdict, "comment": evaluation.comment}
            initial.update({f"step_{n}": c for n, c in evaluation.step_comments.items()})
        form = EvaluationForm(initial=initial, step_numbers=step_numbers)
        record(request, AuditEvent.Action.VIEW_SCENARIO, scenario.id)

    conversation = chat.thread(scenario.id, request.user)
    if request.method != "POST":
        chat.mark_read(conversation["conversation"], request.user)
    done = set(Evaluation.objects.filter(evaluator=request.user).values_list("scenario_id", flat=True))
    pending_after = [i for i in ids[position + 1:] + ids[:position] if i not in done]
    return render(request, "review/scenario_detail.html", {
        "scenario": scenario,
        "traffic_available": catalog.har_path(scenario.id) is not None,
        "form": form,
        "evaluation": evaluation,
        "steps": [(step, form[f"step_{step.number}"]) for step in scenario.steps],
        "guide": {value: criterion for value, _, criterion in _guide()},
        "chat": conversation,
        "revision_request": moderation.open_request(scenario.id, request.user),
        "trace": _trace(scenario, [("", evaluation)], "#avaliacao"),
        "message_form": chat.MessageForm(),
        "previous_id": ids[position - 1] if position > 0 else None,
        "next_id": next_id,
        "next_pending_id": pending_after[0] if pending_after else None,
        "done": len(done),
        "position": position + 1,
        "total": len(ids),
    })


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _trace(scenario, verdicts, verdict_href: str) -> list[dict]:
    """Nós da trilha Cenário → Ação → Comportamento → Evidência → Veredito."""
    steps = scenario.steps
    shots = sum(1 for s in steps if s.screenshot)
    calls = sum(len(s.api_calls) for s in steps)
    first_ev = next((s.number for s in steps if s.screenshot or s.api_calls), None)
    verdict = " · ".join(
        label + (evaluation.get_verdict_display() if evaluation else "Pendente") for label, evaluation in verdicts
    )
    return [
        {"label": "Cenário", "value": scenario.id, "href": "#cenario", "done": True, "mono": True},
        {"label": "Ação", "value": _plural(len(steps), "passo"), "href": "#passos", "done": bool(steps)},
        {"label": "Comportamento observado", "value": "Registrado" if scenario.observed_result else "—",
         "href": "#resultado", "done": bool(scenario.observed_result)},
        {"label": "Evidência", "value": f"{_plural(shots, 'captura')} · {_plural(calls, 'chamada')}",
         "href": f"#ev-{first_ev}" if first_ev else "#passos", "done": bool(shots or calls)},
        {"label": "Veredito", "value": verdict, "href": verdict_href, "done": all(e for _, e in verdicts)},
    ]


@transaction.atomic  # com transaction_mode=IMMEDIATE, salvamentos simultâneos esperam a vez
def _save_evaluation(request, scenario_id: str, form: EvaluationForm) -> Evaluation:
    previous = (
        Evaluation.objects.select_for_update()
        .filter(scenario_id=scenario_id, evaluator=request.user)
        .first()
    )
    old_verdict = previous.verdict if previous else ""
    evaluation, _ = Evaluation.objects.update_or_create(
        scenario_id=scenario_id,
        evaluator=request.user,
        defaults={
            "verdict": form.cleaned_data["verdict"],
            "comment": form.cleaned_data["comment"].strip(),
            "step_comments": form.step_comments(),
        },
    )
    number = evaluation.revisions.count() + 1
    revision = EvaluationRevision.objects.create(
        evaluation=evaluation,
        number=number,
        verdict=evaluation.verdict,
        comment=evaluation.comment,
        step_comments=evaluation.step_comments,
    )
    record(
        request,
        AuditEvent.Action.SAVE_EVALUATION,
        scenario_id,
        revision=number,
        verdict_before=old_verdict,
        verdict_after=evaluation.verdict,
        step_comments=len(evaluation.step_comments),
    )
    moderation.resolve_on_save(request, evaluation, revision)
    return evaluation


@login_required
@require_role(*EVALUATORS)
def scenario_traffic(request, scenario_id: str):
    """Chamadas de API do cenário para a visualização. Não contém avaliações de ninguém."""
    chamadas = catalog.traffic(scenario_id)
    if chamadas is None:
        raise Http404("Sem chamadas registradas para este cenário.")
    return JsonResponse({"cenario": scenario_id, "chamadas": chamadas}, json_dumps_params={"ensure_ascii": False})
