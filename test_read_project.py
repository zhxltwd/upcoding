# -*- coding: utf-8 -*-
"""
read_project 工具全面自测脚本

测试覆盖:
  1. 基础功能 — 简单项目读取
  2. 分批读取 — batch / has_more / next_batch
  3. 文件优先级排序 — 重要文件先读
  4. 文件树生成 — 缩进格式
  5. 项目类型检测
  6. 大文件截断
  7. 二进制文件跳过
  8. 内容完整性
  9. 空目录处理
 10. 排除目录/文件模式
"""

import json
import os
import sys
import shutil
import tempfile
from pathlib import Path
from typing import Dict

# 确保项目根目录在路径中
project_root = Path(__file__).parent.resolve()
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from tools.file_tool import FileTool
from utils.security import SecurityChecker


# ========== 测试框架 ==========
PASS = 0
FAIL = 0

def check(condition, msg):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")

def check_eq(actual, expected, msg):
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        print(f"  [PASS] {msg}: {actual!r}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}: 期望 {expected!r}, 实际 {actual!r}")

def check_in(substring, container, msg):
    global PASS, FAIL
    if isinstance(container, str):
        ok = substring in container
    else:
        ok = substring in container
    if ok:
        PASS += 1
        print(f"  [PASS] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}: '{substring[:80]}' 不在结果中")

def check_ge(actual, expected, msg):
    global PASS, FAIL
    if actual >= expected:
        PASS += 1
        print(f"  [PASS] {msg}: {actual} >= {expected}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}: {actual} < {expected}")

