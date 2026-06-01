# -*- coding: utf-8 -*-
"""
Upcoding Agent - Shell 执行工具模块
提供受限的 Shell 命令执行能力
所有命令经过安全校验，超时自动终止
"""

import subprocess
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional

from utils.security import SecurityChecker, SecurityError


class ShellTool:
    """
    安全 Shell 执行工具

    安全策略：
    1. 命令黑名单过滤
    2. 超时自动终止
    3. 输出截断防止内存溢出
    4. 工作目录限制
    """

    def __init__(
        self,
        security_checker: SecurityChecker,
        default_timeout: int = 60,
        max_output_size: int = 100 * 1024,  # 100KB
        working_directory: Optional[str] = None,
    ):
        self.security = security_checker
        self.default_timeout = default_timeout
        self.max_output_size = max_output_size
        self.working_directory = Path(working_directory).resolve() if working_directory else Path.cwd()

    def execute(
        self,
        command: str,
        timeout: Optional[int] = None,
        cwd: Optional[str] = None,
        env: Optional[dict] = None,
        shell: bool = True,
    ) -> Dict:
        """
        执行 Shell 命令

        Args:
            command: 命令字符串
            timeout: 超时时间（秒）
            cwd: 工作目录
            env: 环境变量
            shell: 是否通过 shell 执行

        Returns:
            {
                "success": bool,
                "returncode": int,
                "stdout": str,
                "stderr": str,
                "duration_ms": float,
                "command": str,
                "error": str,
            }
        """
        exec_timeout = timeout or self.default_timeout

        # 安全校验
        try:
            safe_command = self.security.validate_shell_command(command)
        except SecurityError as e:
            return {
                "success": False,
                "returncode": -1,
                "stdout": "",
                "stderr": "",
                "duration_ms": 0.0,
                "command": command,
                "error": str(e),
            }

        # 确定工作目录
        work_dir = Path(cwd).resolve() if cwd else self.working_directory
        try:
            self.security.validate_path(str(work_dir), "execute")
        except SecurityError as e:
            return {
                "success": False, "returncode": -1, "stdout": "", "stderr": "",
                "duration_ms": 0.0, "command": command, "error": str(e),
            }

        import time
        start_time = time.time()

        try:
            # 使用 subprocess 执行
            process = subprocess.Popen(
                safe_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(work_dir),
                env={**dict(os.environ), **(env or {})} if env else None,
                shell=shell,
            )

            # 带超时的输出收集
            stdout_data = []
            stderr_data = []
            killed = False

            def reader(pipe, collector):
                try:
                    for line in iter(pipe.readline, ''):
                        collector.append(line)
                        if sum(len(s) for s in collector) > self.max_output_size:
                            collector.append("\n[输出已截断，超出大小限制]\n")
                            break
                finally:
                    pipe.close()

            stdout_thread = threading.Thread(target=reader, args=(process.stdout, stdout_data))
            stderr_thread = threading.Thread(target=reader, args=(process.stderr, stderr_data))
            stdout_thread.start()
            stderr_thread.start()

            try:
                returncode = process.wait(timeout=exec_timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                killed = True
                returncode = -9

            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)

            stdout = "".join(stdout_data)
            stderr = "".join(stderr_data)

            if killed:
                stderr += f"\n[命令执行超时（>{exec_timeout}秒），已强制终止]\n"

            duration_ms = (time.time() - start_time) * 1000

            return {
                "success": returncode == 0 and not killed,
                "returncode": returncode,
                "stdout": stdout[:self.max_output_size],
                "stderr": stderr[:self.max_output_size],
                "duration_ms": round(duration_ms, 2),
                "command": safe_command,
                "error": None if (returncode == 0 and not killed) else f"返回码: {returncode}",
            }

        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            return {
                "success": False,
                "returncode": -1,
                "stdout": "",
                "stderr": "",
                "duration_ms": round(duration_ms, 2),
                "command": safe_command,
                "error": f"执行异常: {e}",
            }

    def execute_simple(self, command: str, timeout: Optional[int] = None) -> str:
        """
        简化版执行，只返回 stdout 字符串

        Args:
            command: 命令
            timeout: 超时

        Returns:
            stdout 内容（失败时返回错误信息）
        """
        result = self.execute(command, timeout=timeout)
        if result["success"]:
            return result["stdout"]
        return f"执行失败: {result['error'] or result['stderr']}"

    def which(self, program: str) -> Optional[str]:
        """
        查找可执行文件路径

        Args:
            program: 程序名

        Returns:
            可执行文件路径或 None
        """
        # Windows 下使用 where，Linux/Mac 使用 which
        if sys.platform == "win32":
            result = self.execute(f"where {program}", timeout=5)
        else:
            result = self.execute(f"which {program}", timeout=5)

        if result["success"] and result["stdout"].strip():
            return result["stdout"].strip().split("\n")[0]
        return None

    def check_command(self, command: str) -> bool:
        """
        检查命令是否可用

        Args:
            command: 命令名

        Returns:
            是否可用
        """
        return self.which(command) is not None


# 需要导入 os 用于环境变量
import os
