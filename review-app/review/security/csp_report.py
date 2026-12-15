"""Recebe os avisos do navegador quando a CSP barra um script ou recurso.

Cada bloqueio vira uma linha de aviso no log do servidor (logger
"review.security"), com a diretiva violada, o recurso barrado e a página.
Não grava no banco: as tabelas de auditoria são só inclusão e um volume
grande de avisos falsos não pode enchê-las.
"""
from __future__ import annotations

import json
import logging
from hashlib import sha256

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from review.services.audit import client_ip

logger = logging.getLogger("review.security")
MAX_BODY = 8 * 1024  # avisos legítimos têm poucas centenas de bytes


def _within_rate_limit(request) -> bool:
    ip = client_ip(request) or "unknown"
    key = "review:csp-report:" + sha256(ip.encode("utf-8")).hexdigest()
    window = settings.REVIEW_CSP_REPORT_RATE_WINDOW

    count = None
    for _ in range(3):
        try:
            count = cache.incr(key)
            break
        except ValueError:
            if cache.add(key, 1, timeout=window):
                count = 1
                break
    if count is None:
        # Uma expiração no exato instante da concorrência abre uma janela nova.
        cache.set(key, 1, timeout=window)
        count = 1
    return count <= settings.REVIEW_CSP_REPORT_RATE_LIMIT


def _reports(payload) -> list[dict]:
    if isinstance(payload, dict) and "csp-report" in payload:  # formato report-uri
        return [payload["csp-report"]]
    if isinstance(payload, list):  # formato Reporting API (report-to)
        return [item.get("body", {}) for item in payload if isinstance(item, dict)][:10]
    return []


@csrf_exempt  # o navegador envia o aviso sem token; a view não altera nada
@require_POST
def csp_report(request):
    if not _within_rate_limit(request):
        return HttpResponse(status=429, headers={"Retry-After": str(settings.REVIEW_CSP_REPORT_RATE_WINDOW)})
    body = request.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        return HttpResponse(status=413)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return HttpResponse(status=400)
    for report in _reports(payload):
        if not isinstance(report, dict):
            continue
        clip = lambda key: str(report.get(key) or report.get(key.replace("-", "")) or "")[:200]  # noqa: E731
        logger.warning(
            "CSP bloqueou: diretiva=%s recurso=%s página=%s ip=%s",
            clip("violated-directive") or clip("effectiveDirective"),
            clip("blocked-uri") or clip("blockedURL"),
            clip("document-uri") or clip("documentURL"),
            client_ip(request),
        )
    return HttpResponse(status=204)
