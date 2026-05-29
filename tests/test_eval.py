import builtins
from pathlib import Path

import pytest

from repopilot.eval import (
    EvalResult,
    EvalTask,
    _write_task_files,
    load_eval_task,
    main,
    results_to_markdown,
    run_eval_task,
    summarize_results,
)


def test_load_eval_task(tmp_path):
    task_file = tmp_path / "task.yaml"
    task_file.write_text(
        """
id: fix_import
prompt: Fix the broken import.
files:
  main.py: |
    from utils import halper
    print(halper())
  utils.py: |
    def helper():
        return "ok"
test_command: python main.py
""",
        encoding="utf-8",
    )

    task = load_eval_task(task_file)

    assert task.id == "fix_import"
    assert task.prompt == "Fix the broken import."
    assert "main.py" in task.files
    assert task.test_command == "python main.py"


def test_load_eval_task_reads_content_assertions(tmp_path):
    task_file = tmp_path / "task.yaml"
    task_file.write_text(
        """
id: rename_variable
prompt: Rename old_name to new_name.
files:
  main.py: |
    old_name = "Tom"
    print(old_name)
test_command: python main.py
assert_contains:
  main.py:
    - new_name
assert_not_contains:
  main.py:
    - old_name
""",
        encoding="utf-8",
    )

    task = load_eval_task(task_file)

    assert task.assert_contains == {"main.py": ["new_name"]}
    assert task.assert_not_contains == {"main.py": ["old_name"]}


def test_load_eval_task_reports_missing_eval_dependency(tmp_path, monkeypatch):
    task_file = tmp_path / "task.yaml"
    task_file.write_text("id: task\n", encoding="utf-8")
    original_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "yaml":
            raise ImportError("No module named yaml")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(
        RuntimeError,
        match=r"Install eval dependencies with: pip install 'repopilot\[eval\]'",
    ):
        load_eval_task(task_file)


def test_write_task_files_rejects_parent_directory_escape(tmp_path):
    with pytest.raises(ValueError):
        _write_task_files(tmp_path, {"../leak.py": "x"})


def test_write_task_files_rejects_absolute_path(tmp_path):
    absolute_path = tmp_path.parent / "leak.py"

    with pytest.raises(ValueError):
        _write_task_files(tmp_path, {str(absolute_path): "x"})


class FakeEvalAgent:
    def __init__(self):
        self.llm = type("LLM", (), {"model": "fake-model"})()

    def chat(self, prompt, trace=None):
        import pathlib

        pathlib.Path("main.py").write_text('print("ok")\n', encoding="utf-8")
        return "fixed"


class FailingEvalAgent:
    def __init__(self):
        self.llm = type("LLM", (), {"model": "fake-model"})()

    def chat(self, prompt, trace=None):
        import pathlib

        pathlib.Path("main.py").write_text('print("partial")\n', encoding="utf-8")
        raise RuntimeError("agent failed")


class NoOpEvalAgent:
    def __init__(self):
        self.llm = type("LLM", (), {"model": "fake-model"})()

    def chat(self, prompt, trace=None):
        return "done"


def test_run_eval_task_with_fake_agent():
    task = EvalTask(
        id="fix_script",
        prompt="Fix script.",
        files={"main.py": 'print("bad")\n'},
        test_command="python main.py",
    )

    result = run_eval_task(task, agent_factory=lambda: FakeEvalAgent())

    assert result.task_id == "fix_script"
    assert result.passed is True
    assert result.test_exit_code == 0
    assert result.changed_files == 1


def test_run_eval_task_fails_when_content_assertions_do_not_match():
    task = EvalTask(
        id="rename_variable",
        prompt="Rename old_name to new_name.",
        files={"main.py": 'old_name = "Tom"\nprint(old_name)\n'},
        test_command="python main.py",
        assert_contains={"main.py": ["new_name"]},
        assert_not_contains={"main.py": ["old_name"]},
    )

    result = run_eval_task(task, agent_factory=lambda: NoOpEvalAgent())

    assert result.passed is False
    assert result.test_exit_code == 0
    assert "new_name" in result.error
    assert "old_name" in result.error


def test_run_eval_task_calls_agent_factory_from_eval_root():
    task = EvalTask(
        id="factory_cwd",
        prompt="Fix script.",
        files={"main.py": 'print("bad")\n'},
        test_command="python main.py",
    )
    original_cwd = Path.cwd()
    captured_cwd = None
    captured_main_exists = False

    def agent_factory():
        nonlocal captured_cwd, captured_main_exists
        captured_cwd = Path.cwd()
        captured_main_exists = (captured_cwd / "main.py").exists()
        return FakeEvalAgent()

    run_eval_task(task, agent_factory=agent_factory)

    assert captured_cwd is not None
    assert captured_cwd != original_cwd
    assert captured_main_exists is True
    assert Path.cwd() == original_cwd


