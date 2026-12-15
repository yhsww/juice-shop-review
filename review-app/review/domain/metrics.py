"""Métricas de concordância entre os avaliadores A e B."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence


def agreement(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Proporção de cenários com o mesmo veredito (None sem pares)."""
    if not pairs:
        return None
    return sum(1 for a, b in pairs if a == b) / len(pairs)


def cohen_kappa(pairs: Sequence[tuple[str, str]], categories: Iterable[str]) -> float | None:
    """Kappa de Cohen: concordância corrigida pelo acaso.

    κ = (pₒ − pₑ) / (1 − pₑ), com pₑ = Σ p_A(c) · p_B(c).
    Retorna None sem pares ou quando pₑ = 1 (todos na mesma categoria),
    caso em que o kappa não é definido.
    """
    n = len(pairs)
    if not n:
        return None
    a_counts = Counter(a for a, _ in pairs)
    b_counts = Counter(b for _, b in pairs)
    p_o = sum(1 for a, b in pairs if a == b) / n
    p_e = sum((a_counts[c] / n) * (b_counts[c] / n) for c in categories)
    if p_e >= 1:
        return None
    return (p_o - p_e) / (1 - p_e)


def kappa_label(kappa: float | None) -> str:
    """Faixas de Landis & Koch (1977)."""
    if kappa is None:
        return "—"
    if kappa < 0:
        return "pior que o acaso"
    for limit, label in ((0.20, "leve"), (0.40, "razoável"), (0.60, "moderada"), (0.80, "substancial")):
        if kappa <= limit:
            return label
    return "quase perfeita"


def confusion(pairs: Sequence[tuple[str, str]], categories: Sequence[str]) -> list[list[int]]:
    """Matriz [veredito de A][veredito de B]."""
    index = {c: i for i, c in enumerate(categories)}
    matrix = [[0] * len(categories) for _ in categories]
    for a, b in pairs:
        matrix[index[a]][index[b]] += 1
    return matrix
