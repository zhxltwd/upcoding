# -*- coding: utf-8 -*-
"""
Upcoding Agent - 配置管理模块
统一管理所有配置项，支持从配置文件、环境变量、默认值三级加载
适配内网环境，所有外部依赖均可配置为本地/内网地址
"""

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Any


@dataclass
class LLMConfig:
    """LLM 配置：支持多种后端（Ollama、vLLM、本地 API 等）"""

    # 后端类型: "ollama" | "openai_compatible" | "local" | "none"
    backend: str = "ollama"

    # API 基础地址（内网地址）
    base_url: str = "http://localhost:11434"

    # 模型名称
    model: str = "qwen2.5-coder:14b"

    # API Key（如需要）
    api_key: Optional[str] = None

    # 生成参数
    temperature: float = 0.2
    max_tokens: int = 4096
    top_p: float = 0.9

    # 系统提示词文件路径
    system_prompt_file: Optional[str] = None

    # 是否启用流式输出
    stream: bool = True

    # 请求超时（秒）
    timeout: int = 120

    # API 版本路径（OpenAI 兼容服务用，默认 v1；智谱 AI 等已含版本的路径设为空字符串）
    api_version: str = "v1"


@dataclass
class SecurityConfig:
    """安全配置"""

    # 严格模式
    strict_mode: bool = True

    # 允许访问的根目录（白名单）
    allowed_roots: List[str] = field(default_factory=list)

    # 自定义命令黑名单
    blocked_commands: List[str] = field(default_factory=list)

    # 代码执行沙箱超时（秒）
    code_timeout: int = 60

    # 单次代码执行最大内存（MB）
    max_memory_mb: int = 512

    # 最大文件读取大小（MB）
    max_file_size_mb: float = 50.0


@dataclass
class ToolConfig:
    """工具配置"""

    # Python 解释器路径（默认使用当前环境）
    python_executable: str = "python"

    # pip 配置：内网源地址
    pip_index_url: Optional[str] = None
    pip_trusted_host: Optional[str] = None

    # 额外 pip 参数
    pip_extra_args: List[str] = field(default_factory=list)

    # 是否启用文件搜索工具（需要 ripgrep）
    enable_ripgrep: bool = True

    # ripgrep 可执行文件路径
    ripgrep_path: str = "rg"

    # 是否启用 git 工具
    enable_git: bool = True


@dataclass
class GitConfig:
    """Git 版本管理配置：所有 Git 相关参数均可在此统一修改"""

    # Git 用户名（用于 git config user.name）
    user_name: str = "Upcoding Agent"

    # Git 邮箱（用于 git config user.email）
    user_email: str = "agent@upcoding.local"

    # Git 密码/Token（用于远程仓库认证，不硬编码在命令中）
    password: str = ""

    # 远程仓库名称（默认 origin）
    remote_name: str = "origin"

    # 远程仓库地址（如 https://github.com/user/repo.git）
    remote_url: str = ""

    # 默认分支名（用于 git init -b）
    default_branch: str = "main"

    # 是否允许 push 操作（严格模式，默认禁止）
    allow_push: bool = False


@dataclass
class MemoryConfig:
    """记忆/上下文配置"""

    # 记忆存储目录
    memory_dir: str = "./memory_store"

    # 最大上下文轮数
    max_context_turns: int = 50

    # 是否持久化对话历史
    persist_history: bool = True

    # 对话历史文件
    history_file: str = "conversation_history.json"

    # 摘要触发阈值（超过此轮数自动摘要）
    summarize_threshold: int = 30


@dataclass
class AgentConfig:
    """Agent 主配置"""

    # Agent 名称
    name: str = "Upcoding"

    # 版本号
    version: str = "0.1.0"

    # 项目根目录
    project_root: str = "."

    # 日志目录
    log_dir: str = "./logs"

    # 调试模式
    debug: bool = False

    # LLM 配置
    llm: LLMConfig = field(default_factory=LLMConfig)

    # 安全配置
    security: SecurityConfig = field(default_factory=SecurityConfig)

    # 工具配置
    tools: ToolConfig = field(default_factory=ToolConfig)

    # 记忆配置
    memory: MemoryConfig = field(default_factory=MemoryConfig)

    # Git 版本管理配置
    git: GitConfig = field(default_factory=GitConfig)

    # 自定义键值对（扩展用）
    extra: Dict[str, Any] = field(default_factory=dict)


