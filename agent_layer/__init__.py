"""统一 Agent 适配层的协议与注册表（设计见 docs/agent-adapter-design.md §3）。

只定协议，不含具体 agent 实现；实现见 agent_layer/adapters.py。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Iterator, Literal, Protocol, runtime_checkable

Permission = Literal["read-only", "workspace-write", "danger-full-access"]


class AgentNotFound(RuntimeError):
    """请求的 agent 没有安装 / 不在 PATH 上。"""


@dataclass(frozen=True)
class TurnRequest:
    prompt: str
    workspace: Path
    model: str | None = None
    system_extra: str = ""
    attachments: list[str] = field(default_factory=list)
    permission: Permission = "workspace-write"
    timeout_s: int = 1800


@dataclass(frozen=True)
class Detection:
    agent_id: str
    version: str
    executable: str
    config_home: Path


@dataclass(frozen=True)
class Event:
    type: str  # turn.started / text.delta / thinking.delta / tool.call / tool.result / turn.completed / error
    turn: str
    data: dict

    def as_dict(self) -> dict:
        return {"type": self.type, "turn": self.turn, **self.data}


@runtime_checkable
class AgentAdapter(Protocol):
    id: ClassVar[str]

    def detect(self) -> Detection | None: ...
    def capabilities(self) -> frozenset[str]: ...
    def prepare(self, workspace: Path, *, mcp_url: str | None = None) -> list[Path]: ...
    def run(self, req: TurnRequest) -> Iterator[Event]: ...
    def cancel(self, turn_id: str) -> None: ...


REGISTRY: dict[str, type] = {}


def register(cls: type) -> type:
    REGISTRY[cls.id] = cls
    return cls


def instantiate(agent_id: str) -> AgentAdapter:
    cls = REGISTRY.get(agent_id)
    if cls is None:
        raise AgentNotFound(f"未知 agent：{agent_id}（已注册：{', '.join(sorted(REGISTRY))}）")
    return cls()


def resolve(agent_id: str) -> AgentAdapter:
    """拿到一个**确实装了**的适配器；没装就抛 AgentNotFound，不返回半残对象。"""
    adapter = instantiate(agent_id)
    if adapter.detect() is None:
        raise AgentNotFound(f"{agent_id} 没有安装或不在 PATH 上")
    return adapter


def available() -> list[Detection]:
    found = []
    for agent_id, cls in REGISTRY.items():
        try:
            det = cls().detect()
        except Exception:
            det = None
        if det:
            found.append(det)
    return sorted(found, key=lambda d: d.agent_id)
