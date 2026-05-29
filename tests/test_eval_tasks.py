from pathlib import Path

from repopilot.eval import load_eval_task


def test_seed_eval_tasks_load():
    task_paths = sorted(Path("eval/tasks").glob("*.yaml"))

    assert [path.name for path in task_paths] == [
        "add_cli_flag.yaml",
        "add_unit_test.yaml",
        "fix_import.yaml",
        "fix_off_by_one.yaml",
        "fix_path_join.yaml",
    ]

    for task_path in task_paths:
        task = load_eval_task(task_path)

        assert task.id == task_path.stem
        assert task.prompt
        assert task.files
        assert task.test_command

