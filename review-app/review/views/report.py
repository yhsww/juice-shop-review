"""Veredito final da moderação e relatório final da avaliação cruzada.

Para cada cenário o relatório junta o veredito de A, o de B e o veredito final:
o da moderação quando ela decidiu, ou o consenso quando A e B concordam e a
moderação ainda não registrou nada. Sai como página (com versão para impressão
e PDF pelo navegador) e como CSV.
"""
from __future__ import annotations

import csv
from collections import Counter

from django import forms
from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from review.infrastructure import catalog
from review.domain import metrics
from review.security import throttle
from review.services.audit import record, require_role
from review.views.context import evaluator_name
from review.models import AuditEvent, Evaluation, FinalDecision, User

VERDICTS = [value for value, _ in Evaluation.Verdict.choices]
LABELS = dict(Evaluation.Verdict.choices)


class DecisionForm(forms.Form):
    final_verdict = forms.ChoiceField(choices=Evaluation.Verdict.choices)
    reason = forms.CharField(max_length=2000, required=False)


@login_required
@require_role(User.Role.MODERATOR)
@require_POST
def decide(request, scenario_id: str):
    scenario = catalog.get_scenario(scenario_id)
    if scenario is None:
        raise Http404
    back = reverse("moderator_scenario_detail", args=[scenario.id]) + "#veredito-final"
    if throttle.exceeded(request.user, AuditEvent.Action.DECISION_MADE):
        flash.error(request, throttle.LIMIT_MESSAGE)
        return redirect(back)
    form = DecisionForm(request.POST)
    if not form.is_valid():
        flash.error(request, "Escolha um veredito (a justificativa vai até 2.000 caracteres).")
        return redirect(back)
    decision = FinalDecision.objects.create(scenario_id=scenario.id, author=request.user,
                                            verdict=form.cleaned_data["final_verdict"],
                                            reason=form.cleaned_data["reason"].strip())
    record(request, AuditEvent.Action.DECISION_MADE, scenario.id, verdict=decision.verdict)
    flash.success(request, f"Veredito final de {scenario.id}: {decision.get_verdict_display()}.")
    return redirect(back)


def _active_evaluations() -> dict[str, dict[str, Evaluation]]:
    by_role: dict[str, dict[str, Evaluation]] = {User.Role.EVALUATOR_A: {}, User.Role.EVALUATOR_B: {}}
    for evaluation in (Evaluation.objects.select_related("evaluator")
                       .filter(evaluator__role__in=list(by_role), evaluator__is_active=True)):
        by_role[evaluation.evaluator.role][evaluation.scenario_id] = evaluation
    return by_role


def _stats(rows) -> dict:
    pairs = [(r["a"].verdict, r["b"].verdict) for r in rows if r["a"] and r["b"]]
    share = metrics.agreement(pairs)
    kappa = metrics.cohen_kappa(pairs, VERDICTS)
    final = Counter(r["final"] for r in rows if r["final"])
    return {
        "total": len(rows),
        "both": len(pairs),
        "agree": sum(1 for r in rows if r["state"] == "concordam"),
        "diverge": sum(1 for r in rows if r["state"] == "divergem"),
        "diverge_decided": sum(1 for r in rows if r["state"] == "divergem" and r["decision"]),
        "agreement": None if share is None else round(100 * share),
        "kappa": kappa,
        "kappa_label": metrics.kappa_label(kappa),
        "final_done": sum(final.values()),
        "pending": len(rows) - sum(final.values()),
        "final": [(v, LABELS[v], final.get(v, 0)) for v in VERDICTS],
    }


def build() -> dict:
    """Linhas por cenário, resumo geral e resumo por domínio."""
    by_role = _active_evaluations()
    decisions = FinalDecision.current()
    rows = []
    for scenario in catalog.all_scenarios():
        a = by_role[User.Role.EVALUATOR_A].get(scenario.id)
        b = by_role[User.Role.EVALUATOR_B].get(scenario.id)
        decision = decisions.get(scenario.id)
        if a and b:
            state = "concordam" if a.verdict == b.verdict else "divergem"
        else:
            state = "incompleto"
        if decision:
            final, source = decision.verdict, "Moderação"
        elif state == "concordam":
            final, source = a.verdict, "Consenso de A e B"
        else:
            final, source = "", ""
        rows.append({"scenario": scenario, "a": a, "b": b, "decision": decision, "state": state,
                     "final": final, "final_label": LABELS.get(final, ""), "source": source})
    domains = []
    for code, name in catalog.DOMAIN_NAMES.items():
        domain_rows = [r for r in rows if r["scenario"].domain == code]
        domains.append({"code": code, "name": name, "rows": domain_rows, **_stats(domain_rows)})
    summary = _stats(rows)
    summary["finished"] = summary["final_done"] == summary["total"]
    return {"rows": rows, "domains": domains, "summary": summary,
            "name_a": evaluator_name(User.Role.EVALUATOR_A), "name_b": evaluator_name(User.Role.EVALUATOR_B)}


@login_required
@require_role(User.Role.MODERATOR)
def report_page(request):
    return render(request, "review/moderator_report.html", {**build(), "generated_at": timezone.localtime()})


def _cell(value) -> str:
    """Texto seguro para planilhas: sem quebra de linha e sem fórmula (CSV injection)."""
    text = " ".join(str(value or "").split())
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@login_required
@require_role(User.Role.MODERATOR)
def report_csv(request):
    data = build()
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response["Content-Disposition"] = f'attachment; filename="relatorio-final-{stamp}.csv"'
    response.write("﻿")  # BOM: o Excel reconhece os acentos
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["cenario", "dominio", "nome", "tipo_de_fluxo",
                     "avaliador_a", "veredito_a", "comentario_a",
                     "avaliador_b", "veredito_b", "comentario_b",
                     "situacao", "veredito_final", "origem_do_veredito_final", "justificativa_da_moderacao",
                     "decidido_em"])
    for r in data["rows"]:
        s, a, b, d = r["scenario"], r["a"], r["b"], r["decision"]
        writer.writerow([_cell(v) for v in (
            s.id, s.domain_name, s.name, s.flow_type,
            data["name_a"], a.get_verdict_display() if a else "Pendente", a.comment if a else "",
            data["name_b"], b.get_verdict_display() if b else "Pendente", b.comment if b else "",
            r["state"], r["final_label"] or "Pendente", r["source"], d.reason if d else "",
            timezone.localtime(d.created_at).strftime("%d/%m/%Y %H:%M") if d else "",
        )])
    return response