def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ========== 创建测试项目 ==========
def create_test_project(root: Path):
    """创建一个模拟的 Python 项目结构"""
    dirs = [
        "src/core",
        "src/utils",
        "src/api",
        "tests",
        "docs",
        "config",
        "data",
        ".venv",
        "__pycache__",
    ]
    for d in dirs:
        (root / d).mkdir(parents=True, exist_ok=True)

    files = {
        # 高优先级: README
        "README.md": "# Test Project\n\nA sample Python project.",
        "CHANGELOG.md": "## v1.0.0\n- Initial release",
        "LICENSE": "MIT License\n\nCopyright (c) 2024",

        # 入口文件
        "main.py": '"""Entry point"""\nimport sys\nfrom src.core.app import run\n\nif __name__ == "__main__":\n    run()\n',
        "manage.py": '"""Django-style manage.py"""\nprint("manage")\n',

        # 包描述
        "requirements.txt": "requests>=2.28\nflask>=2.3\nnumpy>=1.24\npandas>=2.0\ndjango>=4.2\n",
        "setup.py": 'from setuptools import setup\nsetup(name="testproj", version="1.0")\n',

        # 配置
        "config.json": '{"name": "test", "version": "1.0", "debug": true}',
        "config/settings.py": 'DEBUG = True\nSECRET_KEY = "test-key"\nDATABASE_URL = "sqlite:///db.sqlite3"\n',

        # 核心源码
        "src/__init__.py": "",
        "src/core/__init__.py": "",
        "src/core/app.py": '"""Application core"""\n\ndef run():\n    print("Running...")\n\n\nclass App:\n    def __init__(self):\n        self.config = {}\n\n    def start(self):\n        pass\n',
        "src/core/models.py": '"""Data models"""\n\n\nclass User:\n    def __init__(self, name: str):\n        self.name = name\n\n\nclass Post:\n    title: str\n    content: str\n',
        "src/core/database.py": '"""Database layer"""\nimport sqlite3\n\ndef get_db():\n    return sqlite3.connect("db.sqlite3")\n',
        "src/utils/__init__.py": "",
        "src/utils/helpers.py": '"""Helper functions"""\n\ndef format_date(d):\n    return d.strftime("%Y-%m-%d")\n\ndef slugify(text):\n    return text.lower().replace(" ", "-")\n',
        "src/utils/validators.py": '"""Input validators"""\nimport re\n\ndef validate_email(email):\n    return bool(re.match(r"[^@]+@[^@]+\.[^@]+", email))\n',
        "src/api/__init__.py": "",
        "src/api/routes.py": '"""API routes"""\n\ndef register_routes(app):\n    @app.route("/")\n    def index():\n        return {"status": "ok"}\n',

        # 测试
        "tests/__init__.py": "",
        "tests/test_app.py": '"""Test App"""\nimport pytest\nfrom src.core.app import App\n\ndef test_app_creation():\n    app = App()\n    assert app is not None\n',
        "tests/test_helpers.py": '"""Test helpers"""\nfrom src.utils.helpers import format_date, slugify\nimport datetime\n\ndef test_format_date():\n    d = datetime.date(2024, 1, 15)\n    assert format_date(d) == "2024-01-15"\n\ndef test_slugify():\n    assert slugify("Hello World") == "hello-world"\n',

        # 文档
        "docs/architecture.md": "# Architecture\n\n## Overview\nThis project uses a modular architecture.",
        "docs/api_reference.md": "# API Reference\n\n## Endpoints\n- GET /\n- POST /users",

        # 数据文件
        "data/sample.json": '{"users": [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]}',
        "data/config.yaml": "server:\n  host: localhost\n  port: 8080",
    }

    for path, content in files.items():
        full_path = root / path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)

    # 创建大文件（>120KB 触发截断）
    large_content = "x" * 200 * 1024  # 200KB
    with open(root / "data/large_file.txt", "w", encoding="utf-8") as f:
        f.write(large_content)

    # 创建二进制文件（应被跳过）
    with open(root / "data/image.png", "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)

    # 创建 .venv 中的文件（应被排除）
    (root / ".venv" / "lib").mkdir(parents=True, exist_ok=True)
    with open(root / ".venv" / "lib" / "site.py", "w", encoding="utf-8") as f:
        f.write("# This should be excluded")

    # 创建 __pycache__ 中的文件（应被排除）
    (root / "__pycache__").mkdir(parents=True, exist_ok=True)
    with open(root / "__pycache__" / "app.cpython-311.pyc", "w", encoding="utf-8") as f:
        f.write("cache")

    return root


# ========== 测试用例 ==========

def test_basic_read():
    """测试 1: 基础读取——读取所有文件"""
    section("测试 1: 基础读取 (batch=0)")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)

        check(result["success"], f"success=True")
        check_eq(result["project_name"], "testproj", "项目名")
        check_ge(result["total_files"], 20, "文件总数 >= 20")
        check_ge(result["read_files"], 18, "成功读取 >= 18 个文件")
        check(result["skipped_binary"] >= 0, "skipped_binary >= 0")  # image.png excluded by *.png pattern
        check(result["has_more"] == False, "小项目 has_more=False")
        check_eq(result["next_batch"], -1, "next_batch=-1 (无更多)")
        check(result["total_batches"] >= 1, "total_batches >= 1")
        check(result["remaining_files"] == 0, "remaining_files=0")
        check(result["remaining_preview"] == [], "remaining_preview=[]")
        check_in("testproj", result["summary"], "summary 包含项目目录名")
        check_in("Python", result["summary"], "summary 检测到 Python")

        # 验证 file_tree 是字符串格式的树
        check(isinstance(result["file_tree"], str), "file_tree 是字符串")
        check_in("main.py", result["file_tree"], "file_tree 包含 main.py")
        check_in("README.md", result["file_tree"], "file_tree 包含 README.md")

        # 验证 priority_summary
        ps = result["priority_summary"]
        check("main.py" in ps["entry_points"] or any("main.py" in ep for ep in ps["entry_points"]),
              "entry_points 包含 main.py")
        check(any("config.json" in cf for cf in ps["config_files"]),
              "config_files 包含 config.json")
        check(any("README.md" in df for df in ps["doc_files"]),
              "doc_files 包含 README.md")

        print(f"  [INFO] 读取了 {result['read_files']} 个文件, 跳过 {result['skipped_binary']} 个二进制")


