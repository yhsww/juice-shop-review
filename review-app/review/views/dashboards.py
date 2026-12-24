"""Dashboards da moderação: andamento, concordância (percentual e kappa) e linha do tempo."""
from __future__ import annotations

from collections import Counter

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from review.domain import charts, metrics
from review.infrastructure import catalog
from review.models import Evaluation, EvaluationRevision, User
from review.services.audit import require_role
from review.views.context import evaluator_name
from review.views.shared import EVALUATORS, evaluations_by_role, list_filters

DASHBOARD_SECTIONS = {
    "geral": "Visão geral",
    "avaliadores": "Avaliadores",
    "dominios": "Domínios",
    "cenarios": "Cenários",
}


def _short(name: str, size: int = 14) -> str:
    """Rótulo no fim da linha do gráfico: cabe na margem direita."""
    return name if len(name) <= size else name[: size - 1] + "…"


@login_required
@require_role(User.Role.MODERATOR)
def moderator_dashboards(request, section: str = "geral"):
    """Dashboards em subpáginas: visão geral, avaliadores, domínios e cenários."""
    if section not in DASHBOARD_SECTIONS:
        raise Http404("Seção não encontrada.")
    domain, _ = list_filters(request, set())
    everything = [s for s in catalog.all_scenarios() if not domain or s.domain == domain]
    by_role = evaluations_by_role()
    a_map, b_map = by_role[User.Role.EVALUATOR_A], by_role[User.Role.EVALUATOR_B]
    verdicts = [value for value, _ in Evaluation.Verdict.choices]
    labels = dict(Evaluation.Verdict.choices)
    total = len(everything)

    def distribution(ids, mapping):
        counts = Counter(mapping[sid].verdict for sid in ids if sid in mapping)
        done = sum(counts.values())
        return {
            "done": done,
            "pending": len(ids) - done,
            "segments": [(v, labels[v], counts.get(v, 0), 100 * counts.get(v, 0) / len(ids) if ids else 0) for v in verdicts],
        }

    def comparison(ids):
        pairs = [(a_map[sid].verdict, b_map[sid].verdict) for sid in ids if sid in a_map and sid in b_map]
        kappa = metrics.cohen_kappa(pairs, verdicts)
        share = metrics.agreement(pairs)
        return {"pairs": len(pairs), "agreement": None if share is None else round(100 * share),
                "kappa": kappa, "kappa_label": metrics.kappa_label(kappa)}

    ids = [s.id for s in everything]
    timeline = _timeline(ids, verdicts)
    domains = []
    for code, name in catalog.DOMAIN_NAMES.items():
        if domain and code != domain:
            continue
        dids = [s.id for s in catalog.all_scenarios() if s.domain == code]
        domains.append({"code": code, "name": name, "total": len(dids),
                        "a": distribution(dids, a_map), "b": distribution(dids, b_map), **comparison(dids)})

    order = {"divergem": 0, "concordam": 1, "incompleto": 2}
    rows = []
    for scenario in everything:
        ea, eb = a_map.get(scenario.id), b_map.get(scenario.id)
        state = ("divergem" if ea.verdict != eb.verdict else "concordam") if ea and eb else "incompleto"
        rows.append((order[state], scenario.domain, scenario.number, scenario, ea, eb, state))
    rows.sort(key=lambda r: r[:3])

    return render(request, "review/moderator_dashboards.html", {
        "section": section,
        "sections": DASHBOARD_SECTIONS.items(),
        "domains_filter": catalog.DOMAIN_NAMES,
        "current_domain": domain,
        "total": total,
        "a": distribution(ids, a_map),
        "b": distribution(ids, b_map),
        "overall": comparison(ids),
        "progress_chart": timeline["progress"],
        "agreement_chart": timeline["agreement"],
        "domains": domains,
        "scenario_rows": [r[3:] for r in rows],
    })


def _timeline(ids, verdicts) -> dict:
    """Progresso acumulado (A, B) e concordância por dia, com os vereditos válidos em cada data.

    Usa o histórico de revisões: em cada dia vale a última revisão salva até o
    fim daquele dia, de modo que mudanças posteriores não reescrevem o passado.
    """
    wanted = set(ids)
    revisions = (EvaluationRevision.objects
                 .filter(evaluation__evaluator__role__in=EVALUATORS, evaluation__evaluator__is_active=True,
                         evaluation__scenario_id__in=wanted)
                 .select_related("evaluation__evaluator").order_by("created_at", "pk"))
    events = [(timezone.localtime(r.created_at).date(), r.evaluation.evaluator.role, r.evaluation.scenario_id, r.verdict)
              for r in revisions]
    if not events:
        return {"progress": charts.layout([], 1), "agreement": charts.layout([], 100)}

    days = charts.day_range(events[0][0], max(events[-1][0], timezone.localdate()))
    state = {User.Role.EVALUATOR_A: {}, User.Role.EVALUATOR_B: {}}
    progress_a, progress_b, agreement_pts = [], [], []
    i = 0
    for day in days:
        while i < len(events) and events[i][0] <= day:
            _, role, sid, verdict = events[i]
            state[role][sid] = verdict
            i += 1
        a, b = state[User.Role.EVALUATOR_A], state[User.Role.EVALUATOR_B]
        progress_a.append((day, len(a)))
        progress_b.append((day, len(b)))
        pairs = [(a[sid], b[sid]) for sid in a if sid in b]
        share = metrics.agreement(pairs)
        if share is not None:
            agreement_pts.append((day, 100 * share))

    progress = charts.layout(
        [charts.Series("a", _short(evaluator_name(User.Role.EVALUATOR_A)), progress_a),
         charts.Series("b", _short(evaluator_name(User.Role.EVALUATOR_B)), progress_b)],
        y_max=len(ids), width=500, height=260,
    )
    agreement = charts.layout([charts.Series("agree", "Concordância", agreement_pts, unit="%")],
                              y_max=100, y_suffix="%", width=500, height=260)
    return {"progress": progress, "agreement": agreement}
