import json

from repopilot.trace import RunTrace


def test_run_trace_records_tool_metrics():
    trace = RunTrace.start(prompt="fix the bug", model="fake-model")
    round_id = trace.start_round()
    trace.finish_round(round_id, prompt_tokens=100, completion_tokens=25)

    tool_id = trace.start_tool_call(
        round_id=round_id,
        name="read_file",
        arguments={"file_path": "main.py"},
    )
    trace.finish_tool_call(tool_id, output="ok", success=True)
    trace.finish(status="success", response="done", changed_files=["main.py"])

    data = trace.to_dict()

    assert data["prompt"] == "fix the bug"
    assert data["model"] == "fake-model"
    assert data["status"] == "success"
    assert data["metrics"]["rounds"] == 1
    assert data["metrics"]["tool_calls"] == 1
    assert data["metrics"]["prompt_tokens"] == 100
    assert data["metrics"]["completion_tokens"] == 25
    assert data["metrics"]["changed_files"] == 1
    assert data["rounds"][0]["tool_calls"][0]["name"] == "read_file"


def test_run_trace_json_is_valid():
    trace = RunTrace.start(prompt="hello", model="fake-model")
    trace.finish(status="success", response="world")

    parsed = json.loads(trace.to_json())

    assert parsed["prompt"] == "hello"
    assert parsed["response"] == "world"


def test_run_trace_tool_ids_are_unique_across_rounds():
    trace = RunTrace.start(prompt="fix the bug", model="fake-model")
    first_round_id = trace.start_round()
    second_round_id = trace.start_round()

    trace.start_tool_call(
        round_id=first_round_id,
        name="read_file",
        arguments={"file_path": "first.py"},
    )
    second_tool_id = trace.start_tool_call(
        round_id=second_round_id,
        name="read_file",
        arguments={"file_path": "second.py"},
    )

    trace.finish_tool_call(second_tool_id, output="second", success=True)

    data = trace.to_dict()
    first_tool_call = data["rounds"][0]["tool_calls"][0]
    second_tool_call = data["rounds"][1]["tool_calls"][0]

    assert first_tool_call["success"] is None
    assert first_tool_call["output"] == ""
    assert second_tool_call["success"] is True
    assert second_tool_call["output"] == "second"


def test_run_trace_snapshots_tool_call_arguments():
    trace = RunTrace.start(prompt="fix the bug", model="fake-model")
    round_id = trace.start_round()
    arguments = {"file_path": "main.py"}

    trace.start_tool_call(
        round_id=round_id,
        name="read_file",
        arguments=arguments,
    )
    arguments["file_path"] = "changed.py"

    data = trace.to_dict()

    assert data["rounds"][0]["tool_calls"][0]["arguments"] == {
        "file_path": "main.py"
    }


def test_run_trace_snapshots_changed_files():
    trace = RunTrace.start(prompt="fix the bug", model="fake-model")
    changed_files = ["main.py"]

    trace.finish(status="success", response="done", changed_files=changed_files)
    changed_files.append("changed.py")

    data = trace.to_dict()

    assert data["changed_files"] == ["main.py"]
    assert data["metrics"]["changed_files"] == 1


def test_run_trace_markdown_contains_key_metrics():
    trace = RunTrace.start(prompt="hello", model="fake-model")
    round_id = trace.start_round()
    trace.finish_round(round_id, prompt_tokens=10, completion_tokens=5)
    trace.finish(status="success", response="done", changed_files=["a.py", "b.py"])

    md = trace.to_markdown()

    assert "# RepoPilot Run Trace" in md
    assert "Status: success" in md
    assert "Model: fake-model" in md
    assert "Prompt tokens: 10" in md
    assert "Completion tokens: 5" in md
    assert "Changed files: 2" in md

