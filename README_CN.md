# RepoPilot

[中文](README_CN.md) | [English](README.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![OpenAI Compatible](https://img.shields.io/badge/OpenAI-compatible-412991) ![Rich](https://img.shields.io/badge/Rich-terminal-0f766e) ![Pytest](https://img.shields.io/badge/tests-pytest-0a7ea4) ![License](https://img.shields.io/badge/license-MIT-green)

RepoPilot 是一个面向本地代码仓库的轻量级 AI Coding Agent。项目基于 Python 和 OpenAI 兼容 API 构建，提供代码理解、精确文件编辑、命令行验证、会话持久化、执行轨迹记录和本地任务评测等能力。

RepoPilot 聚焦真实仓库中的开发流程：配置模型端点，启动 CLI，描述开发任务，由 Agent 检查并修改文件，再通过 diff review 和测试命令确认变更后提交。

## 功能特点

- 支持交互式终端 REPL 和一次性 prompt 模式
- 支持 OpenAI 兼容接口，可通过 `OPENAI_BASE_URL` 使用自定义模型服务
- 可选 LiteLLM 模式，用于接入更多模型后端
- 内置文件读取、写入、搜索、glob、编辑、shell 命令和子任务工具
- 支持会话保存和恢复
- 支持长会话上下文压缩
- 一次性任务可输出 JSON 和 Markdown 运行轨迹
- 内置 YAML eval runner，用于本地 coding task 回归检查
- 使用 `.env` 管理本地配置，避免把 API key 写进代码

## 环境要求

- Python 3.10 或更高版本
- 一个兼容 OpenAI Chat Completions API 的模型服务
- 对应模型服务的 API key

本地开发推荐使用 Python 3.11。

## 安装

创建并激活 conda 环境：

```bash
conda create -n repopilot-dev python=3.11
conda activate repopilot-dev
```

以可编辑模式安装项目：

```bash
python -m pip install -e ".[dev,litellm,eval]"
```

创建本地环境变量文件：

```bash
cp .env.example .env
```

Windows PowerShell：

```powershell
Copy-Item .env.example .env
```

然后编辑 `.env`，填入自己的模型配置。真实 API key 只放在 `.env` 中，不要提交到 Git。

## 环境配置

RepoPilot 会读取系统环境变量；安装了 `python-dotenv` 后，也会自动读取当前项目中的 `.env` 文件。

常用变量：

| 变量 | 说明 |
| --- | --- |
| `OPENAI_API_KEY` | OpenAI 兼容接口的 API key |
| `OPENAI_BASE_URL` | 可选的自定义 API base URL |
| `REPOPILOT_MODEL` | 默认模型名称 |
| `REPOPILOT_PROVIDER` | `openai` 或 `litellm` |
| `REPOPILOT_API_KEY` | RepoPilot 专用 API key fallback |
| `REPOPILOT_BASE_URL` | RepoPilot 专用 base URL fallback |
| `REPOPILOT_MAX_TOKENS` | 最大输出 token 数 |
| `REPOPILOT_MAX_CONTEXT` | 上下文预算 |
| `REPOPILOT_TEMPERATURE` | 采样温度 |

OpenAI 兼容接口示例：

```env
OPENAI_API_KEY=your_api_key_here
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
REPOPILOT_MODEL=qwen3.6-plus
REPOPILOT_PROVIDER=openai
```

默认 OpenAI 接口示例：

```env
OPENAI_API_KEY=your_api_key_here
REPOPILOT_MODEL=gpt-4o
REPOPILOT_PROVIDER=openai
```

## 命令行使用

启动交互式会话：

```bash
repopilot
```

指定模型启动：

```bash
repopilot -m qwen3.6-plus
```

执行一次性任务后退出：

```bash
repopilot -p "检查失败的 import 并修复。"
```

恢复已保存会话：

```bash
repopilot -r session_20260529_173703_bfd6493e
```

为一次性任务写出运行轨迹：

```bash
repopilot -p "检查项目配置。" --trace-dir .repopilot/runs
```

常用 REPL 命令：

```text
/help          查看可用命令
/model         查看当前模型
/model <name>  在会话中切换模型
/tokens        查看 token 使用情况
/compact       压缩当前上下文
/diff          查看本次会话修改过的文件
/save          保存当前会话
/sessions      列出已保存会话
/reset         清空当前对话
quit           退出 REPL
```

## Eval Runner

RepoPilot 带有一个本地 eval 命令，可用于跑 YAML 定义的 coding task：

```bash
repopilot-eval eval/tasks/*.yaml --report eval-report.md
```

一个 eval task 可以定义初始文件、任务 prompt、测试命令和内容断言。生成的报告会包含通过率、耗时、token 使用量、工具调用次数和修改文件数量。

## 开发检查

运行测试：

```bash
python -m pytest -q
```

如果 Windows 临时目录权限导致 pytest 初始化失败，可以指定项目内临时目录：

```bash
python -m pytest -q --basetemp "pytest-tmp"
```

检查包导入和 CLI：

```bash
python -c "import repopilot; print(repopilot.__version__)"
repopilot --help
repopilot-eval --help
```

## 项目结构

```text
repopilot/
├── cli.py              CLI 入口、REPL 和命令
├── agent.py            Agent 循环和并行工具执行
├── llm.py              OpenAI 兼容客户端和 LiteLLM 模式
├── context.py          长会话上下文压缩
├── session.py          会话保存、列表和恢复
├── prompt.py           系统提示词组装
├── config.py           环境变量和 .env 配置
├── trace.py            JSON/Markdown 运行轨迹记录
├── eval.py             YAML 本地 eval runner
├── __main__.py         python -m repopilot 入口
└── tools/
    ├── bash.py         Shell 执行和工作目录跟踪
    ├── edit.py         搜索替换编辑和 diff
    ├── read.py         文件读取
    ├── write.py        文件写入
    ├── glob_tool.py    文件模式搜索
    ├── grep.py         内容搜索
    ├── agent.py        子任务执行
    └── base.py         工具接口
```

## License

MIT
