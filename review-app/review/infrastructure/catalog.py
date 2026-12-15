"""Leitura do catálogo congelado (catalogo-v1) a partir dos arquivos do repositório.

Nada aqui grava: o review-app só exibe o que a execução e a humanização
produziram. Os caminhos vêm de settings (CATALOG_*_DIR).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

SCENARIO_ID = re.compile(r"^CEN-[A-Z]{3}-\d{2}$")
SCREENSHOT_NAME = re.compile(r"^CEN-[A-Z]{3}-\d{2}_step_\d{2}\.png$")
HAR_NAME = re.compile(r"^CEN-[A-Z]{3}-\d{2}\.har$")

DOMAIN_NAMES = {
    "ADM": "Administração",
    "CAR": "Carrinho",
    "CAT": "Catálogo",
    "CHK": "Checkout",
    "IDT": "Identidade",
    "PER": "Perfil",
}


@dataclass(frozen=True)
class Step:
    number: str
    action: str
    data: str
    response: str
    screenshot: str  # só o nome do arquivo
    api_calls: tuple[str, ...]
    route: str = ""  # rota do Juice Shop após o passo, ex.: /#/basket


@dataclass(frozen=True)
class Scenario:
    id: str
    domain: str
    name: str
    actor: str
    flow_type: str
    base_scenario: str
    status: str
    precondition: str
    flow: str
    data: str
    observed_result: str
    messages: tuple[str, ...]
    steps: tuple[Step, ...] = field(default_factory=tuple)

    @property
    def number(self) -> int:
        return int(self.id.rsplit("-", 1)[1])

    @property
    def domain_name(self) -> str:
        return DOMAIN_NAMES.get(self.domain, self.domain)


def _route(url: str) -> str:
    """Só o caminho visível da aplicação (sem host): http://127.0.0.1:3000/#/basket -> /#/basket."""
    match = re.match(r"^https?://[^/]+(/.*)?$", url)
    return (match.group(1) or "/") if match else ""


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _catalog_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(Path(settings.CATALOG_SCENARIOS_DIR).glob("*.json")):
        if path.name.startswith("_"):
            continue
        payload = _read_json(path)
        items = payload.get("scenarios", payload) if isinstance(payload, dict) else payload
        entries.extend(item for item in items or [] if isinstance(item, dict))
    return entries


def _build(entry: dict[str, Any]) -> Scenario:
    sid = str(entry["id"])
    execution = _read_json(Path(settings.CATALOG_EXECUTIONS_DIR) / f"{sid}.json") or {}
    humanized = (_read_json(Path(settings.CATALOG_HUMANIZED_DIR) / f"{sid}.json") or {}).get("content") or {}
    described = {str(item.get("number")): item for item in humanized.get("steps") or []}

    steps = []
    for raw in execution.get("steps") or []:
        number = str(raw.get("step") or "")
        text = described.get(number, {})
        steps.append(Step(
            number=number,
            action=str(text.get("action") or raw.get("user_action") or ""),
            data=str(text.get("data") or raw.get("data") or ""),
            response=str(text.get("response") or ""),
            screenshot=Path(str(raw.get("screenshot") or "")).name,
            api_calls=tuple(raw.get("network") or ()),
            route=_route(raw.get("url_after") or raw.get("url_before") or ""),
        ))

    return Scenario(
        id=sid,
        domain=str(entry.get("domain") or "").upper(),
        name=str(entry.get("name") or ""),
        actor=str(entry.get("actor") or ""),
        flow_type=str(entry.get("flow_type") or "Fluxo principal"),
        base_scenario=str(entry.get("base_scenario") or ""),
        status=str(execution.get("status") or "NÃO EXECUTADO"),
        precondition=str(humanized.get("precondition") or entry.get("precondition") or ""),
        flow=str(humanized.get("flow") or entry.get("flow") or ""),
        data=str(humanized.get("data") or entry.get("data") or ""),
        observed_result=str(humanized.get("observed_result") or execution.get("final_result") or ""),
        messages=tuple(str(m) for m in humanized.get("messages") or ()),
        steps=tuple(steps),
    )


