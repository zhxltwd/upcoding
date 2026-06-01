# -*- coding: utf-8 -*-
"""
Upcoding Agent - 记忆/上下文存储模块
管理对话历史、项目记忆、上下文窗口压缩
支持 JSON 文件持久化，内网无外部依赖
"""

import json
import os
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Dict, Optional, Any
from datetime import datetime


@dataclass
class Message:
    """单条对话消息"""
    role: str  # "user" | "assistant" | "system" | "tool"
    content: str
    timestamp: float = 0.0
    metadata: Optional[Dict[str, Any]] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None  # OpenAI function calling
    tool_call_id: Optional[str] = None  # OpenAI tool result

    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()
        if self.metadata is None:
            self.metadata = {}

    def to_dict(self) -> dict:
        result = {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "metadata": self.metadata or {},
        }
        if self.tool_calls is not None:
            result["tool_calls"] = self.tool_calls
        if self.tool_call_id is not None:
            result["tool_call_id"] = self.tool_call_id
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "Message":
        return cls(
            role=data["role"],
            content=data["content"],
            timestamp=data.get("timestamp", time.time()),
            metadata=data.get("metadata", {}),
            tool_calls=data.get("tool_calls"),
            tool_call_id=data.get("tool_call_id"),
        )

    def format_for_display(self) -> str:
        """格式化为可读的对话显示"""
        dt = datetime.fromtimestamp(self.timestamp).strftime("%H:%M:%S")
        role_emoji = {
            "user": "👤",
            "assistant": "🤖",
            "system": "⚙️",
            "tool": "🛠️",
        }.get(self.role, "❓")
        return f"[{dt}] {role_emoji} {self.role.upper()}:\n{self.content}\n"


