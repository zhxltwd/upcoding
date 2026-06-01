#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Upcoding Agent - 主入口文件
启动 Agent 的快捷入口，支持多种运行模式
"""

import sys
from pathlib import Path

# 确保项目根目录在路径中
project_root = Path(__file__).parent.resolve()
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from interface.cli import main as cli_main


if __name__ == "__main__":
    cli_main()