@lru_cache(maxsize=1)
def all_scenarios() -> tuple[Scenario, ...]:
    """Os cenários em ordem de domínio e número (CAR-01 … PER-16)."""
    scenarios = [_build(entry) for entry in _catalog_entries() if SCENARIO_ID.match(str(entry.get("id", "")))]
    return tuple(sorted(scenarios, key=lambda s: (s.domain, s.number)))


def get_scenario(scenario_id: str) -> Scenario | None:
    if not SCENARIO_ID.match(scenario_id):
        return None
    return next((s for s in all_scenarios() if s.id == scenario_id), None)


def screenshot_path(name: str) -> Path | None:
    """Caminho seguro de uma captura; recusa qualquer nome fora do padrão."""
    if not SCREENSHOT_NAME.match(name):
        return None
    path = Path(settings.CATALOG_EXECUTIONS_DIR) / name
    return path if path.is_file() else None


def har_path(scenario_id: str) -> Path | None:
    """HAR do cenário (tráfego de API mascarado), se existir."""
    name = f"{scenario_id}.har"
    if not HAR_NAME.match(name):
        return None
    path = Path(settings.CATALOG_EXECUTIONS_DIR) / name
    return path if path.is_file() else None


CABECALHOS_OCULTOS = {"authorization", "cookie", "set-cookie", "x-auth-token"}
CORPO_MAX = 200_000  # caracteres por corpo; acima disso o texto é cortado e sinalizado


def _cabecalhos(lista: Any) -> list[dict[str, str]]:
    """Cabeçalhos do HAR sem credenciais (autorização e cookies nunca vão para a tela)."""
    saida = []
    for item in lista or ():
        nome = str(item.get("name", ""))
        if nome.lower() in CABECALHOS_OCULTOS:
            continue
        saida.append({"nome": nome, "valor": str(item.get("value", ""))})
    return saida


def _corpo(texto: Any) -> dict[str, Any] | None:
    """Corpo da mensagem: JSON já interpretado quando possível, senão texto bruto."""
    if not isinstance(texto, str) or not texto:
        return None
    truncado = len(texto) > CORPO_MAX
    texto = texto[:CORPO_MAX]
    try:
        return {"formato": "json", "dados": json.loads(texto), "truncado": truncado}
    except json.JSONDecodeError:
        return {"formato": "texto", "texto": texto, "truncado": truncado}


def traffic(scenario_id: str) -> list[dict[str, Any]] | None:
    """Chamadas de API do cenário (a partir do HAR mascarado); None se não houver HAR."""
    path = har_path(scenario_id)
    if path is None:
        return None
    try:
        har = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    chamadas = []
    for n, entry in enumerate(har.get("log", {}).get("entries", []), start=1):
        req = entry.get("request", {})
        res = entry.get("response", {})
        conteudo = res.get("content", {})
        url = str(req.get("url", ""))
        partes = urlsplit(url)
        caminho = partes.path + (f"?{partes.query}" if partes.query else "")
        chamadas.append({
            "n": n,
            "metodo": str(req.get("method", "")),
            "url": url,
            "caminho": caminho,
            "status": int(res.get("status", 0) or 0),
            "tempo_ms": round(float(entry.get("time", 0) or 0)),
            "requisicao": {
                "cabecalhos": _cabecalhos(req.get("headers")),
                "corpo": _corpo((req.get("postData") or {}).get("text")),
            },
            "resposta": {
                "cabecalhos": _cabecalhos(res.get("headers")),
                "tipo": str(conteudo.get("mimeType", "")),
                "corpo": _corpo(conteudo.get("text")),
            },
        })
    return chamadas


def endpoints(scenario: Scenario) -> list[dict[str, object]]:
    """Chamadas de API do cenário agrupadas: método + caminho + status, e em quais passos."""
    grouped: dict[str, list[str]] = {}
    for step in scenario.steps:
        for call in step.api_calls:
            grouped.setdefault(call, [])
            if step.number not in grouped[call]:
                grouped[call].append(step.number)
    rows = []
    for call, steps in grouped.items():
        request, _, status = call.partition(" -> ")
        method, _, path = request.partition(" ")
        rows.append({"method": method, "path": path, "status": status, "steps": steps})
    return sorted(rows, key=lambda r: (r["path"], r["method"]))
