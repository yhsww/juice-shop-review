"""Telas do moderador: painel, histórico e comparação cenário a cenário.

Somente leitura: o moderador vê os cenários, as evidências e as avaliações de
A e B. Não avalia e não tem acesso ao /admin/ (convites e contas).
"""
from __future__ import annotations

from collections import Counter

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from review.domain import metrics
from review.infrastructure import catalog
from review.models import AuditEvent, Evaluation, FinalDecision, ModeratorNote, RevisionRequest, User
from review.services.audit import record, require_role
from review.views import chat, moderation
from review.views.shared import EVALUATORS, evaluations_by_role, group_by_domain, list_filters

MODERATOR_STATUS_FILTERS = {"concordam", "divergem", "incompleto"}
MODERATOR_VIEWS = ("ambos", "a", "b")  # quem a moderação observa no cenário
HISTORY_PAGE_SIZE = 50
HISTORY_ACTIONS = (AuditEvent.Action.VIEW_SCENARIO, AuditEvent.Action.SAVE_EVALUATION)


@login_required
@require_role(User.Role.MODERATOR)
def moderator_home(request):
    """Painel do moderador: indicadores de progresso e de concordância."""
    everything = catalog.all_scenarios()
    total = len(everything)
    by_role = evaluations_by_role()
    a_map, b_map = by_role[User.Role.EVALUATOR_A], by_role[User.Role.EVALUATOR_B]

    evaluators = []
    for role, label in ((User.Role.EVALUATOR_A, "A"), (User.Role.EVALUATOR_B, "B")):
        user = User.objects.filter(role=role, is_active=True).first()
        evaluations = by_role[role]
        verdicts = Counter(e.verdict for e in evaluations.values())
        last = AuditEvent.objects.filter(actor=user, action__in=HISTORY_ACTIONS).first() if user else None
        evaluators.append({
            "label": label,
            "user": user,
            "done": len(evaluations),
            "verdicts": [(value, name, verdicts.get(value, 0),
                          round(100 * verdicts.get(value, 0) / total, 1))
                         for value, name in Evaluation.Verdict.choices],
            "last_activity": last.created_at if last else None,
        })

    both = [sid for sid in a_map if sid in b_map]
    agree = sum(1 for sid in both if a_map[sid].verdict == b_map[sid].verdict)
    kappa = metrics.cohen_kappa([(a_map[sid].verdict, b_map[sid].verdict) for sid in both],
                                Evaluation.Verdict.values)
    diverging = [s for s in everything if s.id in a_map and s.id in b_map
                 and a_map[s.id].verdict != b_map[s.id].verdict]
    recent = (AuditEvent.objects.select_related("actor")
              .filter(actor__role__in=EVALUATORS, action=AuditEvent.Action.SAVE_EVALUATION)[:6])

    return render(request, "review/moderator_home.html", {
        "total": total,
        "evaluators": evaluators,
        "both": len(both),
        "agree": agree,
        "diverge": len(both) - agree,
        "kappa": kappa,
        "agreement_pct": round(100 * agree / len(both)) if both else None,
        "diverging": [(sc, a_map[sc.id], b_map[sc.id]) for sc in diverging[:6]],
        "recent": recent,
        "open_requests": RevisionRequest.objects.filter(status=RevisionRequest.Status.OPEN)
                         .select_related("evaluator")[:6],
    })


@login_required
@require_role(User.Role.MODERATOR)
def moderator_history(request):
    """Histórico da análise dos cenários pelos avaliadores. Somente leitura.

    Mostra só o que interessa à moderação: avaliadores A e B abrindo cenários
    e salvando avaliações. Login, senhas, convites e ações do administrador
    continuam no registro de auditoria, mas não aparecem aqui.
    """
    events = AuditEvent.objects.select_related("actor").filter(
        actor__role__in=EVALUATORS, action__in=HISTORY_ACTIONS,
    )
    people = User.objects.filter(role__in=EVALUATORS).order_by("role", "username")
    actions = [(value, label) for value, label in AuditEvent.Action.choices if value in HISTORY_ACTIONS]

    person = request.GET.get("pessoa", "")
    action = request.GET.get("acao", "")
    scenario = request.GET.get("cenario", "").strip().upper()
    if person.isdigit() and people.filter(pk=int(person)).exists():
        events = events.filter(actor_id=int(person))
    else:
        person = ""
    if action in dict(actions):
        events = events.filter(action=action)
    else:
        action = ""
    if scenario and catalog.SCENARIO_ID.match(scenario):
        events = events.filter(scenario_id=scenario)
    else:
        scenario = ""

    page = Paginator(events, HISTORY_PAGE_SIZE).get_page(request.GET.get("pagina"))
    query = "&".join(f"{k}={v}" for k, v in (("pessoa", person), ("acao", action), ("cenario", scenario)) if v)
    return render(request, "review/moderator_history.html", {
        "page": page,
        "people": people,
        "actions": actions,
        "person": person,
        "action": action,
        "scenario": scenario,
        "query": query,
        "filtered": bool(person or action or scenario),
    })


