# -*- coding: utf-8 -*-
"""
Upcoding Agent - Git 版本管理工具模块
提供 Git 仓库初始化、配置、提交、状态查询等操作。
所有操作经过安全检查，敏感信息（密码）不暴露在日志中。
"""

import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from utils.security import SecurityChecker, SecurityError
from utils.logger import AgentLogger


class GitTool:
    """
    Git 版本管理工具

    提供完整的 Git 工作流支持：
    - 仓库初始化 (init)
    - 用户配置 (config)
    - 文件暂存 (add)
    - 提交变更 (commit)
    - 状态查询 (status)
    - 日志查看 (log)
    - 差异对比 (diff)
    - 分支管理 (branch)
    - 远程仓库管理 (remote)

    安全设计：
    - 严格禁止 git push 操作（需配置 allow_push=True 并显式确认）
    - 密码/Token 不打印到日志
    - 所有路径经过 SecurityChecker 校验
    """

    # 禁止执行的 Git 命令模式（正则匹配）
    FORBIDDEN_PATTERNS = [
        r"push\b",                  # 禁止 push
        r"--force",                 # 禁止 force
        r"-f\b",                    # 禁止 -f 简写
        r"reset\s+--hard",          # 禁止硬重置（危险）
        r"clean\s+-[d]*f",          # 禁止强制清理
    ]

    def __init__(
        self,
        security_checker: SecurityChecker,
        logger: Optional[AgentLogger] = None,
        git_config: Optional[object] = None,
    ):
        """
        初始化 Git 工具

        Args:
            security_checker: 安全校验器
            logger: 日志记录器
            git_config: GitConfig 配置对象（可选，优先从 Agent 配置加载）
        """
        self.security = security_checker
        self.logger = logger
        self.git_config = git_config

    def _run_git(
        self,
        args: List[str],
        cwd: Optional[str] = None,
        timeout: int = 60,
        capture_stderr: bool = True,
    ) -> Dict:
        """
        执行 Git 命令（底层方法）

        Args:
            args: Git 命令参数列表（不含 'git' 前缀）
            cwd: 工作目录
            timeout: 超时秒数
            capture_stderr: 是否捕获标准错误

        Returns:
            {"success": bool, "stdout": str, "stderr": str, "returncode": int, "error": str}
        """
        # 安全检查：拦截禁止的命令模式
        cmd_str = " ".join(args)
        for pattern in self.FORBIDDEN_PATTERNS:
            if re.search(pattern, cmd_str, re.IGNORECASE):
                # 额外检查：push 只有显式允许时才放行
                if "push" in pattern and self.git_config and getattr(self.git_config, "allow_push", False):
                    continue
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": f"安全拦截: Git 命令 '{cmd_str}' 被禁止 (匹配规则: {pattern})",
                    "returncode": -1,
                    "error": f"安全拦截: 禁止执行 Git {pattern} 操作",
                }

        # 路径校验（如果指定了 cwd）
        if cwd:
            try:
                self.security.validate_path(cwd, "read")
            except SecurityError as e:
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": "",
                    "returncode": -1,
                    "error": f"安全拦截: {e}",
                }

        try:
            full_cmd = ["git"] + args
            # 屏蔽密码出现在日志中
            safe_cmd = self._mask_sensitive(full_cmd)

            if self.logger:
                self.logger.info(f"Git 执行: {' '.join(safe_cmd)}")

            result = subprocess.run(
                full_cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )

            return {
                "success": result.returncode == 0,
                "stdout": result.stdout.strip(),
                "stderr": result.stderr.strip(),
                "returncode": result.returncode,
                "error": result.stderr.strip() if result.returncode != 0 else None,
            }

        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "returncode": -1,
                "error": f"Git 命令执行超时 ({timeout}s): git {' '.join(args)[:100]}",
            }
        except FileNotFoundError:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "returncode": -1,
                "error": "未找到 git 可执行文件，请确认已安装 Git",
            }
        except Exception as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "returncode": -1,
                "error": f"Git 执行异常: {e}",
            }

    def _mask_sensitive(self, cmd_parts: List[str]) -> List[str]:
        """脱敏命令中的敏感信息（密码等）用于日志输出"""
        masked = []
        skip_next = False
        for i, part in enumerate(cmd_parts):
            if skip_next:
                masked.append("***")
                skip_next = False
                continue
            # 检测包含密码的参数
            lower = part.lower()
            if any(kw in lower for kw in ("password", "passwd", "token", "secret", "credential")):
                masked.append(part)
                if i + 1 < len(cmd_parts):
                    masked.append("***")
                    skip_next = True
                continue
            # 检测 URL 中的密码 (https://user:password@host)
            url_match = re.match(r"(https?://[^:]+:)([^@]+)(@.*)", part)
            if url_match:
                masked.append(f"{url_match.group(1)}***{url_match.group(3)}")
                continue
            masked.append(part)
        return masked

    def _check_git_available(self) -> Dict:
        """检查 Git 是否可用"""
        return self._run_git(["--version"])

    # ==================== 公开 API ====================

    def init(self, dir_path: str, branch: Optional[str] = None) -> Dict:
        """
        初始化 Git 仓库

        Args:
            dir_path: 项目目录路径
            branch: 默认分支名（默认从配置读取，若未配置则用 'main'）

        Returns:
            {"success": bool, "path": str, "message": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "write")

            if not resolved.exists():
                return {"success": False, "path": str(resolved), "message": "", "error": f"目录不存在: {dir_path}"}

            # 检查是否已经是 Git 仓库
            git_dir = resolved / ".git"
            if git_dir.exists():
                return {
                    "success": True,
                    "path": str(resolved),
                    "message": f"Git 仓库已存在，无需重复初始化 (已有 {git_dir})",
                    "error": None,
                }

            # 确定分支名
            branch_name = branch
            if not branch_name and self.git_config:
                branch_name = getattr(self.git_config, "default_branch", "main")
            if not branch_name:
                branch_name = "main"

            # 执行 git init
            args = ["init", "-b", branch_name]
            result = self._run_git(args, cwd=str(resolved))

            if result["success"]:
                return {
                    "success": True,
                    "path": str(resolved),
                    "message": f"Git 仓库初始化成功 (分支: {branch_name})",
                    "output": result["stdout"],
                    "error": None,
                }
            else:
                return {
                    "success": False,
                    "path": str(resolved),
                    "message": "",
                    "error": result["error"] or "初始化失败",
                }

        except SecurityError as e:
            return {"success": False, "path": dir_path, "message": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "path": dir_path, "message": "", "error": f"Git init 异常: {e}"}

    def config_user(self, dir_path: str, user_name: Optional[str] = None,
                    user_email: Optional[str] = None) -> Dict:
        """
        配置 Git 用户名和邮箱

        Args:
            dir_path: 项目目录路径
            user_name: 用户名（默认从配置读取）
            user_email: 邮箱（默认从配置读取）

        Returns:
            {"success": bool, "user_name": str, "user_email": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "write")

            name = user_name
            email = user_email

            # 从配置读取默认值
            if not name and self.git_config:
                name = getattr(self.git_config, "user_name", "Upcoding Agent")
            if not email and self.git_config:
                email = getattr(self.git_config, "user_email", "agent@local")

            if not name:
                name = "Upcoding Agent"
            if not email:
                email = "agent@local"

            errors = []

            # 配置 user.name
            r1 = self._run_git(["config", "user.name", name], cwd=str(resolved))
            if not r1["success"]:
                errors.append(f"user.name: {r1['error']}")

            # 配置 user.email
            r2 = self._run_git(["config", "user.email", email], cwd=str(resolved))
            if not r2["success"]:
                errors.append(f"user.email: {r2['error']}")

            if errors:
                return {
                    "success": False,
                    "user_name": name,
                    "user_email": email,
                    "error": "; ".join(errors),
                }

            return {
                "success": True,
                "user_name": name,
                "user_email": email,
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "user_name": "", "user_email": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "user_name": "", "user_email": "", "error": f"配置异常: {e}"}

    def status(self, dir_path: str) -> Dict:
        """
        查看仓库状态

        Args:
            dir_path: 项目目录路径

        Returns:
            {"success": bool, "is_clean": bool, "branch": str, "status_text": str,
             "staged": [str], "unstaged": [str], "untracked": [str], "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "read")

            # 获取分支名
            branch_result = self._run_git(
                ["rev-parse", "--abbrev-ref", "HEAD"],
                cwd=str(resolved),
            )
            branch = branch_result["stdout"] if branch_result["success"] else "unknown"

            # 获取完整状态
            status_result = self._run_git(
                ["status", "--porcelain"],
                cwd=str(resolved),
            )

            if not status_result["success"]:
                return {
                    "success": False,
                    "is_clean": None,
                    "branch": branch,
                    "status_text": "",
                    "staged": [], "unstaged": [], "untracked": [],
                    "error": status_result["error"] or "获取状态失败",
                }

            status_text = status_result["stdout"]
            is_clean = not status_text.strip()

            # 解析状态
            # porcelain v1 格式: "XY filename"（XY 是两个状态字符，中间空格）
            # 关键：不能 strip() 开头，因为 " M" 的第一个字符是空格
            staged, unstaged, untracked = [], [], []
            for line in status_text.split("\n"):
                if not line:
                    continue
                if len(line) >= 4:
                    status_code = line[:2]
                    file_path = line[3:].rstrip()
                    if status_code[0] not in " ?!" and status_code[1] not in "?!" :
                        staged.append((status_code, file_path))
                    elif status_code[1] in "MD":
                        unstaged.append((status_code, file_path))
                    elif status_code[0] == "?":
                        untracked.append(file_path)

            return {
                "success": True,
                "is_clean": is_clean,
                "branch": branch,
                "status_text": status_text if status_text else "(clean)",
                "staged": [p for _, p in staged],
                "unstaged": [p for _, p in unstaged],
                "untracked": untracked,
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "is_clean": None, "branch": "", "status_text": "",
                    "staged": [], "unstaged": [], "untracked": [], "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "is_clean": None, "branch": "", "status_text": "",
                    "staged": [], "unstaged": [], "untracked": [], "error": f"状态查询异常: {e}"}

    def add(self, dir_path: str, paths: Optional[List[str]] = None) -> Dict:
        """
        将文件添加到暂存区

        Args:
            dir_path: 项目目录路径
            paths: 要添加的文件路径列表（默认 ['.'] 添加所有）

        Returns:
            {"success": bool, "added": [str], "message": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "write")

            add_paths = paths if paths else ["."]
            args = ["add"] + add_paths

            result = self._run_git(args, cwd=str(resolved), timeout=120)

            if result["success"]:
                return {
                    "success": True,
                    "added": add_paths,
                    "message": f"成功添加 {add_paths} 到暂存区",
                    "error": None,
                }
            else:
                return {
                    "success": False,
                    "added": [],
                    "message": "",
                    "error": result["error"] or "git add 失败",
                }

        except SecurityError as e:
            return {"success": False, "added": [], "message": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "added": [], "message": "", "error": f"Git add 异常: {e}"}

    def commit(self, dir_path: str, message: str, allow_empty: bool = False) -> Dict:
        """
        提交暂存区变更

        Args:
            dir_path: 项目目录路径
            message: 提交信息
            allow_empty: 是否允许空提交（默认 False）

        Returns:
            {"success": bool, "commit_hash": str, "message": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "write")

            if not message or not message.strip():
                return {
                    "success": False,
                    "commit_hash": "",
                    "message": "",
                    "error": "提交信息不能为空",
                }

            args = ["commit", "-m", message]
            if allow_empty:
                args.append("--allow-empty")

            result = self._run_git(args, cwd=str(resolved))

            if result["success"]:
                # 获取最新 commit hash
                hash_result = self._run_git(
                    ["rev-parse", "--short", "HEAD"],
                    cwd=str(resolved),
                )
                commit_hash = hash_result["stdout"] if hash_result["success"] else "unknown"

                return {
                    "success": True,
                    "commit_hash": commit_hash,
                    "message": f"提交成功 [{commit_hash}]: {message[:80]}",
                    "error": None,
                }
            else:
                return {
                    "success": False,
                    "commit_hash": "",
                    "message": "",
                    "error": result["error"] or "提交失败",
                }

        except SecurityError as e:
            return {"success": False, "commit_hash": "", "message": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "commit_hash": "", "message": "", "error": f"Git commit 异常: {e}"}

    def log(self, dir_path: str, count: int = 10, oneline: bool = True) -> Dict:
        """
        查看提交日志

        Args:
            dir_path: 项目目录路径
            count: 显示最近 N 条记录
            oneline: 是否单行显示

        Returns:
            {"success": bool, "commits": [{"hash": str, "author": str, "date": str,
             "message": str}], "raw_log": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "read")

            args = ["log", f"-{count}"]
            if oneline:
                args.append("--oneline")
            args.extend(["--decorate", "--graph"])

            result = self._run_git(args, cwd=str(resolved))

            if not result["success"]:
                return {
                    "success": False,
                    "commits": [],
                    "raw_log": "",
                    "error": result["error"] or "获取日志失败",
                }

            # 解析提交记录
            full_result = self._run_git(
                ["log", f"-{count}", "--format=%H|%an|%ad|%s", "--date=short"],
                cwd=str(resolved),
            )
            commits = []
            if full_result["success"]:
                for line in full_result["stdout"].split("\n"):
                    parts = line.split("|", 3)
                    if len(parts) == 4:
                        commits.append({
                            "hash": parts[0][:8],
                            "author": parts[1],
                            "date": parts[2],
                            "message": parts[3],
                        })

            return {
                "success": True,
                "commits": commits,
                "raw_log": result["stdout"],
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "commits": [], "raw_log": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "commits": [], "raw_log": "", "error": f"日志查询异常: {e}"}

    def diff(self, dir_path: str, staged: bool = False) -> Dict:
        """
        查看工作区差异

        Args:
            dir_path: 项目目录路径
            staged: True=查看暂存区差异, False=查看工作区差异

        Returns:
            {"success": bool, "diff_text": str, "changed_files": [str], "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "read")

            args = ["diff"]
            if staged:
                args.append("--staged")

            result = self._run_git(args, cwd=str(resolved))

            # 同时获取变更文件列表
            name_result = self._run_git(
                args + ["--name-only"],
                cwd=str(resolved),
            )
            changed_files = [
                f.strip() for f in name_result["stdout"].split("\n") if f.strip()
            ] if name_result["success"] else []

            return {
                "success": result["success"],
                "diff_text": result["stdout"] if result["stdout"] else "(无差异)",
                "changed_files": changed_files,
                "error": result["error"],
            }

        except SecurityError as e:
            return {"success": False, "diff_text": "", "changed_files": [], "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "diff_text": "", "changed_files": [], "error": f"差异查询异常: {e}"}

    def branch(self, dir_path: str, action: str = "list", branch_name: Optional[str] = None) -> Dict:
        """
        分支管理

        Args:
            dir_path: 项目目录路径
            action: 操作类型 — 'list'=列出分支, 'current'=当前分支,
                    'create'=创建新分支, 'switch'=切换分支
            branch_name: 分支名（create/switch 时必填）

        Returns:
            {"success": bool, "branches": [str], "current_branch": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "read")

            if action == "list":
                result = self._run_git(["branch", "--list"], cwd=str(resolved))
                branches = []
                current = ""
                for line in result["stdout"].split("\n"):
                    line = line.strip()
                    if line.startswith("*"):
                        current = line[1:].strip()
                        branches.append(current)
                    elif line:
                        branches.append(line)

                return {
                    "success": True,
                    "branches": branches,
                    "current_branch": current,
                    "error": None,
                }

            elif action == "current":
                result = self._run_git(
                    ["rev-parse", "--abbrev-ref", "HEAD"],
                    cwd=str(resolved),
                )
                return {
                    "success": result["success"],
                    "branches": [result["stdout"]] if result["success"] else [],
                    "current_branch": result["stdout"] if result["success"] else "",
                    "error": result["error"],
                }

            elif action == "create":
                if not branch_name:
                    return {"success": False, "branches": [], "current_branch": "",
                            "error": "创建分支需要指定 branch_name"}
                resolved = self.security.validate_path(dir_path, "write")
                result = self._run_git(
                    ["branch", branch_name],
                    cwd=str(resolved),
                )
                return {
                    "success": result["success"],
                    "branches": [branch_name] if result["success"] else [],
                    "current_branch": branch_name if result["success"] else "",
                    "error": result["error"],
                }

            elif action == "switch":
                if not branch_name:
                    return {"success": False, "branches": [], "current_branch": "",
                            "error": "切换分支需要指定 branch_name"}
                resolved = self.security.validate_path(dir_path, "write")
                result = self._run_git(
                    ["switch", branch_name],
                    cwd=str(resolved),
                )
                return {
                    "success": result["success"],
                    "branches": [],
                    "current_branch": branch_name if result["success"] else "",
                    "error": result["error"],
                }

            else:
                return {"success": False, "branches": [], "current_branch": "",
                        "error": f"未知的分支操作: {action} (支持: list, current, create, switch)"}

        except SecurityError as e:
            return {"success": False, "branches": [], "current_branch": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "branches": [], "current_branch": "", "error": f"分支操作异常: {e}"}

    def remote_add(self, dir_path: str, remote_name: Optional[str] = None,
                   remote_url: Optional[str] = None) -> Dict:
        """
        添加远程仓库

        Args:
            dir_path: 项目目录路径
            remote_name: 远程仓库名称（默认从配置读取）
            remote_url: 远程仓库地址（默认从配置读取）

        Returns:
            {"success": bool, "remote_name": str, "remote_url": str, "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "write")

            name = remote_name
            url = remote_url

            if not name and self.git_config:
                name = getattr(self.git_config, "remote_name", "origin")
            if not url and self.git_config:
                url = getattr(self.git_config, "remote_url", "")

            if not name:
                name = "origin"
            if not url:
                return {
                    "success": False,
                    "remote_name": name,
                    "remote_url": "",
                    "error": "远程仓库地址未配置 (remote_url 为空)",
                }

            # 检查是否已存在同名 remote
            check_result = self._run_git(
                ["remote", "get-url", name],
                cwd=str(resolved),
            )
            if check_result["success"]:
                # 已存在，更新 URL
                update_result = self._run_git(
                    ["remote", "set-url", name, url],
                    cwd=str(resolved),
                )
                if update_result["success"]:
                    return {
                        "success": True,
                        "remote_name": name,
                        "remote_url": self._mask_url(url),
                        "message": f"远程仓库 {name} 地址已更新",
                        "error": None,
                    }
                else:
                    return {
                        "success": False,
                        "remote_name": name,
                        "remote_url": self._mask_url(url),
                        "error": update_result["error"] or "更新远程地址失败",
                    }

            # 新建 remote
            result = self._run_git(
                ["remote", "add", name, url],
                cwd=str(resolved),
            )

            return {
                "success": result["success"],
                "remote_name": name,
                "remote_url": self._mask_url(url),
                "message": f"远程仓库 {name} 添加成功" if result["success"] else "",
                "error": result["error"],
            }

        except SecurityError as e:
            return {"success": False, "remote_name": "", "remote_url": "", "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "remote_name": "", "remote_url": "", "error": f"远程操作异常: {e}"}

    def remote_show(self, dir_path: str) -> Dict:
        """
        查看远程仓库配置

        Args:
            dir_path: 项目目录路径

        Returns:
            {"success": bool, "remotes": [{"name": str, "url": str, "type": str}], "error": str}
        """
        try:
            resolved = self.security.validate_path(dir_path, "read")

            result = self._run_git(
                ["remote", "-v"],
                cwd=str(resolved),
            )

            if not result["success"]:
                return {"success": False, "remotes": [], "error": result["error"]}

            remotes = []
            seen = set()
            for line in result["stdout"].split("\n"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    name = parts[0]
                    url = parts[1]
                    rtype = parts[2].strip("()") if len(parts) >= 3 else ""
                    if name not in seen:
                        remotes.append({
                            "name": name,
                            "url": self._mask_url(url),
                            "type": rtype,
                        })
                        seen.add(name)

            return {"success": True, "remotes": remotes, "error": None}

        except SecurityError as e:
            return {"success": False, "remotes": [], "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "remotes": [], "error": f"远程查询异常: {e}"}

    @staticmethod
    def _mask_url(url: str) -> str:
        """脱敏 URL 中的密码部分"""
        masked = re.sub(
            r"(https?://[^:]+:)([^@]+)(@.*)",
            r"\1***\3",
            url,
        )
        return masked
