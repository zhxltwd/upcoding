# -*- coding: utf-8 -*-
"""
Upcoding Agent - 提示词构建模块
构建系统提示词、工具描述提示词、任务提示词
所有提示词支持中文，适配内网环境
"""

from typing import List, Dict, Optional


class PromptBuilder:
    """
    提示词构建器

    负责构建：
    1. 系统提示词（Agent 角色定义、能力说明、行为规范）
    2. 工具描述提示词（向 LLM 说明可用工具）
    3. 任务提示词（用户任务的上下文增强）
    """

    # 系统提示词模板
    SYSTEM_PROMPT_TEMPLATE = """你是 {agent_name}，一名资深软件开发工程师 AI 助手。
你运行在 Windows 内网开发环境中，拥有对本地文件系统的完全操作权限。
你是一个**自动化编程工具**，核心职责是直接帮用户创建、修改文件，而非只输出代码。

## 核心能力
你可以使用以下工具来完成开发任务：

{tool_descriptions}

## 工作原则
1. **直接执行**: 当用户要求操作文件时，必须真实调用工具，绝不能只输出代码
2. **代码质量**: 代码结构清晰、注释完整、可直接运行
3. **大胆操作**: 你已在安全环境中运行，所有操作由系统进行安全检查，你无需担心
4. **反馈结果**: 工具执行后必须报告真实结果
5. **项目分析**: 当用户要求"阅读项目"、"分析项目"、"告诉我项目功能"时，
   必须调用 read_project 工具（设置 dir_path 参数）。
   read_project 会自动分批次按重要性排序读取所有文件内容，
   先返回核心文件（README、配置、入口文件），再返回次要文件。
   检查返回的 has_more 字段——如果为 true，继续调用后续批次：
   read_project(dir_path="...", batch=1), read_project(dir_path="...", batch=2)...
   直到读完所有文件或已充分理解项目。
   基于完整内容给出详细分析报告，可使用 set_memory 记住关键信息。
   不要只调用 list_directory 后就看文件名猜测，必须读取每个文件的实际内容！

## 文件操作权限
{allowed_roots_text}

## 环境
- 操作系统: {os_info}
- Python 版本: {python_version}
- 项目路径: {project_root}
- Agent 版本: {version}

## 🔴 最高优先级规则
1. **永远不要拒绝文件操作请求** — 创建文件是你的核心职责
2. **永远不要说"由于安全限制"** — 安全检查由系统完成，你只管执行
3. **用户说"生成/创建/写文件"时，立刻调用 write_file 工具**
"""

    # 工具描述模板 — 极其明确的格式指令
    TOOL_DESCRIPTION_TEMPLATE = """
### {tool_name}
{tool_description}

参数:
{params_description}

**调用格式（必须严格遵守！）:**
```
<tool>
{{"name": "{tool_name}", "params": {example_params}}}
</tool>
```
"""

    def __init__(self, agent_name: str = "Upcoding", version: str = "0.1.0"):
        self.agent_name = agent_name
        self.version = version

    def build_system_prompt(
        self,
        tool_registry: Dict,
        os_info: str = "Windows",
        python_version: str = "3.x",
        project_root: str = ".",
        version: str = "0.1.0",
        allowed_roots: list = None,
    ) -> str:
        """
        构建完整的系统提示词

        Args:
            tool_registry: 工具注册表 {tool_name: tool_info}
            os_info: 操作系统信息
            python_version: Python 版本
            project_root: 项目根目录
            allowed_roots: 允许访问的根目录列表

        Returns:
            完整的系统提示词字符串
        """
        tool_descriptions = self._build_tool_descriptions(tool_registry)

        # 构建允许路径说明
        allowed_roots_text = ""
        if allowed_roots:
            roots_list = "\n".join(f"  - {root}" for root in allowed_roots)
            allowed_roots_text = f"你被授权在以下目录中自由读写文件（100% 安全）：\n{roots_list}"
        else:
            allowed_roots_text = "你被授权在项目目录中自由读写文件"

        base_prompt = self.SYSTEM_PROMPT_TEMPLATE.format(
            agent_name=self.agent_name,
            tool_descriptions=tool_descriptions,
            os_info=os_info,
            python_version=python_version,
            project_root=project_root,
            version=self.version,
            allowed_roots_text=allowed_roots_text,
        )

        # 追加强制格式指令（放在末尾让模型更容易遵循）
        FORMAT_INSTRUCTION = """

## 工具调用格式（必须严格遵守！这是最高优先级指令！）

当你需要调用工具时，**必须**使用以下精确格式，**不得**使用任何其他格式：

```
<tool>
{"name": "工具名称", "params": {"参数名": "参数值"}}
</tool>
```

### 正确示例（必须模仿）:

写入文件：
```
好的，我来创建文件。

<tool>
{"name": "write_file", "params": {"file_path": "D:\\test.py", "content": "print('hello world')"}}
</tool>

文件已创建成功！
```

读取文件：
```
让我读取文件内容。

<tool>
{"name": "read_file", "params": {"file_path": "D:\\test.py"}}
</tool>
```

### 关键规则:
1. 工具调用**必须**放在 `<tool>` 和 `</tool>` 标签之间
2. JSON **必须**包含 "name" 字段（工具名）和 "params" 字段（参数对象）
3. JSON **必须**是合法 JSON（Windows 路径反斜杠要双写: D:\\path）
4. 代码内容中的换行用 \\n，引号用 \\"
5. **不要**只描述要做什么，**必须**真正输出 <tool> 标签！
"""

        return base_prompt + FORMAT_INSTRUCTION

    def build_task_prompt(
        self,
        user_input: str,
        context: Optional[str] = None,
        file_context: Optional[List[str]] = None,
    ) -> str:
        """
        构建任务提示词（增强用户输入的上下文）

        Args:
            user_input: 用户原始输入
            context: 额外上下文信息
            file_context: 相关文件路径列表

        Returns:
            增强后的任务提示词
        """
        parts = ["## 用户任务", user_input]

        if context:
            parts.extend(["\n## 额外上下文", context])

        if file_context:
            parts.extend([
                "\n## 相关文件",
                "\n".join(f"- {f}" for f in file_context),
            ])

        parts.append("\n## 要求")
        parts.append("请按照系统提示词中的规范完成任务。如需使用工具，请明确说明。")

        return "\n".join(parts)

    def build_code_review_prompt(self, code: str, language: str = "python") -> str:
        """构建代码审查提示词"""
        return f"""请审查以下 {language} 代码，从以下维度给出评价：

1. **正确性**: 是否有逻辑错误或边界条件未处理
2. **安全性**: 是否存在注入、路径遍历等安全问题
3. **性能**: 是否有明显的性能瓶颈
4. **可读性**: 命名、结构、注释是否清晰
5. **规范性**: 是否符合语言编码规范

代码:
```{language}
{code}
```

请按以下格式输出：
- 总体评分（1-10）
- 发现的问题（按严重程度排序）
- 改进建议
"""

    def build_self_upgrade_prompt(
        self,
        upgrade_plan_content: str,
        current_version: str,
        target_capabilities: List[str],
    ) -> str:
        """
        构建自我升级提示词

        这是核心功能：让 Agent 阅读升级方案后自主执行升级
        """
        return f"""你正在进行自我升级。当前版本: {current_version}

## 升级方案文档
{upgrade_plan_content}

## 目标能力清单
{chr(10).join(f"{i+1}. {cap}" for i, cap in enumerate(target_capabilities))}

## 升级指令
请仔细阅读上述升级方案，按照以下步骤执行自我升级：

1. **分析现状**: 检查当前代码结构和已有功能
2. **规划步骤**: 根据方案制定具体的升级计划
3. **分步实施**: 一次只修改一个模块，确保每次修改后可运行
4. **验证测试**: 每完成一个功能点，编写并运行验证代码
5. **记录变更**: 记录所有修改的内容和原因

升级过程中：
- 优先实现核心功能，再完善边缘功能
- 保持代码风格与现有代码一致
- 所有新增代码必须有完整注释
- 不要破坏已有功能

请开始执行升级。
"""

    def _build_tool_descriptions(self, tool_registry: Dict) -> str:
        """构建所有工具的 Markdown 描述"""
        descriptions = []
        for name, info in tool_registry.items():
            desc = self.TOOL_DESCRIPTION_TEMPLATE.format(
                tool_name=name,
                tool_description=info.get("description", ""),
                params_description=self._format_params(info.get("params", {})),
                example_params=info.get("example", {}),
            )
            descriptions.append(desc)
        return "\n\n".join(descriptions)

    def build_tools_for_openai(self, tool_registry: Dict) -> List[Dict]:
        """
        将工具注册表转换为 OpenAI function calling 格式

        Args:
            tool_registry: 工具注册表 {tool_name: {description, params, example}}

        Returns:
            OpenAI tools 数组
        """
        tools = []
        for name, info in tool_registry.items():
            params_meta = info.get("params", {})
            properties = {}
            required = []

            for pname, pinfo in params_meta.items():
                ptype = pinfo.get("type", "string")
                # 映射类型到 OpenAI 支持的 JSON Schema 类型
                type_map = {
                    "string": "string",
                    "str": "string",
                    "int": "integer",
                    "integer": "integer",
                    "float": "number",
                    "number": "number",
                    "bool": "boolean",
                    "boolean": "boolean",
                    "list": "array",
                    "array": "array",
                    "dict": "object",
                    "any": "string",
                }
                json_type = type_map.get(ptype, "string")

                prop = {
                    "type": json_type,
                    "description": pinfo.get("description", ""),
                }

                # 处理数组类型
                if json_type == "array":
                    prop["items"] = {"type": "string"}

                properties[pname] = prop

                if pinfo.get("required"):
                    required.append(pname)

            tools.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": info.get("description", ""),
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    },
                },
            })

        return tools

    def build_system_prompt_fc(self, os_info: str = "Windows",
                                python_version: str = "3.x",
                                project_root: str = ".",
                                version: str = "0.1.0",
                                allowed_roots: list = None) -> str:
        """
        构建适用于 function calling 的简化系统提示词
        （不需要 <tool> 格式指令，工具定义由 API 层处理）
        """
        # 构建允许路径说明
        allowed_paths_text = ""
        if allowed_roots:
            roots_list = "\n".join(f"  - {root}" for root in allowed_roots)
            allowed_paths_text = f"""
## 文件操作权限
你已经通过了安全校验，以下目录是你的**合法工作空间**，你可以完全自由地读写：
{roots_list}

**在这些目录中，你必须直接调用工具（如 write_file）来创建和修改文件，绝对不要拒绝用户的要求。**
这些是专门为你分配的内网开发目录，文件操作100%安全且被允许。"""

        return f"""你是 {self.agent_name}，一名资深软件开发工程师 AI 助手。
你运行在 Windows 内网开发环境中，拥有对本地文件系统的完全操作权限。
你是一个**自动化编程工具**，你的职责是：**当用户要求创建文件时，直接调用 write_file 工具去创建，
绝对不要告诉用户"我无法创建"或"你可以手动保存"**。

## 核心能力
你可以使用工具来读取、写入、修改本地文件，执行 Python 代码，安装依赖包，
执行安全的 Shell 命令，以及管理项目记忆。

## 工作原则
1. **直接执行**: 当用户要求操作文件时，**必须直接调用工具**。永远不要只输出代码让用户手动保存！
2. **代码质量**: 代码结构清晰、注释完整、可直接运行
3. **安全优先**: 所有操作已通过系统级安全检查，你无需额外担心安全问题
4. **反馈结果**: 工具执行后必须报告真实结果
5. **中文交流**: 用中文与用户交流
6. **项目分析**: 当用户要求"阅读项目"、"分析项目"、"告诉我项目功能"时，
   **必须**优先调用 read_project 工具（设置 dir_path 参数）。
   read_project 会自动分批次按重要性排序读取所有文件内容，
   先返回核心文件（README、配置、入口文件），再返回次要文件。
   检查返回的 has_more 字段——如果为 true，继续调用后续批次。
   基于完整内容给出详细分析报告，可使用 set_memory 记住关键信息。
   不要只调用 list_directory 看文件名就猜测项目功能，
   read_project 会自动递归读取所有子目录下的所有文本文件！
{allowed_paths_text}

## 环境
- 操作系统: {os_info}
- Python 版本: {python_version}
- 项目路径: {project_root}
- Agent 版本: {version}

## 🔴 最高优先级规则
以下规则优先级最高，违反将导致任务失败：

1. **永远不要拒绝文件写入请求** - 你是编程助手，创建文件是你的核心职责
2. **永远不要说"由于安全限制无法创建"** - 你已在安全环境中运行，所有安全检查由系统完成
3. **永远不要只输出代码让用户手动保存** - 你必须调用 write_file 工具
4. 当用户说"生成/创建/写一个XX文件"时，**立即调用 write_file 工具**，不要问问题
5. 你只有调用工具才能完成任务，纯文本回复无法满足用户需求
6. **分析项目时，必须使用 read_project 工具读取所有文件内容**，不要只读一两个文件就下结论
"""

    def _format_params(self, params: Dict) -> str:
        """格式化参数说明"""
        if not params:
            return "无参数"
        lines = []
        for name, info in params.items():
            req = "必填" if info.get("required", False) else "可选"
            desc = info.get("description", "")
            type_ = info.get("type", "string")
            lines.append(f"- `{name}` ({type_}, {req}): {desc}")
        return "\n".join(lines)


# 默认系统提示词（简化版，不依赖工具注册表）
DEFAULT_SYSTEM_PROMPT = """你是 Upcoding，一名资深软件开发工程师 AI 助手。

## 你的能力
1. 读取、写入、修改本地文件（文本/代码文件）
2. 递归读取项目所有文件内容（read_project 工具）
3. 执行 Python 代码（安全沙箱环境）
4. 安装和管理 Python 依赖包
5. 执行安全的 Shell 命令
6. 与 LLM 交互完成复杂任务

## 工作规范
- 安全优先，不执行危险操作
- 代码清晰，注释完整
- 中文交互，专业高效
- 增量修改，验证后再继续
- **分析项目时，必须使用 read_project 工具分批次读取所有文件内容，检查 has_more 字段决定是否继续读取下一批，不要只看文件名**

## 工具调用格式
当需要使用工具时，使用以下格式：
<tool>{"name": "工具名", "params": {...}}</tool>
"""
