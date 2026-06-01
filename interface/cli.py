# -*- coding: utf-8 -*-
"""
Upcoding Agent - 命令行交互界面
提供交互式 REPL、单条命令执行、状态查看等功能
支持彩色输出、命令历史、自动补全
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional
# from  upcoding.core import *
# 将项目根目录加入路径
project_root = Path(__file__).parent.parent.resolve()
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from upcoding_20260531.core.agent import UpcodingAgent
from upcoding_20260531.core.config import AgentConfig, load_config
from upcoding_20260531.core.session import AgentSession
from upcoding_20260531.utils.logger import AgentLogger


class Colors:
    """终端颜色代码"""
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    BG_BLUE = "\033[44m"

    @classmethod
    def enable_windows(cls):
        """在 Windows 上启用 ANSI 颜色"""
        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            except Exception:
                pass


class CLI:
    """
    命令行交互界面

    支持模式：
    1. REPL 交互模式 - 持续对话
    2. 单条命令模式 - 执行一次退出
    3. 工具直接调用模式 - 绕过 LLM 直接执行工具
    """

    # CLI 内置命令
    COMMANDS = {
        "/help": "显示帮助信息",
        "/status": "显示 Agent 状态",
        "/tools": "列出所有可用工具",
        "/clear": "清空对话历史",
        "/reset": "重置 Agent 状态",
        "/save": "保存对话历史",
        "/config": "显示当前配置",
        "/tool": "直接调用工具，格式: /tool <tool_name> [json_params]",
        "/exec": "直接执行 Python 代码，格式: /exec <code>",
        "/shell": "直接执行 Shell 命令，格式: /shell <command>",
        "/file": "文件快捷操作，格式: /file <read|write|edit|list> <path> [content]",
        "/exit": "退出程序",
        "/quit": "退出程序",
    }

    def __init__(self, config_path: Optional[str] = None):
        Colors.enable_windows()
        self.config_path = config_path
        self.agent: Optional[UpcodingAgent] = None
        self.logger: Optional[AgentLogger] = None

    def print_banner(self):
        """打印启动横幅"""
        banner = f"""
{Colors.CYAN}{Colors.BOLD}
 ██████╗ ██████╗  ██████╗ ██████╗ ██████╗ ███████╗
 ██╔═══██╗██╔══██╗██╔════╝██╔═══██╗██╔══██╗██╔════╝
 ██║   ██║██████╔╝██║     ██║   ██║██║  ██║█████╗
 ██║   ██║██╔══██╗██║     ██║   ██║██║  ██║██╔══╝
 ╚██████╔╝██║  ██║╚██████╗╚██████╔╝██████╔╝███████╗
  ╚═════╝ ╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝
{Colors.RESET}
{Colors.GREEN}  Upcoding Agent v0.1.0 - 本地 AI 编程助手{Colors.RESET}
{Colors.DIM}  输入 /help 查看可用命令，直接输入内容与 AI 对话{Colors.RESET}
"""
        print(banner)

    def print_prompt(self):
        """打印输入提示符"""
        print(f"\n{Colors.BLUE}{Colors.BOLD}Upcoding{Colors.RESET}{Colors.YELLOW} ⋙ {Colors.RESET}", end="", flush=True)

    def print_response(self, text: str):
        """打印 AI 响应"""
        print(f"\n{Colors.GREEN}{Colors.BOLD}AI:{Colors.RESET}\n{text}")

    def print_error(self, text: str):
        """打印错误信息"""
        print(f"{Colors.RED}[错误] {text}{Colors.RESET}")

    def print_info(self, text: str):
        """打印信息"""
        print(f"{Colors.CYAN}[信息] {text}{Colors.RESET}")

    def print_success(self, text: str):
        """打印成功信息"""
        print(f"{Colors.GREEN}[成功] {text}{Colors.RESET}")

    def print_tool_result(self, result: dict):
        """格式化打印工具执行结果"""
        success = result.get("success", False)
        icon = f"{Colors.GREEN}[OK]{Colors.RESET}" if success else f"{Colors.RED}[FAIL]{Colors.RESET}"
        print(f"\n{icon} {Colors.BOLD}工具执行结果:{Colors.RESET}")

        # 过滤掉内部的 None 值
        display = {k: v for k, v in result.items() if v is not None}
        try:
            print(json.dumps(display, ensure_ascii=False, indent=2))
        except UnicodeEncodeError:
            # 终端编码不支持时，使用 ascii 输出
            print(json.dumps(display, ensure_ascii=True, indent=2))

    def initialize(self):
        """初始化 Agent"""
        try:
            self.print_info("正在初始化 Agent...")
            session = AgentSession(config_path=self.config_path)
            self.agent = UpcodingAgent(session)
            self.logger = session.logger
            self.print_success("Agent 初始化完成")

            # 显示 LLM 状态
            status = self.agent.get_status()
            if status.get("llm_connected"):
                self.print_success(f"LLM 已连接: {status['llm_model']} ({status['llm_backend']})")
            else:
                self.print_info("LLM 未连接，将使用 Dummy 模式。请配置 LLM 后端以启用 AI 功能。")

        except Exception as e:
            self.print_error(f"Agent 初始化失败: {e}")
            import traceback
            traceback.print_exc()
            sys.exit(1)

    def run_repl(self):
        """运行交互式 REPL"""
        self.print_banner()
        self.initialize()

        print(f"\n{Colors.DIM}--- 对话开始 ---{Colors.RESET}\n")

        while True:
            try:
                self.print_prompt()
                user_input = input().strip()

                if not user_input:
                    continue

                # 处理内置命令
                if user_input.startswith("/"):
                    should_continue = self._handle_command(user_input)
                    if not should_continue:
                        break
                    continue

                # 处理普通对话
                self._handle_chat(user_input)

            except KeyboardInterrupt:
                print(f"\n{Colors.YELLOW}[提示] 按 Ctrl+C 再次退出，或输入 /exit{Colors.RESET}")
                try:
                    time.sleep(0.5)
                except KeyboardInterrupt:
                    break
            except EOFError:
                break

        self._shutdown()

    def _handle_chat(self, user_input: str):
        """处理普通对话"""
        try:
            print(f"{Colors.DIM}思考中...{Colors.RESET}", end="", flush=True)

            response = self.agent.chat(user_input)

            # 清除"思考中"
            print("\r" + " " * 20 + "\r", end="")

            self.print_response(response)

        except Exception as e:
            print("\r" + " " * 20 + "\r", end="")
            self.print_error(f"处理失败: {e}")
            import traceback
            traceback.print_exc()

    def _handle_command(self, cmd_input: str) -> bool:
        """
        处理内置命令

        Returns:
            True: 继续运行
            False: 退出程序
        """
        parts = cmd_input.split(None, 1)
        cmd = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        if cmd in ("/exit", "/quit"):
            return False

        elif cmd == "/help":
            self._show_help()

        elif cmd == "/status":
            self._show_status()

        elif cmd == "/tools":
            self._show_tools()

        elif cmd == "/clear":
            self.agent.reset()
            self.print_success("对话历史已清空")

        elif cmd == "/reset":
            self.agent.reset()
            self.print_success("Agent 已重置")

        elif cmd == "/config":
            self._show_config()

        elif cmd == "/tool":
            self._handle_tool_command(args)

        elif cmd == "/exec":
            self._handle_exec_command(args)

        elif cmd == "/shell":
            self._handle_shell_command(args)

        elif cmd == "/file":
            self._handle_file_command(args)

        else:
            self.print_error(f"未知命令: {cmd}，输入 /help 查看帮助")

        return True

    def _show_help(self):
        """显示帮助信息"""
        print(f"\n{Colors.BOLD}可用命令:{Colors.RESET}")
        print("-" * 50)
        for cmd, desc in self.COMMANDS.items():
            print(f"  {Colors.YELLOW}{cmd:<15}{Colors.RESET} {desc}")
        print("-" * 50)
        print(f"\n{Colors.DIM}直接输入文本即可与 AI 对话。{Colors.RESET}")

    def _show_status(self):
        """显示 Agent 状态"""
        if not self.agent:
            self.print_error("Agent 未初始化")
            return

        status = self.agent.get_status()
        print(f"\n{Colors.BOLD}Agent 状态:{Colors.RESET}")
        print(f"  名称: {status['name']}")
        print(f"  版本: {status['version']}")
        print(f"  LLM 后端: {status['llm_backend']}")
        print(f"  模型: {status['llm_model']}")
        print(f"  LLM 连接: {'✓' if status['llm_connected'] else '✗'}")
        print(f"  工具数量: {status['tools_count']}")
        print(f"  对话轮数: {status['conversation_stats']['total_messages']}")

    def _show_tools(self):
        """显示可用工具"""
        if not self.agent:
            return

        tools = self.agent.tool_registry.list_tools()
        print(f"\n{Colors.BOLD}可用工具 ({len(tools)} 个):{Colors.RESET}")
        for tool in sorted(tools):
            print(f"  • {tool}")

    def _show_config(self):
        """显示当前配置"""
        if not self.agent:
            return

        config = self.agent.config
        print(f"\n{Colors.BOLD}当前配置:{Colors.RESET}")
        print(f"  项目根目录: {config.project_root}")
        print(f"  日志目录: {config.log_dir}")
        print(f"  调试模式: {config.debug}")
        print(f"  LLM 后端: {config.llm.backend}")
        print(f"  LLM 地址: {config.llm.base_url}")
        print(f"  LLM 模型: {config.llm.model}")
        print(f"  安全严格模式: {config.security.strict_mode}")
        print(f"  允许目录: {config.security.allowed_roots}")
        print(f"  代码超时: {config.security.code_timeout}秒")
        print(f"  pip 源: {config.tools.pip_index_url or '默认'}")

    def _handle_tool_command(self, args: str):
        """处理 /tool 命令"""
        if not args:
            self.print_error("用法: /tool <tool_name> [json_params]")
            return

        parts = args.split(None, 1)
        tool_name = parts[0]

        try:
            params = json.loads(parts[1]) if len(parts) > 1 else {}
        except json.JSONDecodeError:
            self.print_error("参数必须是有效的 JSON 格式")
            return

        self.print_info(f"调用工具: {tool_name}")
        result = self.agent.direct_tool_call(tool_name, **params)
        self.print_tool_result(result)

    def _handle_exec_command(self, code: str):
        """处理 /exec 命令"""
        if not code:
            self.print_error("用法: /exec <Python 代码>")
            return

        self.print_info("执行 Python 代码...")
        result = self.agent.direct_tool_call("execute_python", code=code)
        self.print_tool_result(result)

    def _handle_shell_command(self, command: str):
        """处理 /shell 命令"""
        if not command:
            self.print_error("用法: /shell <命令>")
            return

        self.print_info(f"执行 Shell: {command}")
        result = self.agent.direct_tool_call("execute_shell", command=command)
        self.print_tool_result(result)

    def _handle_file_command(self, args: str):
        """处理 /file 命令"""
        parts = args.split(None, 2)
        if len(parts) < 2:
            self.print_error("用法: /file <read|write|edit|list> <path> [content]")
            return

        action, path = parts[0], parts[1]
        content = parts[2] if len(parts) > 2 else ""

        if action == "read":
            result = self.agent.direct_tool_call("read_file", file_path=path)
            if result.get("success"):
                print(f"\n{Colors.BOLD}{path}:{Colors.RESET}")
                print(result["content"])
            else:
                self.print_error(result.get("error", "读取失败"))

        elif action == "write":
            if not content:
                self.print_error("写入需要提供内容")
                return
            result = self.agent.direct_tool_call("write_file", file_path=path, content=content)
            self.print_tool_result(result)

        elif action == "list":
            result = self.agent.direct_tool_call("list_directory", dir_path=path, recursive=True)
            if result.get("success"):
                print(f"\n{Colors.BOLD}目录: {path}{Colors.RESET}")
                for entry in result.get("entries", []):
                    icon = "📁" if entry["type"] == "directory" else "📄"
                    print(f"  {icon} {entry['name']}")
            else:
                self.print_error(result.get("error", "列出失败"))

        else:
            self.print_error(f"未知文件操作: {action}")

    def run_single(self, message: str):
        """执行单条命令并退出"""
        self.initialize()
        response = self.agent.chat(message)
        print(response)
        self._shutdown()

    def run_direct_tool(self, tool_name: str, params: dict):
        """直接执行工具并退出"""
        self.initialize()
        result = self.agent.direct_tool_call(tool_name, **params)
        try:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except UnicodeEncodeError:
            print(json.dumps(result, ensure_ascii=True, indent=2))
        self._shutdown()

    def _shutdown(self):
        """关闭清理"""
        print(f"\n{Colors.DIM}--- 再见 ---{Colors.RESET}")


def main():
    """CLI 入口"""
    parser = argparse.ArgumentParser(
        description="Upcoding Agent - 本地 AI 编程助手",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m interface.cli                    # 交互式模式
  python -m interface.cli -m "帮我写个排序函数"  # 单条命令
  python -m interface.cli -t read_file -p '{"file_path": "main.py"}'  # 直接调用工具
        """,
    )

    parser.add_argument(
        "-c", "--config",
        help="配置文件路径（默认: config.json）",
        default=None,
    )
    parser.add_argument(
        "-m", "--message",
        help="单条命令模式：执行指定消息然后退出",
        default=None,
    )
    parser.add_argument(
        "-t", "--tool",
        help="直接调用工具模式",
        default=None,
    )
    parser.add_argument(
        "-p", "--params",
        help="工具参数（JSON 格式）",
        default="{}",
    )

    args = parser.parse_args()

    cli = CLI(config_path=args.config)

    if args.tool:
        # 直接调用工具模式
        try:
            params = json.loads(args.params)
        except json.JSONDecodeError as e:
            print(f"[错误] 参数 JSON 解析失败: {e}")
            sys.exit(1)
        cli.run_direct_tool(args.tool, params)

    elif args.message:
        # 单条命令模式
        cli.run_single(args.message)

    else:
        # 交互式 REPL 模式
        cli.run_repl()


if __name__ == "__main__":
    main()