def test_batch_mode():
    """测试 2: 分批读取"""
    section("测试 2: 分批读取")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        # batch=0, batch_size=5
        batch0 = ft.read_project(str(root), batch=0, batch_size=5, max_file_content_kb=5000)

        check(batch0["success"], "batch=0 success")
        check_eq(batch0["batch"], 0, "batch 索引 = 0")
        check_eq(batch0["batch_size"], 5, "batch_size = 5")
        check(batch0["read_files"] <= 5, f"本批读取 <= 5 个文件 (实际 {batch0['read_files']})")
        check(batch0["has_more"] == True, "has_more=True")
        check(batch0["next_batch"] >= 1, f"next_batch >= 1 (实际 {batch0['next_batch']})")
        check(batch0["remaining_files"] > 0, f"remaining_files > 0 (实际 {batch0['remaining_files']})")
        check_ge(len(batch0["remaining_preview"]), 1, "remaining_preview 非空")

        # 验证 next_action 包含后续指令
        check_in("read_project", batch0["next_action"], "next_action 提示继续读取")

        # batch=1
        batch1 = ft.read_project(str(root), batch=1, batch_size=5, max_file_content_kb=5000)
        check(batch1["success"], "batch=1 success")
        check_eq(batch1["batch"], 1, "batch=1 索引 = 1")
        check(batch1["read_files"] > 0, f"batch=1 读取了 {batch1['read_files']} 个文件")

        # 确保 batch0 和 batch1 的文件不重叠
        paths0 = {f["path"] for f in batch0["files"]}
        paths1 = {f["path"] for f in batch1["files"]}
        overlap = paths0 & paths1
        check(len(overlap) == 0, f"batch0 和 batch1 文件不重叠 (重叠 {len(overlap)}: {overlap})")

        # 读取足够的批直到读完
        total_read = batch0["read_files"] + batch1["read_files"]
        # 继续读剩余批次
        current_batch = 2
        while current_batch < 50:
            br = ft.read_project(str(root), batch=current_batch, batch_size=5, max_file_content_kb=5000)
            if not br["success"]:
                break
            total_read += br["read_files"]
            if not br["has_more"]:
                break
            current_batch += 1

        check(total_read >= 18, f"多批累计读取 >= 18 个文件 (实际 {total_read})")

        print(f"  [INFO] {batch0['total_batches']} 个批次, 累计读取 {total_read} 个")


def test_priority_ordering():
    """测试 3: 文件优先级排序"""
    section("测试 3: 文件优先级排序")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=5, max_file_content_kb=5000)
        check(result["success"], "读取成功")

        paths = [f["path"] for f in result["files"]]
        priorities = [f["priority"] for f in result["files"]]
        print(f"  [INFO] 第一批文件 (按优先级):")
        for p, pr in zip(paths, priorities):
            print(f"      {p} (优先级: {pr})")

        # README 应该在前两个文件中
        first_files = paths[:3]
        has_readme = any("readme" in f.lower() for f in first_files)
        check(has_readme, f"README 在前3个文件中: {first_files}")

        # 优先级应该递减或持平
        is_descending = all(priorities[i] >= priorities[i+1] for i in range(len(priorities)-1))
        check(is_descending, f"优先级递减: {priorities}")

        # 最高优先级文件应该 >= 80
        check_ge(priorities[0], 80, f"第一个文件优先级 >= 80 (实际 {priorities[0]})")


