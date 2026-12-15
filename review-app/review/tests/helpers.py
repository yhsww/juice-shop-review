"""Utilitários compartilhados pelos testes."""
from pathlib import Path

from review.models import User

REVIEW_DIR = Path(__file__).resolve().parent.parent  # pasta do app `review`

SCENARIO = "CEN-CAR-12"

def make_user(username, role):
    return User.objects.create_user(username=username, password="senha-de-teste-123", role=role)

def settings_base_dir():
    from django.conf import settings
    return settings.BASE_DIR
