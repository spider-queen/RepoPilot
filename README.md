# RepoPilot

[English](README.md) | [中文](README_CN.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![OpenAI Compatible](https://img.shields.io/badge/OpenAI-compatible-412991) ![Rich](https://img.shields.io/badge/Rich-terminal-0f766e) ![Pytest](https://img.shields.io/badge/tests-pytest-0a7ea4) ![License](https://img.shields.io/badge/license-MIT-green)

RepoPilot is a lightweight AI Coding Agent for local code repositories. Built with Python and an OpenAI-compatible API client, it provides a terminal workflow for code understanding, precise file edits, shell-based verification, session persistence, execution tracing, and local task evaluation.

The project focuses on a practical repository workflow: configure a model endpoint, start the CLI, describe a development task, let RepoPilot inspect and modify files, then review the diff and run checks before committing changes.

## Highlights

- Interactive terminal REPL and one-shot prompt mode
- OpenAI-compatible API support, including custom `OPENAI_BASE_URL`
- Optional LiteLLM provider mode for additional model backends
- Built-in tools for file reading, file writing, search, glob, editing, shell commands, and agent sub-tasks
- Session save and resume support
- Context compaction for longer conversations
- JSON and Markdown trace output for one-shot runs
- YAML-based local eval runner for regression-style coding tasks
- `.env` based configuration so API keys stay out of source code

## Requirements

- Python 3.10 or newer
- A model endpoint compatible with the OpenAI Chat Completions API
- An API key for the model provider you want to use

I use Python 3.11 during local development.

## Setup

Create and activate a conda environment:

```bash
conda create -n repopilot-dev python=3.11
conda activate repopilot-dev
```

Install the project in editable mode:

```bash
python -m pip install -e ".[dev,litellm,eval]"
```

Create a local environment file:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and add your own model configuration. Keep real keys in `.env`; do not commit that file.

## Configuration

RepoPilot reads configuration from environment variables and from `.env` when `python-dotenv` is installed.

Common variables:

| Variable | Description |
| --- | --- |
| `OPENAI_API_KEY` | API key for OpenAI-compatible endpoints |
| `OPENAI_BASE_URL` | Optional custom API base URL |
| `REPOPILOT_MODEL` | Default model name |
| `REPOPILOT_PROVIDER` | `openai` or `litellm` |
| `REPOPILOT_API_KEY` | RepoPilot-specific API key fallback |
| `REPOPILOT_BASE_URL` | RepoPilot-specific base URL fallback |
| `REPOPILOT_MAX_TOKENS` | Max completion tokens |
| `REPOPILOT_MAX_CONTEXT` | Context budget |
| `REPOPILOT_TEMPERATURE` | Sampling temperature |

Example for an OpenAI-compatible endpoint:

```env
OPENAI_API_KEY=your_api_key_here
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
REPOPILOT_MODEL=qwen3.6-plus
REPOPILOT_PROVIDER=openai
```

Example for the default OpenAI endpoint:

```env
OPENAI_API_KEY=your_api_key_here
REPOPILOT_MODEL=gpt-4o
REPOPILOT_PROVIDER=openai
```

## CLI Usage

Start an interactive session:

```bash
repopilot
```

Use a specific model:

```bash
repopilot -m qwen3.6-plus
```

Run a single task and exit:

```bash
repopilot -p "Find the failing import and fix it."
```

Resume a saved session:

```bash
repopilot -r session_20260529_173703_bfd6493e
```

Write trace artifacts for a one-shot run:

```bash
repopilot -p "Review the project configuration." --trace-dir .repopilot/runs
```

Useful REPL commands:

```text
/help          Show available commands
/model         Show the current model
/model <name>  Switch model during the session
/tokens        Show token usage
/compact       Compact conversation context
/diff          Show files changed during the session
/save          Save the current session
/sessions      List saved sessions
/reset         Clear the current conversation
quit           Exit the REPL
```

## Eval Runner

RepoPilot includes a small eval command for local coding tasks:

```bash
repopilot-eval eval/tasks/*.yaml --report eval-report.md
```

An eval task can define initial files, a prompt, a test command, and content assertions. The generated report includes pass rate, runtime, token usage, tool call count, and changed file count.

## Development Checks

Run the test suite:

```bash
python -m pytest -q
```

If Windows temporary directory permissions cause pytest setup errors, use a project-local temp directory:

```bash
python -m pytest -q --basetemp "pytest-tmp"
```

Check the package import and CLI:

```bash
python -c "import repopilot; print(repopilot.__version__)"
repopilot --help
repopilot-eval --help
```

## Project Layout

```text
repopilot/
├── cli.py              CLI entrypoint, REPL, and commands
├── agent.py            Agent loop and parallel tool execution
├── llm.py              OpenAI-compatible client and LiteLLM mode
├── context.py          Context compaction for long sessions
├── session.py          Session save, list, and resume
├── prompt.py           System prompt assembly
├── config.py           Environment and .env configuration
├── trace.py            JSON/Markdown run trace records
├── eval.py             YAML-based local eval runner
├── __main__.py         python -m repopilot entrypoint
└── tools/
    ├── bash.py         Shell execution and working-directory tracking
    ├── edit.py         Search/replace editing with diffs
    ├── read.py         File reading
    ├── write.py        File writing
    ├── glob_tool.py    File pattern search
    ├── grep.py         Content search
    ├── agent.py        Sub-agent task execution
    └── base.py         Tool interface
```

## License

MIT
