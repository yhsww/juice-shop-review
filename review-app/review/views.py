"""Telas do review-app.

Isolamento cego: toda consulta de avaliação feita por um avaliador é filtrada
por evaluator=request.user. Não existe rota em que um avaliador receba dados
de outro avaliador.
"""
from __future__ import annotations

from collections import Counter

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone

from . import catalog, charts, chat, metrics, moderation, throttle
from .audit import client_ip, record, require_role
from .context import evaluator_name
from .forms import VERDICT_GUIDE, EvaluationForm, InviteSignupForm
from .invites import role_taken
from .models import AuditEvent, Evaluation, EvaluationRevision, FinalDecision, Invite, ModeratorNote, RevisionRequest, User

EVALUATORS = (User.Role.EVALUATOR_A, User.Role.EVALUATOR_B)
STATUS_FILTERS = {"pendente", "avaliado", "revisao"}
MODERATOR_STATUS_FILTERS = {"concordam", "divergem", "incompleto"}


def _short(name: str, size: int = 14) -> str:
    """Rótulo no fim da linha do gráfico: cabe na margem direita."""
    return name if len(name) <= size else name[: size - 1] + "…"


MODERATOR_VIEWS = ("ambos", "a", "b")  # quem a moderação observa no cenário


def _filters(request, allowed_status):
    """Filtros da lista; valores desconhecidos são ignorados (nada é refletido na página)."""
    domain = request.GET.get("dominio", "")
    status = request.GET.get("situacao", "")
    return (domain if domain in catalog.DOMAIN_NAMES else "",
            status if status in allowed_status else "")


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


@login_required
@require_role(*EVALUATORS)
def scenario_list(request):
    mine = {e.scenario_id: e for e in Evaluation.objects.filter(evaluator=request.user)}
    requests_open = moderation.open_requests_for(request.user)
    everything = catalog.all_scenarios()
    domain, status = _filters(request, STATUS_FILTERS)
    scenarios = [
        s for s in everything
        if (not domain or s.domain == domain)
        and (status != "pendente" or s.id not in mine)
        and (status != "avaliado" or s.id in mine)
        and (status != "revisao" or s.id in requests_open)
    ]
    groups = _group_by_domain([(s, mine.get(s.id), requests_open.get(s.id)) for s in scenarios])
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


def _group_by_domain(rows):
    """[(código, nome, [linhas])] na ordem do catálogo."""
    groups: dict[str, list] = {}
    for row in rows:
        groups.setdefault(row[0].domain, []).append(row)
    return [(code, catalog.DOMAIN_NAMES.get(code, code), items) for code, items in groups.items()]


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
def screenshot(request, name: str):
    path = catalog.screenshot_path(name)
    if path is None:
        raise Http404("Captura não encontrada.")
    return FileResponse(path.open("rb"), content_type="image/png")


@login_required
@require_role(User.Role.MODERATOR)
def moderator_home(request):
    """Painel do moderador: indicadores de progresso e de concordância."""
    everything = catalog.all_scenarios()
    total = len(everything)
    by_role = _evaluations_by_role()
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
        "agreement_pct": round(100 * agree / len(both)) if both else None,
        "diverging": [(sc, a_map[sc.id], b_map[sc.id]) for sc in diverging[:6]],
        "recent": recent,
        "open_requests": RevisionRequest.objects.filter(status=RevisionRequest.Status.OPEN)
                         .select_related("evaluator")[:6],
    })


DASHBOARD_SECTIONS = {
    "geral": "Visão geral",
    "avaliadores": "Avaliadores",
    "dominios": "Domínios",
    "cenarios": "Cenários",
}
HISTORY_PAGE_SIZE = 50
HISTORY_ACTIONS = (AuditEvent.Action.VIEW_SCENARIO, AuditEvent.Action.SAVE_EVALUATION)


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


# ---------------------------------------------------------------------------
# Moderador: vê os cenários, as evidências e as avaliações de A e B, somente
# leitura. Não avalia e não tem acesso ao /admin/ (convites e contas).
# ---------------------------------------------------------------------------

def _evaluations_by_role(scenario_ids=None) -> dict[str, dict[str, Evaluation]]:
    """{role: {scenario_id: Evaluation}} das contas ATIVAS dos dois avaliadores.

    Cada papel tem uma única conta ativa; avaliações de uma conta desativada
    (substituída) ficam fora da comparação, em vez de se misturarem com as da
    conta nova (auditoria F-04).
    """
    queryset = Evaluation.objects.select_related("evaluator").filter(
        evaluator__role__in=EVALUATORS, evaluator__is_active=True,
    )
    if scenario_ids is not None:
        queryset = queryset.filter(scenario_id__in=scenario_ids)
    result: dict[str, dict[str, Evaluation]] = {role: {} for role in EVALUATORS}
    for evaluation in queryset:
        result[evaluation.evaluator.role][evaluation.scenario_id] = evaluation
    return result


@login_required
@require_role(User.Role.MODERATOR)
def moderator_scenario_list(request):
    everything = catalog.all_scenarios()
    domain, status = _filters(request, MODERATOR_STATUS_FILTERS)
    by_role = _evaluations_by_role()
    a_map, b_map = by_role[User.Role.EVALUATOR_A], by_role[User.Role.EVALUATOR_B]

    def state(sid):
        a, b = a_map.get(sid), b_map.get(sid)
        if a and b:
            return "concordam" if a.verdict == b.verdict else "divergem"
        return "incompleto"

    scenarios = [s for s in everything
                 if (not domain or s.domain == domain) and (not status or state(s.id) == status)]
    groups = _group_by_domain([(s, a_map.get(s.id), b_map.get(s.id)) for s in scenarios])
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

    by_role = _evaluations_by_role()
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


@login_required
@require_role(*EVALUATORS)
def scenario_traffic(request, scenario_id: str):
    """Chamadas de API do cenário para a visualização. Não contém avaliações de ninguém."""
    chamadas = catalog.traffic(scenario_id)
    if chamadas is None:
        raise Http404("Sem chamadas registradas para este cenário.")
    return JsonResponse({"cenario": scenario_id, "chamadas": chamadas}, json_dumps_params={"ensure_ascii": False})


@login_required
@require_role(User.Role.MODERATOR)
def har_download(request, scenario_id: str):
    path = catalog.har_path(scenario_id)
    if path is None:
        raise Http404("HAR não encontrado.")
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name,
                        content_type="application/json")


@login_required
@require_role(User.Role.MODERATOR)
def moderator_dashboards(request, section: str = "geral"):
    """Dashboards em subpáginas: visão geral, avaliadores, domínios e cenários."""
    if section not in DASHBOARD_SECTIONS:
        raise Http404("Seção não encontrada.")
    domain, _ = _filters(request, set())
    everything = [s for s in catalog.all_scenarios() if not domain or s.domain == domain]
    by_role = _evaluations_by_role()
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
        share = metrics.agreement(pairs)
        return {"pairs": len(pairs), "agreement": None if share is None else round(100 * share)}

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
    events = [(charts.local_day(r.created_at), r.evaluation.evaluator.role, r.evaluation.scenario_id, r.verdict)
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
