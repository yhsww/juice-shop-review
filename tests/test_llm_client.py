import json

import pytest

from reporting.llm import client

VALID = {
    "flow": "f", "precondition": "p", "observed_result": "o",
    "messages": ["m"], "data": "d",
    "steps": [{"number": 1, "action": "a", "data": "d", "response": "r"}],
}
PAYLOAD = {"catalog": {}, "execution": {}}


def _settings(name):
    return client.ProviderSettings(
        name=name, model="modelo-x", base_url="u", api_key="k", protocol=client.PROVIDERS[name][5]
    )


def _fake(responses, calls):
    def fake_request(**kwargs):
        calls.append(kwargs["use_schema"])
        return responses.pop(0)
    return fake_request


def test_openai_compatible_returns_parsed_dict(monkeypatch):
    calls = []
    fenced = "```json\n" + json.dumps(VALID) + "\n```"
    monkeypatch.setattr(client, "_request_openai_compatible", _fake([fenced], calls))
    result = client.run(PAYLOAD, _settings("openai"))
    assert result == VALID
    assert calls == [True]


def test_openai_compatible_retries_without_schema(monkeypatch):
    calls = []
    monkeypatch.setattr(client, "_request_openai_compatible",
                        _fake(["desculpe, não sei", json.dumps(VALID)], calls))
    assert client.run(PAYLOAD, _settings("groq")) == VALID
    assert calls == [True, False]


def test_openai_compatible_raises_controlled_error(monkeypatch):
    calls = []
    monkeypatch.setattr(client, "_request_openai_compatible", _fake(["x", "y"], calls))
    with pytest.raises(client.LLMHumanizerError, match="não retornou JSON válido"):
        client.run(PAYLOAD, _settings("gemini"))


# --- fluxo comum: Claude e demais provedores -------------------------------

from types import SimpleNamespace  # noqa: E402

import anthropic  # noqa: E402


def _claude_fake(monkeypatch, replies, calls):
    class FakeMessages:
        def create(self, **kwargs):
            calls.append(kwargs)
            item = replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=item)])

    class FakeAnthropic:
        def __init__(self, **_):
            self.messages = FakeMessages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeAnthropic)


def test_claude_uses_schema_then_falls_back_to_text_json(monkeypatch):
    calls = []
    _claude_fake(monkeypatch, ["desculpe", json.dumps(VALID)], calls)
    assert client.run(PAYLOAD, _settings("claude")) == VALID
    assert "output_config" in calls[0] and "output_config" not in calls[1]
    assert "RETORNE SOMENTE UM OBJETO JSON" in calls[1]["messages"][0]["content"]


@pytest.mark.parametrize("provider", sorted(client.PROVIDERS))
def test_no_provider_ever_receives_images(monkeypatch, provider):
    sent = []

    def anthropic_create(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(VALID))])

    def openai_create(**kwargs):
        sent.append(kwargs)
        message = SimpleNamespace(content=json.dumps(VALID))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda **_: SimpleNamespace(messages=SimpleNamespace(create=anthropic_create)))
    monkeypatch.setattr(client, "OpenAI", lambda **_: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=openai_create))))
    payload = {"catalog": {}, "execution": {"artifacts": {"screenshots": [__file__]}}}
    assert client.run(payload, _settings(provider)) == VALID
    messages = sent[0]["messages"]
    assert all(isinstance(message["content"], str) for message in messages)
    system = sent[0].get("system") or messages[0]["content"]
    assert "screenshot" not in system.lower()
    assert "image_url" not in json.dumps(sent[0], default=str)


def test_provider_errors_are_reported_the_same_way(monkeypatch):
    monkeypatch.setenv("REPORTING_LLM_PROVIDER", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    calls = []
    _claude_fake(monkeypatch, [RuntimeError("falha de rede")], calls)
    with pytest.raises(client.LLMHumanizerError, match=r"Falha ao consultar a LLM \(claude"):
        client.humanize(PAYLOAD)


def test_default_provider_is_claude(monkeypatch):
    monkeypatch.delenv("REPORTING_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert client.settings().name == "claude"


def test_model_is_resolved_without_api_key(monkeypatch):
    monkeypatch.setenv("REPORTING_LLM_PROVIDER", "claude")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CLAUDE_LLM_MODEL", "claude-sonnet-5")
    assert client.settings(require_key=False).model == "claude-sonnet-5"


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("REPORTING_LLM_PROVIDER", "nao-existe")
    with pytest.raises(client.LLMHumanizerError, match="inválido"):
        client.settings(require_key=False)
