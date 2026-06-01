# Upcoding Agent - 本地 AI 编程助手

## 📋 项目简介

Upcoding 是一款专为**公司内网环境**设计的本地 AI 编程助手，具备完整的文件操作、代码执行、依赖管理和 LLM 交互能力。

## ✨ 核心功能

| 功能 | 说明 |
|------|------|
| 📁 文件操作 | 读取、写入、编辑、搜索任意文本文件 |
| 🐍 代码执行 | 安全沙箱执行 Python 代码，超时自动终止 |
| 📦 包管理 | 自动化安装 Python 依赖，支持内网 PyPI 源 |
| 🔒 安全沙箱 | 路径白名单、命令黑名单、代码 AST 静态分析 |
| 🧠 对话记忆 | 多轮对话历史、项目记忆持久化 |
| 🤖 LLM 集成 | 支持 Ollama、vLLM、OpenAI 兼容 API |
| 🔄 自我升级 | 可阅读升级方案自主迭代进化 |

## 🚀 快速开始

### 1. 环境准备

```bash
# Python 3.8+ 已安装
python --version

# 进入项目目录
cd D:\upc\upcoding_20260531
```

### 2. 配置 LLM（可选，不配置也可运行）

#### 方式 A：Ollama（推荐，内网部署）
```bash
# 1. 在内网服务器安装 Ollama
# 2. 拉取代码模型
ollama pull qwen2.5-coder:14b

# 3. 启动服务
ollama serve
```

#### 方式 B：vLLM / OpenAI 兼容服务
```bash
# 配置 config.json 指向内网 API 地址
```

### 3. 启动 Agent

```bash
# 交互式模式
python main.py

# 单条命令
python main.py -m "帮我写一个快速排序算法"

# 直接调用工具
python main.py -t read_file -p '{"file_path": "main.py"}'
```

## 📁 项目结构

```
upcoding/
├── core/                   # 核心引擎
│   ├── config.py           # 配置管理
│   ├── session.py          # 会话管理
│   └── agent.py            # Agent 编排核心
├── tools/                  # 工具层
│   ├── file_tool.py        # 文件操作
│   ├── shell_tool.py       # Shell 执行
│   ├── code_executor.py    # 代码沙箱执行
│   └── package_manager.py  # 依赖包管理
├── llm/                    # LLM 集成
│   ├── llm_client.py       # LLM 客户端（多后端支持）
│   └── prompt_builder.py   # 提示词构建
├── memory/                 # 记忆存储
│   └── memory_store.py     # 对话历史 + 项目记忆
├── utils/                  # 工具函数
│   ├── logger.py           # 日志系统
│   └── security.py         # 安全校验
├── interface/              # 交互界面
│   └── cli.py              # 命令行 REPL
├── docs/                   # 文档
│   └── self_upgrade_plan.md # 自我升级方案
├── main.py                 # 入口文件
├── config.json             # 配置文件（运行时生成）
└── requirements.txt        # 依赖列表
```

## ⚙️ 配置说明

创建 `config.json` 文件：

```json
{
  "name": "Upcoding",
  "version": "0.1.0",
  "project_root": "D:\\upc\\upcoding_20260531",
  "log_dir": "./logs",
  "debug": false,
  "llm": {
    "backend": "ollama",
    "base_url": "http://localhost:11434",
    "model": "qwen2.5-coder:14b",
    "temperature": 0.2,
    "max_tokens": 4096,
    "stream": true,
    "timeout": 120
  },
  "security": {
    "strict_mode": true,
    "allowed_roots": ["D:\\upc\\upcoding_20260531"],
    "code_timeout": 60,
    "max_file_size_mb": 50
  },
  "tools": {
    "python_executable": "python",
    "pip_index_url": null,
    "pip_trusted_host": null
  },
  "memory": {
    "memory_dir": "./memory_store",
    "max_context_turns": 50,
    "persist_history": true
  }
}
```

### 环境变量覆盖

```bash
# Windows
set UPCODING_LLM_BACKEND=ollama
set UPCODING_LLM_MODEL=qwen2.5-coder:14b
set UPCODING_LLM_BASE_URL=http://localhost:11434

# Linux/Mac
export UPCODING_LLM_BACKEND=ollama
```

## 🛡️ 安全机制

1. **路径白名单** - 只允许访问指定目录
2. **命令黑名单** - 禁止执行 rm -rf / 等危险命令
3. **AST 静态分析** - 代码执行前检测危险导入
4. **超时控制** - 代码执行超时自动终止
5. **子进程隔离** - Python 代码在独立进程中运行
6. **输出截断** - 防止大输出导致内存溢出

## 🔄 自我升级

Upcoding 具备自我升级能力：

1. 阅读 `docs/self_upgrade_plan.md` 升级方案
2. 按方案逐步实现新功能
3. 每次修改后运行验证
4. 记录变更日志

详见 [自我升级方案](docs/self_upgrade_plan.md)

## 📝 CLI 命令

| 命令 | 说明 |
|------|------|
| `/help` | 显示帮助 |
| `/status` | 显示 Agent 状态 |
| `/tools` | 列出可用工具 |
| `/clear` | 清空对话历史 |
| `/config` | 显示配置 |
| `/tool <name> [params]` | 直接调用工具 |
| `/exec <code>` | 执行 Python 代码 |
| `/shell <cmd>` | 执行 Shell 命令 |
| `/file <op> <path>` | 文件快捷操作 |
| `/exit` | 退出 |

## 📄 License

MIT License - 内网自由使用