class ConfigManager:
    """
    配置管理器

    加载优先级（从高到低）：
    1. 代码中直接设置
    2. 环境变量（UPCODING_* 前缀）
    3. 配置文件（config.json）
    4. 默认值
    """

    # 默认配置文件名
    CONFIG_FILE = "config.json"

    def __init__(self, config_path: Optional[str] = None):
        self.config_path = config_path or self.CONFIG_FILE
        self._config: Optional[AgentConfig] = None

    def load(self) -> AgentConfig:
        """加载配置（支持配置文件 + 环境变量覆盖）"""
        # 1. 从默认配置开始
        config = AgentConfig()

        # 2. 尝试加载配置文件
        config_file_path = Path(self.config_path)
        if config_file_path.exists():
            try:
                with open(config_file_path, "r", encoding="utf-8") as f:
                    file_data = json.load(f)
                config = self._merge_dict_into_config(config, file_data)
            except Exception as e:
                print(f"[警告] 配置文件加载失败，使用默认配置: {e}")

        # 3. 环境变量覆盖（UPCODING_* 前缀）
        config = self._apply_env_overrides(config)

        # 4. 确保路径是绝对路径
        config.project_root = str(Path(config.project_root).resolve())
        config.log_dir = str(Path(config.log_dir).resolve())
        config.memory.memory_dir = str(Path(config.memory.memory_dir).resolve())

        # 如果没有设置 allowed_roots，默认只允许项目目录
        if not config.security.allowed_roots:
            config.security.allowed_roots = [config.project_root]

        self._config = config
        return config

    def save(self, config: Optional[AgentConfig] = None) -> None:
        """保存配置到文件"""
        cfg = config or self._config
        if cfg is None:
            raise ValueError("没有可保存的配置")

        data = asdict(cfg)
        config_file_path = Path(self.config_path)
        config_file_path.parent.mkdir(parents=True, exist_ok=True)

        with open(config_file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def get(self) -> AgentConfig:
        """获取当前配置（如未加载则自动加载）"""
        if self._config is None:
            return self.load()
        return self._config

    def _merge_dict_into_config(self, config: AgentConfig, data: dict) -> AgentConfig:
        """将字典数据合并到配置对象"""
        if "llm" in data:
            for k, v in data["llm"].items():
                if hasattr(config.llm, k):
                    setattr(config.llm, k, v)

        if "security" in data:
            for k, v in data["security"].items():
                if hasattr(config.security, k):
                    setattr(config.security, k, v)

        if "tools" in data:
            for k, v in data["tools"].items():
                if hasattr(config.tools, k):
                    setattr(config.tools, k, v)

        if "memory" in data:
            for k, v in data["memory"].items():
                if hasattr(config.memory, k):
                    setattr(config.memory, k, v)

        if "git" in data:
            for k, v in data["git"].items():
                if hasattr(config.git, k):
                    setattr(config.git, k, v)

        # 顶层字段
        for k, v in data.items():
            if k not in ("llm", "security", "tools", "memory", "git", "extra"):
                if hasattr(config, k):
                    setattr(config, k, v)

        if "extra" in data:
            config.extra.update(data["extra"])

        return config

    def _apply_env_overrides(self, config: AgentConfig) -> AgentConfig:
        """应用环境变量覆盖"""
        env_mapping = {
            "UPCODING_LLM_BACKEND": ("llm", "backend"),
            "UPCODING_LLM_BASE_URL": ("llm", "base_url"),
            "UPCODING_LLM_MODEL": ("llm", "model"),
            "UPCODING_LLM_API_KEY": ("llm", "api_key"),
            "UPCODING_LLM_TEMPERATURE": ("llm", "temperature"),
            "UPCODING_LLM_MAX_TOKENS": ("llm", "max_tokens"),
            "UPCODING_SECURITY_STRICT": ("security", "strict_mode"),
            "UPCODING_TOOLS_PIP_INDEX": ("tools", "pip_index_url"),
            "UPCODING_LOG_DIR": ("log_dir", None),
            "UPCODING_DEBUG": ("debug", None),
        }

        for env_key, (target, attr) in env_mapping.items():
            value = os.environ.get(env_key)
            if value is not None:
                if target == "llm":
                    obj = config.llm
                elif target == "security":
                    obj = config.security
                elif target == "tools":
                    obj = config.tools
                else:
                    obj = config

                # 类型转换
                current_val = getattr(obj, attr or target)
                if isinstance(current_val, bool):
                    value = value.lower() in ("true", "1", "yes", "on")
                elif isinstance(current_val, int):
                    value = int(value)
                elif isinstance(current_val, float):
                    value = float(value)

                setattr(obj, attr or target, value)

        return config


# 便捷函数：快速获取配置
def load_config(config_path: Optional[str] = None) -> AgentConfig:
    """加载配置（全局便捷函数）"""
    return ConfigManager(config_path).load()
