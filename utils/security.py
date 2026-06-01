# -*- coding: utf-8 -*-
"""
Upcoding Agent - 安全校验模块
提供路径安全校验、命令黑名单过滤、敏感信息检测等安全机制
确保 Agent 在内网环境中安全可控地执行操作
"""

import os
import re
from pathlib import Path
from typing import List, Optional, Set, Tuple


class SecurityError(Exception):
    """安全违规异常"""
    pass


class SecurityChecker:
    """
    安全检查器：对 Agent 的所有操作进行安全预审

    核心原则：
    1. 路径白名单/黑名单机制 - 禁止访问系统关键目录
    2. 命令黑名单 - 禁止执行高危系统命令
    3. 敏感信息检测 - 防止泄露密钥、密码等
    4. 沙箱边界校验 - 确保代码执行在受控范围内
    """

    # 禁止访问的系统关键目录（绝对路径匹配）
    BLOCKED_PATHS: List[str] = [
        "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64",
        "/boot", "/dev", "/proc", "/sys", "/var/log",
        "C:\\Windows", "C:\\Program Files", "C:\\ProgramData",
        "C:\\System32", "C:\\SysWOW64",
    ]

    # Shell 命令黑名单（禁止执行的危险命令）
    BLOCKED_COMMANDS: Set[str] = {
        "rm -rf /", "rm -rf /*", "rm -rf ~", "rm -rf ~/*",
        "mkfs", "dd if=/dev/zero", "format", ":(){:|:&};:",
        "del /f /s /q c:\\", "rd /s /q c:\\",
        "powershell -enc", "powershell -encoded",
        "cmd /c", "cmd /k",
        "reg delete", "regedit /s",
    }

    # 敏感信息正则模式（用于检测是否包含密钥/密码）
    SENSITIVE_PATTERNS: List[Tuple[str, str]] = [
        (r"password\s*[=:]\s*[^\s\"']+", "password"),
        (r"secret\s*[=:]\s*[^\s\"']+", "secret"),
        (r"api[_-]?key\s*[=:]\s*[^\s\"']+", "api_key"),
        (r"token\s*[=:]\s*[^\s\"']+", "token"),
        (r"private[_-]?key", "private_key"),
        (r"-----BEGIN (RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----", "pem_key"),
        (r"AKIA[0-9A-Z]{16}", "aws_access_key"),
        (r"ghp_[a-zA-Z0-9]{36}", "github_token"),
    ]

    def __init__(
        self,
        allowed_roots: Optional[List[str]] = None,
        custom_blocked_commands: Optional[Set[str]] = None,
        strict_mode: bool = True,
    ):
        """
        初始化安全检查器

        Args:
            allowed_roots: 允许访问的根目录列表（白名单模式）
            custom_blocked_commands: 自定义命令黑名单
            strict_mode: 严格模式（True=拒绝任何可疑操作）
        """
        self.allowed_roots = allowed_roots or []
        self.custom_blocked_commands = custom_blocked_commands or set()
        self.strict_mode = strict_mode
        self.blocked_commands = self.BLOCKED_COMMANDS | self.custom_blocked_commands

    def validate_path(self, path: str, operation: str = "read") -> Path:
        """
        校验文件路径是否安全

        Args:
            path: 待校验的路径
            operation: 操作类型（read/write/execute/delete）

        Returns:
            解析后的 Path 对象

        Raises:
            SecurityError: 路径不安全时抛出
        """
        # 解析绝对路径（strict=False 避免因目标路径暂时不存在而抛异常）
        try:
            resolved = Path(path).resolve(strict=False)
        except Exception as e:
            raise SecurityError(f"无效路径: {path} - {e}")

        path_str = str(resolved).lower()

        # 检查是否命中黑名单路径
        for blocked in self.BLOCKED_PATHS:
            blocked_lower = blocked.lower()
            if path_str.startswith(blocked_lower) or path_str == blocked_lower:
                raise SecurityError(
                    f"安全拦截: 禁止访问系统关键目录 '{blocked}' (操作: {operation})"
                )

        # 白名单模式：如果配置了 allowed_roots，则只允许访问这些目录下的文件
        if self.allowed_roots:
            in_allowed = any(
                str(resolved).lower().startswith(root.lower().rstrip("/\\"))
                for root in self.allowed_roots
            )
            if not in_allowed:
                raise SecurityError(
                    f"安全拦截: 路径 '{resolved}' 不在允许访问的目录范围内 "
                    f"(允许: {self.allowed_roots})"
                )

        return resolved

    def validate_shell_command(self, command: str) -> str:
        """
        校验 Shell 命令是否安全

        Args:
            command: 待执行的命令字符串

        Returns:
            清洗后的命令

        Raises:
            SecurityError: 命令包含危险操作时抛出
        """
        cmd_lower = command.lower().strip()

        # 空命令检查
        if not cmd_lower:
            raise SecurityError("安全拦截: 空命令")

        # 黑名单匹配
        for blocked in self.blocked_commands:
            if blocked.lower() in cmd_lower:
                raise SecurityError(
                    f"安全拦截: 命令包含危险操作 '{blocked}'"
                )

        # 检测路径穿越攻击
        if ".." in command and not self._is_safe_path_traversal(command):
            raise SecurityError("安全拦截: 检测到可疑路径穿越")

        # 检测管道和重定向滥用（简单规则）
        dangerous_patterns = [
            r">\s*/dev/(sd|hd|xvd)",
            r"<\s*/dev/urandom",
        ]
        for pattern in dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                raise SecurityError(f"安全拦截: 检测到危险重定向模式 '{pattern}'")

        return command

    def validate_code_source(self, code: str, allowed_imports: Optional[Set[str]] = None) -> str:
        """
        校验待执行的 Python 代码是否安全

        Args:
            code: Python 源代码
            allowed_imports: 允许导入的模块白名单

        Returns:
            校验通过的代码

        Raises:
            SecurityError: 代码包含危险操作时抛出
        """
        # 检测危险导入
        dangerous_imports = {
            "os.system", "subprocess.call", "subprocess.run", "subprocess.Popen",
            "eval", "exec", "compile", "__import__",
            "socket", "urllib.request.urlopen", "http.client",
            "ctypes", "mmap", "resource",
        }

        for dangerous in dangerous_imports:
            # 简单字符串检测（生产环境应使用 AST 解析）
            patterns = [
                rf"import\s+{re.escape(dangerous.split('.')[0])}",
                rf"from\s+{re.escape(dangerous.split('.')[0])}\s+import",
            ]
            for pattern in patterns:
                if re.search(pattern, code, re.IGNORECASE):
                    # 检查是否在白名单中
                    module = dangerous.split('.')[0]
                    if allowed_imports and module in allowed_imports:
                        continue
                    raise SecurityError(
                        f"安全拦截: 代码包含危险导入 '{dangerous}'"
                    )

        # 检测 eval/exec 直接调用
        if re.search(r"\beval\s*\(", code) or re.search(r"\bexec\s*\(", code):
            raise SecurityError("安全拦截: 代码包含 eval/exec 调用")

        return code

    def scan_sensitive_info(self, content: str) -> List[dict]:
        """
        扫描内容中的敏感信息

        Args:
            content: 待扫描的文本内容

        Returns:
            检测到的敏感信息列表 [{type, match, position}]
        """
        findings = []
        for pattern, info_type in self.SENSITIVE_PATTERNS:
            for match in re.finditer(pattern, content, re.IGNORECASE):
                findings.append({
                    "type": info_type,
                    "match": match.group()[:50],  # 截断防止泄露
                    "position": (match.start(), match.end()),
                })
        return findings

    def _is_safe_path_traversal(self, command: str) -> bool:
        """判断路径穿越是否在安全范围内"""
        # 简单的启发式规则：允许 git 等常见命令中的 ..
        safe_prefixes = ["git ", "cd ", "ls ", "dir "]
        return any(command.lower().startswith(p) for p in safe_prefixes)

    def check_file_size(self, file_path: str, max_size_mb: float = 100.0) -> None:
        """
        检查文件大小是否超出限制

        Args:
            file_path: 文件路径
            max_size_mb: 最大允许大小（MB）

        Raises:
            SecurityError: 文件过大时抛出
        """
        try:
            size = os.path.getsize(file_path)
            max_size = max_size_mb * 1024 * 1024
            if size > max_size:
                raise SecurityError(
                    f"安全拦截: 文件大小 {size / 1024 / 1024:.1f}MB "
                    f"超过限制 {max_size_mb}MB"
                )
        except OSError as e:
            raise SecurityError(f"无法检查文件大小: {e}")


# 全局默认安全检查器实例
default_checker = SecurityChecker()