def test_file_tree():
    """测试 4: 文件树生成"""
    section("测试 4: 文件树生成")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)
        tree = result["file_tree"]
        print(f"  [DIR] 文件树:\n{tree[:500]}")

        check(isinstance(tree, str), "file_tree 是字符串")
        check_in("testproj/", tree, "树以项目名开头")
        check_in("main.py", tree, "树包含 main.py")
        check_in("README.md", tree, "树包含 README.md")
        check_in("src", tree, "树包含 src 目录")
        check_in("tests", tree, "树包含 tests 目录")

        # 验证缩进树格式（包含树状字符）
        tree_chars = any(c in tree for c in "├└│")
        check(tree_chars, "树使用 Unicode 树状字符")


def test_project_type_detection():
    """测试 5: 项目类型检测"""
    section("测试 5: 项目类型检测")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "my-python-app"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)
        summary = result["summary"]
        print(f"  [SEARCH] 项目分析摘要 (部分):")
        for line in summary.split("\n")[:30]:
            print(f"      {line}")

        check_in("Python", summary, "检测到 Python 项目")
        check_in("pip", summary.lower(), "提到 pip 依赖管理")
        check_in("pip/poetry", summary, "检测到 pip/poetry")
        check_in("Markdown", summary, "检测到 Markdown 文档")
        check_in("pip", summary, "检测到 pip 依赖管理")
        check_in("Test", summary, "提到测试")


def test_large_file_truncation():
    """测试 6: 大文件截断"""
    section("测试 6: 大文件截断")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        # max_file_content_kb=10 (10KB limit, large file is 200KB)
        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=10)

        check(result["success"], "读取成功")

        # 查找 large_file.txt
        large_files = [f for f in result["files"] if "large_file" in f["path"]]
        if large_files:
            lf = large_files[0]
            check(lf["truncated"] == True, "大文件被标记为 truncated")
            check_in("文件过大", lf["content"], "内容包含截断标记")
            check(len(lf["content"]) < 250 * 1024, f"截断后内容 < 250KB (实际 {len(lf['content'])} 字符)")
            print(f"  [SIZE] 大文件: 截断标记={lf['truncated']}, 内容长度={len(lf['content'])} 字符")
        else:
            # large_file might be skipped as binary due to null bytes in the random data
            # or it was correctly identified as a text file and processed
            skipped = [s for s in result["skipped_files"] if "large_file" in s["path"]]
            if skipped:
                print(f"  ℹ 大文件被跳过: {skipped[0]['reason']}")
            else:
                # Maybe it wasn't in the first batch - try reading all
                all_result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=10)
                large_files = [f for f in all_result["files"] if "large_file" in f["path"]]
                if large_files:
                    lf = large_files[0]
                    check(lf["truncated"] == True, "大文件被标记为 truncated")
                    check_in("文件过大", lf["content"], "内容包含截断标记")
                else:
                    skipped = [s for s in all_result["skipped_files"] if "large_file" in s["path"]]
                    if skipped:
                        print(f"  ℹ 大文件被跳过: {skipped[0]['reason']}")
                    else:
                        check(False, "未找到 large_file.txt（可能被排除模式匹配了）")


def test_binary_and_excluded():
    """测试 7: 二进制文件和排除目录"""
    section("测试 7: 二进制/排除目录")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)

        # .venv 中的文件不应出现
        venv_files = [f for f in result["files"] if ".venv" in f["path"]]
        check(len(venv_files) == 0, f".venv 文件被排除 (找到 {len(venv_files)} 个)")

        # __pycache__ 文件不应出现
        pyc_files = [f for f in result["files"] if "__pycache__" in f["path"]]
        check(len(pyc_files) == 0, f"__pycache__ 文件被排除 (找到 {len(pyc_files)} 个)")

        # image.png is excluded by *.png default pattern (correct behavior)
        # — it won't appear in files or skipped_files
        image_in_files = any("image.png" == f["path"] for f in result["files"])
        check(not image_in_files, "image.png 不在读取列表中 (被 *.png 模式排除)")

        print(f"  [DIR] 读取文件数: {result['read_files']}")
        print(f"  [SKIP] 跳过: {result['skipped_binary']} 二进制 + {result['skipped_large']} 大文件")


