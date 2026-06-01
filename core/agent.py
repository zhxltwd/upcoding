# -*- coding: utf-8 -*-
"""
Upcoding Agent - 核心 Agent 模块
 orchestration 层：协调 LLM、工具、记忆完成用户任务
支持工具调用解析、执行、结果反馈的完整循环
"""

import json
import re
import time
from typing import Dict, List, Optional, Any, Callable, Tuple

from core.config import AgentConfig
from core.session import AgentSession
from llm.llm_client import LLMClientFactory, BaseLLMClient, LLMResponse
from llm.prompt_builder import PromptBuilder, DEFAULT_SYSTEM_PROMPT
from memory.memory_store import ConversationStore
from tools.file_tool import FileTool
from tools.shell_tool import ShellTool
from tools.code_executor import CodeExecutor, CodeRunner
from tools.package_manager import PackageManager
from tools.git_tool import GitTool
from utils.logger import AgentLogger
from utils.security import SecurityChecker


class ToolRegistry:
    """
    工具注册表
    管理所有可用工具，提供统一的调用接口
    """

    def __init__(self, session: AgentSession):
        self.session = session
        self.security = session.security
        self.logger = session.logger

        # 初始化工具实例
        self.file_tool = FileTool(self.security, session.config.security.max_file_size_mb)
        self.shell_tool = ShellTool(
            self.security,
            default_timeout=session.config.security.code_timeout,
        )
        self.code_executor = CodeExecutor(
            self.security,
            timeout=session.config.security.code_timeout,
            python_executable=session.config.tools.python_executable,
        )
        self.package_manager = PackageManager(
            self.security,
            python_executable=session.config.tools.python_executable,
            pip_index_url=session.config.tools.pip_index_url,
            pip_trusted_host=session.config.tools.pip_trusted_host,
        )
        self.code_runner = CodeRunner(self.code_executor)

        # 初始化 Git 工具
        self.git_tool = GitTool(
            self.security,
            logger=session.logger,
            git_config=session.config.git,
        )

        # 注册工具映射
        self._tools: Dict[str, Callable] = {
            # 文件操作
            "read_file": self.file_tool.read_file,
            "write_file": self.file_tool.write_file,
            "edit_file": self.file_tool.edit_file,
            "append_file": self.file_tool.append_file,
            "delete_file": self.file_tool.delete_file,
            "list_directory": self.file_tool.list_directory,
            "create_directory": self.file_tool.create_directory,
            "search_in_file": self.file_tool.search_in_file,
            "search_in_directory": self.file_tool.search_in_directory,
            "get_file_info": self.file_tool.get_file_info,
            "read_project": self.file_tool.read_project,

            # Shell 执行
            "execute_shell": self.shell_tool.execute,
            "which": self._tool_which,
            "check_command": self._tool_check_command,

            # 代码执行
            "execute_python": self._tool_execute_python,
            "evaluate_expression": self._tool_evaluate,

            # 包管理
            "install_package": self._tool_install_package,
            "list_packages": self._tool_list_packages,
            "check_package": self._tool_check_package,

            # 记忆操作
            "get_memory": self._tool_get_memory,
            "set_memory": self._tool_set_memory,

            # Git 版本管理
            "git_init": self.git_tool.init,
            "git_config_user": self.git_tool.config_user,
            "git_status": self.git_tool.status,
            "git_add": self.git_tool.add,
            "git_commit": self.git_tool.commit,
            "git_log": self.git_tool.log,
            "git_diff": self.git_tool.diff,
            "git_branch": self.git_tool.branch,
            "git_remote_add": self.git_tool.remote_add,
            "git_remote_show": self.git_tool.remote_show,

            # Agent 自省
            "get_stats": self._tool_get_stats,
            "clear_history": self._tool_clear_history,
        }

        # 工具元数据（用于提示词描述）
        self._tool_metadata = self._build_metadata()

    def call(self, tool_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """调用指定工具"""
        if tool_name not in self._tools:
            return {
                "success": False,
                "error": f"未知工具: {tool_name}",
                "available_tools": list(self._tools.keys()),
            }

        self.logger.tool_call(tool_name, params)
        start = time.time()

        try:
            result = self._tools[tool_name](**params)
            if not isinstance(result, dict):
                result = {"success": True, "result": result}
            success = result.get("success", True)
        except Exception as e:
            result = {"success": False, "error": f"工具执行异常: {e}"}
            success = False

        duration = (time.time() - start) * 1000
        self.logger.tool_result(tool_name, success, str(result)[:200])

        return result

    def list_tools(self) -> List[str]:
        """获取所有工具名称"""
        return list(self._tools.keys())

    def get_metadata(self) -> Dict:
        """获取工具元数据（用于提示词）"""
        return self._tool_metadata

    def _build_metadata(self) -> Dict:
        """构建工具元数据"""
        return {
            "read_file": {
                "description": "读取文件内容，支持指定行范围和编码自动检测",
                "params": {
                    "file_path": {"type": "string", "required": True, "description": "文件路径"},
                    "offset": {"type": "int", "required": False, "description": "起始行号（1-based）"},
                    "limit": {"type": "int", "required": False, "description": "最大读取行数"},
                },
                "example": {"file_path": "./main.py", "offset": 1, "limit": 50},
            },
            "write_file": {
                "description": "写入文件内容（覆盖模式）",
                "params": {
                    "file_path": {"type": "string", "required": True, "description": "文件路径"},
                    "content": {"type": "string", "required": True, "description": "文件内容"},
                },
                "example": {"file_path": "./hello.py", "content": "print('hello')"},
            },
            "edit_file": {
                "description": "精确替换文件内容（old_string 必须在文件中唯一匹配）",
                "params": {
                    "file_path": {"type": "string", "required": True, "description": "文件路径"},
                    "old_string": {"type": "string", "required": True, "description": "待替换的原文本"},
                    "new_string": {"type": "string", "required": True, "description": "新文本"},
                },
                "example": {"file_path": "./main.py", "old_string": "x = 1", "new_string": "x = 2"},
            },
            "list_directory": {
                "description": "列出目录内容",
                "params": {
                    "dir_path": {"type": "string", "required": False, "description": "目录路径"},
                    "recursive": {"type": "bool", "required": False, "description": "是否递归"},
                },
                "example": {"dir_path": "./", "recursive": True},
            },
            "read_project": {
                "description": (
                    "【最重要！分析项目必用！】分批次递归读取项目目录下所有文本文件的完整内容。\n"
                    "自动按重要性排序（README > 配置 > 入口文件 > 核心源码 > 其他），\n"
                    "先让你理解项目骨架，再深入细节。支持超大项目的分批读取。\n"
                    "适用: 代码项目、文字报告、图文说明文档等任意文本文件集合。\n"
                    "\n"
                    "使用策略:\n"
                    "  1. 首次调用 batch=0，获取项目概览 + 第一批核心文件\n"
                    "  2. 检查返回的 has_more 字段，如果为 true，继续调用 batch=1,2,...\n"
                    "  3. 直到 has_more=false 或你已充分理解项目结构\n"
                    "  4. 建议使用 set_memory 保存项目关键架构信息\n"
                    "\n"
                    "返回字段说明:\n"
                    "  - file_tree: 缩进格式的完整文件树，一目了然\n"
                    "  - priority_summary: 入口文件/配置文件/文档/测试/主目录分类\n"
                    "  - summary: 多维度项目分析（类型推测、技术栈、文件分布）\n"
                    "  - has_more/next_batch: 分批控制，告诉你是否还有文件需继续读取\n"
                    "  - remaining_files/remaining_preview: 未读文件预览\n"
                    "  - next_action: 明确的下一步操作建议\n"
                ),
                "params": {
                    "dir_path": {"type": "string", "required": True,
                                "description": "项目根目录路径（必填）。如 '.' 表示当前项目"},
                    "batch": {"type": "int", "required": False,
                             "description": "批次索引（0-based）。batch=0 返回概览+第一批核心文件；batch=1,2,... 读后续批次。默认 0"},
                    "batch_size": {"type": "int", "required": False,
                                  "description": "每批文件数，默认50。建议30-80"},
                    "exclude_dirs": {"type": "list", "required": False,
                                    "description": "额外排除的目录名列表"},
                    "exclude_patterns": {"type": "list", "required": False,
                                        "description": "额外排除的文件名模式，如 ['*.log']"},
                    "max_files": {"type": "int", "required": False,
                                 "description": "项目总文件数上限，默认500"},
                    "max_file_content_kb": {"type": "int", "required": False,
                                           "description": "单文件最大内容KB数，默认120"},
                },
                "example": {"dir_path": ".", "batch": 0, "batch_size": 50},
            },
            "search_in_directory": {
                "description": "在目录中搜索文件内容（正则匹配）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "搜索目录"},
                    "pattern": {"type": "string", "required": True, "description": "正则表达式"},
                    "file_pattern": {"type": "string", "required": False, "description": "文件名匹配"},
                },
                "example": {"dir_path": "./src", "pattern": "def ", "file_pattern": "*.py"},
            },
            "execute_shell": {
                "description": "执行安全的 Shell 命令",
                "params": {
                    "command": {"type": "string", "required": True, "description": "命令字符串"},
                    "timeout": {"type": "int", "required": False, "description": "超时秒数"},
                },
                "example": {"command": "dir", "timeout": 30},
            },
            "execute_python": {
                "description": "在安全沙箱中执行 Python 代码",
                "params": {
                    "code": {"type": "string", "required": True, "description": "Python 代码"},
                    "timeout": {"type": "int", "required": False, "description": "超时秒数"},
                },
                "example": {"code": "print(1 + 1)", "timeout": 30},
            },
            "install_package": {
                "description": "安装 Python 包",
                "params": {
                    "packages": {"type": "list", "required": True, "description": "包名列表"},
                },
                "example": {"packages": ["requests", "numpy"]},
            },
            "get_memory": {
                "description": "读取项目记忆",
                "params": {
                    "key": {"type": "string", "required": True, "description": "记忆键名"},
                },
                "example": {"key": "project_style"},
            },
            "set_memory": {
                "description": "写入项目记忆",
                "params": {
                    "key": {"type": "string", "required": True, "description": "记忆键名"},
                    "value": {"type": "any", "required": True, "description": "记忆值"},
                },
                "example": {"key": "project_style", "value": "PEP8"},
            },
            # ========== Git 版本管理工具 ==========
            "git_init": {
                "description": "在当前项目目录初始化 Git 仓库（git init）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "branch": {"type": "string", "required": False, "description": "默认分支名（默认 main）"},
                },
                "example": {"dir_path": ".", "branch": "main"},
            },
            "git_config_user": {
                "description": "配置 Git 用户名和邮箱（git config user.name / user.email）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "user_name": {"type": "string", "required": False, "description": "用户名（默认从 config.json 读取）"},
                    "user_email": {"type": "string", "required": False, "description": "邮箱（默认从 config.json 读取）"},
                },
                "example": {"dir_path": ".", "user_name": "My Name", "user_email": "my@email.com"},
            },
            "git_status": {
                "description": "查看 Git 仓库状态（git status），返回分支、暂存区、工作区信息",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                },
                "example": {"dir_path": "."},
            },
            "git_add": {
                "description": "将文件添加到 Git 暂存区（git add）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "paths": {"type": "list", "required": False, "description": "要添加的文件路径列表（默认 ['.'] 全部）"},
                },
                "example": {"dir_path": ".", "paths": ["main.py", "config.json"]},
            },
            "git_commit": {
                "description": "提交 Git 暂存区变更（git commit）。注意：不会执行 git push，如需推送请手动操作",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "message": {"type": "string", "required": True, "description": "提交信息"},
                    "allow_empty": {"type": "bool", "required": False, "description": "是否允许空提交（默认 false）"},
                },
                "example": {"dir_path": ".", "message": "feat: add new feature"},
            },
            "git_log": {
                "description": "查看 Git 提交日志（git log）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "count": {"type": "int", "required": False, "description": "显示最近 N 条（默认 10）"},
                },
                "example": {"dir_path": ".", "count": 5},
            },
            "git_diff": {
                "description": "查看 Git 工作区差异（git diff）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "staged": {"type": "bool", "required": False, "description": "true=暂存区差异, false=工作区差异"},
                },
                "example": {"dir_path": ".", "staged": False},
            },
            "git_branch": {
                "description": "Git 分支管理（git branch）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "action": {"type": "string", "required": False, "description": "操作: list(列出), current(当前), create(创建), switch(切换)"},
                    "branch_name": {"type": "string", "required": False, "description": "分支名（create/switch 时必填）"},
                },
                "example": {"dir_path": ".", "action": "list"},
            },
            "git_remote_add": {
                "description": "添加/更新 Git 远程仓库地址（git remote add/set-url）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                    "remote_name": {"type": "string", "required": False, "description": "远程仓库名（默认 origin）"},
                    "remote_url": {"type": "string", "required": False, "description": "远程仓库地址（默认从 config.json 读取）"},
                },
                "example": {"dir_path": ".", "remote_name": "origin", "remote_url": "https://github.com/user/repo.git"},
            },
            "git_remote_show": {
                "description": "查看 Git 远程仓库配置（git remote -v）",
                "params": {
                    "dir_path": {"type": "string", "required": True, "description": "项目目录路径"},
                },
                "example": {"dir_path": "."},
            },
        }

    # ===== 工具包装方法 =====

    def _tool_which(self, program: str) -> Dict:
        result = self.shell_tool.which(program)
        return {"success": result is not None, "path": result}

    def _tool_check_command(self, command: str) -> Dict:
        return {"success": self.shell_tool.check_command(command)}

    def _tool_execute_python(self, code: str, timeout: Optional[int] = None) -> Dict:
        return self.code_executor.execute(code, timeout=timeout)

    def _tool_evaluate(self, expression: str) -> Dict:
        try:
            value = self.code_executor.evaluate(expression)
            return {"success": True, "value": value}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _tool_install_package(self, packages: List[str]) -> Dict:
        return self.package_manager.install(packages)

    def _tool_list_packages(self) -> Dict:
        return {"success": True, "packages": self.package_manager.list_installed()}

    def _tool_check_package(self, package_name: str) -> Dict:
        return {"success": True, "installed": self.package_manager.check_package(package_name)}

    def _tool_get_memory(self, key: str) -> Dict:
        return {"success": True, "value": self.session.project_memory.get(key)}

    def _tool_set_memory(self, key: str, value: Any) -> Dict:
        self.session.project_memory.set(key, value)
        return {"success": True}

    def _tool_get_stats(self) -> Dict:
        return {"success": True, "stats": self.session.get_stats()}

    def _tool_clear_history(self) -> Dict:
        self.session.conversation.clear()
        return {"success": True}