class ConversationStore:
    """
    对话存储器

    功能：
    - 管理多轮对话历史
    - 自动维护上下文窗口大小
    - 支持对话摘要压缩
    - JSON 文件持久化
    """

    def __init__(
        self,
        storage_dir: str = "./memory_store",
        max_turns: int = 50,
        persist: bool = True,
        history_file: str = "conversation_history.json",
    ):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.max_turns = max_turns
        self.persist = persist
        self.history_file = self.storage_dir / history_file

        # 内存中的消息列表
        self.messages: List[Message] = []
        self.summaries: List[str] = []  # 历史摘要列表

        # 加载已有历史
        if self.persist:
            self._load_history()

    def add_message(self, role: str, content: str, metadata: Optional[Dict] = None,
                    tool_calls: Optional[List[Dict]] = None,
                    tool_call_id: Optional[str] = None) -> Message:
        """
        添加一条消息到对话历史

        Args:
            role: 消息角色
            content: 消息内容
            metadata: 额外元数据（如工具调用信息）
            tool_calls: OpenAI function calling 的 tool_calls
            tool_call_id: OpenAI function calling 的 tool_call_id
        """
        msg = Message(role=role, content=content, metadata=metadata,
                      tool_calls=tool_calls, tool_call_id=tool_call_id)
        self.messages.append(msg)

        # 维护窗口大小
        self._maintain_window()

        # 持久化
        if self.persist:
            self._save_history()

        return msg

    def add_user_message(self, content: str) -> Message:
        """添加用户消息"""
        return self.add_message("user", content)

    def add_assistant_message(self, content: str, metadata: Optional[Dict] = None) -> Message:
        """添加助手消息"""
        return self.add_message("assistant", content, metadata)

    def add_system_message(self, content: str) -> Message:
        """添加系统消息"""
        return self.add_message("system", content)

    def add_tool_result(self, tool_name: str, result: str, success: bool = True,
                        tool_call_id: Optional[str] = None) -> Message:
        """添加工具执行结果（支持 OpenAI function calling 的 tool_call_id）"""
        content = f"[工具: {tool_name}] 结果:\n{result}"
        return self.add_message("tool", content, metadata={
            "tool_name": tool_name,
            "success": success,
        }, tool_call_id=tool_call_id)

    def add_assistant_tool_calls(self, content: str, tool_calls: List[Dict]) -> Message:
        """添加包含 tool_calls 的助手消息（OpenAI function calling 格式）"""
        return self.add_message("assistant", content, tool_calls=tool_calls)

    def get_recent_messages(self, n: Optional[int] = None) -> List[Message]:
        """
        获取最近 N 条消息

        Args:
            n: 获取条数，None 表示全部

        Returns:
            消息列表（按时间顺序）
        """
        if n is None or n >= len(self.messages):
            return self.messages.copy()
        return self.messages[-n:].copy()

    def get_context_for_llm(
        self,
        system_prompt: str = "",
        max_messages: int = 20,
    ) -> List[Dict[str, Any]]:
        """
        获取格式化为 LLM 接口的上下文消息

        Args:
            system_prompt: 系统提示词
            max_messages: 最大消息数

        Returns:
            OpenAI 格式的消息列表 [{role, content, ...}, ...]
            支持 tool_calls 和 tool_call_id 字段（OpenAI function calling）
        """
        result = []

        # 系统提示词
        if system_prompt:
            result.append({"role": "system", "content": system_prompt})

        # 添加历史摘要（如果有）
        if self.summaries:
            summary_text = "\n\n".join(
                f"[历史摘要 {i+1}] {s}" for i, s in enumerate(self.summaries[-3:])
            )
            result.append({
                "role": "system",
                "content": f"以下是对话历史摘要:\n{summary_text}",
            })

        # 添加最近消息
        recent = self.get_recent_messages(max_messages)
        for msg in recent:
            entry = {"role": msg.role, "content": msg.content}

            # 保留 tool_calls（OpenAI function calling）
            if msg.tool_calls is not None:
                entry["tool_calls"] = msg.tool_calls

            # 保留 tool_call_id（OpenAI function calling）
            if msg.tool_call_id is not None:
                entry["tool_call_id"] = msg.tool_call_id

            result.append(entry)

        return result

    def clear(self) -> None:
        """清空对话历史"""
        self.messages = []
        self.summaries = []
        if self.persist and self.history_file.exists():
            self.history_file.unlink()

    def get_stats(self) -> Dict[str, Any]:
        """获取对话统计信息"""
        return {
            "total_messages": len(self.messages),
            "user_messages": sum(1 for m in self.messages if m.role == "user"),
            "assistant_messages": sum(1 for m in self.messages if m.role == "assistant"),
            "tool_calls": sum(1 for m in self.messages if m.role == "tool"),
            "summaries": len(self.summaries),
            "storage_file": str(self.history_file),
        }

    def _maintain_window(self) -> None:
        """维护上下文窗口大小，超出时进行摘要或删除"""
        # 简单策略：超过 max_turns 时，删除最旧的用户-助手对话对
        while len(self.messages) > self.max_turns:
            # 保留系统消息，删除最早的非系统消息
            for i, msg in enumerate(self.messages):
                if msg.role != "system":
                    removed = self.messages.pop(i)
                    # 如果是用户消息，尝试配对删除助手回复
                    if removed.role == "user" and i < len(self.messages):
                        if self.messages[i].role == "assistant":
                            self.messages.pop(i)
                    break

    def _save_history(self) -> None:
        """持久化对话历史到文件"""
        try:
            data = {
                "messages": [m.to_dict() for m in self.messages],
                "summaries": self.summaries,
                "saved_at": time.time(),
            }
            with open(self.history_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[警告] 对话历史保存失败: {e}")

    def _load_history(self) -> None:
        """从文件加载对话历史"""
        if not self.history_file.exists():
            return

        try:
            with open(self.history_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.messages = [Message.from_dict(m) for m in data.get("messages", [])]
            self.summaries = data.get("summaries", [])
        except Exception as e:
            print(f"[警告] 对话历史加载失败: {e}")


class ProjectMemory:
    """
    项目记忆存储

    存储项目级别的持久化信息：
    - 项目结构索引
    - 代码规范约定
    - 常用代码片段
    - 用户偏好设置
    """

    def __init__(self, storage_dir: str = "./memory_store"):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.memory_file = self.storage_dir / "project_memory.json"
        self._data: Dict[str, Any] = {}
        self._load()

    def get(self, key: str, default: Any = None) -> Any:
        """获取记忆项"""
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """设置记忆项"""
        self._data[key] = value
        self._save()

    def update(self, key: str, value: Any) -> None:
        """更新记忆项（字典则合并）"""
        if key in self._data and isinstance(self._data[key], dict) and isinstance(value, dict):
            self._data[key].update(value)
        else:
            self._data[key] = value
        self._save()

    def delete(self, key: str) -> None:
        """删除记忆项"""
        if key in self._data:
            del self._data[key]
            self._save()

    def keys(self) -> List[str]:
        """获取所有记忆键"""
        return list(self._data.keys())

    def _save(self) -> None:
        """持久化"""
        try:
            with open(self.memory_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[警告] 项目记忆保存失败: {e}")

    def _load(self) -> None:
        """加载"""
        if not self.memory_file.exists():
            return
        try:
            with open(self.memory_file, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except Exception as e:
            print(f"[警告] 项目记忆加载失败: {e}")