@login_required
@require_role(User.Role.MODERATOR)
def moderator_scenario_list(request):
    everything = catalog.all_scenarios()
    domain, status = list_filters(request, MODERATOR_STATUS_FILTERS)
    by_role = evaluations_by_role()
    a_map, b_map = by_role[User.Role.EVALUATOR_A], by_role[User.Role.EVALUATOR_B]

    def state(sid):
        a, b = a_map.get(sid), b_map.get(sid)
        if a and b:
            return "concordam" if a.verdict == b.verdict else "divergem"
        return "incompleto"

    scenarios = [s for s in everything
                 if (not domain or s.domain == domain) and (not status or state(s.id) == status)]
    groups = group_by_domain([(s, a_map.get(s.id), b_map.get(s.id)) for s in scenarios])
    states = Counter(state(s.id) for s in everything)
    return render(request, "review/moderator_scenario_list.html", {
        "groups": groups,
        "domains": [(code, name, sum(1 for s in everything if s.domain == code))
                    for code, name in catalog.DOMAIN_NAMES.items()],
        "current_domain": domain,
        "current_status": status,
        "states": states,
        "total": len(everything),
        "shown": len(scenarios),
    })


@login_required
@require_role(User.Role.MODERATOR)
def moderator_scenario_detail(request, scenario_id: str):
    scenario = catalog.get_scenario(scenario_id)
    if scenario is None:
        raise Http404("Cenário não encontrado.")
    record(request, AuditEvent.Action.VIEW_SCENARIO, scenario.id, as_moderator=True)

    # Quem observar (A, B ou ambos) fica na sessão: vale ao trocar de cenário e
    # depois de enviar uma nota, um pedido de revisão ou uma mensagem.
    view = request.GET.get("ver")
    if view in MODERATOR_VIEWS:
        request.session["mod_view"] = view
    view = request.session.get("mod_view", "ambos")
    if view not in MODERATOR_VIEWS:
        view = "ambos"

    by_role = evaluations_by_role()
    a_map, b_map = by_role[User.Role.EVALUATOR_A], by_role[User.Role.EVALUATOR_B]
    evaluation_a, evaluation_b = a_map.get(scenario.id), b_map.get(scenario.id)
    notes = list(ModeratorNote.objects.filter(scenario_id=scenario.id).select_related("author"))
    panes = []
    for label, role, evaluation in (("A", User.Role.EVALUATOR_A, evaluation_a),
                                    ("B", User.Role.EVALUATOR_B, evaluation_b)):
        letter = label.lower()
        comments = evaluation.step_comments if evaluation else {}
        evaluator = evaluation.evaluator if evaluation else User.objects.filter(role=role, is_active=True).first()
        chat_thread = chat.thread(scenario.id, evaluator) if evaluator else None
        if chat_thread and (view == "ambos" or view == letter):
            chat.mark_read(chat_thread["conversation"], request.user)
        panes.append({
            "label": label,
            "letter": letter,
            "name": (evaluator.get_full_name() or evaluator.username) if evaluator else f"Avaliador {label}",
            "shown": view in ("ambos", letter),
            "evaluator": evaluator,
            "evaluation": evaluation,
            # Por passo: o comentário do avaliador e as notas da moderação sobre ele.
            "steps": [(step, comments.get(step.number, ""),
                       [n for n in notes if n.step == step.number and n.target == letter])
                      for step in scenario.steps],
            "revisions": list(evaluation.revisions.order_by("-number")) if evaluation else [],
            "request": moderation.open_request(scenario.id, evaluator),
            "chat": chat_thread,
        })

    sidebar_domain = request.GET.get("dominio", scenario.domain)
    if sidebar_domain not in catalog.DOMAIN_NAMES:
        sidebar_domain = scenario.domain
    everything = catalog.all_scenarios()
    sidebar = [(s, a_map.get(s.id), b_map.get(s.id)) for s in everything if s.domain == sidebar_domain]
    ids = [s.id for s in catalog.all_scenarios()]
    position = ids.index(scenario.id)
    ids = [s.id for s in everything]
    position = ids.index(scenario.id)
    return render(request, "review/moderator_scenario_detail.html", {
        "scenario": scenario,
        "view": view,
        "panes": panes,
        "shown_panes": [p for p in panes if p["shown"]],
        # Uma linha por passo, com a resposta de cada avaliador exibido lado a lado.
        "rows": [(step, [(p, p["steps"][i][1], p["steps"][i][2]) for p in panes if p["shown"]])
                 for i, step in enumerate(scenario.steps)],
        "decision": FinalDecision.objects.filter(scenario_id=scenario.id).order_by("-created_at", "-pk").first(),
        "verdict_choices": Evaluation.Verdict.choices,
        "consensus": evaluation_a.verdict if (evaluation_a and evaluation_b and evaluation_a.verdict == evaluation_b.verdict) else "",
        "general_notes": [n for n in notes if not n.step],
        "older_notes": [n for n in notes if n.step and n.target not in ("a", "b")],
        "message_form": chat.MessageForm(),
        "endpoints": catalog.endpoints(scenario),
        "has_har": catalog.har_path(scenario.id) is not None,
        "agree": bool(evaluation_a and evaluation_b and evaluation_a.verdict == evaluation_b.verdict),
        "both": bool(evaluation_a and evaluation_b),
        "domains": [(code, name) for code, name in catalog.DOMAIN_NAMES.items()],
        "sidebar_domain": sidebar_domain,
        "sidebar": sidebar,
        "previous_id": ids[position - 1] if position > 0 else None,
        "next_id": ids[position + 1] if position + 1 < len(ids) else None,
        "position": position + 1,
        "total": len(ids),
    })
