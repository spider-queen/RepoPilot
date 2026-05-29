import json
import sys
from types import SimpleNamespace

import pytest

from repopilot.cli import _parse_args, _repl, _run_once, _write_trace_artifacts
from repopilot.trace import RunTrace


def test_write_trace_artifacts(tmp_path):
    trace = RunTrace.start(prompt="hello", model="fake-model")
    trace.finish(status="success", response="done")

    json_path, md_path = _write_trace_artifacts(trace, tmp_path)

    assert json_path.exists()
    assert md_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["status"] == "success"
    assert "Status: success" in md_path.read_text(encoding="utf-8")


def test_write_trace_artifacts_uses_utf8(tmp_path, monkeypatch):
    trace = RunTrace.start(prompt="hello 你好", model="fake-model-🚀")
    trace.finish(status="success", response="done 完成")
    write_encodings = []
    original_write_text = type(tmp_path).write_text

    def spy_write_text(self, data, encoding=None, errors=None, newline=None):
        write_encodings.append(encoding)
        return original_write_text(
            self,
            data,
            encoding=encoding,
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(type(tmp_path), "write_text", spy_write_text)

    json_path, md_path = _write_trace_artifacts(trace, tmp_path)

    assert write_encodings == ["utf-8", "utf-8"]
    assert json.loads(json_path.read_text(encoding="utf-8"))["response"] == "done 完成"
    assert "fake-model-🚀" in md_path.read_text(encoding="utf-8")


def test_parse_args_accepts_trace_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys,
        "argv",
        ["repopilot", "--trace-dir", str(tmp_path), "-p", "hello"],
    )

    args = _parse_args()

    assert args.trace_dir == str(tmp_path)


def test_run_once_writes_success_trace_with_changed_files(tmp_path, monkeypatch):
    class FakeLLM:
        model = "fake-model"

    class FakeAgent:
        llm = FakeLLM()

        def chat(self, prompt, on_token=None, on_tool=None, trace=None):
            assert prompt == "hello"
            assert trace is not None
            return "done"

    monkeypatch.setattr(
        "repopilot.cli._changed_files",
        {"z.py", "a.py"},
    )

    _run_once(FakeAgent(), "hello", trace_dir=tmp_path)

    trace_file = next(tmp_path.glob("*.json"))
    data = json.loads(trace_file.read_text(encoding="utf-8"))
    assert data["status"] == "success"
    assert data["response"] == "done"
    assert data["changed_files"] == ["a.py", "z.py"]


def test_run_once_writes_error_trace_and_reraises(tmp_path):
    class FakeLLM:
        model = "fake-model"

    class FakeAgent:
        llm = FakeLLM()

        def chat(self, prompt, on_token=None, on_tool=None, trace=None):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        _run_once(FakeAgent(), "hello", trace_dir=tmp_path)

    trace_file = next(tmp_path.glob("*.json"))
    data = json.loads(trace_file.read_text(encoding="utf-8"))
    assert data["status"] == "error"
    assert data["response"] == "boom"


def test_run_once_preserves_agent_exception_when_trace_write_fails(monkeypatch, tmp_path):
    class FakeLLM:
        model = "fake-model"

    class FakeAgent:
        llm = FakeLLM()

        def chat(self, prompt, on_token=None, on_tool=None, trace=None):
            raise RuntimeError("boom")

    def fail_write(trace, trace_dir):
        raise OSError("trace write failed")

    monkeypatch.setattr("repopilot.cli._write_trace_artifacts", fail_write)

    with pytest.raises(RuntimeError, match="boom"):
        _run_once(FakeAgent(), "hello", trace_dir=tmp_path)


def test_repl_writes_trace_for_each_interactive_prompt(tmp_path, monkeypatch):
    class FakeLLM:
        model = "fake-model"
        total_prompt_tokens = 0
        total_completion_tokens = 0
        estimated_cost = None

    class FakeAgent:
        llm = FakeLLM()

        def __init__(self):
            self.prompts = []

        def chat(self, prompt, on_token=None, on_tool=None, trace=None):
            assert trace is not None
            self.prompts.append(prompt)
            if prompt == "first":
                trace_round = trace.start_round()
                trace.finish_round(trace_round, prompt_tokens=10, completion_tokens=2)
                monkeypatch.setattr("repopilot.cli._changed_files", {"a.py"})
            if prompt == "second":
                trace_round = trace.start_round()
                trace.finish_round(trace_round, prompt_tokens=20, completion_tokens=4)
                monkeypatch.setattr("repopilot.cli._changed_files", {"a.py", "b.py"})
            return f"done {prompt}"

    inputs = iter(["first", "second", "quit"])
    monkeypatch.setattr("repopilot.cli.pt_prompt", lambda *args, **kwargs: next(inputs))
    monkeypatch.setattr("repopilot.cli._changed_files", set())
    agent = FakeAgent()

    _repl(
        agent,
        SimpleNamespace(model="fake-model", base_url=None),
        trace_dir=tmp_path,
    )

    traces = sorted(tmp_path.glob("*.json"))
    assert len(traces) == 2
    by_prompt = {}
    for path in traces:
        data = json.loads(path.read_text(encoding="utf-8"))
        by_prompt[data["prompt"]] = data
    first = by_prompt["first"]
    second = by_prompt["second"]
    assert [first["prompt"], second["prompt"]] == ["first", "second"]
    assert first["changed_files"] == ["a.py"]
    assert second["changed_files"] == ["b.py"]

