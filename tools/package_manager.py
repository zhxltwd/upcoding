# -*- coding: utf-8 -*-
"""
Upcoding Agent - 依赖包管理工具模块
自动化安装、卸载、更新 Python 依赖包
支持内网 PyPI 镜像源配置
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from utils.security import SecurityChecker


class PackageManager:
    """
    Python 依赖包管理器

    支持功能：
    - 安装/卸载/更新包
    - 内网 PyPI 源配置
    - requirements.txt 管理
    - 已安装包列表查询
    - 依赖冲突检测
    """

    def __init__(
        self,
        security_checker: SecurityChecker,
        python_executable: Optional[str] = None,
        pip_index_url: Optional[str] = None,
        pip_trusted_host: Optional[str] = None,
        pip_extra_args: Optional[List[str]] = None,
    ):
        self.security = security_checker
        self.python_executable = python_executable or sys.executable
        self.pip_index_url = pip_index_url
        self.pip_trusted_host = pip_trusted_host
        self.pip_extra_args = pip_extra_args or []

    def _build_pip_command(self, action: str, packages: List[str], extra: Optional[List[str]] = None) -> List[str]:
        """构建 pip 命令"""
        cmd = [self.python_executable, "-m", "pip", action]

        # 添加内网源配置
        if self.pip_index_url:
            cmd.extend(["--index-url", self.pip_index_url])
        if self.pip_trusted_host:
            cmd.extend(["--trusted-host", self.pip_trusted_host])

        # 通用优化参数
        cmd.extend(["--no-cache-dir", "--disable-pip-version-check"])

        # 额外参数
        if self.pip_extra_args:
            cmd.extend(self.pip_extra_args)

        if extra:
            cmd.extend(extra)

        cmd.extend(packages)
        return cmd

    def install(
        self,
        packages: List[str],
        upgrade: bool = False,
        force_reinstall: bool = False,
        timeout: int = 300,
    ) -> Dict:
        """
        安装 Python 包

        Args:
            packages: 包名列表（如 ["requests", "numpy==1.24.0"]）
            upgrade: 是否升级
            force_reinstall: 是否强制重新安装
            timeout: 超时时间

        Returns:
            {"success": bool, "stdout": str, "stderr": str, "packages": list, "error": str}
        """
        extra = []
        if upgrade:
            extra.append("--upgrade")
        if force_reinstall:
            extra.append("--force-reinstall")

        cmd = self._build_pip_command("install", packages, extra)

        return self._run_pip(cmd, timeout)

    def uninstall(self, packages: List[str], timeout: int = 120) -> Dict:
        """
        卸载 Python 包

        Args:
            packages: 包名列表
            timeout: 超时时间

        Returns:
            执行结果
        """
        cmd = [self.python_executable, "-m", "pip", "uninstall", "-y"] + packages
        return self._run_pip(cmd, timeout)

    def install_from_requirements(self, requirements_file: str, timeout: int = 300) -> Dict:
        """
        从 requirements.txt 安装依赖

        Args:
            requirements_file: requirements.txt 路径
            timeout: 超时时间

        Returns:
            执行结果
        """
        req_path = Path(requirements_file).resolve()
        self.security.validate_path(str(req_path), "read")

        extra = ["-r", str(req_path)]
        cmd = self._build_pip_command("install", [], extra)

        return self._run_pip(cmd, timeout)

    def export_requirements(self, output_file: str, include_versions: bool = True) -> Dict:
        """
        导出当前环境的依赖列表到 requirements.txt

        Args:
            output_file: 输出文件路径
            include_versions: 是否包含版本号

        Returns:
            执行结果
        """
        packages = self.list_installed()

        lines = []
        for pkg in packages:
            if include_versions and pkg.get("version"):
                lines.append(f"{pkg['name']}=={pkg['version']}")
            else:
                lines.append(pkg["name"])

        content = "\n".join(lines) + "\n"

        # 写入文件
        from tools.file_tool import FileTool
        file_tool = FileTool(self.security)
        result = file_tool.write_file(output_file, content)

        if result["success"]:
            return {
                "success": True,
                "stdout": f"已导出 {len(lines)} 个包到 {output_file}",
                "stderr": "",
                "packages": [pkg["name"] for pkg in packages],
                "error": None,
            }
        return {
            "success": False,
            "stdout": "",
            "stderr": "",
            "packages": [],
            "error": result["error"],
        }

    def list_installed(self) -> List[Dict]:
        """
        列出所有已安装的包

        Returns:
            [{"name": str, "version": str, "location": str}, ...]
        """
        try:
            result = subprocess.run(
                [self.python_executable, "-m", "pip", "list", "--format=json"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                packages = json.loads(result.stdout)
                return [
                    {
                        "name": pkg["name"],
                        "version": pkg["version"],
                        "location": pkg.get("location", ""),
                    }
                    for pkg in packages
                ]
        except Exception:
            pass

        # 降级方案：解析文本格式
        try:
            result = subprocess.run(
                [self.python_executable, "-m", "pip", "list"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            packages = []
            for line in result.stdout.split("\n")[2:]:  # 跳过表头
                parts = line.strip().split()
                if len(parts) >= 2:
                    packages.append({"name": parts[0], "version": parts[1], "location": ""})
            return packages
        except Exception:
            return []

    def show_package(self, package_name: str) -> Dict:
        """
        查看包详细信息

        Args:
            package_name: 包名

        Returns:
            {"success": bool, "info": dict, "error": str}
        """
        try:
            result = subprocess.run(
                [self.python_executable, "-m", "pip", "show", package_name],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                info = {}
                for line in result.stdout.split("\n"):
                    if ":" in line:
                        key, value = line.split(":", 1)
                        info[key.strip()] = value.strip()
                return {"success": True, "info": info, "error": None}
            return {"success": False, "info": {}, "error": result.stderr}
        except Exception as e:
            return {"success": False, "info": {}, "error": str(e)}

    def check_package(self, package_name: str) -> bool:
        """
        检查包是否已安装

        Args:
            package_name: 包名

        Returns:
            是否已安装
        """
        try:
            __import__(package_name.split("[")[0].strip())  # 处理 extras（如 requests[socks]）
            return True
        except ImportError:
            pass

        # 备用：通过 pip list 检查
        installed = self.list_installed()
        return any(pkg["name"].lower() == package_name.lower() for pkg in installed)

    def ensure_installed(self, packages: List[str], timeout: int = 300) -> Dict:
        """
        确保包已安装（未安装则自动安装）

        Args:
            packages: 包名列表
            timeout: 超时时间

        Returns:
            执行结果
        """
        missing = []
        for pkg in packages:
            name = pkg.split("==")[0].split(">=")[0].split("[")[0].strip()
            if not self.check_package(name):
                missing.append(pkg)

        if not missing:
            return {
                "success": True,
                "stdout": f"所有包已安装: {packages}",
                "stderr": "",
                "packages": packages,
                "error": None,
            }

        return self.install(missing, timeout=timeout)

    def _run_pip(self, cmd: List[str], timeout: int) -> Dict:
        """执行 pip 命令"""
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

            return {
                "success": result.returncode == 0,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "packages": [],
                "error": None if result.returncode == 0 else f"pip 返回码: {result.returncode}",
            }
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "packages": [],
                "error": f"pip 命令执行超时（>{timeout}秒）",
            }
        except Exception as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": "",
                "packages": [],
                "error": f"pip 执行异常: {e}",
            }

    def get_outdated(self) -> List[Dict]:
        """
        获取可更新的包列表

        Returns:
            [{"name": str, "current": str, "latest": str}, ...]
        """
        try:
            result = subprocess.run(
                [self.python_executable, "-m", "pip", "list", "--outdated", "--format=json"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode == 0:
                packages = json.loads(result.stdout)
                return [
                    {
                        "name": pkg["name"],
                        "current": pkg["version"],
                        "latest": pkg.get("latest_version", "unknown"),
                    }
                    for pkg in packages
                ]
        except Exception:
            pass
        return []
