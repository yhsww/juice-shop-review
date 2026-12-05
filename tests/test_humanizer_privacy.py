import json

from reporting import humanizer

SCENARIO = {"id": "CEN-X-01", "name": "n", "actor": "a", "flow": "f", "precondition": "p", "data": "d"}
SECRET = "SEGREDO-NAO-PODE-SAIR-123"


def _executions(tmp_path, name="exec"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "CEN-X-01.json").write_text(
        json.dumps({"scenario_id": "CEN-X-01", "status": "PASSED", "steps": [],
                    "final_visible_text": "ok", "messages": []}),
        encoding="utf-8",
    )
    (folder / "CEN-X-01.md").write_text(f"relatório bruto com {SECRET}", encoding="utf-8")
    (folder / "CEN-X-01_step_01.png").write_bytes(b"\x89PNG")
    return folder


def test_raw_reports_never_reach_the_llm(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(humanizer, "humanize", lambda payload: sent.append(payload) or {
        "flow": "f", "precondition": "p", "observed_result": "o", "messages": [], "data": "d", "steps": []})
    folder = _executions(tmp_path)
    execution = humanizer.load_execution(folder / "CEN-X-01.json")
    humanizer.humanize_scenario(SCENARIO, execution, tmp_path / "out", force=True)
    assert SECRET not in json.dumps(sent[0], ensure_ascii=False)
    assert "artifacts" not in sent[0]["execution"]
    assert ".png" not in json.dumps(sent[0])


def test_fingerprint_does_not_depend_on_the_machine_path(tmp_path, monkeypatch):
    monkeypatch.setattr(humanizer, "humanize", lambda payload: {
        "flow": "f", "precondition": "p", "observed_result": "o", "messages": [], "data": "d", "steps": []})
    saved = []
    for name in ("uma", "outra"):
        folder = _executions(tmp_path, name)
        out = tmp_path / f"saida-{name}"
        humanizer.humanize_scenario(SCENARIO, humanizer.load_execution(folder / "CEN-X-01.json"), out, force=True)
        saved.append(json.loads((out / "CEN-X-01.json").read_text(encoding="utf-8"))["fingerprint"])
    assert saved[0] == saved[1]


def test_saved_text_records_provider_and_model(tmp_path, monkeypatch):
    monkeypatch.setenv("REPORTING_LLM_PROVIDER", "claude")
    monkeypatch.setenv("CLAUDE_LLM_MODEL", "claude-sonnet-5")
    monkeypatch.setattr(humanizer, "humanize", lambda payload: {
        "flow": "f", "precondition": "p", "observed_result": "o", "messages": [], "data": "d", "steps": []})
    folder = _executions(tmp_path)
    humanizer.humanize_scenario(SCENARIO, humanizer.load_execution(folder / "CEN-X-01.json"),
                                tmp_path / "out", force=True)
    saved = json.loads((tmp_path / "out" / "CEN-X-01.json").read_text(encoding="utf-8"))
    assert saved["provider"] == "claude" and saved["model"] == "claude-sonnet-5"
    assert saved["prompt_sha"] and saved["generated_at"]
