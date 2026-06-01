# -*- coding: utf-8 -*-
"""
Upcoding Agent - 日志工具模块
提供统一的日志记录功能，支持文件和控制台双输出
"""

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional


class AgentLogger:
    """Agent 专用日志器：支持彩色控制台输出 + 文件持久化"""

    # 日志级别颜色映射（ANSI 转义码）
    COLORS = {
        "DEBUG": "\033[36m",      # 青色
        "INFO": "\033[32m",       # 绿色
        "WARNING": "\033[33m",    # 黄色
        "ERROR": "\033[31m",      # 红色
        "CRITICAL": "\033[35m",   # 紫色
        "RESET": "\033[0m",       # 重置
    }

    def __init__(
        self,
        name: str = "Upcoding",
        log_dir: Optional[str] = None,
        level: int = logging.DEBUG,
        console_level: int = logging.INFO,
    ):
        self.name = name
        self.logger = logging.getLogger(name)
        self.logger.setLevel(level)
        self.logger.handlers = []  # 清除已有处理器，避免重复

        # 统一日志格式
        self.formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # 控制台处理器（带颜色）
        self._setup_console_handler(console_level)

        # 文件处理器（持久化）
        if log_dir:
            self._setup_file_handler(log_dir, level)

    def _setup_console_handler(self, level: int) -> None:
        """配置彩色控制台输出"""
        class ColorHandler(logging.StreamHandler):
            def emit(self, record):
                color = AgentLogger.COLORS.get(record.levelname, AgentLogger.COLORS["RESET"])
                reset = AgentLogger.COLORS["RESET"]
                # 在 Windows 上尝试启用 ANSI 颜色支持并设置 UTF-8 编码
                if sys.platform == "win32":
                    try:
                        import ctypes
                        kernel32 = ctypes.windll.kernel32
                        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
                    except Exception:
                        pass
                    # 强制设置 stdout 编码为 utf-8，避免中文乱码
                    try:
                        if hasattr(sys.stdout, "reconfigure"):
                            sys.stdout.reconfigure(encoding="utf-8")
                        elif hasattr(sys.stdout, "buffer"):
                            import io
                            sys.stdout = io.TextIOWrapper(
                                sys.stdout.buffer, encoding="utf-8", errors="replace"
                            )
                    except Exception:
                        pass
                original_levelname = record.levelname
                record.levelname = f"{color}{record.levelname}{reset}"
                try:
                    msg = self.format(record)
                    stream = self.stream
                    try:
                        stream.write(msg + self.terminator)
                    except UnicodeEncodeError:
                        # 终端编码不支持时，使用替换模式
                        safe_msg = msg.encode(
                            stream.encoding or "ascii", "replace"
                        ).decode(stream.encoding or "ascii")
                        stream.write(safe_msg + self.terminator)
                    self.flush()
                except Exception:
                    self.handleError(record)
                finally:
                    record.levelname = original_levelname

        console_handler = ColorHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(self.formatter)
        self.logger.addHandler(console_handler)

    def _setup_file_handler(self, log_dir: str, level: int) -> None:
        """配置日志文件持久化，按天滚动"""
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)

        # 使用日期命名日志文件
        today = datetime.now().strftime("%Y-%m-%d")
        log_file = log_path / f"upcoding_{today}.log"

        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(self.formatter)
        self.logger.addHandler(file_handler)

    def debug(self, msg: str) -> None:
        self.logger.debug(msg)

    def info(self, msg: str) -> None:
        self.logger.info(msg)

    def warning(self, msg: str) -> None:
        self.logger.warning(msg)

    def error(self, msg: str) -> None:
        self.logger.error(msg)

    def critical(self, msg: str) -> None:
        self.logger.critical(msg)

    def tool_call(self, tool_name: str, params: dict) -> None:
        """记录工具调用"""
        self.logger.info(f"[TOOL] 工具调用: {tool_name} | 参数: {params}")

    def tool_result(self, tool_name: str, success: bool, result: str) -> None:
        """记录工具执行结果"""
        icon = "[OK]" if success else "[FAIL]"
        self.logger.info(f"{icon} 工具结果: {tool_name} | 成功={success} | 结果: {result[:200]}...")

    def llm_request(self, model: str, prompt_len: int) -> None:
        """记录 LLM 请求"""
        self.logger.info(f"[LLM] 请求: model={model}, prompt_length={prompt_len}")

    def llm_response(self, model: str, response_len: int, duration_ms: float) -> None:
        """记录 LLM 响应"""
        self.logger.info(
            f"[LLM] 响应: model={model}, response_length={response_len}, "
            f"duration={duration_ms:.0f}ms"
        )


# 全局日志实例（懒加载）
_logger_instance: Optional[AgentLogger] = None


def get_logger(
    log_dir: Optional[str] = None,
    level: int = logging.DEBUG,
) -> AgentLogger:
    """获取全局日志实例"""
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = AgentLogger(log_dir=log_dir, level=level)
    return _logger_instance
