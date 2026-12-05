"""Cliente único para a humanização com LLM.

Todos os provedores passam pelo mesmo fluxo: o mesmo prompt de sistema, a mesma
entrada, o mesmo schema, a mesma validação e a mesma política de repetição.
A entrada é somente texto: nenhum provedor recebe imagens. O que muda de um
provedor para outro é só a configuração e o protocolo (Anthropic ou compatível
com a OpenAI).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


from reporting.llm.prompt import HUMANIZER_SCHEMA, HUMANIZER_SYSTEM_PROMPT


# Teto de saída, não custo: paga-se só o que é gerado.
MAX_OUTPUT_TOKENS = int(os.getenv("REPORTING_LLM_MAX_TOKENS", "8000"))

# Mesma política para todos os provedores. O SDK repete sozinho em erro de
# conexão, 429 e 5xx, com espera exponencial.
MAX_RETRIES = 6
TIMEOUT_SECONDS = 180

# Padrão igual ao .env.example e ao guia de automação.
DEFAULT_PROVIDER = "claude"

# provedor: (variável da chave, variável da URL, URL padrão,
#            variável do modelo, modelo padrão, protocolo da API)
PROVIDERS: dict[str, tuple[str, str, str, str, str, str]] = {
    "claude": (
        "ANTHROPIC_API_KEY", "ANTHROPIC_API_BASE_URL", "https://api.anthropic.com",
        "CLAUDE_LLM_MODEL", "claude-sonnet-5-5", "anthropic",
    ),
    "gemini": (
        "GEMINI_API_KEY", "GEMINI_API_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "GEMINI_LLM_MODEL", "gemini-3.5-flash-lite", "openai",
    ),
    "openai": (
        "OPENAI_API_KEY", "OPENAI_API_BASE_URL", "https://api.openai.com/v1",
        "OPENAI_LLM_MODEL", "gpt-6.2-sol", "openai",
    ),
    "kimi": (
        "KIMI_API_KEY", "KIMI_API_BASE_URL", "https://api.moonshot.ai/v1",
        "KIMI_LLM_MODEL", "kimi-k3.1-pro", "openai",
    ),
    "groq": (
        "GROQ_API_KEY", "GROQ_API_BASE_URL", "https://api.groq.com/openai/v1",
        "GROQ_LLM_MODEL", "openai/gpt-oss-120b", "openai",
    ),
}

_FALLBACK_INSTRUCTION = (
    "RETORNE SOMENTE UM OBJETO JSON VÁLIDO, seguindo exatamente este schema, "
    "sem Markdown e sem texto fora do JSON:\n"
    + json.dumps(HUMANIZER_SCHEMA, ensure_ascii=False)
)


class LLMHumanizerError(RuntimeError):
    """Erro controlado ao gerar documentação com LLM."""


@dataclass(frozen=True)
class ProviderSettings:
    name: str
    model: str
    base_url: str
    api_key: str
    protocol: str


def settings(require_key: bool = True) -> ProviderSettings:
    """Configuração efetiva do provedor. Única fonte para código e impressão digital.

    require_key=False serve para ler o modelo sem exigir a chave (o reaproveitamento
    de textos já gerados não chama a API).
    """
    provider = os.getenv("REPORTING_LLM_PROVIDER", DEFAULT_PROVIDER).strip().lower()
    if provider not in PROVIDERS:
        raise LLMHumanizerError(
            f"REPORTING_LLM_PROVIDER inválido: {provider}. "
            f"Use: {', '.join(sorted(PROVIDERS))}."
        )
    key_var, url_var, url_default, model_var, model_default, protocol = PROVIDERS[provider]
    api_key = os.getenv(key_var, "").strip()
    if require_key and not api_key:
        raise LLMHumanizerError(f"{key_var} não configurada.")
    return ProviderSettings(
        name=provider,
        model=os.getenv(model_var, model_default).strip(),
        base_url=os.getenv(url_var, url_default).strip(),
        api_key=api_key,
        protocol=protocol,
    )


def humanize(payload: dict[str, Any]) -> dict[str, Any]:
    s = settings()
    try:
        return run(payload, s)
    except LLMHumanizerError:
        raise
    except Exception as exc:
        raise _provider_error(s, exc) from exc


def run(payload: dict[str, Any], s: ProviderSettings) -> dict[str, Any]:
    """Fluxo comum: schema estruturado; se a resposta não for JSON válido,
    uma nova tentativa com o schema escrito no texto."""
    raw = ""
    for use_schema, extra in ((True, ""), (False, _FALLBACK_INSTRUCTION)):
        raw = _send(s, payload, use_schema=use_schema, extra=extra)
        result = _parse_and_validate(raw)
        if result is not None:
            return result
    raise LLMHumanizerError(
        f"{s.name} ({s.model}) não retornou JSON válido no schema esperado. "
        f"Início da resposta: {raw[:300]!r}"
    )


def _send(s: ProviderSettings, payload: dict[str, Any], *, use_schema: bool, extra: str) -> str:
    text = _build_input(payload)
    if extra:
        text = f"{text}\n\n{extra}"
    request = _request_anthropic if s.protocol == "anthropic" else _request_openai_compatible
    return request(
        api_key=s.api_key,
        base_url=s.base_url,
        model=s.model,
        system=HUMANIZER_SYSTEM_PROMPT,
        user_content=text,
        use_schema=use_schema,
    )


def _request_openai_compatible(
    *,
    api_key: str,
    base_url: str,
    model: str,
    system: str,
    user_content: str,
    use_schema: bool,
) -> str:
    client = OpenAI(api_key=api_key, base_url=base_url, max_retries=MAX_RETRIES, timeout=TIMEOUT_SECONDS)
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        "max_tokens": MAX_OUTPUT_TOKENS,
    }
    if use_schema:
        kwargs["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "qa_humanized_scenario",
                "strict": True,
                "schema": HUMANIZER_SCHEMA,
            },
        }
    response = client.chat.completions.create(**kwargs)
    return (response.choices[0].message.content or "").strip()


def _request_anthropic(
    *,
    api_key: str,
    base_url: str,
    model: str,
    system: str,
    user_content: str,
    use_schema: bool,
) -> str:
    try:
        from anthropic import Anthropic
    except ImportError as exc:
        raise LLMHumanizerError(
            "O suporte a Claude requer o pacote 'anthropic'. "
            "Execute: pip install -r requirements.txt"
        ) from exc

    client = Anthropic(api_key=api_key, base_url=base_url, max_retries=MAX_RETRIES, timeout=TIMEOUT_SECONDS)
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "system": system,
        "messages": [{"role": "user", "content": user_content}],
    }
    if use_schema:
        # Structured Outputs: a API restringe a saída ao schema.
        kwargs["output_config"] = {"format": {"type": "json_schema", "schema": HUMANIZER_SCHEMA}}
    response = client.messages.create(**kwargs)
    return "\n".join(
        block.text for block in response.content if getattr(block, "type", None) == "text"
    ).strip()


def _provider_error(s: ProviderSettings, exc: Exception) -> LLMHumanizerError:
    details: list[str] = []
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        details.append(f"HTTP {status}")

    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            for key in ("type", "status", "code", "message"):
                if error.get(key):
                    details.append(f"{key}={error[key]}")
        elif error:
            details.append(f"error={error}")
    elif body:
        details.append(f"body={str(body)[:1200]}")

    if not details:
        details.append(str(exc))

    return LLMHumanizerError(
        f"Falha ao consultar a LLM ({s.name}, modelo {s.model}): " + " | ".join(details)
    )


def _build_input(payload: dict[str, Any]) -> str:
    return "\n".join(
        [
            "Transforme as evidências abaixo em documentação funcional.",
            "",
            "CATÁLOGO DO CENÁRIO:",
            json.dumps(payload["catalog"], ensure_ascii=False, indent=2),
            "",
            "EVIDÊNCIAS DA EXECUÇÃO:",
            json.dumps(payload["execution"], ensure_ascii=False, indent=2),
            "",
            "IMPORTANTE:",
            "A execução estruturada é a fonte da verdade.",
        ]
    )


def _parse_and_validate(raw: str) -> dict[str, Any] | None:
    if not raw:
        return None

    candidates = [raw.strip()]

    fenced = re.findall(
        r"```(?:json)?\s*(.*?)\s*```",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    candidates.extend(item.strip() for item in fenced if item.strip())

    for candidate in list(candidates):
        extracted = _extract_json_object(candidate)
        if extracted:
            candidates.append(extracted)

    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)

        try:
            result = json.loads(candidate)
        except json.JSONDecodeError:
            continue

        if not isinstance(result, dict):
            continue

        try:
            _validate(result)
        except LLMHumanizerError:
            continue

        return result

    return None


def _extract_json_object(text: str) -> str | None:
    start = text.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]

        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]

    return None


def _validate(result: Any) -> None:
    if not isinstance(result, dict):
        raise LLMHumanizerError("Resposta estruturada não é um objeto JSON.")

    required = {"flow", "precondition", "observed_result", "messages", "data", "steps"}

    missing = required - set(result)
    if missing:
        raise LLMHumanizerError(
            f"Resposta estruturada incompleta. Campos ausentes: {', '.join(sorted(missing))}."
        )

    if (
        not isinstance(result["flow"], str)
        or not isinstance(result["precondition"], str)
        or not isinstance(result["observed_result"], str)
        or not isinstance(result["data"], str)
        or not isinstance(result["messages"], list)
        or not isinstance(result["steps"], list)
    ):
        raise LLMHumanizerError("Resposta estruturada com tipos inválidos.")

    if not all(isinstance(item, str) for item in result["messages"]):
        raise LLMHumanizerError("Resposta estruturada com mensagens inválidas.")

    for step in result["steps"]:
        if not isinstance(step, dict):
            raise LLMHumanizerError("Passo humanizado inválido.")

        required_step = {"number", "action", "data", "response"}
        missing_step = required_step - set(step)
        if missing_step:
            raise LLMHumanizerError("Passo humanizado incompleto.")

        if (
            not isinstance(step["number"], int)
            or not isinstance(step["action"], str)
            or not isinstance(step["data"], str)
            or not isinstance(step["response"], str)
        ):
            raise LLMHumanizerError("Passo humanizado com tipos inválidos.")
