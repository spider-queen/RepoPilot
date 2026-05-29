"""Serializable trace models for RepoPilot runs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4


def _now() -> datetime:
    return datetime.now()


def _duration_ms(started_at: datetime, finished_at: datetime | None = None) -> int:
    end = finished_at or _now()
    return int((end - started_at).total_seconds() * 1000)


@dataclass
class ToolCallTrace:
    id: str
    round_id: str
    name: str
    arguments: dict[str, Any]
    started_at: datetime = field(default_factory=_now)
    finished_at: datetime | None = None
    success: bool | None = None
    output: str = ""

    @property
    def output_chars(self) -> int:
        return len(self.output)

    @property
    def duration_ms(self) -> int:
        return _duration_ms(self.started_at, self.finished_at)

    def finish(self, output: str, success: bool) -> None:
        self.output = output
        self.success = success
        self.finished_at = _now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "round_id": self.round_id,
            "name": self.name,
            "arguments": self.arguments,
            "success": self.success,
            "output": self.output,
            "output_chars": self.output_chars,
            "duration_ms": self.duration_ms,
        }


@dataclass
class LLMRoundTrace:
    """Trace for one LLM request; child tool calls are timed separately."""

    id: str
    started_at: datetime = field(default_factory=_now)
    finished_at: datetime | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tool_calls: list[ToolCallTrace] = field(default_factory=list)

    @property
    def duration_ms(self) -> int:
        return _duration_ms(self.started_at, self.finished_at)

    def finish(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.finished_at = _now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "duration_ms": self.duration_ms,
            "tool_calls": [tool_call.to_dict() for tool_call in self.tool_calls],
        }


@dataclass
class RunTrace:
    id: str
    prompt: str
    model: str
    started_at: datetime = field(default_factory=_now)
    finished_at: datetime | None = None
    status: str | None = None
    response: str = ""
    changed_files: list[str] = field(default_factory=list)
    rounds: list[LLMRoundTrace] = field(default_factory=list)

    @classmethod
    def start(cls, prompt: str, model: str) -> "RunTrace":
        timestamp = _now().strftime("%Y%m%d_%H%M%S")
        suffix = uuid4().hex[:8]
        return cls(id=f"run_{timestamp}_{suffix}", prompt=prompt, model=model)

    def start_round(self) -> str:
        round_id = f"round_{len(self.rounds) + 1}"
        self.rounds.append(LLMRoundTrace(id=round_id))
        return round_id

    def finish_round(
        self,
        round_id: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> None:
        self._round_by_id(round_id).finish(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    def start_tool_call(
        self,
        round_id: str,
        name: str,
        arguments: dict[str, Any],
    ) -> str:
        llm_round = self._round_by_id(round_id)
        tool_count = sum(len(round_trace.tool_calls) for round_trace in self.rounds)
        tool_id = f"tool_{tool_count + 1}"
        llm_round.tool_calls.append(
            ToolCallTrace(
                id=tool_id,
                round_id=round_id,
                name=name,
                arguments=dict(arguments),
            )
        )
        return tool_id

    def finish_tool_call(self, tool_id: str, output: str, success: bool) -> None:
        self._tool_call_by_id(tool_id).finish(output=output, success=success)

    def finish(
        self,
        status: str,
        response: str,
        changed_files: list[str] | None = None,
    ) -> None:
        self.status = status
        self.response = response
        self.changed_files = list(changed_files or [])
        self.finished_at = _now()

    @property
    def metrics(self) -> dict[str, int]:
        tool_calls = [
            tool_call for llm_round in self.rounds for tool_call in llm_round.tool_calls
        ]
        return {
            "duration_ms": _duration_ms(self.started_at, self.finished_at),
            "rounds": len(self.rounds),
            "tool_calls": len(tool_calls),
            "failed_tool_calls": sum(
                1 for tool_call in tool_calls if tool_call.success is False
            ),
            "prompt_tokens": sum(llm_round.prompt_tokens for llm_round in self.rounds),
            "completion_tokens": sum(
                llm_round.completion_tokens for llm_round in self.rounds
            ),
            "changed_files": len(self.changed_files),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "model": self.model,
            "status": self.status,
            "response": self.response,
            "changed_files": self.changed_files,
            "metrics": self.metrics,
            "rounds": [llm_round.to_dict() for llm_round in self.rounds],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    def to_markdown(self) -> str:
        metrics = self.metrics
        return "\n".join(
            [
                "# RepoPilot Run Trace",
                "",
                f"Status: {self.status}",
                f"Model: {self.model}",
                f"Prompt tokens: {metrics['prompt_tokens']}",
                f"Completion tokens: {metrics['completion_tokens']}",
                f"Changed files: {metrics['changed_files']}",
            ]
        )

    def _round_by_id(self, round_id: str) -> LLMRoundTrace:
        for llm_round in self.rounds:
            if llm_round.id == round_id:
                return llm_round
        raise ValueError(f"Unknown round id: {round_id}")

    def _tool_call_by_id(self, tool_id: str) -> ToolCallTrace:
        for llm_round in self.rounds:
            for tool_call in llm_round.tool_calls:
                if tool_call.id == tool_id:
                    return tool_call
        raise ValueError(f"Unknown tool call id: {tool_id}")

