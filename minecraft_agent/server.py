from __future__ import annotations

import asyncio
import json
import platform
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .rcon import command as rcon_command


def _start_command(config: dict[str, Any]) -> str:
    server_dir = Path(config["server_dir"])
    if platform.system() == "Windows" and (server_dir / "run.bat").exists():
        return 'call "run.bat"'
    if platform.system() != "Windows" and (server_dir / "run.sh").exists():
        return "bash ./run.sh"

    command = str(config.get("start_command", "")).strip()
    if not command:
        raise RuntimeError("未找到 run.sh/run.bat，且未配置 start_command")
    return command


def _screen_exists(name: str) -> bool:
    result = subprocess.run(
        ["screen", "-ls"], capture_output=True, text=True, check=False
    )
    return any(
        f".{name}" in line and "Dead" not in line for line in result.stdout.splitlines()
    )


def _start(config: dict[str, Any]) -> str:
    server_dir = Path(config["server_dir"])
    if not server_dir.is_dir():
        raise RuntimeError(f"服务器目录不存在：{server_dir}")

    command = _start_command(config)
    system = platform.system()
    name = str(config.get("screen_name", "MINECRAFT_SERVER"))

    if system == "Linux":
        if not shutil.which("screen"):
            raise RuntimeError("未安装 GNU Screen")
        if _screen_exists(name):
            return f"服务器会话已存在：{name}"
        shell_command = f"cd {shlex.quote(str(server_dir))} && exec {command}"
        result = subprocess.run(
            ["screen", "-DmS", name, "bash", "-lc", shell_command],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                (result.stderr or result.stdout).strip() or "Screen 启动失败"
            )
        return f"已通过 Screen 启动服务器：{name}"

    if system == "Darwin":
        shell_command = f"cd {shlex.quote(str(server_dir))} && {command}"
        script = (
            'tell application "Terminal"\n'
            "activate\n"
            f"do script {json.dumps(shell_command)}\n"
            f"set custom title of front window to {json.dumps(name)}\n"
            "end tell"
        )
        result = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "osascript 启动失败")
        return "已通过 Terminal 启动服务器"

    if system == "Windows":
        subprocess.Popen(
            command,
            cwd=server_dir,
            shell=True,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        return "已在新控制台启动服务器"

    raise RuntimeError(f"不支持的系统：{system}")


async def start(config: dict[str, Any]) -> str:
    return await asyncio.to_thread(_start, config)


async def stop(config: dict[str, Any]) -> str:
    result = await rcon_command(config, "stop")
    return result or "已发送 stop 命令"
