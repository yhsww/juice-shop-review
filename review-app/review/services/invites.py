"""Convites e redefinição de senha.

Fluxo normal: o administrador gera um convite para um papel (Invite.issue) e
envia o link. Quem recebe escolhe o próprio nome de usuário e a senha; o
administrador não conhece nenhum dos dois. Cada papel tem uma única conta.

Se alguém esquecer a senha, o administrador gera um link de redefinição
(reset_url), que usa o gerador de tokens do Django: expira em
PASSWORD_RESET_TIMEOUT e deixa de valer assim que a senha é trocada.
"""
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from review.models import User


def invite_url(request, token: str) -> str:
    return request.build_absolute_uri(reverse("accept_invite", kwargs={"token": token}))


def reset_url(request, user) -> str:
    path = reverse("set_password", kwargs={
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    })
    return request.build_absolute_uri(path)


def role_taken(role: str) -> bool:
    """Cada papel (Avaliador A, Avaliador B, Moderador) tem uma única conta ativa."""
    return User.objects.filter(role=role, is_active=True).exists()
