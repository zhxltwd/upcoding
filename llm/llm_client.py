# -*- coding: utf-8 -*-
"""
Upcoding Agent - LLM 客户端模块
支持多种 LLM 后端：Ollama、OpenAI 兼容 API、本地模型等
适配内网环境，所有请求可配置为本地/内网地址
"""

import json
import time
import urllib.request
import urllib.error
from typing import Dict, List, Optional, Any, Generator
from dataclasses import dataclass

from core.config import LLMConfig
from utils.logger import AgentLogger


@dataclass
class LLMResponse:
    """LLM 响应结构"""
    content: str
    model: str
    usage: Optional[Dict] = None
    duration_ms: float = 0.0
    raw_response: Optional[Dict] = None
    tool_calls: Optional[List[Dict]] = None  # OpenAI function calling


class BaseLLMClient:
    """LLM 客户端基类"""

    def __init__(self, config: LLMConfig, logger: Optional[AgentLogger] = None):
        self.config = config
        self.logger = logger

    def chat(self, messages: List[Dict[str, str]], stream: bool = False) -> LLMResponse:
        """发送聊天请求"""
        raise NotImplementedError

    def chat_stream(self, messages: List[Dict[str, str]]) -> Generator[str, None, None]:
        """流式聊天请求"""
        raise NotImplementedError

    def _log_request(self, prompt_len: int):
        if self.logger:
            self.logger.llm_request(self.config.model, prompt_len)

    def _log_response(self, response_len: int, duration_ms: float):
        if self.logger:
            self.logger.llm_response(self.config.model, response_len, duration_ms)


class OllamaClient(BaseLLMClient):
    """
    Ollama 本地 LLM 客户端
    支持内网部署的 Ollama 服务
    """

    def __init__(self, config: LLMConfig, logger: Optional[AgentLogger] = None):
        super().__init__(config, logger)
        self.base_url = config.base_url.rstrip("/")
        self.api_chat = f"{self.base_url}/api/chat"
        self.api_generate = f"{self.base_url}/api/generate"

    def chat(self, messages: List[Dict[str, str]], stream: bool = False) -> LLMResponse:
        """发送聊天请求到 Ollama"""
        start_time = time.time()
        self._log_request(sum(len(m.get("content", "")) for m in messages))

        payload = {
            "model": self.config.model,
            "messages": messages,
            "stream": stream,
            "options": {
                "temperature": self.config.temperature,
                "num_predict": self.config.max_tokens,
                "top_p": self.config.top_p,
            },
        }

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                self.api_chat,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            with urllib.request.urlopen(req, timeout=self.config.timeout) as response:
                raw = response.read().decode("utf-8")

            # Ollama 流式响应可能包含多行 JSON
            lines = [line for line in raw.strip().split("\n") if line.strip()]
            full_content = ""
            final_response = {}

            for line in lines:
                try:
                    chunk = json.loads(line)
                    if "message" in chunk and "content" in chunk["message"]:
                        full_content += chunk["message"]["content"]
                    final_response = chunk
                except json.JSONDecodeError:
                    continue

            duration_ms = (time.time() - start_time) * 1000
            self._log_response(len(full_content), duration_ms)

            return LLMResponse(
                content=full_content,
                model=self.config.model,
                usage=final_response.get("prompt_eval_count", 0) if final_response else None,
                duration_ms=duration_ms,
                raw_response=final_response,
            )

        except urllib.error.URLError as e:
            error_msg = f"无法连接到 Ollama 服务 ({self.base_url}): {e}"
            if self.logger:
                self.logger.error(error_msg)
            return LLMResponse(
                content=f"[错误] {error_msg}\n请检查 Ollama 是否已启动。",
                model=self.config.model,
                duration_ms=(time.time() - start_time) * 1000,
            )
        except Exception as e:
            return LLMResponse(
                content=f"[错误] LLM 请求失败: {e}",
                model=self.config.model,
                duration_ms=(time.time() - start_time) * 1000,
            )

    def chat_stream(self, messages: List[Dict[str, str]]) -> Generator[str, None, None]:
        """流式聊天请求"""
        payload = {
            "model": self.config.model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": self.config.temperature,
                "num_predict": self.config.max_tokens,
                "top_p": self.config.top_p,
            },
        }

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                self.api_chat,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            with urllib.request.urlopen(req, timeout=self.config.timeout) as response:
                for line in response:
                    line = line.decode("utf-8").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                        if "message" in chunk and "content" in chunk["message"]:
                            yield chunk["message"]["content"]
                        if chunk.get("done", False):
                            break
                    except json.JSONDecodeError:
                        continue

        except Exception as e:
            yield f"\n[错误] 流式请求失败: {e}\n"

    def list_models(self) -> List[str]:
        """获取 Ollama 可用模型列表"""
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/tags",
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    def check_connection(self) -> bool:
        """检查 Ollama 连接"""
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/tags",
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=5):
                return True
        except Exception:
            return False


