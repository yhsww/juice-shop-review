"""Peças compartilhadas pelas telas: papéis, filtros de lista e agrupamento por domínio."""
from __future__ import annotations

from review.infrastructure import catalog
from review.models import Evaluation, User

EVALUATORS = (User.Role.EVALUATOR_A, User.Role.EVALUATOR_B)


def list_filters(request, allowed_status):
    """Filtros da lista; valores desconhecidos são ignorados (nada é refletido na página)."""
    domain = request.GET.get("dominio", "")
    status = request.GET.get("situacao", "")
    return (domain if domain in catalog.DOMAIN_NAMES else "",
            status if status in allowed_status else "")


def group_by_domain(rows):
    """[(código, nome, [linhas])] na ordem do catálogo."""
    groups: dict[str, list] = {}
    for row in rows:
        groups.setdefault(row[0].domain, []).append(row)
    return [(code, catalog.DOMAIN_NAMES.get(code, code), items) for code, items in groups.items()]


def evaluations_by_role(scenario_ids=None) -> dict[str, dict[str, Evaluation]]:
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
