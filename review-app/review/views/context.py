"""Dados de identidade disponíveis em todos os templates."""
from django.conf import settings


def site(request):
    return {"app_name": settings.REVIEW_SITE_NAME, "study_name": settings.REVIEW_STUDY_NAME}


def evaluator_name(role: str) -> str:
    """Nome de quem ocupa a vaga; com a vaga livre, o nome genérico do papel."""
    from review.models import User
    user = User.objects.filter(role=role, is_active=True).first()
    if user is None:
        return User.Role(role).label
    return user.get_full_name() or user.username


def evaluator_names(request):
    """name_a / name_b para as telas da moderação. Avaliadores não recebem o nome
    do outro: a avaliação continua cega também quanto à identidade."""
    from review.models import User
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and (user.is_moderator or user.is_superuser)):
        return {}
    return {"name_a": evaluator_name(User.Role.EVALUATOR_A), "name_b": evaluator_name(User.Role.EVALUATOR_B)}