class UpcodingAgent:
    """
    Upcoding 核心 Agent

    职责：
    1. 接收用户输入
    2. 构建上下文（系统提示 + 历史对话 + 用户输入）
    3. 调用 LLM 生成响应
    4. 解析响应中的工具调用
    5. 执行工具调用
    6. 将结果反馈给 LLM
    7. 返回最终响应给用户
    """

    # 工具调用正则匹配模式（支持多种格式变体）
    TOOL_CALL_PATTERN = re.compile(
        r"<tool>\s*(?:```(?:json)?\s*)?(\{.*?\})(?:\s*```)?\s*</tool>",
        re.DOTALL | re.IGNORECASE,
    )
    # 备用模式：匹配 Markdown 代码块中的 JSON
    JSON_BLOCK_PATTERN = re.compile(
        r"```(?:json)?\s*(\{[\s\S]*?\"name\"\s*:\s*\"[^\"]+\"[\s\S]*?\"params\"[\s\S]*?\})\s*```",
        re.DOTALL | re.IGNORECASE,
    )

    def __init__(self, session: AgentSession):
        self.session = session
        self.config = session.config
        self.logger = session.logger

        # 初始化 LLM 客户端
        self.llm_client: BaseLLMClient = LLMClientFactory.create(
            self.config.llm,
            self.logger,
        )

        # 初始化工具注册表
        self.tool_registry = ToolRegistry(session)

        # 初始化提示词构建器
        self.prompt_builder = PromptBuilder(
            agent_name=self.config.name,
            version=self.config.version,
        )

        # 系统提示词
        self.system_prompt = self._build_system_prompt()

        self.logger.info("Agent 初始化完成")
        self.logger.info(f"  - LLM 后端: {self.config.llm.backend}")
        self.logger.info(f"  - 模型: {self.config.llm.model}")
        self.logger.info(f"  - 可用工具: {len(self.tool_registry.list_tools())} 个")

    def _build_system_prompt(self) -> str:
        """构建系统提示词"""
        system_info = self.session.get_system_info()
        # 如果支持原生 function calling，使用简化提示词（工具定义由 API 层处理）
        if getattr(self.llm_client, 'supports_function_calling', False):
            return self.prompt_builder.build_system_prompt_fc(**system_info)
        return self.prompt_builder.build_system_prompt(
            tool_registry=self.tool_registry.get_metadata(),
            **system_info,
        )

    def chat(self, user_input: str, auto_execute_tools: bool = True) -> str:
        """
        处理用户输入并返回响应

        Args:
            user_input: 用户输入文本
            auto_execute_tools: 是否自动执行检测到的工具调用

        Returns:
            Agent 的最终响应文本
        """
        self.logger.info(f"用户输入: {user_input[:100]}...")

        # 1. 添加用户消息到对话历史
        self.session.conversation.add_user_message(user_input)

        # === 如果支持原生 function calling，使用新路径 ===
        if getattr(self.llm_client, 'supports_function_calling', False):
            return self._chat_with_function_calling()

        # 2. 构建 LLM 上下文
        messages = self.session.conversation.get_context_for_llm(
            system_prompt=self.system_prompt,
            max_messages=20,
        )

        # 3. 调用 LLM
        self.logger.info("调用 LLM...")
        response = self.llm_client.chat(messages, stream=False)

        if not response.content:
            self.logger.error("LLM 返回空内容")
            return "[错误] LLM 未返回有效内容"

        # 日志记录原始 LLM 响应（调试用）
        self.logger.debug(
            f"LLM 原始响应 ({len(response.content)} 字符):\n{response.content[:1000]}"
        )

        # 4. 解析工具调用
        tool_calls = self._parse_tool_calls(response.content)
        self.logger.info(f"解析到 {len(tool_calls)} 个工具调用")

        if tool_calls and auto_execute_tools:
            # 5. 执行工具调用
            self.logger.info(f"开始执行 {len(tool_calls)} 个工具调用...")
            tool_results = []
            for idx, call in enumerate(tool_calls):
                self.logger.info(
                    f"  [{idx + 1}/{len(tool_calls)}] 执行: {call['name']}"
                )
                result = self.tool_registry.call(call["name"], call["params"])
                success = result.get("success", False)
                tool_results.append({
                    "tool": call["name"],
                    "params": call["params"],
                    "result": result,
                })
                # 添加工具执行结果到对话历史
                result_str = json.dumps(result, ensure_ascii=False, indent=2)[:2000]
                self.session.conversation.add_tool_result(
                    call["name"], result_str, success
                )
                if success:
                    self.logger.info(
                        f"  [{idx + 1}/{len(tool_calls)}] [OK] {call['name']} 执行成功"
                    )
                else:
                    self.logger.error(
                        f"  [{idx + 1}/{len(tool_calls)}] [FAIL] {call['name']} "
                        f"失败: {result.get('error', '未知错误')[:200]}"
                    )

            # 6. 将工具结果反馈给 LLM
            feedback_prompt = self._build_tool_feedback(tool_results)
            self.session.conversation.add_user_message(feedback_prompt)

            # 重新调用 LLM
            self.logger.info("工具执行完成，调用 LLM 生成最终响应...")
            messages = self.session.conversation.get_context_for_llm(
                system_prompt=self.system_prompt,
                max_messages=25,
            )
            response = self.llm_client.chat(messages, stream=False)
            self.logger.debug(
                f"LLM 最终响应 ({len(response.content)} 字符):\n{response.content[:500]}"
            )

        # 7. 添加助手响应到对话历史
        self.session.conversation.add_assistant_message(
            response.content,
            metadata={"duration_ms": response.duration_ms},
        )

        # 8. 清理响应中的工具调用标记，返回给用户
        final_response = self._clean_response(response.content)
        return final_response

    def chat_stream(self, user_input: str):
        """
        流式聊天（生成器，逐字返回）

        Yields:
            文本片段
        """
        self.session.conversation.add_user_message(user_input)

        messages = self.session.conversation.get_context_for_llm(
            system_prompt=self.system_prompt,
            max_messages=20,
        )

        for chunk in self.llm_client.chat_stream(messages):
            yield chunk

    def _chat_with_function_calling(self, max_turns: int = 10) -> str:
        """
        使用原生 OpenAI function calling 的对话循环

        与基于文本的工具调用不同，此方法：
        1. 将工具定义以 OpenAI tools 格式传给 API
        2. 从 API 响应中直接获取结构化的 tool_calls
        3. 以正确的 role=tool + tool_call_id 格式反馈结果
        4. 支持多轮工具调用（LLM 可以连续调用多个工具）

        Args:
            max_turns: 最大工具调用轮数

        Returns:
            Agent 的最终响应文本
        """
        turn = 0
        final_response_text = ""
        all_tool_results = []

        # 构建 OpenAI 格式的工具定义
        openai_tools = self.prompt_builder.build_tools_for_openai(
            self.tool_registry.get_metadata()
        )

        while turn < max_turns:
            turn += 1

            # 构建上下文消息（保留 tool_calls 和 tool_call_id）
            messages = self.session.conversation.get_context_for_llm(
                system_prompt=self.system_prompt,
                max_messages=30,
            )

            if turn == 1:
                self.logger.info(f"[FC轮次 {turn}] 调用 LLM (function calling)...")
            else:
                self.logger.info(f"[FC轮次 {turn}] 继续调用 LLM...")

            response = self.llm_client.chat(messages, tools=openai_tools, stream=False)

            # 检查空响应
            if not response.content and not response.tool_calls:
                self.logger.error("LLM 返回空内容")
                if turn == 1:
                    return "[错误] LLM 未返回有效内容"
                break

            self.logger.debug(
                f"LLM 响应: content={len(response.content or '')} 字符, "
                f"tool_calls={len(response.tool_calls or [])} 个"
            )

            # === 检查是否有函数调用 ===
            if response.tool_calls:
                self.logger.info(
                    f"[FC轮次 {turn}] 解析到 {len(response.tool_calls)} 个函数调用"
                )

                # 将包含 tool_calls 的 assistant 消息添加到对话历史
                self.session.conversation.add_assistant_tool_calls(
                    response.content or "", response.tool_calls
                )

                # 执行每个工具调用
                for tc in response.tool_calls:
                    func = tc.get("function", {})
                    call_name = func.get("name", "")
                    call_id = tc.get("id", "")

                    # 解析参数 JSON
                    try:
                        call_params = json.loads(func.get("arguments", "{}"))
                    except json.JSONDecodeError:
                        self.logger.warning(
                            f"函数调用参数 JSON 解析失败: "
                            f"{func.get('arguments', '')[:200]}"
                        )
                        call_params = {}

                    if not call_params:
                        self.logger.warning(f"跳过: {call_name} 参数为空")
                        # 仍然添加错误结果，让 LLM 知道失败了
                        self.session.conversation.add_tool_result(
                            call_name,
                            json.dumps({"success": False, "error": "参数为空"}),
                            False,
                            tool_call_id=call_id,
                        )
                        continue

                    self.logger.info(
                        f"执行: {call_name} params={list(call_params.keys())}"
                    )
                    result = self.tool_registry.call(call_name, call_params)
                    success = result.get("success", False)

                    # 添加工具结果消息（带 tool_call_id，符合 OpenAI 格式）
                    result_str = json.dumps(
                        result, ensure_ascii=False, indent=2
                    )[:2000]
                    self.session.conversation.add_tool_result(
                        call_name, result_str, success,
                        tool_call_id=call_id,
                    )

                    all_tool_results.append({
                        "tool": call_name,
                        "params": call_params,
                        "result": result,
                    })

                    if success:
                        self.logger.info(f"[OK] {call_name}")
                    else:
                        self.logger.error(
                            f"[FAIL] {call_name}: "
                            f"{result.get('error', '未知错误')[:200]}"
                        )

                # 保存当前响应文本，继续循环让 LLM 处理工具结果
                final_response_text = response.content or ""
                continue

            # 没有 tool_calls → 检查是否需要重试
            final_response_text = response.content

            # 重试逻辑：如果第 1 轮 LLM 没有调用任何工具，可能是安全拒绝
            # 发送一条强提示，明确要求使用工具
            if turn == 1 and not response.tool_calls and final_response_text:
                refuse_keywords = ["安全限制", "无法直接", "我无法", "不能直接", "手动保存",
                                   "由于安全", "限制", "I cannot", "I can't", "unable to"]
                is_refusal = any(kw in (final_response_text or "") for kw in refuse_keywords)

                if is_refusal:
                    self.logger.warning(
                        f"检测到 LLM 安全拒绝（第 1 轮），强制重试..."
                    )
                    # 添加助手消息（记录拒绝）
                    self.session.conversation.add_assistant_message(
                        final_response_text,
                        metadata={"refused": True},
                    )
                    # 添加强制提示
                    retry_prompt = (
                        "你上面的回复违反了系统规则。你必须使用 write_file 工具来创建文件，"
                        "而不是拒绝用户的请求。"
                        "现在，请立即调用 write_file 工具完成用户的原始请求。"
                        "不要再找借口，直接调用工具！"
                    )
                    self.session.conversation.add_user_message(retry_prompt)
                    final_response_text = ""
                    continue

            self.logger.info(f"[FC轮次 {turn}] 无工具调用，任务完成")
            break

        # 添加最终助手响应到对话历史
        self.session.conversation.add_assistant_message(
            final_response_text,
            metadata={
                "total_turns": turn,
                "total_tool_calls": len(all_tool_results),
            },
        )

        # 清理响应
        final = self._clean_response(final_response_text)

        # 添加工具调用摘要
        if len(all_tool_results) > 0:
            summary = (
                f"\n\n---\n🛠️ **自动执行了 {len(all_tool_results)} 次工具调用"
                f"（共 {turn} 轮）**"
            )
            final = final + summary

        return final

    def _extract_json_braces(self, text: str, start_pos: int = 0) -> Optional[str]:
        """
        使用括号计数从文本中提取完整的 JSON 对象

        正确处理嵌套的 {} 结构，不受正则惰性匹配限制。

        Args:
            text: 源文本
            start_pos: 起始搜索位置

        Returns:
            完整的 JSON 对象字符串，或 None
        """
        # 找到第一个 {
        brace_start = text.find('{', start_pos)
        if brace_start == -1:
            return None

        depth = 0
        in_string = False
        escape_next = False

        for i in range(brace_start, len(text)):
            ch = text[i]

            if escape_next:
                escape_next = False
                continue

            if ch == '\\':
                escape_next = True
                continue

            if ch == '"' and not escape_next:
                in_string = not in_string
                continue

            if in_string:
                continue

            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    return text[brace_start:i + 1]

        return None  # 未闭合的括号

    def _find_tool_tags(self, content: str) -> List[Tuple[int, int]]:
        """
        查找所有 <tool>...</tool> 标签的位置

        Returns:
            [(start, end), ...] 每个标签在 content 中的起止位置
        """
        results = []
        pattern = re.compile(r'<tool>(.*?)</tool>', re.DOTALL | re.IGNORECASE)
        for match in pattern.finditer(content):
            results.append((match.start(), match.end(), match.group(1)))
        return results

    def _parse_tool_calls(self, content: str) -> List[Dict]:
        """
        解析响应中的工具调用

        使用分层策略：
        0. GLM 原生格式: tool_name\\n{params_json}（最优先，GLM 模型惯用）
        1. 查找 <tool> 标签，用括号计数提取完整 JSON
        2. 查找 Markdown 代码块中的 JSON
        3. 在全文搜索 JSON 对象（含 "name" 和 "params" 键）

        Args:
            content: LLM 响应文本

        Returns:
            工具调用列表 [{"name": str, "params": dict}]
        """
        calls = []
        extracted_pairs = []  # 收集 (tool_name, params_dict, span_start, span_end)
        covered_ranges = []   # 已覆盖的文本范围，避免重复

        def is_covered(start, end):
            return any(s <= start and end <= e for s, e in covered_ranges)

        known_tools = set(self.tool_registry.list_tools())

        # ================================================================
        # 策略 0: GLM 原生格式 — "tool_name\\n{raw_params}"
        # GLM-4-Flash 会忽略 <tool> 格式，自行输出: 工具名 + 换行 + JSON参数
        # 例如: read_file\\n{"file_path": "D:\\\\test.py"}
        # ================================================================
        for tool_name in sorted(known_tools, key=len, reverse=True):
            # 搜索每个已知工具名在文本中的位置
            # 工具名可能紧接中文句号（如 "操作。execute_shell"）
            search_pos = 0
            while True:
                idx = content.find(tool_name, search_pos)
                if idx == -1:
                    break
                search_pos = idx + len(tool_name)

                # 检查工具名是否在 Markdown 代码块内
                # 检查从内容开头到工具名位置之间的 ``` 数量
                before_all = content[:idx]
                in_code_block = before_all.count('```') % 2 == 1
                if in_code_block:
                    continue

                # 检查后面是否跟着 { 开始的 JSON（可能在下一行）
                after = content[idx + len(tool_name):idx + len(tool_name) + 5]
                json_start_candidate = content.find('{', idx + len(tool_name))
                if json_start_candidate == -1:
                    continue
                # JSON 必须在工具名后不超过 5 个字符（允许换行和空格）
                if json_start_candidate - (idx + len(tool_name)) > 5:
                    continue

                json_str = self._extract_json_braces(content, json_start_candidate)
                if not json_str:
                    continue
                if is_covered(idx, json_start_candidate + len(json_str)):
                    continue

                # 解析 JSON（GLM 格式是纯参数 JSON，不含 "name" 字段）
                params = None

                # 尝试 1: 直接解析
                try:
                    params = json.loads(json_str)
                except json.JSONDecodeError:
                    pass

                # 尝试 2: 修复反斜杠后解析
                if params is None:
                    try:
                        fixed = self._fix_json_escapes(json_str)
                        params = json.loads(fixed)
                    except json.JSONDecodeError:
                        pass

                # 尝试 3: 结构感知修复（处理多行内容、未转义引号等）
                if params is None:
                    repaired = self._repair_malformed_json(json_str)
                    if repaired and isinstance(repaired, dict):
                        params = repaired

                # 验证 params 是字典且有内容
                if not isinstance(params, dict) or not params:
                    continue

                extracted_pairs.append((
                    tool_name, params,
                    idx, json_start_candidate + len(json_str),
                ))
                covered_ranges.append((idx, json_start_candidate + len(json_str)))
                self.logger.info(
                    f"GLM 格式检测: tool={tool_name}, "
                    f"params keys={list(params.keys())}"
                )

        # 将 GLM 格式的结果添加到 calls
        for tool_name, params, _, _ in extracted_pairs:
            calls.append({"name": tool_name, "params": params})

        # ================================================================
        # 策略 1: 查找 <tool>...</tool> 标签，用括号计数提取完整 JSON
        # ================================================================
        for tag_start, tag_end, tag_inner in self._find_tool_tags(content):
            if is_covered(tag_start, tag_end):
                continue
            json_str = self._extract_json_braces(tag_inner)
            if json_str:
                data = self._parse_tool_json(json_str)
                if data:
                    self.logger.info(f"<tool> 格式解析成功: {data['name']}")
                    calls.append(data)
                    covered_ranges.append((tag_start, tag_end))
            if not json_str:
                # 回退：在整个内容中搜索
                json_str = self._extract_json_braces(content, tag_start)
                if json_str and json_str.startswith('{'):
                    data = self._parse_tool_json(json_str)
                    if data:
                        self.logger.info(f"<tool> 回退解析成功: {data['name']}")
                        calls.append(data)
                        covered_ranges.append((tag_start, tag_start + len(json_str)))

        # ================================================================
        # 策略 2: 查找 Markdown 代码块中的 JSON（含 "name" 键）
        # ================================================================
        code_block_pattern = re.compile(
            r'```(?:json)?\s*\n?([\s\S]*?)\n?```',
            re.DOTALL | re.IGNORECASE,
        )
        for match in code_block_pattern.finditer(content):
            block_start, block_end = match.start(), match.end()
            if is_covered(block_start, block_end):
                continue

            block_content = match.group(1)
            json_str = self._extract_json_braces(block_content)
            if json_str and '"name"' in json_str and '"params"' in json_str:
                data = self._parse_tool_json(json_str)
                if data:
                    self.logger.info(f"代码块格式解析成功: {data['name']}")
                    calls.append(data)
                    covered_ranges.append((block_start, block_end))

        # ================================================================
        # 策略 3: 在全文搜索 JSON 对象（含 "name" 键）
        # ================================================================
        for m in re.finditer(r'\{\s*"name"\s*:', content):
            pos = m.start()
            if any(s <= pos <= e for s, e in covered_ranges):
                continue
            json_str = self._extract_json_braces(content, pos)
            if json_str:
                data = self._parse_tool_json(json_str)
                if data:
                    self.logger.info(f"全文 JSON 解析成功: {data['name']}")
                    calls.append(data)
                    covered_ranges.append((pos, pos + len(json_str)))

        if not calls:
            # 诊断：检查是否有工具名出现在响应中
            tools_in_response = [t for t in known_tools if t in content]
            if tools_in_response:
                self.logger.warning(
                    f"检测到工具名 {tools_in_response} 在响应中但无法解析。"
                    f"LLM 响应前 800 字符:\n{content[:800]}"
                )

        return calls

    def _repair_malformed_json(self, json_str: str) -> Optional[Dict]:
        """
        修复并解析 LLM 生成的有缺陷 JSON

        针对 GLM 模型常见错误：
        1. JSON 字符串值中包含未转义的实际换行符（应该是 \\n）
        2. Windows 路径中的反斜杠未转义
        3. 代码内容中未转义的引号

        策略: 找到每个 JSON string value 并用安全方式提取内容
        """
        # 策略 A: 直接解析（最常见）
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            pass

        # 策略 B: 修复反斜杠后解析
        try:
            fixed = self._fix_json_escapes(json_str)
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass

        # 策略 C: 结构感知修复 — 逐个提取已知字段
        # 基于键名定位，用定制方式提取每个值
        result = {}
        content = json_str

        # 已知的常见参数字段及其提取规则
        string_fields = ["file_path", "content", "command", "dir_path",
                         "pattern", "code", "key", "package_name", "expression",
                         "old_string", "new_string", "packages", "value"]

        for field in string_fields:
            # 匹配 "field_name": 后面的值
            # 支持字符串值: "field": "value"
            field_pattern = rf'"{field}"\s*:\s*"'
            match = re.search(field_pattern, content)
            if not match:
                continue

            val_start = match.end()
            # 从 val_start 开始，找到未转义的闭合引号
            # 需要考虑转义引号 \" 和 转义反斜杠 \\"
            val_chars = []
            i = val_start
            while i < len(content):
                ch = content[i]
                if ch == '\\' and i + 1 < len(content):
                    next_ch = content[i + 1]
                    # 保留转义序列原样（包括 \\b, \\t, \\n 等）
                    val_chars.append(content[i:i + 2])
                    i += 2
                    continue
                if ch == '"':
                    # 找到字符串结束（非转义引号）
                    break
                if ord(ch) < 32:
                    # 控制字符（如 LLM 将 \\b 解释为退格符 0x08）
                    # 将其转回 JSON 转义序列形式
                    ctrl_map = {
                        '\b': '\\b', '\f': '\\f', '\n': '\\n',
                        '\r': '\\r', '\t': '\\t',
                    }
                    if ch in ctrl_map:
                        val_chars.append(ctrl_map[ch])
                    else:
                        val_chars.append(f'\\u{ord(ch):04x}')
                else:
                    val_chars.append(ch)
                i += 1

            raw_value = ''.join(val_chars)
            # 对 file_path 特殊处理：修复 LLM 生成的无效转义
            if field == 'file_path':
                # 1. 将所有控制字符替换为字面反斜杠+字母
                ctrl_to_literal = {
                    '\b': 'b', '\f': 'f', '\n': 'n',
                    '\r': 'r', '\t': 't',
                }
                for ctrl, literal in ctrl_to_literal.items():
                    raw_value = raw_value.replace(ctrl, '\\' + literal)
                # 2. 确保所有反斜杠都是字面含义（加倍处理）
                raw_value = raw_value.replace('\\', '\\\\')
                # 3. 修复过度转义
                while '\\\\\\\\' in raw_value:
                    raw_value = raw_value.replace('\\\\\\\\', '\\\\')
            elif field == 'content':
                # 解码 JSON 转义序列为实际字符（顺序重要！）
                # 先处理 \\\\ → \\，再处理其他转义
                raw_value = raw_value.replace('\\\\', '\\')
                raw_value = raw_value.replace('\\n', '\n')
                raw_value = raw_value.replace('\\t', '\t')
                raw_value = raw_value.replace('\\r', '\r')
                raw_value = raw_value.replace('\\"', '"')
            result[field] = raw_value

        # 提取数字和布尔字段
        for field in ["offset", "limit", "timeout", "recursive"]:
            num_pattern = rf'"{field}"\s*:\s*(\d+(?:\.\d+)?|true|false)'
            m = re.search(num_pattern, content, re.IGNORECASE)
            if m:
                val = m.group(1)
                if val == 'true':
                    result[field] = True
                elif val == 'false':
                    result[field] = False
                else:
                    result[field] = float(val) if '.' in val else int(val)

        if result:
            self.logger.info(f"结构修复解析成功: {list(result.keys())}")
            return result

        return None

    def _parse_tool_json(self, json_str: str) -> Optional[Dict]:
        """
        解析工具调用的 JSON 字符串，带自动修复功能

        Args:
            json_str: JSON 字符串

        Returns:
            解析后的字典或 None
        """
        # 尝试 1: 直接解析
        try:
            data = json.loads(json_str)
            if "name" in data:
                return {
                    "name": data["name"],
                    "params": data.get("params", {}),
                }
        except json.JSONDecodeError as e:
            self.logger.debug(f"工具调用 JSON 直接解析失败: {e}")

        # 尝试 2: 修复未转义的反斜杠（常见于 Windows 路径）
        try:
            fixed_json = self._fix_json_escapes(json_str)
            data = json.loads(fixed_json)
            if "name" in data:
                self.logger.info("工具调用 JSON 通过反斜杠修复成功解析")
                return {
                    "name": data["name"],
                    "params": data.get("params", {}),
                }
        except json.JSONDecodeError:
            pass

        # 尝试 3: 结构感知修复
        repaired = self._repair_malformed_json(json_str)
        if repaired and "name" in repaired:
            self.logger.info("工具调用 JSON 通过结构修复成功解析")
            return {
                "name": repaired["name"],
                "params": {k: v for k, v in repaired.items() if k != "name"},
            }

        # 尝试 4: 使用正则提取关键字段
        data = self._extract_tool_info(json_str)
        if data:
            self.logger.info("工具调用 JSON 通过正则提取成功解析")
            return data

        self.logger.warning(f"工具调用 JSON 解析完全失败，原始内容: {json_str[:200]}...")
        return None

    def _fix_json_escapes(self, json_str: str) -> str:
        """
        修复 JSON 字符串中未正确转义的反斜杠（常见于 Windows 路径）

        关键改进：Windows 文件路径中的 \\b, \\t, \\n, \\r, \\f 看起来像
        合法的 JSON 转义序列，但实际上应该是字面反斜杠 + 字母。
        本方法识别疑似 Windows 路径并特殊处理。
        """

        def looks_like_windows_path(s: str) -> bool:
            """检查字符串是否像 Windows 文件路径"""
            # 1. 包含盘符（如 C:\ D:\）——最可靠的信号
            if re.search(r'[a-zA-Z]:[\\\\/]', s):
                return True
            # 2. 有文件扩展名（\.ext 在尾部）且包含反斜杠路径分隔符
            if re.search(r'[\\\\][\w\-]+\.\w{1,6}\s*$', s) and s.count('\\') >= 1:
                return True
            return False

        def fix_string(match):
            s = match.group(0)
            inner = s[1:-1]  # 去掉引号

            # 判断是否疑似 Windows 路径（包含盘符或反斜杠路径结构）
            is_path = looks_like_windows_path(inner)

            if is_path:
                # Windows 路径：将所有 \\x 序列中的反斜杠加倍
                # \\b, \\t, \\n, \\r, \\f 在这些场景下是字面反斜杠 + 字母
                result = ['"']
                i = 0
                while i < len(inner):
                    if inner[i] == '\\':
                        # 在路径上下文中，所有单反斜杠都需要转义
                        result.append('\\\\')
                        i += 1
                    else:
                        result.append(inner[i])
                        i += 1
                result.append('"')
                return ''.join(result)
            else:
                # 非路径字符串：使用保守修复
                result = ['"']
                i = 0
                while i < len(inner):
                    if inner[i] == '\\' and i + 1 < len(inner):
                        next_char = inner[i + 1]
                        if next_char in '"\\/bfnrtu':
                            # 保留合法的 JSON 转义序列
                            result.append(inner[i:i + 2])
                            i += 2
                        elif next_char == 'u' and i + 5 < len(inner):
                            hex_chars = inner[i + 2:i + 6]
                            if all(c in '0123456789abcdefABCDEF' for c in hex_chars):
                                result.append(inner[i:i + 6])
                                i += 6
                            else:
                                result.append('\\\\')
                                result.append(next_char)
                                i += 2
                        else:
                            result.append('\\\\')
                            result.append(next_char)
                            i += 2
                    else:
                        result.append(inner[i])
                        i += 1
                result.append('"')
                return ''.join(result)

        # 匹配 JSON 字符串（处理转义引号）
        return re.sub(r'"(?:[^"\\]|\\.)*"', fix_string, json_str)

    def _extract_tool_info(self, text: str) -> Optional[Dict]:
        """
        当 JSON 解析完全失败时，使用正则提取工具名称和参数

        增强版：使用括号计数提取嵌套的 params 对象

        Args:
            text: 包含工具调用的文本

        Returns:
            {"name": str, "params": dict} 或 None
        """
        # 提取 name
        name_match = re.search(r'"name"\s*:\s*"([^"]+)"', text)
        if not name_match:
            return None

        name = name_match.group(1)
        params = {}

        # 提取 params 对象：使用括号计数
        params_start = text.find('"params"')
        if params_start != -1:
            # 找到 : 后面的 {
            colon_pos = text.find(':', params_start)
            if colon_pos != -1:
                brace_str = self._extract_json_braces(text, colon_pos)
                if brace_str:
                    try:
                        params = json.loads(brace_str)
                    except json.JSONDecodeError:
                        # 对 params 对象也尝试修复转义
                        try:
                            fixed = self._fix_json_escapes(brace_str)
                            params = json.loads(fixed)
                        except json.JSONDecodeError:
                            # 最后使用简化正则提取
                            params = self._extract_params_fallback(brace_str)

        return {"name": name, "params": params}

    def _extract_params_fallback(self, params_text: str) -> Dict:
        """
        提取 params 对象中的键值对（简化正则，不要求嵌套解析）
        """
        # 只提取顶层键值对
        params = {}
        # 匹配 "key": "value"（简单字符串值）
        str_pattern = r'"([^"]+)"\s*:\s*"((?:\\.|[^"\\])*)"'
        for m in re.finditer(str_pattern, params_text):
            key = m.group(1)
            if key in params or key in ('name',):
                continue
            value = m.group(2)
            value = value.replace('\\n', '\n').replace('\\t', '\t')
            value = value.replace('\\\\', '\\').replace('\\"', '"')
            params[key] = value
        return params

    def _build_tool_feedback(self, tool_results: List[Dict]) -> str:
        """构建工具执行结果的反馈提示词"""
        lines = ["以下是你之前请求的工具执行结果，请根据结果继续完成用户任务："]
        for i, tr in enumerate(tool_results, 1):
            lines.append(f"\n### 工具 {i}: {tr['tool']}")
            lines.append(f"参数: {json.dumps(tr['params'], ensure_ascii=False)}")
            lines.append(f"结果: {json.dumps(tr['result'], ensure_ascii=False, indent=2)}")
        lines.append("\n请继续完成用户的原始请求。")
        return "\n".join(lines)

    def _clean_response(self, content: str) -> str:
        """清理响应中的工具调用标记（支持 <tool> 和 GLM 原生格式）"""
        cleaned = content
        known_tools = set(self.tool_registry.list_tools())

        # 1. 移除 <tool>...</tool> 标签及其内容
        cleaned = re.sub(
            r'<tool>\s*[\s\S]*?\s*</tool>',
            '',
            cleaned,
            flags=re.DOTALL | re.IGNORECASE,
        )

        # 2. 移除 GLM 原生格式: tool_name\n{json_params}
        for tool_name in sorted(known_tools, key=len, reverse=True):
            # 精确替换: tool_name 后面紧跟换行和 JSON 对象
            pattern = re.compile(
                rf'\b{re.escape(tool_name)}\b\s*\n?\s*(\{{[\s\S]*?\}})',
                re.DOTALL,
            )
            # 使用 brace counting 而不是非贪心匹配来正确处理嵌套 JSON
            search_pos = 0
            while True:
                idx = cleaned.find(tool_name, search_pos)
                if idx == -1:
                    break
                search_pos = idx + len(tool_name)

                json_start = cleaned.find('{', idx + len(tool_name))
                if json_start == -1 or json_start - (idx + len(tool_name)) > 5:
                    continue

                json_str = self._extract_json_braces(cleaned, json_start)
                if not json_str:
                    continue

                # 验证提取的 JSON 后，移除 tool_name + JSON
                try:
                    params = json.loads(json_str)
                    if isinstance(params, dict):
                        # 移除: 从 tool_name 开始到 JSON 结束
                        span_start = idx
                        span_end = json_start + len(json_str)
                        # 也移除前面的换行/空格
                        while span_start > 0 and cleaned[span_start - 1] in ' \t':
                            span_start -= 1
                        if span_start > 0 and cleaned[span_start - 1] == '\n':
                            span_start -= 1
                        cleaned = cleaned[:span_start] + cleaned[span_end:]
                        search_pos = span_start  # 重置搜索位置
                        break
                except (json.JSONDecodeError, TypeError):
                    continue

        # 3. 移除独立 JSON 对象（含 "name" 和 "params" 字段，裸格式）
        result_parts = []
        i = 0
        while i < len(cleaned):
            if cleaned[i] == '{':
                json_str = self._extract_json_braces(cleaned, i)
                if json_str and '"name"' in json_str and '"params"' in json_str:
                    before = cleaned[max(0, i-5):i].strip()
                    after_start = i + len(json_str)
                    after = cleaned[after_start:after_start+5].strip()
                    if (not before or before.endswith('\n') or before.endswith('。')) and \
                       (not after or after.startswith('\n') or after.startswith('。')):
                        i += len(json_str)
                        while i < len(cleaned) and cleaned[i] in ' \t':
                            i += 1
                        continue
                result_parts.append(cleaned[i])
                i += 1
            else:
                result_parts.append(cleaned[i])
                i += 1
        cleaned = ''.join(result_parts)

        # 4. 清理多余空行
        lines = cleaned.split("\n")
        result = []
        prev_empty = False
        for line in lines:
            is_empty = not line.strip()
            if is_empty and prev_empty:
                continue
            result.append(line)
            prev_empty = is_empty

        return "\n".join(result).strip()

    def direct_tool_call(self, tool_name: str, **params) -> Dict:
        """
        直接调用工具（不经过 LLM）

        Args:
            tool_name: 工具名
            **params: 工具参数

        Returns:
            工具执行结果
        """
        return self.tool_registry.call(tool_name, params)

    def get_status(self) -> Dict:
        """获取 Agent 状态"""
        return {
            "name": self.config.name,
            "version": self.config.version,
            "llm_backend": self.config.llm.backend,
            "llm_model": self.config.llm.model,
            "llm_connected": self.llm_client.check_connection() if hasattr(self.llm_client, 'check_connection') else False,
            "tools_count": len(self.tool_registry.list_tools()),
            "conversation_stats": self.session.conversation.get_stats(),
        }

    def reset(self) -> None:
        """重置 Agent 状态（清空对话历史）"""
        self.session.conversation.clear()
        self.logger.info("Agent 状态已重置")
