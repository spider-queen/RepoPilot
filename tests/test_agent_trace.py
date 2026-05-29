from dataclasses import dataclass

from repopilot.agent import Agent
from repopilot.llm import LLMResponse, ToolCall
from repopilot.tools.base import Tool
from repopilot.trace import RunTrace


class EchoTool(Tool):
    name = "echo"
    description = "Echo text."
    parameters = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }

    def execute(self, text: str) -> str:
        return f"echo:{text}"


class NormalErrorTextTool(Tool):
    name = "normal_error_text"
    description = "Return normal text that starts with Error."
    parameters = {"type": "object", "properties": {}, "required": []}

    def execute(self) -> str:
        return "Error: this is normal output"


@dataclass
class FakeLLM:
    model: str = "fake-model"
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    tool_name: str = "echo"
    tool_arguments: dict | None = None
    final_content: str = "done"

    def __post_init__(self):
        self.calls = 0
        if self.tool_arguments is None:
            self.tool_arguments = {"text": "hello"}

    def chat(self, messages, tools=None, on_token=None):
        self.calls += 1
        if self.calls == 1:
            return LLMResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="tc_1",
                        name=self.tool_name,
                        arguments=self.tool_arguments,
                    )
                ],
                prompt_tokens=20,
                completion_tokens=5,
            )
        return LLMResponse(
            content=self.final_content,
            tool_calls=[],
            prompt_tokens=30,
            completion_tokens=10,
        )


def test_agent_records_rounds_and_tool_calls():
    llm = FakeLLM()
    trace = RunTrace.start(prompt="use echo", model=llm.model)
    agent = Agent(llm=llm, tools=[EchoTool()])

    response = agent.chat("use echo", trace=trace)
    trace.finish(status="success", response=response, changed_files=[])

    assert response == "done"
    assert trace.metrics["rounds"] == 2
    assert trace.metrics["tool_calls"] == 1
    assert trace.metrics["prompt_tokens"] == 50
    assert trace.metrics["completion_tokens"] == 15
    assert trace.rounds[0].tool_calls[0].name == "echo"
    assert trace.rounds[0].tool_calls[0].success is True


def test_agent_restricted_tools_do_not_fall_back_to_global_tools():
    llm = FakeLLM(
        tool_name="read_file",
        tool_arguments={"file_path": "pyproject.toml"},
    )
    trace = RunTrace.start(prompt="read file", model=llm.model)
    agent = Agent(llm=llm, tools=[EchoTool()])

    response = agent.chat("read file", trace=trace)

    assert response == "done"
    assert trace.rounds[0].tool_calls[0].name == "read_file"
    assert trace.rounds[0].tool_calls[0].success is False
    assert trace.rounds[0].tool_calls[0].output == "Error: unknown tool 'read_file'"


def test_agent_traces_tool_returning_error_text_as_success():
    llm = FakeLLM(tool_name="normal_error_text", tool_arguments={})
    trace = RunTrace.start(prompt="normal error text", model=llm.model)
    agent = Agent(llm=llm, tools=[NormalErrorTextTool()])

    response = agent.chat("normal error text", trace=trace)

    assert response == "done"
    assert trace.rounds[0].tool_calls[0].output == "Error: this is normal output"
    assert trace.rounds[0].tool_calls[0].success is True

