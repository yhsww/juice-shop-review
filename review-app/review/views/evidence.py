"""Arquivos de evidência servidos ao navegador: capturas de tela e HAR."""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404

from review.infrastructure import catalog
from review.models import User
from review.services.audit import require_role


@login_required
def screenshot(request, name: str):
    path = catalog.screenshot_path(name)
    if path is None:
        raise Http404("Captura não encontrada.")
    return FileResponse(path.open("rb"), content_type="image/png")


@login_required
@require_role(User.Role.MODERATOR)
def har_download(request, scenario_id: str):
    path = catalog.har_path(scenario_id)
    if path is None:
        raise Http404("HAR não encontrado.")
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name,
                        content_type="application/json")