class OpenAICompatibleClient(BaseLLMClient):
    """
    OpenAI 兼容 API 客户端
    支持 vLLM、LM Studio、LocalAI 等内网部署的 OpenAI 兼容服务
    """

    supports_function_calling: bool = True  # 支持原生 function calling

    def __init__(self, config: LLMConfig, logger: Optional[AgentLogger] = None):
        super().__init__(config, logger)
        self.base_url = config.base_url.rstrip("/")
        self.api_key = config.api_key or "not-needed"
        # 构建 API 路径：如果 base_url 已含版本号（如智谱 AI 的 /v4），api_version 设为空
        version_part = f"/{config.api_version}" if config.api_version else ""
        self.api_chat = f"{self.base_url}{version_part}/chat/completions"

    def chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict]] = None,
             stream: bool = False) -> LLMResponse:
        """发送聊天请求（支持 function calling）"""
        start_time = time.time()
        self._log_request(sum(len(m.get("content", "") or "") for m in messages))

        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "top_p": self.config.top_p,
            "stream": False,
        }

        # 传入 tools 参数（OpenAI function calling 格式）
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                self.api_chat,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                },
                method="POST",
            )

            with urllib.request.urlopen(req, timeout=self.config.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))

            # 解析响应（支持 function calling）
            choice = result["choices"][0] if result.get("choices") else {}
            msg = choice.get("message", {})
            content = msg.get("content") or ""
            tool_calls = msg.get("tool_calls")  # None 或 [{"id":..., "type":"function", "function":{...}}]

            duration_ms = (time.time() - start_time) * 1000
            self._log_response(len(content), duration_ms)

            return LLMResponse(
                content=content,
                model=result.get("model", self.config.model),
                usage=result.get("usage"),
                duration_ms=duration_ms,
                raw_response=result,
                tool_calls=tool_calls,
            )

        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            return LLMResponse(
                content=f"[错误] 请求失败: {e}",
                model=self.config.model,
                duration_ms=duration_ms,
            )

    def chat_stream(self, messages: List[Dict[str, str]]) -> Generator[str, None, None]:
        """流式请求（简化实现）"""
        try:
            # 非流式回退
            response = self.chat(messages, stream=False)
            yield response.content
        except Exception as e:
            yield f"\n[错误] {e}\n"

    def check_connection(self) -> bool:
        """检查连接"""
        try:
            version_part = f"/{self.config.api_version}" if self.config.api_version else ""
            req = urllib.request.Request(
                f"{self.base_url}{version_part}/models",
                headers={"Authorization": f"Bearer {self.api_key}"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=5):
                return True
        except Exception:
            return False


class DummyLLMClient(BaseLLMClient):
    """
    虚拟 LLM 客户端（无 LLM 连接时使用）
    用于测试和演示，返回固定格式的响应
    """

    def chat(self, messages: List[Dict[str, str]], stream: bool = False) -> LLMResponse:
        """返回提示信息"""
        user_msg = messages[-1]["content"] if messages else ""
        return LLMResponse(
            content=f"""[当前未配置 LLM 后端]

我收到了你的消息："{user_msg[:100]}..."

要启用 AI 功能，请配置以下之一：
1. Ollama: 安装并启动 Ollama，加载模型如 qwen2.5-coder:14b
2. vLLM/OpenAI 兼容: 配置本地 API 地址
3. 修改 config.json 或设置环境变量

配置示例（config.json）：
{{
  "llm": {{
    "backend": "ollama",
    "base_url": "http://localhost:11434",
    "model": "qwen2.5-coder:14b"
  }}
}}
""",
            model="dummy",
            duration_ms=0.0,
        )

    def chat_stream(self, messages: List[Dict[str, str]]) -> Generator[str, None, None]:
        yield self.chat(messages).content


class LLMClientFactory:
    """LLM 客户端工厂"""

    @staticmethod
    def create(config: LLMConfig, logger: Optional[AgentLogger] = None) -> BaseLLMClient:
        """根据配置创建对应的 LLM 客户端"""
        backend = config.backend.lower()

        if backend == "ollama":
            return OllamaClient(config, logger)
        elif backend in ("openai_compatible", "openai", "vllm", "lmstudio"):
            return OpenAICompatibleClient(config, logger)
        elif backend == "none" or not backend:
            return DummyLLMClient(config, logger)
        else:
            # 未知后端，回退到 Dummy
            if logger:
                logger.warning(f"未知的 LLM 后端: {backend}，使用 Dummy 客户端")
            return DummyLLMClient(config, logger)