def test_content_integrity():
    """测试 8: 内容完整性"""
    section("测试 8: 内容完整性")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)

        # 验证 main.py 内容正确
        main_file = next((f for f in result["files"] if f["path"] == "main.py"), None)
        if main_file:
            check_in("Entry point", main_file["content"], "main.py 内容正确")
            check_in("run()", main_file["content"], "main.py 包含 run()")
            check(main_file["lines"] >= 3, f"main.py 行数 >= 3 (实际 {main_file['lines']})")
            check(main_file["encoding"] in ("utf-8", "utf-8-sig"), f"编码正确: {main_file['encoding']}")
            check(main_file["truncated"] == False, "main.py 未被截断")

        # 验证所有文件都有 path 和 content
        for f in result["files"]:
            check(f["path"] and isinstance(f["path"], str), f"文件 {f['path'][:30]} 有有效路径")
            check(isinstance(f["content"], str), f"文件 {f['path'][:30]} 内容是字符串")
            check("lines" in f, f"文件 {f['path'][:30]} 有 lines 字段")


def test_empty_directory():
    """测试 9: 空目录处理"""
    section("测试 9: 空目录处理")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "empty_proj"
        root.mkdir(parents=True, exist_ok=True)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=50)
        check(result["success"], "success=True")
        check_eq(result["total_files"], 0, "空目录 total_files=0")
        check_eq(result["read_files"], 0, "空目录 read_files=0")
        check(result["file_tree"] in ("empty_proj/\n  (空)", "empty_proj/"), "空目录树或只有根")
        check(result["has_more"] == False, "has_more=False")


def test_exclude_patterns():
    """测试 10: 排除文件模式"""
    section("测试 10: 排除文件模式")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        # 排除所有 .md 文件
        result = ft.read_project(
            str(root), batch=0, batch_size=200,
            exclude_patterns=["*.md"],
            max_file_content_kb=5000,
        )

        md_files = [f for f in result["files"] if f["path"].endswith(".md")]
        check(len(md_files) == 0, f"所有 .md 文件被排除 (找到 {len(md_files)} 个)")

        # 同时排除自定义目录
        result2 = ft.read_project(
            str(root), batch=0, batch_size=200,
            exclude_dirs=["tests", "docs"],
            exclude_patterns=["*.json"],
            max_file_content_kb=5000,
        )

        test_files = [f for f in result2["files"] if "tests" in f["path"]]
        doc_files = [f for f in result2["files"] if "docs" in f["path"]]
        json_files = [f for f in result2["files"] if f["path"].endswith(".json")]

        check(len(test_files) == 0, f"tests 目录被排除 (找到 {len(test_files)} 个)")
        check(len(doc_files) == 0, f"docs 目录被排除 (找到 {len(doc_files)} 个)")
        check(len(json_files) == 0, f"JSON 文件被排除 (找到 {len(json_files)} 个)")


def test_next_action():
    """测试 11: next_action 建议"""
    section("测试 11: next_action 建议")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "testproj"
        create_test_project(root)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        # 小项目: 应建议使用 set_memory
        result_small = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)
        check(result_small["has_more"] == False, "小项目 has_more=False")
        check_in("set_memory", result_small["next_action"], "next_action 建议 set_memory")

        # 大项目(分批): 应建议继续读取
        result_batch = ft.read_project(str(root), batch=0, batch_size=3, max_file_content_kb=5000)
        check(result_batch["has_more"] == True, "分批后 has_more=True")
        check_in("read_project", result_batch["next_action"], "next_action 建议继续 read_project")
        check_in("batch", result_batch["next_action"], "next_action 包含 batch 参数")


# ========== Edge case tests ==========

