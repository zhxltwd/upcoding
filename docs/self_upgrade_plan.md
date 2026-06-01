# Upcoding Agent 自我升级全套方案

> **文档版本**: v1.0  
> **目标版本**: v2.0 - 完整 Claude Code 核心能力  
> **阅读对象**: Upcoding Agent 自身（由 LLM 驱动执行）  
> **执行原则**: 一次只改一个模块，改完验证再下一步

---

## 目录

1. [现状分析](#一现状分析)
2. [升级路线图](#二升级路线图)
3. [Phase 1: 工具增强](#phase-1-工具增强)
4. [Phase 2: 智能编排](#phase-2-智能编排)
5. [Phase 3: 项目感知](#phase-3-项目感知)
6. [Phase 4: 工程化能力](#phase-4-工程化能力)
7. [Phase 5: 交互增强](#phase-5-交互增强)
8. [代码规范](#六代码规范)
9. [接口契约](#七接口契约)
10. [安全规则](#八安全规则)
11. [验证清单](#九验证清单)

---

## 一、现状分析

### 当前已有能力

| 模块 | 能力 | 完成度 |
|------|------|--------|
| `tools/file_tool.py` | 文件读写、编辑、搜索、目录浏览 | 80% |
| `tools/shell_tool.py` | 安全 Shell 执行 | 80% |
| `tools/code_executor.py` | Python 沙箱执行 | 70% |
| `tools/package_manager.py` | pip 包管理 | 70% |
| `llm/llm_client.py` | Ollama/OpenAI 兼容客户端 | 60% |
| `llm/prompt_builder.py` | 提示词构建 | 50% |
| `memory/memory_store.py` | 对话历史、项目记忆 | 60% |
| `core/agent.py` | 主编排逻辑 | 50% |
| `interface/cli.py` | 命令行交互 | 60% |
| `utils/security.py` | 安全校验 | 70% |
| `utils/logger.py` | 日志系统 | 70% |

### 当前缺失能力

1. **Git 集成** - 无法执行 git diff、commit、branch 等操作
2. **项目索引** - 无法建立代码库符号索引（类、函数、变量）
3. **代码搜索增强** - 未集成 ripgrep，搜索效率低
4. **批量编辑** - 一次只能替换一处，无法批量修改
5. **差异查看** - 修改前后没有 diff 展示
6. **LSP 集成** - 无代码补全、跳转、诊断
7. **测试执行** - 无法运行 pytest/unittest
8. **上下文压缩** - 长对话无智能摘要
9. **流式输出** - CLI 不支持逐字输出
10. **MCP 协议** - 不支持 Model Context Protocol
11. **文件观察** - 无法监听文件变化
12. **项目模板** - 无法快速生成项目脚手架

---

## 二、升级路线图

### 总体策略

```
Phase 1 (工具增强) → Phase 2 (智能编排) → Phase 3 (项目感知) → Phase 4 (工程化) → Phase 5 (交互增强)
     2周                  2周                  2周                  2周                 1周
```

### 升级执行原则

1. **增量原则**: 每次只修改一个模块，确保可回滚
2. **验证原则**: 每次修改后必须运行验证脚本
3. **兼容原则**: 保持向后兼容，不破坏已有 API
4. **文档原则**: 每完成一个功能，更新相关注释和文档
5. **测试原则**: 核心功能必须补充单元测试

---

## Phase 1: 工具增强（基础能力建设）

### 1.1 集成 ripgrep 代码搜索

**目标**: 用 ripgrep 替代/增强纯 Python 搜索，提升 10x 速度

**实现步骤**:
1. 在 `tools/` 下新建 `search_tool.py`
2. 封装 ripgrep 调用，提供与现有 `search_in_directory` 相同的接口
3. 若 ripgrep 不可用，自动回退到纯 Python 实现

**代码框架**:

```python
# tools/search_tool.py
import subprocess
import json
from typing import List, Dict, Optional

class SearchTool:
    """基于 ripgrep 的高效代码搜索工具"""

    def __init__(self, ripgrep_path: str = "rg"):
        self.rg_path = ripgrep_path
        self.has_rg = self._check_rg()

    def _check_rg(self) -> bool:
        try:
            subprocess.run([self.rg_path, "--version"],
                          capture_output=True, timeout=5)
            return True
        except Exception:
            return False

    def search(
        self,
        pattern: str,
        path: str = ".",
        file_pattern: Optional[str] = None,
        case_sensitive: bool = False,
        context_lines: int = 2,
    ) -> List[Dict]:
        """
        搜索匹配的内容

        Returns:
            [{"file": str, "line": int, "column": int,
              "content": str, "context_before": [str],
              "context_after": [str]}]
        """
        if self.has_rg:
            return self._search_with_rg(pattern, path, file_pattern,
                                       case_sensitive, context_lines)
        else:
            # 回退到纯 Python 实现（调用 file_tool.search_in_directory）
            return self._search_with_python(pattern, path, file_pattern)

    def _search_with_rg(self, pattern, path, file_pattern,
                        case_sensitive, context_lines) -> List[Dict]:
        cmd = [self.rg_path, "--json", "--line-number",
               "--column", "-C", str(context_lines)]
        if not case_sensitive:
            cmd.append("-i")
        if file_pattern:
            cmd.extend(["-g", file_pattern])
        cmd.extend([pattern, path])

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return self._parse_rg_json(result.stdout)

    def _parse_rg_json(self, stdout: str) -> List[Dict]:
        """解析 ripgrep --json 输出"""
        matches = []
        current_match = None
        for line in stdout.strip().split("\n"):
            if not line:
                continue
            try:
                data = json.loads(line)
                if data.get("type") == "match":
                    m = data["data"]
                    current_match = {
                        "file": m.get("path", {}).get("text", ""),
                        "line": m["line_number"],
                        "column": m.get("submatches", [{}])[0].get("start", 0),
                        "content": m["lines"].get("text", ""),
                        "context_before": [],
                        "context_after": [],
                    }
                    matches.append(current_match)
                elif data.get("type") == "context" and current_match:
                    ctx = data["data"]
                    ctx_line = ctx["lines"].get("text", "")
                    if ctx["line_number"] < current_match["line"]:
                        current_match["context_before"].append(ctx_line)
                    else:
                        current_match["context_after"].append(ctx_line)
            except Exception:
                continue
        return matches
```

**集成到 Agent**:
- 在 `ToolRegistry` 中注册 `search_code` 工具
- 替换现有 `search_in_directory` 的底层实现

### 1.2 Git 工具集成

**目标**: 让 Agent 能够读取 git 状态、diff、log，执行 commit 等操作

**实现步骤**:
1. 在 `tools/` 下新建 `git_tool.py`
2. 封装常用 git 命令为安全工具函数
3. 在 CLI 中添加 `/git` 快捷命令

**功能清单**:

| 功能 | 命令 | 安全级别 |
|------|------|----------|
| 查看状态 | `git status` | 安全 |
| 查看 diff | `git diff`, `git diff --cached` | 安全 |
| 查看 log | `git log --oneline -n 20` | 安全 |
| 查看当前分支 | `git branch` | 安全 |
| 查看文件历史 | `git log -p --follow <file>` | 安全 |
| 添加文件 | `git add <file>` | 需确认 |
| 提交更改 | `git commit -m <msg>` | 需确认 |
| 创建分支 | `git checkout -b <branch>` | 需确认 |
| 切换分支 | `git checkout <branch>` | 需确认 |
| 拉取代码 | `git pull` | 需确认 |
| 推送代码 | `git push` | 需确认 |
| 变基/回滚 | `git reset`, `git rebase` | **禁止** |
| 强制推送 | `git push -f` | **禁止** |

**代码框架**:

```python
# tools/git_tool.py
from typing import Dict, List, Optional
from tools.shell_tool import ShellTool
from utils.security import SecurityChecker

class GitTool:
    """Git 操作工具 - 只读操作为主，写操作需确认"""

    # 安全的只读命令
    SAFE_COMMANDS = {"status", "diff", "log", "branch", "show", "blame"}

    # 需要确认的写命令
    CONFIRM_COMMANDS = {"add", "commit", "checkout", "merge", "pull", "push", "stash"}

    # 禁止的危险命令
    BLOCKED_COMMANDS = {"reset", "rebase", "reflog", "filter-branch", "push -f", "push --force"}

    def __init__(self, shell_tool: ShellTool, security: SecurityChecker):
        self.shell = shell_tool
        self.security = security

    def _run_git(self, args: List[str], need_confirm: bool = False) -> Dict:
        """执行 git 命令"""
        subcmd = args[0] if args else ""

        # 安全检查
        if any(blocked in " ".join(args) for blocked in self.BLOCKED_COMMANDS):
            return {"success": False, "error": "禁止执行的 git 命令"}

        full_cmd = "git " + " ".join(args)
        return self.shell.execute(full_cmd)

    def status(self) -> Dict:
        """查看 git 状态"""
        return self._run_git(["status", "--short"])

    def diff(self, cached: bool = False, file: Optional[str] = None) -> Dict:
        """查看 diff"""
        args = ["diff"]
        if cached:
            args.append("--cached")
        if file:
            args.extend(["--", file])
        return self._run_git(args)

    def log(self, n: int = 20, oneline: bool = True) -> Dict:
        """查看提交历史"""
        args = ["log", f"-{n}"]
        if oneline:
            args.append("--oneline")
        return self._run_git(args)

    def get_changed_files(self) -> List[str]:
        """获取已更改的文件列表"""
        result = self._run_git(["status", "--short"])
        if not result["success"]:
            return []
        files = []
        for line in result["stdout"].split("\n"):
            if line.strip():
                # git status --short 格式: XY filename 或 XY orig -> rename
                parts = line.strip().split()
                if len(parts) >= 2:
                    files.append(parts[-1])
        return files

    def commit(self, message: str, files: Optional[List[str]] = None) -> Dict:
        """提交更改"""
        if files:
            add_result = self._run_git(["add"] + files)
            if not add_result["success"]:
                return add_result
        return self._run_git(["commit", "-m", message], need_confirm=True)
```

### 1.3 批量文件编辑

**目标**: 支持一次替换文件中所有匹配项，支持多文件批量替换

**实现步骤**:
1. 在 `FileTool` 中新增 `edit_file_all()` 方法
2. 新增 `batch_edit()` 方法支持多文件
3. 新增 `replace_in_files()` 支持目录级替换

**代码框架**:

```python
# 在 tools/file_tool.py 的 FileTool 类中添加:

def edit_file_all(
    self,
    file_path: str,
    old_string: str,
    new_string: str,
    encoding: str = "utf-8",
) -> Dict:
    """
    替换文件中所有匹配项

    Returns:
        {"success": bool, "path": str, "replacements": int, "error": str}
    """
    try:
        resolved_path = self.security.validate_path(file_path, "write")
        read_result = self.read_file(file_path, encoding=encoding)
        if not read_result["success"]:
            return {**read_result, "replacements": 0}

        content = read_result["content"]
        count = content.count(old_string)
        if count == 0:
            return {
                "success": False,
                "path": str(resolved_path),
                "replacements": 0,
                "error": "未找到匹配字符串",
            }

        new_content = content.replace(old_string, new_string)
        with open(resolved_path, "w", encoding=encoding) as f:
            f.write(new_content)

        return {
            "success": True,
            "path": str(resolved_path),
            "replacements": count,
            "error": None,
        }
    except Exception as e:
        return {"success": False, "path": file_path, "replacements": 0, "error": str(e)}

def replace_in_files(
    self,
    dir_path: str,
    old_string: str,
    new_string: str,
    file_pattern: str = "*",
    encoding: str = "utf-8",
) -> Dict:
    """
    在目录中批量替换文件内容

    Returns:
        {"success": bool, "modified_files": [{"path", "replacements"}], "total_replacements": int, "error": str}
    """
    try:
        resolved_path = self.security.validate_path(dir_path, "read")
        modified = []
        total = 0

        iterator = resolved_path.rglob(file_pattern)
        for file_path in iterator:
            if file_path.is_dir() or self._is_binary_file(file_path):
                continue

            result = self.edit_file_all(str(file_path), old_string, new_string, encoding)
            if result["success"] and result["replacements"] > 0:
                modified.append({
                    "path": str(file_path.relative_to(resolved_path)),
                    "replacements": result["replacements"],
                })
                total += result["replacements"]

        return {
            "success": True,
            "modified_files": modified,
            "total_replacements": total,
            "error": None,
        }
    except Exception as e:
        return {"success": False, "modified_files": [], "total_replacements": 0, "error": str(e)}
```

### 1.4 差异查看 (Diff)

**目标**: 修改文件前显示 diff，让用户确认

**实现步骤**:
1. 在 `tools/` 下新建 `diff_tool.py`
2. 使用 Python 标准库 `difflib` 生成统一格式 diff
3. 在 `FileTool.edit_file` 中集成 diff 预览

**代码框架**:

```python
# tools/diff_tool.py
import difflib
from typing import List, Optional

class DiffTool:
    """差异对比工具"""

    @staticmethod
    def unified_diff(
        original: str,
        modified: str,
        fromfile: str = "original",
        tofile: str = "modified",
        context: int = 3,
    ) -> str:
        """
        生成统一格式 diff

        Args:
            original: 原始内容
            modified: 修改后内容
            fromfile: 原文件名
            tofile: 新文件名
            context: 上下文行数

        Returns:
            diff 字符串
        """
        original_lines = original.splitlines(keepends=True)
        modified_lines = modified.splitlines(keepends=True)

        # 确保每行都有换行符
        for i, line in enumerate(original_lines):
            if not line.endswith("\n"):
                original_lines[i] += "\n"
        for i, line in enumerate(modified_lines):
            if not line.endswith("\n"):
                modified_lines[i] += "\n"

        diff = difflib.unified_diff(
            original_lines,
            modified_lines,
            fromfile=fromfile,
            tofile=tofile,
            n=context,
        )
        return "".join(diff)

    @staticmethod
    def has_changes(original: str, modified: str) -> bool:
        """检查是否有变化"""
        return original != modified

    @staticmethod
    def highlight_changes(original: str, modified: str) -> str:
        """
        高亮显示变化（简化版）

        Returns:
            带 ANSI 颜色标记的差异文本
        """
        diff = DiffTool.unified_diff(original, modified)
        lines = []
        for line in diff.split("\n"):
            if line.startswith("+") and not line.startswith("+++"):
                lines.append(f"\033[32m{line}\033[0m")  # 绿色添加
            elif line.startswith("-") and not line.startswith("---"):
                lines.append(f"\033[31m{line}\033[0m")  # 红色删除
            elif line.startswith("@@"):
                lines.append(f"\033[36m{line}\033[0m")   # 青色位置
            else:
                lines.append(line)
        return "\n".join(lines)
```

---

## Phase 2: 智能编排（Agent 大脑升级）

### 2.1 工具调用协议标准化

**目标**: 将工具调用格式从简单的 `<tool>` 标签升级为结构化 JSON，支持嵌套调用、错误处理、重试

**新协议格式**:

```json
{
  "thought": "我需要先读取文件了解现状",
  "actions": [
    {
      "id": "action_1",
      "tool": "read_file",
      "params": {"file_path": "main.py"},
      "depends_on": null
    },
    {
      "id": "action_2",
      "tool": "edit_file",
      "params": {
        "file_path": "main.py",
        "old_string": "x = 1",
        "new_string": "x = 2"
      },
      "depends_on": "action_1"
    }
  ]
}
```

**实现步骤**:
1. 在 `core/` 下新建 `tool_protocol.py`
2. 定义 `Action`, `ActionPlan`, `ActionResult` 数据类
3. 在 `Agent.chat()` 中支持解析和执行 action plan

**代码框架**:

```python
# core/tool_protocol.py
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
import json

@dataclass
class Action:
    """单个工具调用动作"""
    id: str
    tool: str
    params: Dict[str, Any]
    depends_on: Optional[str] = None
    result: Optional[Dict] = field(default=None, repr=False)
    status: str = "pending"  # pending | running | success | failed | skipped

@dataclass
class ActionPlan:
    """工具调用计划"""
    thought: str
    actions: List[Action]

    def to_dict(self) -> Dict:
        return {
            "thought": self.thought,
            "actions": [
                {
                    "id": a.id,
                    "tool": a.tool,
                    "params": a.params,
                    "depends_on": a.depends_on,
                }
                for a in self.actions
            ]
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ActionPlan":
        actions = [Action(**a) for a in data.get("actions", [])]
        return cls(thought=data.get("thought", ""), actions=actions)

    def get_execution_order(self) -> List[Action]:
        """
        按依赖关系排序，返回可执行顺序
        使用拓扑排序确保依赖先执行
        """
        # 简单实现：按列表顺序，假设用户已排序
        # 复杂场景需实现完整拓扑排序
        return self.actions.copy()

class ToolProtocol:
    """
    工具调用协议处理器

    负责：
    1. 解析 LLM 响应中的 action plan
    2. 按依赖顺序执行
    3. 收集结果并反馈
    """

    ACTION_PATTERN = r'```action\n(.*?)\n```'

    def __init__(self, tool_registry):
        self.tool_registry = tool_registry

    def parse_response(self, response: str) -> Optional[ActionPlan]:
        """从 LLM 响应中解析 action plan"""
        import re
        match = re.search(self.ACTION_PATTERN, response, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(1))
                return ActionPlan.from_dict(data)
            except json.JSONDecodeError:
                pass
        return None

    def execute_plan(self, plan: ActionPlan) -> List[Dict]:
        """执行 action plan，返回所有结果"""
        results = []
        action_results = {}  # action_id -> result

        for action in plan.get_execution_order():
            # 检查依赖
            if action.depends_on and action.depends_on in action_results:
                dep_result = action_results[action.depends_on]
                if not dep_result.get("success", False):
                    action.status = "skipped"
                    results.append({"action": action.id, "status": "skipped", "reason": "依赖失败"})
                    continue

            # 执行
            action.status = "running"
            result = self.tool_registry.call(action.tool, action.params)
            action.result = result
            action.status = "success" if result.get("success", False) else "failed"
            action_results[action.id] = result

            results.append({
                "action": action.id,
                "tool": action.tool,
                "status": action.status,
                "result": result,
            })

        return results
```

### 2.2 智能上下文管理

**目标**: 长对话自动摘要，保持上下文窗口高效利用

**实现步骤**:
1. 在 `memory/memory_store.py` 中增强 `ConversationStore`
2. 实现 `_summarize_conversation()` 方法
3. 实现 `_compress_context()` 方法
4. 当对话轮数超过阈值时自动触发摘要

**代码框架**:

```python
# 在 memory/memory_store.py 的 ConversationStore 类中添加:

def _summarize_conversation(self, messages: List[Message]) -> str:
    """
    对一段对话进行摘要

    简化版：提取关键信息点
    完整版：调用 LLM 生成摘要
    """
    # 简化实现：提取用户请求和关键结果
    key_points = []
    for msg in messages:
        if msg.role == "user" and len(msg.content) < 500:
            key_points.append(f"用户要求: {msg.content[:200]}")
        elif msg.role == "tool":
            key_points.append(f"执行操作: {msg.content[:100]}")

    return " | ".join(key_points[:5])  # 最多保留 5 个要点

def compress_context(self, threshold: Optional[int] = None) -> str:
    """
    压缩上下文：将超过阈值的历史对话摘要化

    Returns:
        摘要文本
    """
    threshold = threshold or self.max_turns

    if len(self.messages) <= threshold:
        return ""

    # 保留最近 threshold/2 条，摘要之前的
    keep_count = threshold // 2
    to_summarize = self.messages[:-keep_count]
    to_keep = self.messages[-keep_count:]

    summary = self._summarize_conversation(to_summarize)
    self.summaries.append(summary)
    self.messages = to_keep

    if self.persist:
        self._save_history()

    return summary
```

### 2.3 任务规划与分解

**目标**: Agent 能够将复杂任务自动分解为子任务，按顺序执行

**实现步骤**:
1. 在 `core/` 下新建 `task_planner.py`
2. 实现 `Task`, `TaskPlan` 数据类
3. 在 `Agent.chat()` 前增加规划阶段

**代码框架**:

```python
# core/task_planner.py
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from enum import Enum

class TaskStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

@dataclass
class Task:
    """单个任务"""
    id: str
    description: str
    status: TaskStatus = TaskStatus.PENDING
    dependencies: List[str] = field(default_factory=list)
    result: Optional[str] = None
    error: Optional[str] = None

@dataclass
class TaskPlan:
    """任务计划"""
    goal: str
    tasks: List[Task]
    current_task_index: int = 0

    def get_next_task(self) -> Optional[Task]:
        """获取下一个可执行的任务"""
        for task in self.tasks:
            if task.status == TaskStatus.PENDING:
                # 检查依赖是否完成
                deps_satisfied = all(
                    self.get_task(dep_id).status == TaskStatus.COMPLETED
                    for dep_id in task.dependencies
                )
                if deps_satisfied:
                    return task
        return None

    def get_task(self, task_id: str) -> Optional[Task]:
        """按 ID 获取任务"""
        for task in self.tasks:
            if task.id == task_id:
                return task
        return None

    def is_complete(self) -> bool:
        """检查是否所有任务已完成"""
        return all(
            t.status in (TaskStatus.COMPLETED, TaskStatus.SKIPPED)
            for t in self.tasks
        )

    def to_markdown(self) -> str:
        """转换为 Markdown 格式的任务清单"""
        lines = [f"## 任务计划: {self.goal}", ""]
        for task in self.tasks:
            status_icon = {
                TaskStatus.PENDING: "⬜",
                TaskStatus.IN_PROGRESS: "🔄",
                TaskStatus.COMPLETED: "✅",
                TaskStatus.FAILED: "❌",
                TaskStatus.SKIPPED: "⏭️",
            }.get(task.status, "❓")
            lines.append(f"{status_icon} **{task.id}**: {task.description}")
        return "\n".join(lines)


class TaskPlanner:
    """
    任务规划器

    将用户的高级需求分解为可执行的子任务序列
    """

    def __init__(self, llm_client):
        self.llm_client = llm_client

    def plan(self, user_request: str, context: str = "") -> TaskPlan:
        """
        为用户的请求创建任务计划

        简化版：使用预定义模式匹配
        完整版：调用 LLM 生成任务分解
        """
        # 预定义模式匹配（不依赖 LLM）
        patterns = {
            "创建项目": self._plan_create_project,
            "添加功能": self._plan_add_feature,
            "修复bug": self._plan_fix_bug,
            "重构": self._plan_refactor,
            "测试": self._plan_test,
            "文档": self._plan_document,
        }

        # 匹配关键词
        for keyword, planner in patterns.items():
            if keyword in user_request:
                return planner(user_request)

        # 默认：单任务模式
        return TaskPlan(
            goal=user_request,
            tasks=[Task(id="t1", description=user_request)],
        )

    def _plan_create_project(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="分析需求，确定项目结构"),
                Task(id="t2", description="创建目录结构和基础文件", dependencies=["t1"]),
                Task(id="t3", description="编写核心功能代码", dependencies=["t2"]),
                Task(id="t4", description="编写测试代码", dependencies=["t3"]),
                Task(id="t5", description="运行测试验证", dependencies=["t4"]),
            ]
        )

    def _plan_add_feature(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="分析现有代码，确定插入点"),
                Task(id="t2", description="编写新功能代码", dependencies=["t1"]),
                Task(id="t3", description="更新相关调用处", dependencies=["t2"]),
                Task(id="t4", description="运行验证", dependencies=["t3"]),
            ]
        )

    def _plan_fix_bug(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="定位问题代码"),
                Task(id="t2", description="分析根因", dependencies=["t1"]),
                Task(id="t3", description="修复代码", dependencies=["t2"]),
                Task(id="t4", description="验证修复", dependencies=["t3"]),
            ]
        )

    def _plan_refactor(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="分析需要重构的代码"),
                Task(id="t2", description="编写重构后的代码", dependencies=["t1"]),
                Task(id="t3", description="更新所有引用", dependencies=["t2"]),
                Task(id="t4", description="运行测试确保功能不变", dependencies=["t3"]),
            ]
        )

    def _plan_test(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="分析需要测试的功能"),
                Task(id="t2", description="编写测试用例", dependencies=["t1"]),
                Task(id="t3", description="运行测试", dependencies=["t2"]),
                Task(id="t4", description="修复失败的测试", dependencies=["t3"]),
            ]
        )

    def _plan_document(self, request: str) -> TaskPlan:
        return TaskPlan(
            goal=request,
            tasks=[
                Task(id="t1", description="分析代码结构和接口"),
                Task(id="t2", description="编写文档", dependencies=["t1"]),
                Task(id="t3", description="验证文档准确性", dependencies=["t2"]),
            ]
        )
```

---

## Phase 3: 项目感知（代码库理解）

### 3.1 项目结构索引

**目标**: 建立项目内所有文件、类、函数、变量的索引，支持快速定位

**实现步骤**:
1. 在 `tools/` 下新建 `project_index.py`
2. 使用 Python `ast` 模块解析 Python 文件
3. 建立符号索引字典
4. 支持按名称、类型搜索

**代码框架**:

```python
# tools/project_index.py
import ast
import json
from pathlib import Path
from typing import Dict, List, Optional, Set
from dataclasses import dataclass, asdict

@dataclass
class Symbol:
    """代码符号"""
    name: str
    type: str  # "class" | "function" | "method" | "variable" | "module"
    file: str
    line: int
    column: int
    parent: Optional[str] = None  # 所属类/模块
    docstring: Optional[str] = None
    parameters: Optional[List[str]] = None

class ProjectIndex:
    """
    项目索引器

    扫描项目中的所有 Python 文件，建立符号索引
    """

    def __init__(self, project_root: str):
        self.project_root = Path(project_root).resolve()
        self.symbols: List[Symbol] = []
        self.file_index: Dict[str, List[Symbol]] = {}  # file -> symbols
        self.name_index: Dict[str, List[Symbol]] = {}  # name -> symbols
        self._indexed = False

    def build_index(self, pattern: str = "*.py") -> None:
        """构建项目索引"""
        self.symbols = []
        self.file_index = {}
        self.name_index = {}

        for file_path in self.project_root.rglob(pattern):
            if file_path.is_dir():
                continue
            try:
                self._index_file(file_path)
            except Exception as e:
                print(f"索引文件失败 {file_path}: {e}")

        self._indexed = True
        print(f"索引完成: {len(self.symbols)} 个符号, "
              f"{len(self.file_index)} 个文件")

    def _index_file(self, file_path: Path) -> None:
        """索引单个文件"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source)
        except Exception:
            return

        rel_path = str(file_path.relative_to(self.project_root))
        file_symbols = []

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                symbol = Symbol(
                    name=node.name,
                    type="class",
                    file=rel_path,
                    line=node.lineno,
                    column=node.col_offset,
                    docstring=ast.get_docstring(node),
                )
                file_symbols.append(symbol)

                # 索引类内部的方法
                for item in node.body:
                    if isinstance(item, ast.FunctionDef):
                        method = Symbol(
                            name=f"{node.name}.{item.name}",
                            type="method",
                            file=rel_path,
                            line=item.lineno,
                            column=item.col_offset,
                            parent=node.name,
                            parameters=[arg.arg for arg in item.args.args],
                            docstring=ast.get_docstring(item),
                        )
                        file_symbols.append(method)

            elif isinstance(node, ast.FunctionDef):
                # 顶层函数
                if not isinstance(getattr(node, "parent", None), ast.ClassDef):
                    symbol = Symbol(
                        name=node.name,
                        type="function",
                        file=rel_path,
                        line=node.lineno,
                        column=node.col_offset,
                        parameters=[arg.arg for arg in node.args.args],
                        docstring=ast.get_docstring(node),
                    )
                    file_symbols.append(symbol)

        # 更新索引
        self.symbols.extend(file_symbols)
        self.file_index[rel_path] = file_symbols
        for sym in file_symbols:
            if sym.name not in self.name_index:
                self.name_index[sym.name] = []
            self.name_index[sym.name].append(sym)

    def find_symbol(self, name: str) -> List[Symbol]:
        """按名称查找符号"""
        return self.name_index.get(name, [])

    def search_symbols(self, pattern: str) -> List[Symbol]:
        """模糊搜索符号"""
        import re
        results = []
        for name, symbols in self.name_index.items():
            if re.search(pattern, name, re.IGNORECASE):
                results.extend(symbols)
        return results

    def get_file_symbols(self, file_path: str) -> List[Symbol]:
        """获取文件中的所有符号"""
        return self.file_index.get(file_path, [])

    def get_project_structure(self) -> Dict:
        """获取项目结构概览"""
        stats = {
            "total_files": len(self.file_index),
            "total_symbols": len(self.symbols),
            "classes": len([s for s in self.symbols if s.type == "class"]),
            "functions": len([s for s in self.symbols if s.type == "function"]),
            "methods": len([s for s in self.symbols if s.type == "method"]),
            "files": sorted(self.file_index.keys()),
        }
        return stats

    def save_index(self, output_file: str) -> None:
        """保存索引到文件"""
        data = {
            "project_root": str(self.project_root),
            "symbols": [asdict(s) for s in self.symbols],
        }
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def load_index(self, input_file: str) -> None:
        """从文件加载索引"""
        with open(input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.symbols = [Symbol(**s) for s in data.get("symbols", [])]
        self._rebuild_indices()
        self._indexed = True

    def _rebuild_indices(self) -> None:
        """重建索引字典"""
        self.file_index = {}
        self.name_index = {}
        for sym in self.symbols:
            if sym.file not in self.file_index:
                self.file_index[sym.file] = []
            self.file_index[sym.file].append(sym)
            if sym.name not in self.name_index:
                self.name_index[sym.name] = []
            self.name_index[sym.name].append(sym)
```

### 3.2 代码理解与上下文提取

**目标**: 当用户询问某个函数或类时，自动提取其定义、调用处、文档

**实现步骤**:
1. 在 `tools/project_index.py` 中扩展 `ProjectIndex`
2. 新增 `get_symbol_context()` 方法
3. 在 Agent 中集成上下文自动注入

**代码框架**:

```python
# 在 ProjectIndex 类中添加:

def get_symbol_context(self, name: str, context_lines: int = 10) -> Dict:
    """
    获取符号的完整上下文

    Returns:
        {
            "symbol": Symbol,
            "definition": str,  # 源代码
            "callers": [str],   # 调用该符号的文件列表
            "callees": [str],   # 该符号调用的其他符号
            "related": [Symbol], # 相关符号（同文件、同模块）
        }
    """
    symbols = self.find_symbol(name)
    if not symbols:
        return {"error": f"未找到符号: {name}"}

    sym = symbols[0]
    result = {
        "symbol": sym,
        "definition": "",
        "callers": [],
        "callees": [],
        "related": [],
    }

    # 读取定义源代码
    file_path = self.project_root / sym.file
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        start = max(0, sym.line - 1)
        # 尝试找到定义结束（下一个同层级定义或文件结束）
        end = min(len(lines), start + context_lines * 2)
        result["definition"] = "".join(lines[start:end])
    except Exception:
        pass

    # 查找调用者（搜索项目中引用该符号的位置）
    # 简化实现：搜索 "name(" 模式
    for file_path in self.project_root.rglob("*.py"):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            if name in content and str(file_path.relative_to(self.project_root)) != sym.file:
                result["callers"].append(str(file_path.relative_to(self.project_root)))
        except Exception:
            pass

    # 相关符号（同文件的其他符号）
    result["related"] = [
        s for s in self.file_index.get(sym.file, [])
        if s.name != sym.name
    ][:10]

    return result
```

### 3.3 文件变更监听

**目标**: 监听项目文件变化，自动更新索引、触发相关操作

**实现步骤**:
1. 在 `tools/` 下新建 `file_watcher.py`
2. 使用轮询或 watchdog 实现文件监听
3. 变更时自动重建索引

**代码框架**:

```python
# tools/file_watcher.py
import hashlib
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set
from dataclasses import dataclass
from enum import Enum

class ChangeType(Enum):
    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"

@dataclass
class FileChange:
    path: str
    change_type: ChangeType
    timestamp: float

class FileWatcher:
    """
    文件变更监听器（轮询模式，无外部依赖）
    """

    def __init__(self, watch_paths: List[str], interval: float = 2.0):
        self.watch_paths = [Path(p).resolve() for p in watch_paths]
        self.interval = interval
        self._file_hashes: Dict[str, str] = {}
        self._callbacks: List[Callable[[FileChange], None]] = []
        self._running = False

    def add_callback(self, callback: Callable[[FileChange], None]) -> None:
        """添加变更回调"""
        self._callbacks.append(callback)

    def _compute_hash(self, file_path: Path) -> Optional[str]:
        """计算文件哈希"""
        try:
            with open(file_path, "rb") as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception:
            return None

    def _scan_files(self) -> Set[str]:
        """扫描所有被监听的文件"""
        files = set()
        for watch_path in self.watch_paths:
            if watch_path.is_file():
                files.add(str(watch_path))
            elif watch_path.is_dir():
                for f in watch_path.rglob("*"):
                    if f.is_file():
                        files.add(str(f))
        return files

    def check_changes(self) -> List[FileChange]:
        """检查变更，返回变更列表"""
        changes = []
        current_files = self._scan_files()

        # 检测新增和修改
        for file_path in current_files:
            current_hash = self._compute_hash(Path(file_path))
            if file_path not in self._file_hashes:
                changes.append(FileChange(file_path, ChangeType.CREATED, time.time()))
            elif self._file_hashes[file_path] != current_hash:
                changes.append(FileChange(file_path, ChangeType.MODIFIED, time.time()))
            self._file_hashes[file_path] = current_hash

        # 检测删除
        for file_path in list(self._file_hashes.keys()):
            if file_path not in current_files:
                changes.append(FileChange(file_path, ChangeType.DELETED, time.time()))
                del self._file_hashes[file_path]

        return changes

    def start(self) -> None:
        """启动监听（阻塞）"""
        self._running = True
        # 初始扫描
        for file_path in self._scan_files():
            self._file_hashes[file_path] = self._compute_hash(Path(file_path))

        print(f"文件监听已启动，监听 {len(self._file_hashes)} 个文件")

        while self._running:
            changes = self.check_changes()
            for change in changes:
                for callback in self._callbacks:
                    try:
                        callback(change)
                    except Exception as e:
                        print(f"回调执行失败: {e}")
            time.sleep(self.interval)

    def stop(self) -> None:
        """停止监听"""
        self._running = False

    def start_background(self) -> None:
        """在后台线程启动监听"""
        import threading
        thread = threading.Thread(target=self.start, daemon=True)
        thread.start()
```

---

## Phase 4: 工程化能力

### 4.1 测试执行框架

**目标**: 支持运行 pytest/unittest，收集测试结果

**实现步骤**:
1. 在 `tools/` 下新建 `test_runner.py`
2. 封装 pytest 和 unittest 调用
3. 解析测试结果，生成报告

**代码框架**:

```python
# tools/test_runner.py
import json
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

class TestRunner:
    """测试运行器 - 支持 pytest 和 unittest"""

    def __init__(self, python_executable: str = "python"):
        self.python_executable = python_executable

    def run_pytest(
        self,
        path: str = ".",
        verbose: bool = True,
        capture_output: bool = True,
        timeout: int = 300,
    ) -> Dict:
        """
        运行 pytest

        Returns:
            {
                "success": bool,
                "total": int,
                "passed": int,
                "failed": int,
                "skipped": int,
                "errors": int,
                "duration": float,
                "stdout": str,
                "stderr": str,
                "failures": [{"test": str, "message": str, "file": str, "line": int}],
            }
        """
        cmd = [
            self.python_executable, "-m", "pytest",
            path,
            "-v" if verbose else "",
            "--tb=short",
            "--no-header",
            "--disable-warnings",
        ]
        cmd = [c for c in cmd if c]  # 过滤空字符串

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

            # 解析结果
            return self._parse_pytest_output(result)

        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "total": 0, "passed": 0, "failed": 0, "skipped": 0, "errors": 0,
                "duration": 0, "stdout": "", "stderr": "",
                "failures": [],
                "error": "测试执行超时",
            }
        except Exception as e:
            return {
                "success": False,
                "total": 0, "passed": 0, "failed": 0, "skipped": 0, "errors": 0,
                "duration": 0, "stdout": "", "stderr": "",
                "failures": [],
                "error": str(e),
            }

    def _parse_pytest_output(self, result: subprocess.CompletedProcess) -> Dict:
        """解析 pytest 输出"""
        output = result.stdout + "\n" + result.stderr

        # 提取摘要行: "X passed, Y failed, Z skipped, W errors"
        summary = {
            "total": 0, "passed": 0, "failed": 0, "skipped": 0, "errors": 0,
            "duration": 0.0,
        }

        for line in output.split("\n"):
            if "passed" in line or "failed" in line or "error" in line:
                # 解析摘要
                parts = line.replace(",", "").split()
                for i, part in enumerate(parts):
                    if part == "passed" and i > 0:
                        summary["passed"] = int(parts[i-1])
                    elif part == "failed" and i > 0:
                        summary["failed"] = int(parts[i-1])
                    elif part == "skipped" and i > 0:
                        summary["skipped"] = int(parts[i-1])
                    elif part == "error" and i > 0:
                        summary["errors"] = int(parts[i-1])

        summary["total"] = summary["passed"] + summary["failed"] + summary["skipped"] + summary["errors"]
        summary["success"] = summary["failed"] == 0 and summary["errors"] == 0
        summary["stdout"] = result.stdout
        summary["stderr"] = result.stderr
        summary["failures"] = self._extract_failures(result.stdout)

        return summary

    def _extract_failures(self, stdout: str) -> List[Dict]:
        """提取失败用例详情"""
        failures = []
        lines = stdout.split("\n")
        current = None

        for line in lines:
            if line.startswith("FAILED ") or line.startswith("ERROR "):
                test_name = line.split()[1]
                current = {"test": test_name, "message": "", "file": "", "line": 0}
                failures.append(current)
            elif current and line.startswith(" "):
                current["message"] += line + "\n"
                # 尝试提取文件和行号
                if "::" in line and ".py" in line:
                    parts = line.strip().split("::")
                    if len(parts) >= 2:
                        file_part = parts[0]
                        if ".py:" in file_part:
                            fp, ln = file_part.rsplit(":", 1)
                            current["file"] = fp
                            try:
                                current["line"] = int(ln)
                            except ValueError:
                                pass

        return failures

    def run_unittest(self, path: str = ".", pattern: str = "test*.py", timeout: int = 300) -> Dict:
        """运行 unittest 发现测试"""
        cmd = [
            self.python_executable, "-m", "unittest", "discover",
            "-s", path, "-p", pattern, "-v",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return {
                "success": result.returncode == 0,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
            }
        except Exception as e:
            return {"success": False, "error": str(e), "stdout": "", "stderr": ""}

    def check_test_framework(self) -> str:
        """检测项目中使用的测试框架"""
        import os
        for root, dirs, files in os.walk("."):
            for f in files:
                if f.startswith("test_") and f.endswith(".py"):
                    return "pytest"
                if f.startswith("test") and f.endswith(".py"):
                    with open(os.path.join(root, f), "r") as fh:
                        content = fh.read()
                    if "import unittest" in content or "from unittest" in content:
                        return "unittest"
                    if "import pytest" in content or "def test_" in content:
                        return "pytest"
        return "unknown"
```

### 4.2 代码审查自动化

**目标**: 对代码变更自动进行审查，输出报告

**实现步骤**:
1. 在 `tools/` 下新建 `code_review.py`
2. 集成静态分析工具（flake8、pylint 或纯 Python 实现）
3. 对比修改前后的代码质量

**代码框架**:

```python
# tools/code_review.py
import ast
import re
from typing import Dict, List, Optional
from dataclasses import dataclass
from enum import Enum

class IssueSeverity(Enum):
    ERROR = "error"       # 会导致运行失败
    WARNING = "warning"   # 潜在问题
    INFO = "info"         # 建议改进
    STYLE = "style"       # 风格问题

@dataclass
class ReviewIssue:
    severity: IssueSeverity
    file: str
    line: int
    column: int
    message: str
    rule: str  # 规则编号或名称
    suggestion: Optional[str] = None

class CodeReviewer:
    """
    代码审查器

    纯 Python 实现，无需外部工具
    """

    def review_file(self, file_path: str, content: Optional[str] = None) -> List[ReviewIssue]:
        """审查单个文件"""
        if content is None:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

        issues = []
        issues.extend(self._check_syntax(file_path, content))
        issues.extend(self._check_style(file_path, content))
        issues.extend(self._check_security(file_path, content))
        issues.extend(self._check_complexity(file_path, content))

        return issues

    def _check_syntax(self, file_path: str, content: str) -> List[ReviewIssue]:
        """语法检查"""
        issues = []
        try:
            ast.parse(content)
        except SyntaxError as e:
            issues.append(ReviewIssue(
                severity=IssueSeverity.ERROR,
                file=file_path,
                line=e.lineno or 1,
                column=e.offset or 0,
                message=f"语法错误: {e.msg}",
                rule="E001",
            ))
        return issues

    def _check_style(self, file_path: str, content: str) -> List[ReviewIssue]:
        """风格检查"""
        issues = []
        lines = content.split("\n")

        for i, line in enumerate(lines, 1):
            # 行长度检查
            if len(line) > 120:
                issues.append(ReviewIssue(
                    severity=IssueSeverity.STYLE,
                    file=file_path,
                    line=i,
                    column=120,
                    message=f"行长度 {len(line)} 超过 120 字符限制",
                    rule="S001",
                    suggestion="拆分长行或使用括号换行",
                ))

            # 尾部空格
            if line.rstrip() != line:
                issues.append(ReviewIssue(
                    severity=IssueSeverity.STYLE,
                    file=file_path,
                    line=i,
                    column=len(line.rstrip()),
                    message="行尾存在多余空格",
                    rule="S002",
                ))

            # Tab 检查
            if "\t" in line:
                issues.append(ReviewIssue(
                    severity=IssueSeverity.STYLE,
                    file=file_path,
                    line=i,
                    column=line.index("\t"),
                    message="使用 Tab 缩进，应使用 4 个空格",
                    rule="S003",
                ))

        return issues

    def _check_security(self, file_path: str, content: str) -> List[ReviewIssue]:
        """安全检查"""
        issues = []
        dangerous_patterns = [
            (r"eval\s*\(", "使用 eval() 存在代码注入风险", "SEC001"),
            (r"exec\s*\(", "使用 exec() 存在代码注入风险", "SEC002"),
            (r"password\s*=\s*['\"][^'\"]+['\"]", "硬编码密码", "SEC003"),
            (r"subprocess\.call\s*\([^)]*shell\s*=\s*True", "使用 shell=True 存在命令注入风险", "SEC004"),
        ]

        lines = content.split("\n")
        for i, line in enumerate(lines, 1):
            for pattern, message, rule in dangerous_patterns:
                if re.search(pattern, line):
                    issues.append(ReviewIssue(
                        severity=IssueSeverity.WARNING,
                        file=file_path,
                        line=i,
                        column=0,
                        message=message,
                        rule=rule,
                    ))

        return issues

    def _check_complexity(self, file_path: str, content: str) -> List[ReviewIssue]:
        """复杂度检查"""
        issues = []
        try:
            tree = ast.parse(content)
        except Exception:
            return issues

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # 检查函数长度
                func_lines = node.end_lineno - node.lineno if node.end_lineno else 0
                if func_lines > 50:
                    issues.append(ReviewIssue(
                        severity=IssueSeverity.INFO,
                        file=file_path,
                        line=node.lineno,
                        column=0,
                        message=f"函数 '{node.name}' 长度为 {func_lines} 行，建议拆分为更小的函数",
                        rule="C001",
                    ))

                # 检查参数数量
                arg_count = len(node.args.args) + len(node.args.kwonlyargs)
                if arg_count > 5:
                    issues.append(ReviewIssue(
                        severity=IssueSeverity.INFO,
                        file=file_path,
                        line=node.lineno,
                        column=0,
                        message=f"函数 '{node.name}' 有 {arg_count} 个参数，建议封装为对象",
                        rule="C002",
                    ))

        return issues

    def generate_report(self, issues: List[ReviewIssue]) -> str:
        """生成 Markdown 格式审查报告"""
        if not issues:
            return "✅ 代码审查通过，未发现明显问题。"

        by_severity = {"error": [], "warning": [], "info": [], "style": []}
        for issue in issues:
            by_severity[issue.severity.value].append(issue)

        lines = ["## 代码审查报告", ""]
        lines.append(f"总计: {len(issues)} 个问题")
        for sev, items in by_severity.items():
            if items:
                icon = {"error": "❌", "warning": "⚠️", "info": "ℹ️", "style": "💅"}.get(sev, "•")
                lines.append(f"- {icon} {sev.upper()}: {len(items)} 个")
        lines.append("")

        for sev in ["error", "warning", "info", "style"]:
            items = by_severity[sev]
            if not items:
                continue
            lines.append(f"### {sev.upper()} ({len(items)} 个)")
            for issue in items:
                lines.append(f"\n**{issue.rule}** - {issue.file}:{issue.line}")
                lines.append(f"- {issue.message}")
                if issue.suggestion:
                    lines.append(f"- 建议: {issue.suggestion}")
            lines.append("")

        return "\n".join(lines)
```

### 4.3 项目脚手架生成

**目标**: 根据用户需求快速生成项目模板

**实现步骤**:
1. 在 `tools/` 下新建 `scaffold.py`
2. 预定义常见项目模板
3. 支持自定义模板

**代码框架**:

```python
# tools/scaffold.py
from pathlib import Path
from typing import Dict, List, Optional

class ProjectScaffold:
    """
    项目脚手架生成器
    """

    # 预定义模板
    TEMPLATES: Dict[str, Dict] = {
        "python_package": {
            "description": "Python 包项目",
            "files": {
                "README.md": "# {name}\n\n{description}\n",
                "setup.py": '''from setuptools import setup, find_packages\n\nsetup(\n    name="{name}",\n    version="0.1.0",\n    packages=find_packages(),\n    install_requires=[],\n)\n''',
                "{name}/__init__.py": '# -*- coding: utf-8 -*-\n"""{description}"""\n\n__version__ = "0.1.0"\n',
                "tests/__init__.py": "",
                "tests/test_basic.py": '''# -*- coding: utf-8 -*-\nimport pytest\n\ndef test_example():\n    assert True\n''',
            },
        },
        "flask_app": {
            "description": "Flask Web 应用",
            "files": {
                "app.py": '''# -*- coding: utf-8 -*-\nfrom flask import Flask\n\napp = Flask(__name__)\n\n@app.route("/")\ndef hello():\n    return "Hello, World!"\n\nif __name__ == "__main__":\n    app.run(debug=True)\n''',
                "requirements.txt": "flask\n",
                "templates/index.html": "<!DOCTYPE html>\n<html><body>Hello</body></html>\n",
            },
        },
        "cli_tool": {
            "description": "命令行工具",
            "files": {
                "main.py": '''# -*- coding: utf-8 -*-\nimport argparse\n\ndef main():\n    parser = argparse.ArgumentParser(description="{description}")\n    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")\n    args = parser.parse_args()\n\nif __name__ == "__main__":\n    main()\n''',
                "README.md": "# {name}\n\n{description}\n\n## Usage\n\n```bash\npython main.py --help\n```\n",
            },
        },
    }

    def create_project(
        self,
        template: str,
        output_dir: str,
        name: str,
        description: str = "",
        overwrite: bool = False,
    ) -> Dict:
        """
        创建项目脚手架

        Args:
            template: 模板名称
            output_dir: 输出目录
            name: 项目名称
            description: 项目描述
            overwrite: 是否覆盖已有文件

        Returns:
            {"success": bool, "created_files": [str], "error": str}
        """
        if template not in self.TEMPLATES:
            available = ", ".join(self.TEMPLATES.keys())
            return {
                "success": False,
                "created_files": [],
                "error": f"未知模板: {template}。可用模板: {available}",
            }

        tmpl = self.TEMPLATES[template]
        output = Path(output_dir).resolve()
        created = []

        try:
            for file_path_template, content_template in tmpl["files"].items():
                file_path = output / file_path_template.format(name=name)

                if file_path.exists() and not overwrite:
                    continue

                file_path.parent.mkdir(parents=True, exist_ok=True)
                content = content_template.format(name=name, description=description)
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(content)
                created.append(str(file_path.relative_to(output)))

            return {
                "success": True,
                "created_files": created,
                "error": None,
            }

        except Exception as e:
            return {"success": False, "created_files": created, "error": str(e)}

    def list_templates(self) -> List[Dict]:
        """列出所有可用模板"""
        return [
            {"name": name, "description": tmpl["description"]}
            for name, tmpl in self.TEMPLATES.items()
        ]
```

---

## Phase 5: 交互增强

### 5.1 流式输出支持

**目标**: CLI 支持逐字输出 LLM 响应，提升交互体验

**实现步骤**:
1. 修改 `interface/cli.py` 的 `_handle_chat` 方法
2. 使用生成器模式逐字输出
3. 支持流式工具调用

**修改点**:

```python
# 在 interface/cli.py 的 CLI 类中修改 _handle_chat:

def _handle_chat_stream(self, user_input: str):
    """流式处理对话"""
    try:
        print(f"{Colors.GREEN}{Colors.BOLD}AI:{Colors.RESET} ", end="", flush=True)

        full_response = ""
        for chunk in self.agent.chat_stream(user_input):
            print(chunk, end="", flush=True)
            full_response += chunk

        print()  # 换行

    except Exception as e:
        self.print_error(f"处理失败: {e}")
```

### 5.2 命令历史与自动补全

**目标**: REPL 支持上下箭头历史、Tab 补全

**实现步骤**:
1. 在 `interface/cli.py` 中集成 `readline`（Linux/Mac）或 `pyreadline3`（Windows）
2. 提供内置命令补全

**代码框架**:

```python
# 在 interface/cli.py 的 CLI.__init__ 中添加:

def _setup_readline(self):
    """配置命令行历史与补全"""
    try:
        import readline
    except ImportError:
        try:
            import pyreadline3 as readline
        except ImportError:
            return

    # 历史文件
    histfile = Path.home() / ".upcoding_history"
    try:
        readline.read_history_file(str(histfile))
    except FileNotFoundError:
        pass

    import atexit
    atexit.register(readline.write_history_file, str(histfile))

    # 补全器
    class CommandCompleter:
        def __init__(self, commands):
            self.commands = commands

        def complete(self, text, state):
            if state == 0:
                if text.startswith("/"):
                    self.matches = [c for c in self.commands if c.startswith(text)]
                else:
                    self.matches = []
            if state < len(self.matches):
                return self.matches[state]
            return None

    readline.set_completer(CommandCompleter(list(self.COMMANDS.keys())).complete)
    readline.parse_and_bind("tab: complete")
```

### 5.3 Markdown 渲染

**目标**: 在终端中更好地显示 Markdown 格式内容

**实现步骤**:
1. 在 `utils/` 下新建 `markdown_renderer.py`
2. 将 Markdown 基本语法转换为 ANSI 颜色
3. 在 CLI 中使用

**代码框架**:

```python
# utils/markdown_renderer.py
import re
from typing import Optional

class MarkdownRenderer:
    """
    简单 Markdown 到终端 ANSI 的渲染器
    无需外部依赖
    """

    def __init__(self):
        self.in_code_block = False
        self.code_language = ""

    def render(self, text: str) -> str:
        """渲染 Markdown 为终端格式"""
        lines = text.split("\n")
        result = []

        for line in lines:
            # 代码块
            if line.startswith("```"):
                self.in_code_block = not self.in_code_block
                if self.in_code_block:
                    self.code_language = line[3:].strip()
                result.append("")
                continue

            if self.in_code_block:
                result.append(f"\033[90m{line}\033[0m")  # 灰色代码
                continue

            # 标题
            if line.startswith("# "):
                result.append(f"\033[1;36m{line[2:]}\033[0m")  # 加粗青色
            elif line.startswith("## "):
                result.append(f"\033[1;34m{line[3:]}\033[0m")  # 加粗蓝色
            elif line.startswith("### "):
                result.append(f"\033[1;33m{line[4:]}\033[0m")  # 加粗黄色

            # 列表
            elif re.match(r"^\s*[-*]\s+", line):
                content = re.sub(r"^\s*[-*]\s+", "  • ", line)
                result.append(content)

            # 加粗
            elif "**" in line:
                line = re.sub(r"\*\*(.+?)\*\*", r"\033[1m\1\033[0m", line)
                result.append(line)

            # 行内代码
            elif "`" in line:
                line = re.sub(r"`(.+?)`", r"\033[90m`\1`\033[0m", line)
                result.append(line)

            else:
                result.append(line)

        return "\n".join(result)
```

---

## 六、代码规范

### 6.1 Python 编码规范

所有新增/修改代码必须遵循：

```
1. 文件头: # -*- coding: utf-8 -*-
2. 模块文档字符串: """单行描述"""（多行详细说明）
3. 函数文档字符串: Google Style 或 NumPy Style
4. 类型注解: 所有函数参数和返回值必须有类型注解
5. 命名规范:
   - 模块: snake_case.py
   - 类: PascalCase
   - 函数/变量: snake_case
   - 常量: UPPER_SNAKE_CASE
   - 私有: _leading_underscore
6. 行长度: 不超过 120 字符
7. 缩进: 4 个空格
8. 导入顺序: stdlib → third-party → local
9. 异常处理: 尽量捕获具体异常，不裸 catch
10. 日志: 使用 utils.logger.AgentLogger，不用 print
```

### 6.2 模块结构规范

每个新模块必须包含：

```python
# -*- coding: utf-8 -*-
"""
模块名 - 一句话描述

详细说明：模块功能、使用场景、依赖关系
"""

# 1. 导入（标准库 → 第三方 → 本地）
import os
from typing import Dict, List

from utils.logger import get_logger

# 2. 常量定义
DEFAULT_TIMEOUT = 60

# 3. 数据类/枚举定义
class MyClass:
    """类文档字符串"""
    pass

# 4. 核心类/函数定义
def main_function():
    """函数文档字符串"""
    pass

# 5. 便捷函数（模块级 API）
def quick_api():
    pass
```

### 6.3 错误处理规范

```python
# ✅ 正确：捕获具体异常
try:
    result = int(user_input)
except ValueError:
    logger.error(f"无效的整数: {user_input}")
    return None

# ❌ 错误：裸捕获
try:
    result = int(user_input)
except:  # 捕获所有，包括 KeyboardInterrupt
    return None

# ✅ 正确：使用工具函数返回错误信息
def do_something() -> Dict:
    try:
        # 操作
        return {"success": True, "data": data}
    except SpecificError as e:
        return {"success": False, "error": str(e)}
```

---

## 七、接口契约

### 7.1 工具接口契约

所有工具必须返回 `Dict`，包含以下字段：

```python
{
    "success": bool,           # 必须：操作是否成功
    "error": Optional[str],    # 可选：错误信息（失败时必填）
    # 以下为各工具特有字段
    "content": Optional[str],  # 文件内容类
    "path": Optional[str],     # 文件路径类
    "stdout": Optional[str],   # 命令输出类
    "stderr": Optional[str],   # 命令错误输出类
    "returncode": Optional[int], # 命令返回码
    "duration_ms": Optional[float], # 执行耗时
}
```

### 7.2 LLM 接口契约

```python
# 请求格式
messages: List[Dict[str, str]] = [
    {"role": "system", "content": "系统提示词"},
    {"role": "user", "content": "用户输入"},
    {"role": "assistant", "content": "助手响应"},
    {"role": "tool", "content": "工具结果"},
]

# 响应格式
LLMResponse = {
    "content": str,           # 响应内容
    "model": str,             # 使用的模型
    "usage": Optional[Dict],  # Token 使用统计
    "duration_ms": float,     # 响应耗时
}
```

### 7.3 Agent 核心接口

```python
class UpcodingAgent:
    def chat(self, user_input: str, auto_execute_tools: bool = True) -> str:
        """处理用户输入，返回响应文本"""
        pass

    def chat_stream(self, user_input: str) -> Generator[str, None, None]:
        """流式处理用户输入"""
        pass

    def direct_tool_call(self, tool_name: str, **params) -> Dict:
        """直接调用工具"""
        pass

    def get_status(self) -> Dict:
        """获取 Agent 状态"""
        pass

    def reset(self) -> None:
        """重置状态"""
        pass
```

---

## 八、安全规则

### 8.1 绝对禁止的操作

| 操作类型 | 示例 | 风险 |
|----------|------|------|
| 删除系统文件 | `rm -rf /`, `del C:\Windows` | 系统崩溃 |
| 格式化磁盘 | `mkfs`, `format` | 数据丢失 |
| 网络攻击 | `socket` 连接外部 | 安全违规 |
| 执行下载代码 | `eval(requests.get(...).text)` | 远程代码执行 |
| 修改系统配置 | `/etc/passwd`, 注册表 | 系统损坏 |
| 访问敏感文件 | `.ssh/id_rsa`, `.env` | 信息泄露 |

### 8.2 需确认的操作

| 操作类型 | 示例 | 确认方式 |
|----------|------|----------|
| git commit | `git commit -m "xxx"` | 显示 diff 后确认 |
| git push | `git push origin main` | 必须显式确认 |
| 批量替换 | 目录级替换 | 预览影响文件列表 |
| 删除文件 | `delete_file` | 二次确认 |
| 安装包 | `pip install` | 显示包信息后确认 |

### 8.3 沙箱执行规则

1. **子进程隔离**: 所有用户代码在独立进程中运行
2. **超时限制**: 默认 60 秒，可配置
3. **AST 静态分析**: 执行前检测危险导入和调用
4. **危险模块黑名单**: os.system, subprocess, socket, ctypes 等
5. **白名单模式**: 只允许导入已知安全模块
6. **输出截断**: 最大 50KB，防止内存溢出

---

## 九、验证清单

### 9.1 每次升级后的验证步骤

完成每个 Phase 后，按以下清单验证：

```
□ 1. 代码语法检查
    python -m py_compile core/*.py tools/*.py llm/*.py memory/*.py utils/*.py interface/*.py

□ 2. 基础功能测试
    python main.py -t read_file -p '{"file_path": "main.py"}'
    python main.py -t list_directory -p '{"dir_path": "."}'

□ 3. 代码执行测试
    python main.py -t execute_python -p '{"code": "print(1+1)"}'

□ 4. 安全测试
    python main.py -t execute_python -p '{"code": "import os; os.system(\"ls\")"}'
    # 期望返回安全拦截错误

□ 5. LLM 连接测试
    python main.py -m "你好"
    # 期望返回正常响应（或 Dummy 模式提示）

□ 6. 端到端测试
    python main.py -m "读取 main.py 并告诉我它的作用"

□ 7. 会话持久化测试
    # 重启 Agent，检查对话历史是否保留

□ 8. 配置加载测试
    # 修改 config.json，验证新配置生效
```

### 9.2 升级进度追踪

在 `memory_store/project_memory.json` 中记录升级进度：

```json
{
  "upgrade_status": {
    "target_version": "2.0.0",
    "current_phase": "Phase 3",
    "completed_phases": ["Phase 1", "Phase 2"],
    "completed_features": [
      "1.1 ripgrep 搜索",
      "1.2 Git 工具",
      "1.3 批量编辑",
      "1.4 Diff 查看",
      "2.1 工具协议",
      "2.2 上下文压缩",
      "2.3 任务规划"
    ],
    "pending_features": [
      "3.1 项目索引",
      "3.2 代码理解",
      "3.3 文件监听"
    ],
    "last_updated": "2024-01-15T10:30:00",
    "notes": "Phase 2 完成，准备开始 Phase 3"
  }
}
```

---

## 十、执行指南

### 如何执行自我升级

**Step 1: 阅读本方案**
```
使用 read_file 读取 docs/self_upgrade_plan.md 全文
```

**Step 2: 检查当前状态**
```
使用 get_memory 读取 upgrade_status
如果没有，创建初始状态
```

**Step 3: 选择下一个功能**
```
根据 upgrade_status 中的 pending_features
选择优先级最高的功能
```

**Step 4: 实现功能**
```
1. 阅读方案中对应功能的代码框架
2. 检查现有代码，确定插入位置
3. 创建新文件或修改现有文件
4. 确保代码符合"六、代码规范"
5. 添加/更新文档字符串
```

**Step 5: 验证**
```
1. 运行语法检查
2. 运行功能测试
3. 运行安全测试
4. 更新验证清单
```

**Step 6: 记录进度**
```
使用 set_memory 更新 upgrade_status
标记已完成的功能
```

**Step 7: 循环**
```
返回 Step 3，直到所有功能完成
```

### 升级完成标准

当满足以下条件时，升级完成：

1. ✅ 所有 Phase 功能实现完毕
2. ✅ 所有验证清单项目通过
3. ✅ 代码符合规范
4. ✅ Agent 可以自主完成以下任务：
   - 读取项目文件并理解代码结构
   - 编辑多个文件实现功能
   - 执行测试验证修改
   - 使用 git 管理变更
   - 审查代码质量
5. ✅ 更新版本号到 2.0.0
6. ✅ 生成升级总结报告

---

> **文档结束**  
> 祝你升级顺利！记住：一次一步，步步验证。
