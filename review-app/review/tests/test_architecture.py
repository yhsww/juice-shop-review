"""Regra de dependência entre as camadas do app `review`.

    domain          não importa Django nem outras camadas
    infrastructure  não importa as telas (views)
    services        não importa as telas (views)
    security        não importa as telas (views)
"""
import ast
from pathlib import Path

from django.test import SimpleTestCase

from review.tests.helpers import REVIEW_DIR

PROIBIDO = {
    "domain": ("django", "review.infrastructure", "review.services", "review.security", "review.views", "review.models"),
    "infrastructure": ("review.views",),
    "services": ("review.views",),
    "security": ("review.views",),
}


def _importados(arquivo: Path):
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            yield from (a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom) and no.module and no.level == 0:
            yield no.module
            yield from (f"{no.module}.{a.name}" for a in no.names)


class ArquiteturaTests(SimpleTestCase):
    def test_camadas_respeitam_a_regra_de_dependencia(self):
        violacoes = []
        for camada, proibidos in PROIBIDO.items():
            for arquivo in (REVIEW_DIR / camada).rglob("*.py"):
                for modulo in _importados(arquivo):
                    if any(modulo == p or modulo.startswith(p + ".") for p in proibidos):
                        violacoes.append(f"{arquivo.relative_to(REVIEW_DIR)} importa {modulo}")
        self.assertEqual(violacoes, [])