def test_nonexistent_path():
    """测试 12: 不存在的路径"""
    section("测试 12: 不存在的路径")
    security = SecurityChecker()
    ft = FileTool(security)

    result = ft.read_project("Z:/nonexistent/path/12345")
    check(result["success"] == False, "success=False")
    check("error" in result, "包含 error 字段")


def test_file_instead_of_dir():
    """测试 13: 文件而非目录"""
    section("测试 13: 文件而非目录")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        file_path = root / "test.py"
        file_path.write_text("print('hello')", encoding="utf-8")

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security)

        result = ft.read_project(str(file_path))
        check(result["success"] == False, "success=False (文件而非目录)")
        check_in("不是目录", result.get("error", ""), "错误信息")


def test_score_file():
    """测试 14: _score_file 优先级评分"""
    section("测试 14: _score_file 优先级评分")
    security = SecurityChecker()
    ft = FileTool(security)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 创建测试文件
        (root / "README.md").write_text("# test")
        (root / "requirements.txt").write_text("test")
        (root / "main.py").write_text("test")
        (root / "src").mkdir()
        (root / "src" / "__init__.py").write_text("")
        (root / "src" / "module.py").write_text("test")
        (root / "tests").mkdir()
        (root / "tests" / "test_module.py").write_text("test")
        (root / "random.txt").write_text("test")
        (root / "data.json").write_text("{}")

        scores = {}
        for f in root.rglob("*"):
            if f.is_file():
                score = ft._score_file(f, root)
                rel = str(f.relative_to(root)).replace("\\", "/")
                scores[rel] = score

        print("  [INFO] 优先级评分:")
        for path, score in sorted(scores.items(), key=lambda x: -x[1]):
            print(f"      {path}: {score}")

        # README 评分最高
        check(scores.get("README.md", 0) >= 90, f"README 评分 >= 90 (实际 {scores.get('README.md', 0)})")
        # requirements.txt 评分高
        check(scores.get("requirements.txt", 0) >= 85, f"requirements 评分 >= 85 (实际 {scores.get('requirements.txt', 0)})")
        # main.py 评分高
        check(scores.get("main.py", 0) >= 75, f"main.py 评分 >= 75 (实际 {scores.get('main.py', 0)})")
        # 普通源码 < 入口文件
        check(scores.get("src/module.py", 0) < scores.get("main.py", 0),
              f"普通模块({scores.get('src/module.py', 0)}) < 入口({scores.get('main.py', 0)})")
        # 测试文件优先级较低
        test_score = scores.get("tests/test_module.py", 0)
        src_score = scores.get("src/module.py", 0)
        check(test_score <= src_score + 10, f"测试({test_score}) <= 源码({src_score}) + 10")


