# -*- coding: utf-8 -*-
"""
Upcoding Agent - 文件操作工具模块
提供文件读取、写入、修改、搜索等操作
所有操作经过安全检查，支持大文件分段读取
"""

import fnmatch
import os
import re
import shutil
from pathlib import Path
from typing import List, Optional, Dict, Tuple, Union

from utils.security import SecurityChecker, SecurityError


class FileTool:
    """
    文件操作工具

    支持的文件编码自动检测（UTF-8, GBK, GB2312, Latin-1）
    支持二进制文件检测与跳过
    所有操作受安全校验器约束
    """

    # 支持的文本编码列表（按优先级）
    ENCODINGS = ["utf-8", "utf-8-sig", "gbk", "gb2312", "gb18030", "latin-1"]

    # 二进制文件扩展名（跳过编码尝试）
    BINARY_EXTENSIONS = {
        ".exe", ".dll", ".bin", ".so", ".dylib", ".o", ".obj",
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico", ".webp",
        ".mp3", ".mp4", ".wav", ".avi", ".mkv", ".mov",
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".db", ".sqlite", ".sqlite3",
    }

    def __init__(self, security_checker: SecurityChecker, max_file_size_mb: float = 50.0):
        self.security = security_checker
        self.max_file_size_mb = max_file_size_mb

    def read_file(
        self,
        file_path: str,
        offset: int = 0,
        limit: Optional[int] = None,
        encoding: Optional[str] = None,
    ) -> Dict:
        """
        读取文件内容

        Args:
            file_path: 文件路径
            offset: 起始行号（1-based，0 表示从头）
            limit: 最大读取行数
            encoding: 指定编码（None 则自动检测）

        Returns:
            {
                "success": bool,
                "content": str,       # 文件内容
                "encoding": str,      # 实际使用的编码
                "lines": int,         # 总行数（估算或精确）
                "total_size": int,    # 文件字节大小
                "line_range": tuple,  # 实际读取的行范围
                "error": str,         # 错误信息（失败时）
            }
        """
        try:
            # 安全检查
            resolved_path = self.security.validate_path(file_path, "read")
            self.security.check_file_size(str(resolved_path), self.max_file_size_mb)

            # 检查是否二进制文件
            if self._is_binary_file(resolved_path):
                return {
                    "success": False,
                    "content": "",
                    "encoding": "binary",
                    "lines": 0,
                    "total_size": resolved_path.stat().st_size,
                    "line_range": (0, 0),
                    "error": "二进制文件，不支持文本读取",
                }

            # 检测编码
            detected_encoding = encoding or self._detect_encoding(resolved_path)

            # 读取内容
            with open(resolved_path, "r", encoding=detected_encoding, errors="replace") as f:
                if offset <= 0 and limit is None:
                    # 全量读取
                    content = f.read()
                    lines = content.split("\n")
                    line_range = (1, len(lines))
                else:
                    # 分段读取
                    all_lines = f.readlines()
                    start = max(0, offset - 1) if offset > 0 else 0
                    end = start + limit if limit else len(all_lines)
                    selected = all_lines[start:end]
                    content = "".join(selected)
                    lines = all_lines
                    line_range = (start + 1, min(end, len(all_lines)))

            return {
                "success": True,
                "content": content,
                "encoding": detected_encoding,
                "lines": len(lines),
                "total_size": resolved_path.stat().st_size,
                "line_range": line_range,
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "content": "", "encoding": "", "lines": 0, "total_size": 0, "line_range": (0, 0), "error": f"安全拦截: {e}"}
        except FileNotFoundError:
            return {"success": False, "content": "", "encoding": "", "lines": 0, "total_size": 0, "line_range": (0, 0), "error": f"文件不存在: {file_path}"}
        except PermissionError:
            return {"success": False, "content": "", "encoding": "", "lines": 0, "total_size": 0, "line_range": (0, 0), "error": f"权限不足，无法读取: {file_path}"}
        except UnicodeDecodeError as e:
            return {"success": False, "content": "", "encoding": encoding or "unknown", "lines": 0, "total_size": 0, "line_range": (0, 0), "error": f"编码错误 ({encoding or 'auto'}): {e}. 请尝试指定 encoding 参数"}
        except Exception as e:
            return {"success": False, "content": "", "encoding": "", "lines": 0, "total_size": 0, "line_range": (0, 0), "error": f"读取失败: {e}"}

    def write_file(self, file_path: str, content: str, encoding: str = "utf-8") -> Dict:
        """
        写入文件（覆盖模式）

        Args:
            file_path: 目标文件路径
            content: 文件内容
            encoding: 文件编码

        Returns:
            {"success": bool, "path": str, "bytes_written": int, "error": str}
        """
        try:
            resolved_path = self.security.validate_path(file_path, "write")

            # 确保目录存在
            resolved_path.parent.mkdir(parents=True, exist_ok=True)

            with open(resolved_path, "w", encoding=encoding) as f:
                bytes_written = f.write(content)

            return {
                "success": True,
                "path": str(resolved_path),
                "bytes_written": bytes_written,
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "path": file_path, "bytes_written": 0, "error": f"安全拦截: {e}"}
        except PermissionError:
            return {"success": False, "path": file_path, "bytes_written": 0, "error": f"权限不足，无法写入: {file_path}"}
        except OSError as e:
            return {"success": False, "path": file_path, "bytes_written": 0, "error": f"系统错误 (OSError): {e}"}
        except Exception as e:
            return {"success": False, "path": file_path, "bytes_written": 0, "error": f"写入失败: {e}"}

    def append_file(self, file_path: str, content: str, encoding: str = "utf-8") -> Dict:
        """追加内容到文件末尾"""
        try:
            resolved_path = self.security.validate_path(file_path, "write")
            resolved_path.parent.mkdir(parents=True, exist_ok=True)

            with open(resolved_path, "a", encoding=encoding) as f:
                f.write(content)

            return {"success": True, "path": str(resolved_path), "error": None}
        except Exception as e:
            return {"success": False, "path": file_path, "error": str(e)}

    def edit_file(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        encoding: str = "utf-8",
    ) -> Dict:
        """
        精确替换文件内容（要求 old_string 在文件中唯一匹配）

        Args:
            file_path: 文件路径
            old_string: 待替换的字符串
            new_string: 新字符串
            encoding: 文件编码

        Returns:
            {"success": bool, "path": str, "replacements": int, "error": str}
        """
        try:
            resolved_path = self.security.validate_path(file_path, "write")

            # 读取现有内容
            read_result = self.read_file(file_path, encoding=encoding)
            if not read_result["success"]:
                return {**read_result, "replacements": 0}

            content = read_result["content"]

            # 检查匹配次数
            matches = content.count(old_string)
            if matches == 0:
                return {
                    "success": False,
                    "path": str(resolved_path),
                    "replacements": 0,
                    "error": f"未找到匹配字符串: '{old_string[:50]}...'",
                }
            if matches > 1:
                return {
                    "success": False,
                    "path": str(resolved_path),
                    "replacements": 0,
                    "error": f"找到 {matches} 处匹配，请确保 old_string 唯一",
                }

            # 执行替换
            new_content = content.replace(old_string, new_string, 1)

            # 写回文件
            with open(resolved_path, "w", encoding=encoding) as f:
                f.write(new_content)

            return {
                "success": True,
                "path": str(resolved_path),
                "replacements": 1,
                "error": None,
            }

        except Exception as e:
            return {"success": False, "path": file_path, "replacements": 0, "error": f"编辑失败: {e}"}

    def delete_file(self, file_path: str) -> Dict:
        """删除文件"""
        try:
            resolved_path = self.security.validate_path(file_path, "delete")
            if not resolved_path.exists():
                return {"success": False, "path": str(resolved_path), "error": "文件不存在"}
            if resolved_path.is_dir():
                return {"success": False, "path": str(resolved_path), "error": "路径是目录，请使用 delete_directory"}

            resolved_path.unlink()
            return {"success": True, "path": str(resolved_path), "error": None}
        except Exception as e:
            return {"success": False, "path": file_path, "error": str(e)}

    def list_directory(
        self,
        dir_path: str = ".",
        recursive: bool = True,
        pattern: Optional[str] = None,
    ) -> Dict:
        """
        列出目录内容

        Args:
            dir_path: 目录路径
            recursive: 是否递归列出子目录
            pattern: 文件名匹配模式（如 "*.py"）

        Returns:
            {"success": bool, "entries": [{"name", "type", "size", "mtime"}], "error": str}
        """
        try:
            resolved_path = self.security.validate_path(dir_path, "read")

            if not resolved_path.exists():
                return {"success": False, "entries": [], "error": "目录不存在"}
            if not resolved_path.is_dir():
                return {"success": False, "entries": [], "error": "路径不是目录"}

            entries = []
            iterator = resolved_path.rglob("*") if recursive else resolved_path.iterdir()

            for entry in iterator:
                # 跳过隐藏文件（可选）
                if entry.name.startswith("."):
                    continue

                # 模式过滤
                if pattern and not fnmatch.fnmatch(entry.name, pattern):
                    continue

                stat = entry.stat()
                entries.append({
                    "name": entry.name,
                    "path": str(entry.relative_to(resolved_path)),
                    "type": "directory" if entry.is_dir() else "file",
                    "size": stat.st_size if entry.is_file() else 0,
                    "mtime": stat.st_mtime,
                })

            # 排序：目录在前，文件在后，各自按名称排序
            entries.sort(key=lambda x: (0 if x["type"] == "directory" else 1, x["name"].lower()))

            return {"success": True, "entries": entries, "error": None}

        except Exception as e:
            return {"success": False, "entries": [], "error": str(e)}

    def create_directory(self, dir_path: str) -> Dict:
        """创建目录"""
        try:
            resolved_path = self.security.validate_path(dir_path, "write")
            resolved_path.mkdir(parents=True, exist_ok=True)
            return {"success": True, "path": str(resolved_path), "error": None}
        except Exception as e:
            return {"success": False, "path": dir_path, "error": str(e)}

    def delete_directory(self, dir_path: str, recursive: bool = False) -> Dict:
        """删除目录"""
        try:
            resolved_path = self.security.validate_path(dir_path, "delete")
            if not resolved_path.exists():
                return {"success": False, "path": str(resolved_path), "error": "目录不存在"}

            if recursive:
                shutil.rmtree(resolved_path)
            else:
                resolved_path.rmdir()  # 仅删除空目录

            return {"success": True, "path": str(resolved_path), "error": None}
        except Exception as e:
            return {"success": False, "path": dir_path, "error": str(e)}

    def search_in_file(
        self,
        file_path: str,
        pattern: str,
        encoding: Optional[str] = None,
    ) -> Dict:
        """
        在单个文件中搜索正则模式

        Returns:
            {"success": bool, "matches": [{"line", "content", "position"}], "error": str}
        """
        try:
            read_result = self.read_file(file_path, encoding=encoding)
            if not read_result["success"]:
                return {**read_result, "matches": []}

            content = read_result["content"]
            lines = content.split("\n")
            matches = []

            compiled = re.compile(pattern)
            for i, line in enumerate(lines, 1):
                for m in compiled.finditer(line):
                    matches.append({
                        "line": i,
                        "content": line.strip(),
                        "position": (m.start(), m.end()),
                        "match": m.group(),
                    })

            return {"success": True, "matches": matches, "error": None}

        except Exception as e:
            return {"success": False, "matches": [], "error": str(e)}

    def search_in_directory(
        self,
        dir_path: str,
        pattern: str,
        file_pattern: str = "*",
        recursive: bool = True,
    ) -> Dict:
        """
        在目录中递归搜索文件内容

        Args:
            dir_path: 搜索目录
            pattern: 内容正则模式
            file_pattern: 文件名匹配模式
            recursive: 是否递归

        Returns:
            {"success": bool, "results": [{"file", "line", "content", "match"}], "error": str}
        """
        try:
            resolved_path = self.security.validate_path(dir_path, "read")
            results = []

            iterator = resolved_path.rglob(file_pattern) if recursive else resolved_path.glob(file_pattern)

            for file_path in iterator:
                if file_path.is_dir():
                    continue
                if self._is_binary_file(file_path):
                    continue

                search_result = self.search_in_file(str(file_path), pattern)
                if search_result["success"] and search_result["matches"]:
                    for match in search_result["matches"]:
                        results.append({
                            "file": str(file_path.relative_to(resolved_path)),
                            **match,
                        })

            # 按文件和行号排序
            results.sort(key=lambda x: (x["file"], x["line"]))

            return {"success": True, "results": results, "error": None}

        except Exception as e:
            return {"success": False, "results": [], "error": str(e)}

    # ==== read_project 文件优先级评分规则 ====
    # 高优先级文件首先被读取，确保 Agent 先理解项目骨架再深入细节
    _PRIORITY_RULES = [
        # (文件名匹配模式, 评分) —— 按优先级从高到低排列
        # 100: 项目文档（README、变更日志、许可证）
        (lambda name, path: name.lower().startswith("readme"), 100),
        (lambda name, path: name.lower() in ("changelog", "changelog.md", "changes.md"), 99),
        (lambda name, path: name.lower().startswith("license"), 98),
        # 90: 构建/依赖描述文件
        (lambda name, path: name.lower() in ("requirements.txt", "setup.py", "setup.cfg",
                                             "pyproject.toml", "package.json", "cargo.toml",
                                             "go.mod", "pom.xml", "build.gradle", "makefile",
                                             "cmakelists.txt", "dockerfile", "docker-compose.yml"), 90),
        (lambda name, path: name.lower().endswith((".toml", ".cfg", ".ini", ".yaml", ".yml"))
                          and any(kw in path.lower() for kw in ("config", "settings", "env", "deploy")), 85),
        # 80: 入口文件
        (lambda name, path: name.lower() in ("main.py", "app.py", "index.js", "index.ts",
                                             "main.go", "main.rs", "manage.py", "wsgi.py"), 80),
        (lambda name, path: name.lower() in ("config.json", "config.js", "config.ts", ".env.example"), 78),
        # 75: 核心模块的 __init__
        (lambda name, path: name == "__init__.py" and path.count("/") <= 3, 75),
        # 60: 通用 __init__.py
        (lambda name, path: name == "__init__.py", 60),
        # 55: 核心源码目录下的文件
        (lambda name, path: any(d in path.lower().split("/") for d in
                                ("core", "src", "lib", "app", "main", "api", "service")), 55),
        # 50: 通用源代码文件
        (lambda name, path: name.endswith((".py", ".js", ".ts", ".go", ".rs", ".java",
                                            ".c", ".cpp", ".h", ".hpp", ".rb", ".php")), 50),
        # 40: 文档文件
        (lambda name, path: name.endswith((".md", ".rst", ".txt", ".adoc")), 40),
        # 35: 测试文件
        (lambda name, path: name.startswith("test_") or name.endswith("_test.py")
                          or "test" in path.lower().split("/"), 35),
        # 30: HTML/CSS 模板
        (lambda name, path: name.endswith((".html", ".htm", ".css", ".scss", ".less", ".svg")), 30),
        # 25: 数据文件
        (lambda name, path: name.endswith((".json", ".xml", ".csv", ".sql", ".graphql")), 25),
        # 20: 日志/锁文件/其他
        (lambda name, path: name.endswith((".log", ".lock", ".pid")), 20),
        # 15: 其余一切
        (lambda name, path: True, 15),
    ]

    @staticmethod
    def _score_file(file_path: Path, project_root: Path) -> int:
        """为文件打分（分数越高越优先读取）"""
        try:
            rel = str(file_path.relative_to(project_root)).replace("\\", "/")
        except ValueError:
            rel = str(file_path).replace("\\", "/")
        name = file_path.name
        for rule, score in FileTool._PRIORITY_RULES:
            if rule(name, rel):
                return score
        return 10

    def read_project(
        self,
        dir_path: str = ".",
        batch: int = 0,
        batch_size: int = 50,
        exclude_dirs: Optional[List[str]] = None,
        exclude_patterns: Optional[List[str]] = None,
        max_files: int = 500,
        max_file_content_kb: int = 120,
        include_binary_info: bool = True,
    ) -> Dict:
        """
        分批次递归读取项目目录下所有文本文件，整合返回完整项目内容。

        支持超大项目的分批读取：首次调用 batch=0 返回项目概览 + 第一批核心文件，
        Agent 可根据返回的 has_more / next_batch 继续读取后续批次。
        自动根据重要性排序（README > 配置文件 > 入口文件 > 核心源码 > 其他），
        确保 Agent 先理解项目骨架再深入细节。

        适用场景：
        - 代码项目（Python / JS / Go / Rust / Java / ...）
        - 文字报告项目（Markdown / RST / TXT）
        - 图文说明文档项目
        - 任意包含文本文件集合的目录

        Args:
            dir_path: 项目根目录路径（必填）
            batch: 批次索引（0-based）。batch=0 返回项目概览 + 第一批优先级最高的文件；
                   后续 batch=1,2,... 读取下一批文件。默认 0。
            batch_size: 每批最多读取的文件数，默认 50。
                        建议 30-80，太大可能导致单次响应内容过多。
            exclude_dirs: 额外排除的目录名列表（默认排除: __pycache__, .git, .venv,
                          node_modules, .idea, logs, ... 等常见非代码目录）
            exclude_patterns: 额外排除的文件名模式（如 ["*.pyc", "*.log", "*.lock"]）
            max_files: 项目总文件数上限，默认 500（防止超大项目扫描过久）
            max_file_content_kb: 单个文件内容最大 KB 数，默认 120KB。
                                 超过此大小的文件将被截断并标记。
            include_binary_info: 是否在结果中包含跳过的二进制文件信息

        Returns:
            {
                "success": bool,
                "project_root": str,
                "project_name": str,         # 项目目录名
                "batch": int,                # 当前批次索引
                "batch_size": int,           # 每批文件数
                "total_files": int,          # 发现的文本文件总数
                "read_files": int,           # 本批成功读取的文件数
                "skipped_binary": int,       # 跳过的二进制文件数
                "skipped_large": int,        # 跳过的大文件数（>5MB）
                "skipped_other": int,        # 其他原因跳过的文件数
                "file_tree": str,            # 缩进格式的完整文件树
                "priority_summary": {        # 项目关键文件摘要（batch=0 时更丰富）
                    "entry_points": [str],   # 检测到的入口文件
                    "config_files": [str],   # 配置文件
                    "doc_files": [str],      # 文档文件
                    "test_dirs": [str],      # 测试目录
                    "main_dirs": [str],      # 主要源码目录
                },
                "files": [                   # 本批文件的完整内容
                    {
                        "path": str,         # 相对路径
                        "size": int,         # 文件大小（字节）
                        "lines": int,        # 行数
                        "encoding": str,     # 编码
                        "priority": int,     # 优先级分数（越高越重要）
                        "truncated": bool,   # 是否因过大被截断
                        "content": str,      # 完整/截断的文件内容
                    }
                ],
                "skipped_files": [           # 被跳过的文件及原因
                    {"path": str, "reason": str, "size": int}
                ],
                "summary": str,              # 多维度项目概况分析
                "next_action": str,          # 建议的下一步操作
                # --- 分批控制字段 ---
                "has_more": bool,            # 是否还有更多文件未读取
                "next_batch": int,           # 下一批次索引（has_more=True 时有效）
                "total_batches": int,        # 预估总批次数
                "remaining_files": int,      # 尚未读取的文件数
                "remaining_preview": [str],  # 未读文件路径预览（前20个）
                "error": str,
            }
        """
        # ========================
        # 默认排除目录
        # ========================
        default_exclude = {
            "__pycache__", ".git", ".venv", "venv", ".env", "env",
            "node_modules", ".idea", ".svn", ".hg", ".tox",
            "eggs", "dist", "build", ".pytest_cache", ".mypy_cache",
            ".ruff_cache", "wheels", "site-packages",
            ".claude", ".vscode", ".cursor",
        }
        if exclude_dirs:
            default_exclude.update(set(exclude_dirs))
        exclude_dirs_set = default_exclude

        # ========================
        # 默认排除的文件模式
        # ========================
        default_exclude_patterns = [
            "*.pyc", "*.pyo", "*.so", "*.dll", "*.exe", "*.pyd",
            "*.zip", "*.tar", "*.gz", "*.bz2", "*.7z", "*.rar",
            "*.jpg", "*.jpeg", "*.png", "*.gif", "*.bmp", "*.ico", "*.webp",
            "*.mp3", "*.mp4", "*.wav", "*.avi", "*.mkv", "*.mov",
            "*.pdf", "*.doc", "*.docx", "*.xls", "*.xlsx", "*.ppt", "*.pptx",
            "*.db", "*.sqlite", "*.sqlite3",
            "*.lock", "*.sum", "*.woff", "*.woff2", "*.ttf", "*.eot",
        ]
        if exclude_patterns:
            default_exclude_patterns.extend(exclude_patterns)

        try:
            resolved_path = self.security.validate_path(dir_path, "read")
            if not resolved_path.exists():
                return {"success": False, "error": f"目录不存在: {dir_path}"}
            if not resolved_path.is_dir():
                return {"success": False, "error": f"路径不是目录: {dir_path}"}

            # ========================
            # 第一步：递归收集并评分所有文件
            # ========================
            all_scored = []  # [(score, path_obj)]
            skipped_binary = 0
            skipped_large = 0
            skipped_other = 0
            skipped_files = []
            _all_binary_info = [] if include_binary_info else None

            for entry in resolved_path.rglob("*"):
                # 跳过排除的目录
                skip = False
                for parent in entry.parents:
                    if parent.name in exclude_dirs_set:
                        skip = True
                        break
                if skip:
                    continue

                if not entry.is_file():
                    continue

                # 检查文件扩展名是否在排除列表中
                should_exclude = False
                for pattern in default_exclude_patterns:
                    if fnmatch.fnmatch(entry.name, pattern):
                        should_exclude = True
                        break
                if should_exclude:
                    continue

                # 快速预检：二进制/超大文件
                try:
                    if self._is_binary_file(entry):
                        skipped_binary += 1
                        if include_binary_info:
                            skipped_files.append({
                                "path": str(entry.relative_to(resolved_path)).replace("\\", "/"),
                                "reason": "二进制文件",
                                "size": entry.stat().st_size,
                            })
                        continue

                    file_size = entry.stat().st_size
                    if file_size > 5 * 1024 * 1024:
                        skipped_large += 1
                        if include_binary_info:
                            skipped_files.append({
                                "path": str(entry.relative_to(resolved_path)).replace("\\", "/"),
                                "reason": f"文件过大 ({file_size / 1024 / 1024:.1f}MB)",
                                "size": file_size,
                            })
                        continue
                except Exception:
                    pass

                score = self._score_file(entry, resolved_path)
                all_scored.append((score, entry))

            # 按优先级降序 → 路径升序排序
            all_scored.sort(key=lambda x: (-x[0], str(x[1]).lower()))

            # 限制总数
            total_found = len(all_scored)
            if total_found > max_files:
                # 保留高优先级文件，截断低优先级
                all_scored = all_scored[:max_files]
                total_found = len(all_scored)

            # ========================
            # 第二步：计算批次
            # ========================
            effective_batch_size = max(1, min(batch_size, 200))
            total_batches = max(1, (total_found + effective_batch_size - 1) // effective_batch_size)
            batch = max(0, min(batch, total_batches - 1))
            start_idx = batch * effective_batch_size
            end_idx = min(start_idx + effective_batch_size, total_found)
            batch_files = all_scored[start_idx:end_idx]
            has_more = end_idx < total_found
            remaining_count = total_found - end_idx
            next_batch = batch + 1 if has_more else -1

            # ========================
            # 第三步：读取本批文件内容
            # ========================
            max_content_bytes = max_file_content_kb * 1024
            files_content = []
            batch_skipped_other = 0

            for score, file_path in batch_files:
                try:
                    file_size = file_path.stat().st_size
                    detected_encoding = self._detect_encoding(file_path)

                    with open(file_path, "r", encoding=detected_encoding, errors="replace") as f:
                        content = f.read()

                    truncated = False
                    # 截断过大的单文件内容
                    if len(content.encode(detected_encoding, errors="replace")) > max_content_bytes:
                        # 按字符截断（保留前后各一半）
                        half_bytes = max_content_bytes // 2
                        # 简单按字符数截断（近似）
                        trunc_point = max(500, len(content) * max_content_bytes //
                                         max(1, len(content.encode(detected_encoding, errors="replace"))) // 2)
                        front = content[:trunc_point]
                        back = content[-trunc_point:]
                        content = (
                            f"{front}\n\n... [文件过大，中间部分已省略] "
                            f"原始大小: {file_size / 1024:.1f}KB, "
                            f"显示前{len(front)}字符 + 后{len(back)}字符 ...\n\n{back}"
                        )
                        truncated = True

                    lines = content.split("\n")
                    rel_path = str(file_path.relative_to(resolved_path)).replace("\\", "/")

                    files_content.append({
                        "path": rel_path,
                        "size": file_size,
                        "lines": len(lines),
                        "encoding": detected_encoding,
                        "priority": score,
                        "truncated": truncated,
                        "content": content,
                    })

                except Exception as e:
                    batch_skipped_other += 1
                    try:
                        rel_path = str(file_path.relative_to(resolved_path)).replace("\\", "/")
                    except Exception:
                        rel_path = str(file_path).replace("\\", "/")
                    skipped_files.append({
                        "path": rel_path,
                        "reason": f"读取失败: {e}",
                        "size": 0,
                    })

            skipped_other += batch_skipped_other

            # ========================
            # 第四步：构建文件树
            # ========================
            # 构建完整的缩进文件树（所有文件，不限于本批）
            tree_lines = [f"{resolved_path.name}/"]
            all_sorted_paths = sorted(
                str(f.relative_to(resolved_path)).replace("\\", "/")
                for _, f in all_scored
            )
            tree_lines.extend(self._build_indented_tree(all_sorted_paths))
            file_tree_str = "\n".join(tree_lines)

            # ========================
            # 第五步：项目概览分析（batch=0 时更详尽）
            # ========================
            all_paths = all_sorted_paths
            extensions = {}
            for p in all_paths:
                ext = os.path.splitext(p)[1] or "(无扩展名)"
                extensions[ext] = extensions.get(ext, 0) + 1

            # 目录结构
            dirs_set = set()
            for p in all_paths:
                parent = os.path.dirname(p)
                if parent:
                    dirs_set.add(parent)
            top_dirs = sorted(dirs_set)[:30]

            # 检测关键文件
            entry_points = []
            config_files = []
            doc_files = []
            test_dirs = set()
            main_dirs = set()

            entry_names = {"main.py", "app.py", "manage.py", "wsgi.py", "index.js",
                          "index.ts", "main.go", "main.rs", "server.js", "run.py"}
            config_names = {"config.json", ".env.example", "settings.py", "config.py",
                           "webpack.config.js", "tsconfig.json", "vite.config.ts",
                           "next.config.js", "docker-compose.yml", "dockerfile"}
            doc_names = {"readme.md", "readme.txt", "readme", "changelog.md",
                        "changelog", "license", "contributing.md", "architecture.md"}

            for p in all_paths:
                name_lower = os.path.basename(p).lower()
                if name_lower in entry_names or (name_lower == "__main__.py" and p.count("/") <= 1):
                    entry_points.append(p)
                if name_lower in config_names or "config" in name_lower:
                    config_files.append(p)
                if name_lower in doc_names or p.lower().endswith(".md"):
                    doc_files.append(p)
                if "test" in p.lower().split("/"):
                    test_dirs.add(os.path.dirname(p) or ".")
                d = p.split("/")[0] if "/" in p else "."
                if d not in ("docs", "doc", "test", "tests", "spec", "__pycache__"):
                    main_dirs.add(d)

            # 项目类型检测
            project_type_hints = self._detect_project_type(all_paths, resolved_path)

            # 构建增强摘要
            ext_summary = ", ".join(
                f"{ext}({count})"
                for ext, count in sorted(extensions.items(), key=lambda x: -x[1])[:15]
            )
            summary_parts = [
                f"=== 项目概况: {resolved_path.name} ===",
                f"",
                f"【基本信息】",
                f"  项目路径: {resolved_path}",
                f"  文本文件总数: {total_found}",
                f"  本批读取: {len(files_content)} 个文件",
                f"  跳过: {skipped_binary} 二进制 + {skipped_large} 大文件 + {skipped_other} 其他",
            ]

            if project_type_hints:
                summary_parts.extend(["", "【项目类型推测】"] + [f"  {h}" for h in project_type_hints])

            summary_parts.extend([
                "",
                f"【文件类型分布】{ext_summary}",
                "",
                f"【主要目录】({len(top_dirs)} 个)",
            ])
            for d in top_dirs[:20]:
                summary_parts.append(f"  {d}/")
            if len(top_dirs) > 20:
                summary_parts.append(f"  ... 还有 {len(top_dirs) - 20} 个目录")

            if entry_points:
                summary_parts.extend(["", f"【入口文件】({len(entry_points)} 个)"])
                for ep in entry_points[:10]:
                    summary_parts.append(f"  {ep}")
            if config_files:
                summary_parts.extend(["", f"【配置文件】({len(config_files)} 个)"])
                for cf in config_files[:10]:
                    summary_parts.append(f"  {cf}")
            if doc_files:
                summary_parts.extend(["", f"【文档文件】({len(doc_files)} 个)"])
                for df in doc_files[:10]:
                    summary_parts.append(f"  {df}")

            if batch == 0 and total_found > effective_batch_size:
                summary_parts.extend([
                    "",
                    f"【分批读取提示】",
                    f"  当前: 第 {batch + 1}/{total_batches} 批",
                    f"  本批: {len(files_content)} 个文件",
                    f"  剩余: {remaining_count} 个文件待读取",
                    f"  建议: 如需了解完整项目，请调用 read_project(dir_path=\"{resolved_path}\", batch={next_batch}) 读取下一批",
                ])

            summary = "\n".join(summary_parts)

            # ========================
            # 第六步：生成建议下一步操作
            # ========================
            if has_more:
                next_action = (
                    f"项目较大，还有 {remaining_count} 个文件未读取。"
                    f"当前为第 {batch + 1}/{total_batches} 批。\n"
                    f"如需继续了解项目，请调用: "
                    f"read_project(dir_path=\"{resolved_path}\", batch={next_batch})\n"
                    f"或者，如果你已经理解了项目核心结构，也可以直接开始处理用户需求。"
                )
            else:
                next_action = (
                    f"已读取全部 {total_found} 个文件。"
                    f"你可以基于以上完整项目内容进行分析和开发。\n"
                    f"建议使用 set_memory 工具保存关键发现，如: "
                    f"set_memory(key=\"project_architecture\", value=\"...\")"
                )

            # ========================
            # 第七步：构建剩余文件预览
            # ========================
            remaining_preview = []
            if has_more:
                remaining_preview = [
                    str(f.relative_to(resolved_path)).replace("\\", "/")
                    for _, f in all_scored[end_idx:end_idx + 20]
                ]

            # ========================
            # 构建返回结果
            # ========================
            return {
                "success": True,
                "project_root": str(resolved_path),
                "project_name": resolved_path.name,
                "batch": batch,
                "batch_size": effective_batch_size,
                "total_files": total_found,
                "read_files": len(files_content),
                "skipped_binary": skipped_binary,
                "skipped_large": skipped_large,
                "skipped_other": skipped_other,
                "file_tree": file_tree_str,
                "priority_summary": {
                    "entry_points": entry_points[:15],
                    "config_files": config_files[:15],
                    "doc_files": doc_files[:15],
                    "test_dirs": sorted(test_dirs)[:10],
                    "main_dirs": sorted(main_dirs)[:15],
                },
                "files": files_content,
                "skipped_files": skipped_files,
                "summary": summary,
                "next_action": next_action,
                "has_more": has_more,
                "next_batch": next_batch,
                "total_batches": total_batches,
                "remaining_files": remaining_count,
                "remaining_preview": remaining_preview,
                "error": None,
            }

        except SecurityError as e:
            return {"success": False, "error": f"安全拦截: {e}"}
        except Exception as e:
            return {"success": False, "error": f"读取项目失败: {e}"}

    # ===== read_project 辅助方法 =====

    @staticmethod
    def _build_indented_tree(paths: List[str]) -> List[str]:
        """
        将扁平路径列表转换为缩进树形结构

        Args:
            paths: 排序后的相对路径列表（使用 / 分隔）

        Returns:
            带缩进标记的树行列表
        """
        if not paths:
            return ["  (空)"]

        # 构建树节点
        tree = {}
        for p in paths:
            parts = p.split("/")
            node = tree
            for part in parts:
                node = node.setdefault(part, {})

        def render(node, prefix="", is_last=False, depth=0):
            lines = []
            items = sorted(node.keys())
            for i, name in enumerate(items):
                is_item_last = (i == len(items) - 1)
                connector = "└── " if is_item_last else "├── "
                lines.append(f"{prefix}{connector}{name}")
                if node[name]:  # 有子节点
                    extension = "    " if is_item_last else "│   "
                    lines.extend(render(node[name], prefix + extension,
                                       is_last=is_item_last, depth=depth + 1))
            return lines

        result = ["."]
        result.extend(render(tree, prefix="", is_last=True, depth=0))
        return result

    @staticmethod
    def _detect_project_type(all_paths: List[str], project_root: Path) -> List[str]:
        """根据文件列表推测项目类型和技术栈"""
        hints = []
        paths_lower = [p.lower() for p in all_paths]
        all_names = {os.path.basename(p).lower() for p in all_paths}
        all_text = " ".join(all_names)

        # Python
        if any(f.endswith(".py") for f in all_paths):
            py_files = [f for f in all_paths if f.endswith(".py")]
            hints.append(f"[Python] 项目 ({len(py_files)} 个 .py 文件)")
            if "requirements.txt" in all_text or "setup.py" in all_text or "pyproject.toml" in all_text:
                hints.append("  → 使用 pip/poetry 依赖管理")
            if any("django" in p for p in paths_lower):
                hints.append("  → 框架: Django")
            elif any("flask" in p for p in paths_lower):
                hints.append("  → 框架: Flask")
            elif any("fastapi" in p for p in paths_lower):
                hints.append("  → 框架: FastAPI")

        # JavaScript / TypeScript
        js_count = sum(1 for f in all_paths if f.endswith((".js", ".jsx")))
        ts_count = sum(1 for f in all_paths if f.endswith((".ts", ".tsx")))
        if js_count + ts_count > 0:
            parts = []
            if js_count:
                parts.append(f"{js_count} 个 .js/.jsx")
            if ts_count:
                parts.append(f"{ts_count} 个 .ts/.tsx")
            hints.append(f"[JS/TS] 项目 ({', '.join(parts)})")
            if "package.json" in all_text:
                hints.append("  → 使用 npm/yarn 依赖管理")
            if any(kw in all_text for kw in ("next.config",)):
                hints.append("  → 框架: Next.js")
            elif any(kw in all_text for kw in ("vite.config",)):
                hints.append("  → 构建工具: Vite")
            elif "webpack.config" in all_text:
                hints.append("  → 构建工具: Webpack")

        # Go
        go_count = sum(1 for f in all_paths if f.endswith(".go"))
        if go_count > 0:
            hints.append(f"[Go] 项目 ({go_count} 个 .go 文件)")
            if "go.mod" in all_text:
                hints.append("  → 使用 Go Modules")

        # Rust
        rs_count = sum(1 for f in all_paths if f.endswith(".rs"))
        if rs_count > 0:
            hints.append(f"[Rust] 项目 ({rs_count} 个 .rs 文件)")

        # Java
        java_count = sum(1 for f in all_paths if f.endswith(".java"))
        if java_count > 0:
            hints.append(f"[Java] 项目 ({java_count} 个 .java 文件)")

        # Markdown 文档项目
        md_count = sum(1 for f in all_paths if f.endswith(".md"))
        if md_count > 0:
            hints.append(f"[Doc] 含 {md_count} 个 Markdown 文档")

        # 纯文档项目
        non_doc = sum(1 for f in all_paths if not f.endswith((".md", ".txt", ".rst")))
        if non_doc == 0 and len(all_paths) > 0:
            hints.append("[Doc] 纯文档/报告项目")

        # 是否有测试
        test_count = sum(1 for f in all_paths if any("test" in part for part in f.lower().split("/")))
        if test_count > 0:
            hints.append(f"[Test] 含 {test_count} 个测试文件")

        # 是否有 Git
        if (project_root / ".git").exists():
            hints.append("[Git] 含 Git 版本控制")

        # Docker
        if "dockerfile" in all_text or "docker-compose.yml" in all_text:
            hints.append("[Docker] 含 Docker 支持")

        return hints

    def get_file_info(self, file_path: str) -> Dict:
        """获取文件详细信息"""
        try:
            resolved_path = self.security.validate_path(file_path, "read")
            if not resolved_path.exists():
                return {"success": False, "error": "文件不存在"}

            stat = resolved_path.stat()
            return {
                "success": True,
                "name": resolved_path.name,
                "path": str(resolved_path),
                "type": "directory" if resolved_path.is_dir() else "file",
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "ctime": stat.st_ctime,
                "extension": resolved_path.suffix,
                "error": None,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _detect_encoding(self, file_path: Path) -> str:
        """自动检测文件编码"""
        for enc in self.ENCODINGS:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    f.read(4096)  # 只读前 4KB 检测
                return enc
            except (UnicodeDecodeError, UnicodeError):
                continue
        return "utf-8"  # 默认回退

    def _is_binary_file(self, file_path: Path) -> bool:
        """判断是否为二进制文件"""
        if file_path.suffix.lower() in self.BINARY_EXTENSIONS:
            return True

        # 启发式检测：读取前 8KB，检查空字节比例
        try:
            with open(file_path, "rb") as f:
                chunk = f.read(8192)
            if not chunk:
                return False
            # 如果包含空字节，很可能是二进制
            if b"\x00" in chunk:
                return True
            # 如果不可打印字符比例过高，也可能是二进制
            non_text = sum(1 for b in chunk if b < 32 and b not in (9, 10, 13))
            return non_text / len(chunk) > 0.3
        except Exception:
            return True
