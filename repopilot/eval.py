"""Evaluation task loading and reporting helpers."""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from repopilot.agent import Agent
from repopilot.config import Config
from repopilot.llm import LLM, LiteLLM
from repopilot.trace import RunTrace


@dataclass(frozen=True)
class EvalTask:
    id: str
    prompt: str
    files: dict[str, str]
    test_command: str
    assert_contains: dict[str, list[str]] = field(default_factory=dict)
    assert_not_contains: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class EvalResult:
    task_id: str
    passed: bool
    duration_ms: int
    test_exit_code: int
    prompt_tokens: int
    completion_tokens: int
    tool_calls: int
    changed_files: int
    error: str = ""


def load_eval_task(path: str | Path) -> EvalTask:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("Install eval dependencies with: pip install 'repopilot[eval]'") from exc

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return EvalTask(
        id=data["id"],
        prompt=data["prompt"],
        files=data["files"],
        test_command=data["test_command"],
        assert_contains=_content_assertions(data.get("assert_contains")),
        assert_not_contains=_content_assertions(data.get("assert_not_contains")),
    )


def _content_assertions(data) -> dict[str, list[str]]:
    if not data:
        return {}
    return {
        str(path): [str(item) for item in items]
        for path, items in data.items()
    }


def _resolve_task_path(root: Path, relative_path: str) -> Path:
    root_resolved = root.resolve()
    path = (root / relative_path).resolve()
    if path == root_resolved or root_resolved not in path.parents:
        raise ValueError(f"Task file path escapes eval root: {relative_path}")
    return path