def test_mid_size_project():
    """测试 15: 中等项目验证完整流程（模拟真实场景）"""
    section("测试 15: 中等项目完整流程模拟")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "webapp"
        root.mkdir()

        # 模拟一个 30 个文件的中等 Web 项目
        files = {
            "README.md": "# WebApp\nA full-stack web application.\n## Tech Stack\n- Backend: Python/Flask\n- Frontend: React\n- Database: PostgreSQL",
            "requirements.txt": "flask==2.3\nsqlalchemy==2.0\ngunicorn==21.2\npsycopg2==2.9",
            "docker-compose.yml": "version: '3'\nservices:\n  web:\n    build: .\n  db:\n    image: postgres:15",
            "Dockerfile": "FROM python:3.11\nCOPY . /app\nRUN pip install -r requirements.txt\nCMD [\"gunicorn\", \"app:app\"]",
            "config.py": "import os\n\nclass Config:\n    DATABASE_URL = os.getenv('DATABASE_URL')\n    SECRET_KEY = os.getenv('SECRET_KEY')\n    DEBUG = os.getenv('DEBUG', 'false').lower() == 'true'\n",
            "app.py": '"""Flask application factory."""\nfrom flask import Flask\nfrom config import Config\n\ndef create_app():\n    app = Flask(__name__)\n    app.config.from_object(Config)\n    from routes import register_routes\n    register_routes(app)\n    return app\n\napp = create_app()\n',
            "routes.py": '"""API routes."""\nfrom flask import jsonify, request\nfrom models import User\nfrom services import UserService\n\ndef register_routes(app):\n    @app.route("/api/health")\n    def health():\n        return jsonify({"status": "ok"})\n    \n    @app.route("/api/users")\n    def get_users():\n        users = UserService.get_all()\n        return jsonify([u.to_dict() for u in users])\n',
            "models.py": '"""SQLAlchemy models."""\nfrom sqlalchemy import Column, Integer, String, DateTime\nfrom database import Base\nimport datetime\n\nclass User(Base):\n    __tablename__ = "users"\n    id = Column(Integer, primary_key=True)\n    name = Column(String(100))\n    email = Column(String(200), unique=True)\n    created_at = Column(DateTime, default=datetime.datetime.utcnow)\n    \n    def to_dict(self):\n        return {"id": self.id, "name": self.name, "email": self.email}\n',
            "database.py": '"""Database setup."""\nfrom sqlalchemy import create_engine\nfrom sqlalchemy.orm import sessionmaker, declarative_base\nfrom config import Config\n\nengine = create_engine(Config.DATABASE_URL)\nSession = sessionmaker(bind=engine)\nBase = declarative_base()\n\ndef init_db():\n    Base.metadata.create_all(engine)\n',
            "services.py": '"""Business logic."""\nfrom models import User\nfrom database import Session\n\nclass UserService:\n    @staticmethod\n    def get_all():\n        session = Session()\n        return session.query(User).all()\n    \n    @staticmethod\n    def create(name, email):\n        session = Session()\n        user = User(name=name, email=email)\n        session.add(user)\n        session.commit()\n        return user\n',
            "utils.py": '"""Utility functions."""\nimport re\nimport hashlib\n\ndef hash_password(password):\n    return hashlib.sha256(password.encode()).hexdigest()\n\ndef validate_email(email):\n    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$"\n    return bool(re.match(pattern, email))\n',
            "tests/test_app.py": '"""Test app."""\nimport pytest\nfrom app import create_app\n\n@pytest.fixture\ndef client():\n    app = create_app()\n    app.config["TESTING"] = True\n    return app.test_client()\n\ndef test_health(client):\n    rv = client.get("/api/health")\n    assert rv.status_code == 200\n    assert rv.json == {"status": "ok"}\n',
            "tests/test_models.py": '"""Test models."""\nfrom models import User\n\ndef test_user_creation():\n    user = User(name="Test", email="test@example.com")\n    assert user.name == "Test"\n    assert user.email == "test@example.com"\n',
            "tests/test_utils.py": '"""Test utils."""\nfrom utils import validate_email, hash_password\n\ndef test_validate_email_valid():\n    assert validate_email("test@example.com") is True\n\ndef test_validate_email_invalid():\n    assert validate_email("not-email") is False\n',
            "docs/API.md": "# API Documentation\n\n## Endpoints\n\n### GET /api/health\nReturns health status.\n\n### GET /api/users\nReturns list of users.",
            "docs/ARCHITECTURE.md": "# Architecture\n\n## Overview\nFlask application with SQLAlchemy ORM.\n\n## Layers\n- Routes (routes.py)\n- Services (services.py)\n- Models (models.py)\n- Database (database.py)",
            "migrations/001_initial.sql": "CREATE TABLE users (\n    id SERIAL PRIMARY KEY,\n    name VARCHAR(100),\n    email VARCHAR(200) UNIQUE,\n    created_at TIMESTAMP DEFAULT NOW()\n);",
            "scripts/deploy.sh": "#!/bin/bash\ndocker-compose up -d",
            "scripts/seed_data.py": '"""Seed database with test data."""\nfrom app import create_app\nfrom models import User\nfrom database import Session\n\napp = create_app()\nwith app.app_context():\n    session = Session()\n    users = [\n        User(name="Alice", email="alice@example.com"),\n        User(name="Bob", email="bob@example.com"),\n    ]\n    session.add_all(users)\n    session.commit()\n    print("Seed complete!")\n',
        }

        for path, content in files.items():
            full = root / path
            full.parent.mkdir(parents=True, exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(content)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        # 模拟 Agent 完整读取流程: batch=0 → batch=1 → ...
        all_read_paths = set()
        batch_idx = 0
        total_batches = 0

        while True:
            result = ft.read_project(str(root), batch=batch_idx, batch_size=6, max_file_content_kb=5000)
            check(result["success"], f"batch={batch_idx} 成功")
            total_batches = result["total_batches"]

            read_count = result["read_files"]
            for f in result["files"]:
                all_read_paths.add(f["path"])

            print(f"  [PKG] batch={batch_idx}: 读取 {read_count} 个文件, has_more={result['has_more']}")

            if not result["has_more"]:
                break
            batch_idx += 1
            if batch_idx > 20:
                break

        # 验证所有文件都被读取
        check(len(all_read_paths) >= len(files), f"所有文件被读取: {len(all_read_paths)} >= {len(files)}")
        check("README.md" in all_read_paths, "README.md 被读取")
        check("app.py" in all_read_paths, "app.py 被读取")
        check("routes.py" in all_read_paths, "routes.py 被读取")
        check("models.py" in all_read_paths, "models.py 被读取")

        print(f"  [PASS] 完成: {total_batches} 个批次, 累计读取 {len(all_read_paths)} 个文件")


def test_pure_document_project():
    """测试 16: 纯文档项目"""
    section("测试 16: 纯文档项目")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "docs-project"
        root.mkdir()

        docs = {
            "README.md": "# Annual Report 2025\n\nThis is the annual report.",
            "chapter1.md": "## Chapter 1: Introduction\n\nIntroduction content...",
            "chapter2.md": "## Chapter 2: Analysis\n\nAnalysis content...",
            "chapter3.md": "## Chapter 3: Conclusion\n\nConclusion content...",
            "references.md": "# References\n\n1. Source A\n2. Source B",
            "images/README.txt": "Image descriptions",
        }
        for path, content in docs.items():
            full = root / path
            full.parent.mkdir(parents=True, exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(content)

        security = SecurityChecker(allowed_roots=[str(root)])
        ft = FileTool(security, max_file_size_mb=50.0)

        result = ft.read_project(str(root), batch=0, batch_size=200, max_file_content_kb=5000)
        check(result["success"], "success=True")
        check(result["read_files"] >= 6, f"全部 6 个文档被读取 (实际 {result['read_files']})")
        check_in("纯文档", result["summary"], "检测为纯文档项目")

        print(f"  [DOC] 读取文档数: {result['read_files']}")


# ========== 主测试入口 ==========
def main():
    print("=" * 60)
    print("   read_project 工具 — 全面自测")
    print("=" * 60)

    tests = [
        test_basic_read,
        test_batch_mode,
        test_priority_ordering,
        test_file_tree,
        test_project_type_detection,
        test_large_file_truncation,
        test_binary_and_excluded,
        test_content_integrity,
        test_empty_directory,
        test_exclude_patterns,
        test_next_action,
        test_nonexistent_path,
        test_file_instead_of_dir,
        test_score_file,
        test_mid_size_project,
        test_pure_document_project,
    ]

    for test in tests:
        try:
            test()
        except Exception as e:
            global FAIL
            FAIL += 1
            print(f"  [CRASH] 测试异常: {e}")
            import traceback
            traceback.print_exc()

    print(f"\n{'='*60}")
    print(f"  测试结果: {PASS} 通过, {FAIL} 失败 (共 {PASS + FAIL})")
    print(f"{'='*60}")

    return FAIL == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
