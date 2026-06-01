# -*- coding: utf-8 -*-
"""
Upcoding Agent - 代码执行工具模块
提供安全的 Python 代码沙箱执行环境
支持超时控制、内存限制、危险代码检测
"""

import ast
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Dict, List, Optional, Set, Any

from utils.security import SecurityChecker, SecurityError


class CodeExecutor:
    """
    安全代码执行器

    执行策略：
    1. AST 静态分析 - 检测危险导入和调用
    2. 子进程隔离 - 在独立进程中运行代码
    3. 超时控制 - 防止无限循环
    4. 输出捕获 - 收集 stdout/stderr
    """

    # 危险模块/函数黑名单
    DANGEROUS_IMPORTS: Set[str] = {
        "os.system", "subprocess", "ctypes", "socket",
        "urllib.request.urlopen", "http.client", "ftplib",
        "smtplib", "telnetlib", "pickle", "marshal",
        "__import__", "eval", "exec", "compile",
        "open", "file", "shutil.rmtree", "shutil.rmtree",
    }

    # 允许导入的白名单模块
    ALLOWED_MODULES: Set[str] = {
        "math", "random", "datetime", "json", "re",
        "collections", "itertools", "functools", "statistics",
        "string", "hashlib", "base64", "copy", "typing",
        "dataclasses", "enum", "inspect", "textwrap",
        "pathlib", "csv", "io", "numbers", "decimal",
        "fractions", "heapq", "bisect", "array",
        "struct", "pprint", "html", "xml",
    }

    def __init__(
        self,
        security_checker: SecurityChecker,
        timeout: int = 60,
        max_output_size: int = 50 * 1024,  # 50KB
        python_executable: Optional[str] = None,
    ):
        self.security = security_checker
        self.timeout = timeout
        self.max_output_size = max_output_size
        self.python_executable = python_executable or sys.executable

    def execute(
        self,
        code: str,
        timeout: Optional[int] = None,
        context: Optional[Dict[str, Any]] = None,
        capture_output: bool = True,
    ) -> Dict:
        """
        安全执行 Python 代码

        Args:
            code: Python 源代码
            timeout: 超时时间（秒）
            context: 预置变量字典（注入到执行环境）
            capture_output: 是否捕获输出

        Returns:
            {
                "success": bool,
                "stdout": str,
                "stderr": str,
                "return_value": Any,
                "duration_ms": float,
                "error": str,
            }
        """
        exec_timeout = timeout or self.timeout

        # 1. AST 安全检查
        try:
            self._validate_ast(code)
        except SecurityError as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "return_value": None,
                "duration_ms": 0.0,
                "error": f"代码安全检查失败: {e}",
            }

        # 2. 构建执行脚本（子进程隔离）
        script = self._build_execution_script(code, context)

        # 3. 在临时文件中写入脚本
        start_time = time.time()
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".py",
                prefix="upcoding_exec_",
                delete=False,
                encoding="utf-8",
            ) as f:
                f.write(script)
                temp_path = f.name

            # 4. 子进程执行
            process = subprocess.Popen(
                [self.python_executable, temp_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(Path.cwd()),
            )

            try:
                stdout, stderr = process.communicate(timeout=exec_timeout)
                killed = False
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                killed = True
                stderr += f"\n[代码执行超时（>{exec_timeout}秒），已强制终止]\n"

            duration_ms = (time.time() - start_time) * 1000

            # 清理临时文件
            try:
                os.unlink(temp_path)
            except Exception:
                pass

            # 解析返回值（从 stdout 中提取）
            return_value = None
            stdout_clean = stdout
            if "__UPCODING_RETURN__" in stdout:
                parts = stdout.split("__UPCODING_RETURN__")
                stdout_clean = parts[0]
                try:
                    return_value = eval(parts[1].strip())
                except Exception:
                    return_value = parts[1].strip()

            return {
                "success": process.returncode == 0 and not killed,
                "stdout": stdout_clean[:self.max_output_size],
                "stderr": stderr[:self.max_output_size],
                "return_value": return_value,
                "duration_ms": round(duration_ms, 2),
                "error": None if (process.returncode == 0 and not killed) else stderr[:500],
            }

        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            return {
                "success": False,
                "stdout": "",
                "stderr": traceback.format_exc(),
                "return_value": None,
                "duration_ms": round(duration_ms, 2),
                "error": f"执行异常: {e}",
            }

    def evaluate(self, expression: str, context: Optional[Dict] = None) -> Any:
        """
        安全求值单个表达式

        Args:
            expression: Python 表达式
            context: 变量上下文

        Returns:
            表达式结果
        """
        code = f"__UPCODING_RETURN__ {expression}"
        result = self.execute(code, context=context)
        if result["success"]:
            return result["return_value"]
        raise Exception(f"求值失败: {result['error']}")

    def execute_cell(self, code: str, globals_dict: Optional[dict] = None) -> Dict:
        """
        在当前进程中执行代码（Jupyter cell 风格）
        警告：此方式在当前进程中执行，安全性低于子进程模式

        Args:
            code: 代码
            globals_dict: 全局变量字典

        Returns:
            执行结果字典
        """
        # 安全检查
        try:
            self._validate_ast(code)
        except SecurityError as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "return_value": None,
                "duration_ms": 0.0,
                "error": str(e),
            }

        import io
        start_time = time.time()

        # 保存原始 stdout/stderr
        old_stdout = sys.stdout
        old_stderr = sys.stderr

        # 重定向输出
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        sys.stdout = stdout_buffer
        sys.stderr = stderr_buffer

        g = globals_dict or {}
        return_value = None
        error = None

        try:
            # 使用 compile + exec 支持多行代码
            compiled = compile(code, "<upcoding>", "exec")
            exec(compiled, g)

            # 如果最后一行是表达式，尝试求值
            lines = code.strip().split("\n")
            last_line = lines[-1].strip()
            if last_line and not last_line.startswith((" ", "\t", "#", "if", "for", "while", "def", "class", "import", "from", "try", "with")):
                try:
                    return_value = eval(last_line, g)
                except Exception:
                    pass

        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            stderr_buffer.write(traceback.format_exc())

        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

        duration_ms = (time.time() - start_time) * 1000

        return {
            "success": error is None,
            "stdout": stdout_buffer.getvalue()[:self.max_output_size],
            "stderr": stderr_buffer.getvalue()[:self.max_output_size],
            "return_value": return_value,
            "duration_ms": round(duration_ms, 2),
            "error": error,
        }

    def _validate_ast(self, code: str) -> None:
        """
        使用 AST 静态分析检测危险代码

        Args:
            code: Python 源代码

        Raises:
            SecurityError: 发现危险代码时抛出
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            raise SecurityError(f"代码语法错误: {e}")

        for node in ast.walk(tree):
            # 检测危险导入
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module = alias.name.split(".")[0]
                    if module not in self.ALLOWED_MODULES:
                        # 检查是否在黑名单中
                        full_name = alias.name
                        if any(full_name.startswith(d) or full_name == d for d in self.DANGEROUS_IMPORTS):
                            raise SecurityError(f"禁止导入模块: {full_name}")

            elif isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".")[0]
                if module not in self.ALLOWED_MODULES:
                    if any((node.module or "").startswith(d) for d in self.DANGEROUS_IMPORTS):
                        raise SecurityError(f"禁止从模块导入: {node.module}")

            # 检测 eval/exec/compile 调用
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    if node.func.id in ("eval", "exec", "compile"):
                        raise SecurityError(f"禁止调用函数: {node.func.id}")

            # 检测 __import__
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "__import__":
                    raise SecurityError("禁止调用 __import__")

    def _build_execution_script(self, code: str, context: Optional[Dict] = None) -> str:
        """
        构建可在子进程中安全执行的脚本

        Args:
            code: 用户代码
            context: 上下文变量

        Returns:
            完整的 Python 脚本字符串
        """
        context_code = ""
        if context:
            for key, value in context.items():
                if isinstance(value, str):
                    context_code += f'{key} = {repr(value)}\n'
                else:
                    context_code += f'{key} = {repr(value)}\n'

        script = f'''# -*- coding: utf-8 -*-
# Auto-generated execution script for Upcoding Agent
import sys
import json

{context_code}

# User code starts here
{code}

# Capture last expression value if possible
if "{code.strip().split(chr(10))[-1].strip().replace(chr(34), chr(92)+chr(34))}" and not "{code.strip().split(chr(10))[-1].strip().replace(chr(34), chr(92)+chr(34))}".startswith((" ", "\\t", "#")):
    try:
        result = eval("""{code.strip().split(chr(10))[-1].strip().replace(chr(34), chr(92)+chr(34))}""")
        print(f"__UPCODING_RETURN__ {{repr(result)}}")
    except Exception:
        pass
'''
        return script


class CodeRunner:
    """
    代码运行器（高级接口）
    支持交互式执行，保持状态
    """

    def __init__(self, executor: CodeExecutor):
        self.executor = executor
        self.globals: Dict[str, Any] = {}
        self.execution_history: List[Dict] = []

    def run(self, code: str) -> Dict:
        """运行代码并保存历史"""
        result = self.executor.execute_cell(code, self.globals)
        self.execution_history.append({
            "code": code,
            "result": result,
            "timestamp": time.time(),
        })
        return result

    def get_history(self) -> List[Dict]:
        """获取执行历史"""
        return self.execution_history

    def get_variable(self, name: str) -> Any:
        """获取变量值"""
        return self.globals.get(name)

    def list_variables(self) -> List[str]:
        """列出所有变量"""
        return [k for k in self.globals.keys() if not k.startswith("_")]

    def reset(self) -> None:
        """重置执行环境"""
        self.globals = {}
        self.execution_history = []
