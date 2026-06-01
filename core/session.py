# -*- coding: utf-8 -*-
"""
Upcoding Agent - 会话管理模块
管理单次会话的状态：配置、工具、记忆、日志
提供会话级别的上下文隔离
"""

import platform
import sys
from typing import Optional, Dict, Any

from core.config import AgentConfig, ConfigManager
from memory.memory_store import ConversationStore, ProjectMemory
from utils.logger import AgentLogger
from utils.security import SecurityChecker


class AgentSession:
    """
    Agent 会话

    每个会话包含：
    - 独立配置
    - 对话历史
    - 项目记忆
    - 安全校验器
    - 日志记录器

    会话之间互不干扰，支持多会话并发
    """

    def __init__(self, config: Optional[AgentConfig] = None, config_path: Optional[str] = None):
        """
        初始化会话

        Args:
            config: 直接传入配置对象（优先）
            config_path: 配置文件路径
        """
        # 加载配置
        if config:
            self.config = config
        else:
            self.config = ConfigManager(config_path).load()

        # 初始化日志
        self.logger = AgentLogger(
            name=self.config.name,
            log_dir=self.config.log_dir,
            level=0 if self.config.debug else 20,  # DEBUG=10, INFO=20
        )
        self.logger.info(f"会话初始化: {self.config.name} v{self.config.version}")

        # 初始化安全校验器
        self.security = SecurityChecker(
            allowed_roots=self.config.security.allowed_roots,
            custom_blocked_commands=set(self.config.security.blocked_commands),
            strict_mode=self.config.security.strict_mode,
        )

        # 初始化对话存储
        self.conversation = ConversationStore(
            storage_dir=self.config.memory.memory_dir,
            max_turns=self.config.memory.max_context_turns,
            persist=self.config.memory.persist_history,
            history_file=self.config.memory.history_file,
        )

        # 初始化项目记忆
        self.project_memory = ProjectMemory(
            storage_dir=self.config.memory.memory_dir,
        )

        # 会话元数据
        self.metadata: Dict[str, Any] = {
            "session_id": id(self),
            "os": platform.system(),
            "os_version": platform.version(),
            "python_version": platform.python_version(),
            "machine": platform.machine(),
            "started_at": None,
        }

        self.logger.info("会话组件初始化完成")
        self.logger.info(f"  - 项目根目录: {self.config.project_root}")
        self.logger.info(f"  - 允许访问: {self.config.security.allowed_roots}")
        self.logger.info(f"  - 对话持久化: {self.config.memory.persist_history}")

    def get_system_info(self) -> Dict[str, str]:
        """获取系统信息（用于提示词）"""
        return {
            "os_info": f"{self.metadata['os']} {self.metadata['os_version']}",
            "python_version": self.metadata["python_version"],
            "project_root": self.config.project_root,
            "version": self.config.version,
            "allowed_roots": self.config.security.allowed_roots,
        }

    def get_stats(self) -> Dict[str, Any]:
        """获取会话统计信息"""
        return {
            "config": {
                "name": self.config.name,
                "version": self.config.version,
                "llm_backend": self.config.llm.backend,
                "llm_model": self.config.llm.model,
            },
            "conversation": self.conversation.get_stats(),
            "memory_keys": self.project_memory.keys(),
            "system": self.metadata,
        }

    def clear_conversation(self) -> None:
        """清空对话历史"""
        self.conversation.clear()
        self.logger.info("对话历史已清空")

    def save_config(self) -> None:
        """保存当前配置"""
        ConfigManager().save(self.config)
        self.logger.info("配置已保存")

    def __enter__(self):
        """上下文管理器入口"""
        import time
        self.metadata["started_at"] = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        if exc_type:
            self.logger.error(f"会话异常退出: {exc_type.__name__}: {exc_val}")
        else:
            self.logger.info("会话正常结束")
