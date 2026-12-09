"""Métricas de concordância entre os avaliadores A e B."""
from __future__ import annotations

from collections.abc import Sequence


def agreement(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Proporção de cenários com o mesmo veredito (None sem pares)."""
    if not pairs:
        return None
    return sum(1 for a, b in pairs if a == b) / len(pairs)


def confusion(pairs: Sequence[tuple[str, str]], categories: Sequence[str]) -> list[list[int]]:
    """Matriz [veredito de A][veredito de B]."""
    index = {c: i for i, c in enumerate(categories)}
    matrix = [[0] * len(categories) for _ in categories]
    for a, b in pairs:
        matrix[index[a]][index[b]] += 1
    return matrix