def _write_task_files(root: Path, files: dict[str, str]) -> None:
    for relative_path, content in files.items():
        path = _resolve_task_path(root, relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _snapshot_files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _changed_files(root: Path, initial_files: dict[str, bytes]) -> list[str]:
    current_files = _snapshot_files(root)
    file_names = sorted(set(initial_files) | set(current_files))
    return [
        file_name
        for file_name in file_names
        if initial_files.get(file_name) != current_files.get(file_name)
    ]


def _check_content_assertions(root: Path, task: EvalTask) -> list[str]:
    errors = []

    for relative_path, expected_texts in task.assert_contains.items():
        path = _resolve_task_path(root, relative_path)
        if not path.exists():
            errors.append(f"{relative_path}: assertion file not found")
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        for expected_text in expected_texts:
            if expected_text not in content:
                errors.append(f"{relative_path}: missing expected text {expected_text!r}")

    for relative_path, forbidden_texts in task.assert_not_contains.items():
        path = _resolve_task_path(root, relative_path)
        if not path.exists():
            errors.append(f"{relative_path}: assertion file not found")
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        for forbidden_text in forbidden_texts:
            if forbidden_text in content:
                errors.append(f"{relative_path}: forbidden text still present {forbidden_text!r}")

    return errors


def _result_from_trace(
    task_id: str,
    trace: RunTrace | None,
    passed: bool,
    test_exit_code: int,
    error: str = "",
) -> EvalResult:
    metrics = trace.metrics if trace is not None else {}
    return EvalResult(
        task_id=task_id,
        passed=passed,
        duration_ms=metrics.get("duration_ms", 0),
        test_exit_code=test_exit_code,
        prompt_tokens=metrics.get("prompt_tokens", 0),
        completion_tokens=metrics.get("completion_tokens", 0),
        tool_calls=metrics.get("tool_calls", 0),
        changed_files=metrics.get("changed_files", 0),
        error=error,
    )


def run_eval_task(task: EvalTask, agent_factory) -> EvalResult:
    trace: RunTrace | None = None
    original_cwd = Path.cwd()

    try:
        with tempfile.TemporaryDirectory(prefix=f"repopilot_eval_{task.id}_") as temp_dir:
            root = Path(temp_dir)
            try:
                _write_task_files(root, task.files)
                initial_files = _snapshot_files(root)

                try:
                    os.chdir(root)
                    agent = agent_factory()
                    trace = RunTrace.start(prompt=task.prompt, model=agent.llm.model)
                    response = agent.chat(task.prompt, trace=trace)
                finally:
                    os.chdir(original_cwd)

                changed_files = _changed_files(root, initial_files)
                trace.finish(
                    status="success",
                    response=response,
                    changed_files=changed_files,
                )

                completed = subprocess.run(
                    task.test_command,
                    shell=True,
                    cwd=root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                )
                assertion_errors = _check_content_assertions(root, task)
                return _result_from_trace(
                    task_id=task.id,
                    trace=trace,
                    passed=completed.returncode == 0 and not assertion_errors,
                    test_exit_code=completed.returncode,
                    error="\n".join(assertion_errors),
                )
            except Exception as exc:
                if trace is not None and trace.finished_at is None:
                    trace.finish(
                        status="error",
                        response="",
                        changed_files=_changed_files(root, initial_files),
                    )
                return _result_from_trace(
                    task_id=task.id,
                    trace=trace,
                    passed=False,
                    test_exit_code=-1,
                    error=str(exc),
                )
    except Exception as exc:
        return _result_from_trace(
            task_id=task.id,
            trace=trace,
            passed=False,
            test_exit_code=-1,
            error=str(exc),
        )
    finally:
        os.chdir(original_cwd)


def summarize_results(results: list[EvalResult]) -> dict[str, float | int]:
    if not results:
        return {
            "tasks": 0,
            "passed": 0,
            "success_rate": 0,
            "avg_duration_ms": 0,
            "avg_tool_calls": 0,
            "avg_prompt_tokens": 0,
            "avg_completion_tokens": 0,
        }

    task_count = len(results)
    passed = sum(1 for result in results if result.passed)
    return {
        "tasks": task_count,
        "passed": passed,
        "success_rate": passed / task_count,
        "avg_duration_ms": sum(result.duration_ms for result in results) / task_count,
        "avg_tool_calls": sum(result.tool_calls for result in results) / task_count,
        "avg_prompt_tokens": sum(result.prompt_tokens for result in results) / task_count,
        "avg_completion_tokens": sum(result.completion_tokens for result in results) / task_count,
    }


def _format_number(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def results_to_markdown(results: list[EvalResult]) -> str:
    summary = summarize_results(results)
    lines = [
        "# RepoPilot Eval Report",
        "",
        "## Summary",
        "",
        f"- Tasks: {summary['tasks']}",
        f"- Passed: {summary['passed']}",
        f"- Success rate: {summary['success_rate'] * 100:.2f}%",
        f"- Average duration ms: {_format_number(summary['avg_duration_ms'])}",
        f"- Average tool calls: {_format_number(summary['avg_tool_calls'])}",
        f"- Average prompt tokens: {_format_number(summary['avg_prompt_tokens'])}",
        f"- Average completion tokens: {_format_number(summary['avg_completion_tokens'])}",
        "",
        "## Results",
        "",
        "| Task | Passed | Duration ms | Tool calls | Prompt tokens | Completion tokens | Changed files |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for result in results:
        passed = "yes" if result.passed else "no"
        lines.append(
            f"| {result.task_id} | {passed} | {result.duration_ms} | "
            f"{result.tool_calls} | {result.prompt_tokens} | "
            f"{result.completion_tokens} | {result.changed_files} |"
        )
    lines.append("")
    return "\n".join(lines)


def _default_agent_factory(model: str | None = None):
    config = Config.from_env()
    if model:
        config.model = model

    def factory() -> Agent:
        llm_cls = LiteLLM if config.provider == "litellm" else LLM
        llm = llm_cls(
            model=config.model,
            api_key=config.api_key,
            base_url=config.base_url,
            temperature=config.temperature,
            max_tokens=config.max_tokens,
        )
        return Agent(llm=llm, max_context_tokens=config.max_context_tokens)

    return factory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="repopilot-eval",
        description="Run RepoPilot evaluation tasks and write a markdown report.",
    )
    parser.add_argument("tasks", nargs="+", help="Eval task YAML path")
    parser.add_argument("--model", help="Model name override")
    parser.add_argument(
        "--report",
        default="repopilot-eval-report.md",
        help="Markdown report path",
    )
    args = parser.parse_args(argv)

    agent_factory = _default_agent_factory(args.model)
    results = [
        run_eval_task(load_eval_task(task_path), agent_factory)
        for task_path in args.tasks
    ]
    report = results_to_markdown(results)
    Path(args.report).write_text(report, encoding="utf-8")
    print(report)
    return 0 if all(result.passed for result in results) else 1