def test_run_eval_task_reports_changed_files_on_agent_error():
    task = EvalTask(
        id="broken_agent",
        prompt="Fix script.",
        files={"main.py": 'print("bad")\n'},
        test_command="python main.py",
    )

    result = run_eval_task(task, agent_factory=lambda: FailingEvalAgent())

    assert result.passed is False
    assert result.test_exit_code == -1
    assert result.changed_files == 1
    assert result.error == "agent failed"


def test_run_eval_task_restores_cwd_after_agent_error():
    task = EvalTask(
        id="broken_agent",
        prompt="Fix script.",
        files={"main.py": 'print("bad")\n'},
        test_command="python main.py",
    )
    original_cwd = Path.cwd()

    run_eval_task(task, agent_factory=lambda: FailingEvalAgent())

    assert Path.cwd() == original_cwd


def test_summarize_results():
    results = [
        EvalResult("a", True, 1000, 0, 100, 20, 3, 1),
        EvalResult("b", False, 3000, 1, 200, 40, 5, 2, error="failed"),
    ]

    summary = summarize_results(results)

    assert summary["tasks"] == 2
    assert summary["passed"] == 1
    assert summary["success_rate"] == 0.5
    assert summary["avg_duration_ms"] == 2000
    assert summary["avg_tool_calls"] == 4


def test_summarize_results_empty():
    assert summarize_results([]) == {
        "tasks": 0,
        "passed": 0,
        "success_rate": 0,
        "avg_duration_ms": 0,
        "avg_tool_calls": 0,
        "avg_prompt_tokens": 0,
        "avg_completion_tokens": 0,
    }


def test_results_to_markdown_includes_summary_and_result_table():
    markdown = results_to_markdown(
        [
            EvalResult("a", True, 1000, 0, 100, 20, 3, 1),
            EvalResult("b", False, 3000, 1, 200, 40, 5, 2, error="failed"),
        ]
    )

    assert "# RepoPilot Eval Report" in markdown
    assert "- Tasks: 2" in markdown
    assert "- Passed: 1" in markdown
    assert "- Success rate: 50.00%" in markdown
    assert "| Task | Passed | Duration ms | Tool calls | Prompt tokens | Completion tokens | Changed files |" in markdown
    assert "| a | yes | 1000 | 3 | 100 | 20 | 1 |" in markdown
    assert "| b | no | 3000 | 5 | 200 | 40 | 2 |" in markdown


def test_main_runs_tasks_writes_report_and_returns_failure_status(tmp_path, monkeypatch, capsys):
    task_a = tmp_path / "a.yaml"
    task_b = tmp_path / "b.yaml"
    task_a.write_text("id: a\n", encoding="utf-8")
    task_b.write_text("id: b\n", encoding="utf-8")
    report_path = tmp_path / "report.md"
    loaded_paths = []
    factory_models = []
    ran_task_ids = []

    def fake_load_eval_task(path):
        loaded_paths.append(Path(path))
        return EvalTask(id=Path(path).stem, prompt="prompt", files={}, test_command="test")

    def fake_default_agent_factory(model=None):
        factory_models.append(model)
        return lambda: object()

    def fake_run_eval_task(task, agent_factory):
        ran_task_ids.append(task.id)
        agent_factory()
        return EvalResult(
            task.id,
            task.id == "a",
            1000,
            0 if task.id == "a" else 1,
            100,
            20,
            3,
            1,
        )

    monkeypatch.setattr("repopilot.eval.load_eval_task", fake_load_eval_task)
    monkeypatch.setattr("repopilot.eval._default_agent_factory", fake_default_agent_factory)
    monkeypatch.setattr("repopilot.eval.run_eval_task", fake_run_eval_task)

    exit_code = main([
        str(task_a),
        str(task_b),
        "--model",
        "test-model",
        "--report",
        str(report_path),
    ])

    assert exit_code == 1
    assert loaded_paths == [task_a, task_b]
    assert factory_models == ["test-model"]
    assert ran_task_ids == ["a", "b"]
    assert report_path.read_text(encoding="utf-8").startswith("# RepoPilot Eval Report")
    assert "# RepoPilot Eval Report" in capsys.readouterr().out

