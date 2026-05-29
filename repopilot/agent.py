"""Core agent loop.

This is the heart of RepoPilot.  The pattern is simple:

    user message -> LLM (with tools) -> tool calls? -> execute -> loop
                                      -> text reply? -> return to user

It keeps looping until the LLM responds with plain text (no tool calls),
which means it's done working and ready to report back.
"""

import concurrent.futures
from dataclasses import dataclass

from .llm import LLM
from .tools import ALL_TOOLS
from .tools.base import Tool
from .tools.agent import AgentTool
from .prompt import system_prompt
from .context import ContextManager


@dataclass
class ToolResult:
    output: str
    success: bool


class Agent:
    def __init__(
        self,
        llm: LLM,
        tools: list[Tool] | None = None,
        max_context_tokens: int = 128_000,
        max_rounds: int = 50,
    ):
        self.llm = llm
        self.tools = tools if tools is not None else ALL_TOOLS
        self.messages: list[dict] = []
        self.context = ContextManager(max_tokens=max_context_tokens)
        self.max_rounds = max_rounds
        self._system = system_prompt(self.tools)

        # wire up sub-agent capability
        for t in self.tools:
            if isinstance(t, AgentTool):
                t._parent_agent = self

    def _full_messages(self) -> list[dict]:
        return [{"role": "system", "content": self._system}] + self.messages

    def _tool_schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools]

    def chat(self, user_input: str, on_token=None, on_tool=None, trace=None) -> str:
        """Process one user message. May involve multiple LLM/tool rounds."""
        self.messages.append({"role": "user", "content": user_input})
        self.context.maybe_compress(self.messages, self.llm)

        for _ in range(self.max_rounds):
            round_id = trace.start_round() if trace is not None else None
            resp = self.llm.chat(
                messages=self._full_messages(),
                tools=self._tool_schemas(),
                on_token=on_token,
            )
            if trace is not None:
                trace.finish_round(
                    round_id,
                    prompt_tokens=resp.prompt_tokens,
                    completion_tokens=resp.completion_tokens,
                )

            # no tool calls -> LLM is done, return text
            if not resp.tool_calls:
                self.messages.append(resp.message)
                return resp.content

            # tool calls -> execute in parallel when multiple calls are returned
            self.messages.append(resp.message)

            if len(resp.tool_calls) == 1:
                tc = resp.tool_calls[0]
                if on_tool:
                    on_tool(tc.name, tc.arguments)
                result = self._exec_tool(tc, trace=trace, round_id=round_id)
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result,
                })
            else:
                # parallel execution for multiple tool calls
                results = self._exec_tools_parallel(
                    resp.tool_calls,
                    on_tool,
                    trace=trace,
                    round_id=round_id,
                )
                for tc, result in zip(resp.tool_calls, results):
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    })

            # compress if tool outputs are big
            self.context.maybe_compress(self.messages, self.llm)

        return "(reached maximum tool-call rounds)"

    def _exec_tool(self, tc, trace=None, round_id=None, tool_trace_id=None) -> str:
        """Execute a single tool call, returning the result string."""
        if trace is not None and tool_trace_id is None:
            tool_trace_id = trace.start_tool_call(round_id, tc.name, tc.arguments)

        tool_result = self._exec_tool_untraced(tc)

        if trace is not None:
            trace.finish_tool_call(
                tool_trace_id,
                output=tool_result.output,
                success=tool_result.success,
            )
        return tool_result.output

    def _exec_tool_untraced(self, tc) -> ToolResult:
        tool = next((tool for tool in self.tools if tool.name == tc.name), None)
        if tool is None:
            return ToolResult(f"Error: unknown tool '{tc.name}'", False)
        try:
            return ToolResult(tool.execute(**tc.arguments), True)
        except TypeError as e:
            return ToolResult(f"Error: bad arguments for {tc.name}: {e}", False)
        except Exception as e:
            return ToolResult(f"Error executing {tc.name}: {e}", False)

    def _exec_tools_parallel(
        self,
        tool_calls,
        on_tool=None,
        trace=None,
        round_id=None,
    ) -> list[str]:
        """Run multiple tool calls concurrently using threads.

        When the model returns multiple tool calls at once, run them in
        parallel so independent repository operations do not block each other.
        """
        for tc in tool_calls:
            if on_tool:
                on_tool(tc.name, tc.arguments)

        tool_trace_ids = None
        if trace is not None:
            tool_trace_ids = [
                trace.start_tool_call(round_id, tc.name, tc.arguments)
                for tc in tool_calls
            ]

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [
                pool.submit(
                    self._exec_tool,
                    tc,
                    trace,
                    round_id,
                    tool_trace_ids[i] if tool_trace_ids is not None else None,
                )
                for i, tc in enumerate(tool_calls)
            ]
            return [f.result() for f in futures]

    def reset(self):
        """Clear conversation history."""
        self.messages.clear()

