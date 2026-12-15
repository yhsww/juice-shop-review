from django import template

register = template.Library()


@register.filter
def get(mapping, key):
    """{{ dict|get:chave }} — leitura de dicionário com chave variável."""
    try:
        return mapping.get(key, "")
    except AttributeError:
        return ""


@register.filter
def verdict_label(value):
    """Nome legível de um veredito gravado ('nao_conforme' -> 'Não conforme')."""
    from review.models import Evaluation
    return dict(Evaluation.Verdict.choices).get(value, value or "")


@register.simple_tag
def catalog_total():
    """Número de cenários do catálogo (para a tela de entrada)."""
    from review.infrastructure import catalog
    return len(catalog.all_scenarios())
