from __future__ import annotations

import asyncio
import platform
import re
import shutil
import subprocess
import socket
from pathlib import Path
from typing import Any

from mcstatus import JavaServer

from .rcon import command as rcon_command


def _clean_mc_color(text: str) -> str:
    return re.sub(r"§.", "", text or "").strip()


def _parse_tick_query(raw: str) -> tuple[str, str]:
    """解析 Minecraft `tick query` 输出，返回 TPS 和 MSPT。"""
    text = _clean_mc_color(raw)

    target_match = re.search(
        r"Target tick rate:\s*([0-9]+(?:\.[0-9]+)?)",
        text,
        re.IGNORECASE,
    )
    mspt_match = re.search(
        r"Average time per tick:\s*([0-9]+(?:\.[0-9]+)?)\s*ms",
        text,
        re.IGNORECASE,
    )

    target_tps: float | None = None
    tps = "未知"
    mspt = "未知"

    if target_match:
        target_tps = float(target_match.group(1))
        tps = f"{target_tps:.1f}"

    if mspt_match:
        mspt_value = float(mspt_match.group(1))
        mspt = f"{mspt_value:.1f}"

        if target_tps is not None:
            calculated_tps = (
                target_tps
                if mspt_value <= 0
                else min(1000.0 / mspt_value, target_tps)
            )
            tps = f"{calculated_tps:.1f}"

    return tps, mspt


def _log_path(config: dict[str, Any]) -> Path:
    path = Path(str(config.get("log_path", "logs/latest.log"))).expanduser()
    if path.is_absolute():
        return path
    return Path(config["server_dir"]) / path


def _send_screen_command(config: dict[str, Any], command: str) -> None:
    """向 Linux 上由 server.py 创建的 GNU Screen 会话输入控制台命令。"""
    if platform.system() != "Linux":
        raise RuntimeError("Screen 控制台输入仅用于 Linux")

    if not shutil.which("screen"):
        raise RuntimeError("未安装 GNU Screen")

    screen_name = str(config.get("screen_name", "MINECRAFT_SERVER")).strip()
    if not screen_name:
        raise RuntimeError("screen_name 不能为空")

    result = subprocess.run(
        [
            "screen",
            "-S",
            screen_name,
            "-p",
            "0",
            "-X",
            "stuff",
            command + "\r",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(detail or f"无法向 Screen 会话 {screen_name} 发送命令")


async def _issue_tick_query(config: dict[str, Any]) -> str:
    """
    Linux 优先向当前 Screen 控制台输入 `tick query`。
    非 Linux 或显式配置 status_command_mode=rcon 时使用 RCON。
    """
    mode = str(config.get("status_command_mode", "screen")).strip().lower()

    if platform.system() == "Linux" and mode == "screen":
        await asyncio.to_thread(_send_screen_command, config, "tick query")
        return ""

    return await rcon_command(config, "tick query")


async def _get_tps_mspt(
    config: dict[str, Any],
    timeout: float | None = None,
) -> tuple[str, str]:
    """发送 `tick query`，并从命令返回值或 latest.log 新增内容中解析结果。"""
    if timeout is None:
        timeout = float(config.get("status_timeout", 6.0))

    log_path = _log_path(config)

    try:
        stat = log_path.stat()
        file_identity: tuple[int, int] | None = (stat.st_dev, stat.st_ino)
        position = stat.st_size
    except OSError:
        file_identity = None
        position = 0

    try:
        raw_response = await _issue_tick_query(config)
    except Exception:
        return "未知", "未知"

    tps, mspt = _parse_tick_query(raw_response)
    if tps != "未知" and mspt != "未知":
        return tps, mspt

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    collected = raw_response

    while loop.time() < deadline:
        try:
            stat = log_path.stat()
            current_identity = (stat.st_dev, stat.st_ino)

            if file_identity != current_identity or stat.st_size < position:
                file_identity = current_identity
                position = 0

            with log_path.open("r", encoding="utf-8", errors="ignore") as file:
                file.seek(position)
                chunk = file.read()
                position = file.tell()

            if chunk:
                collected += chunk
                parsed_tps, parsed_mspt = _parse_tick_query(collected)

                if parsed_tps != "未知":
                    tps = parsed_tps
                if parsed_mspt != "未知":
                    mspt = parsed_mspt

                if tps != "未知" and mspt != "未知":
                    return tps, mspt
        except OSError:
            pass

        await asyncio.sleep(0.1)

    return tps, mspt


def _status_address(config: dict[str, Any]) -> str:
    configured = str(config.get("status_address", "")).strip()
    if configured:
        return configured

    rcon = config.get("rcon", {})
    host = str(rcon.get("host", "127.0.0.1"))
    port = int(config.get("minecraft_port", 25575))
    return f"{host}:{port}"


def _ping_target(config: dict[str, Any]) -> str:
    configured = str(config.get("ping_target", "")).strip()
    if configured:
        return configured

    address = _status_address(config)
    if address.startswith("[") and "]" in address:
        return address[1 : address.index("]")]

    return address.rsplit(":", 1)[0]

def has_ipv6(domain: str) -> bool:
    try:
        socket.getaddrinfo(
            domain,
            None,
            socket.AF_INET6,
        )
        return True
    except socket.gaierror:
        return False


async def _ping(target: str) -> str:
    if not target:
        return "未知"

    system = platform.system().lower()

    if system == "windows":
        command = ["ping", "-n", "1", "-w", "5000", target]
    elif system == "darwin":
        command = ["ping6", "-c", "1", target] if has_ipv6(target) else ["ping", "-c", "1", target]
    else:
        command = ["ping", "-c", "1", "-W", "5", target]

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=5)
    except (FileNotFoundError, asyncio.TimeoutError):
        return "未知"

    if process.returncode != 0:
        return "未知"

    output = stdout.decode("utf-8", errors="ignore")
    match = re.search(r"time[=<]\s*([\d.]+)\s*ms", output, re.IGNORECASE)
    return str(round(float(match.group(1)))) if match else "未知"


async def _get_server_info(
    config: dict[str, Any],
) -> tuple[str, int, int, str, list[str]]:
    server = await JavaServer.async_lookup(
        _status_address(config),
        timeout=float(config.get("mcstatus_timeout", 5)),
    )
    result = await server.async_status()

    player_names = [
        player.name
        for player in (result.players.sample or [])
    ]

    ignored = {
        str(name)
        for name in config.get("bot_ids", [])
    } | {
        str(name)
        for name in config.get("ignore_player_ids", [])
    }

    player_names = [name for name in player_names if name not in ignored]
    latency_ms = await _ping(_ping_target(config))

    return (
        result.version.name,
        result.players.online,
        result.players.max,
        latency_ms,
        player_names,
    )


def _format_players(player_names: list[str]) -> str:
    anonymous_count = player_names.count("Anonymous Player")
    normal_players = [name for name in player_names if name != "Anonymous Player"]

    parts = normal_players.copy()
    if anonymous_count:
        parts.append(f"[{anonymous_count}个匿名玩家]")
    if not parts:
        parts.append("当前无玩家在线")

    return f"◤ {', '.join(parts)} ◢"


async def status(config: dict[str, Any]) -> str:
    """生成供 Bot 的 mcinfo 指令直接返回的完整状态文本。"""
    try:
        server_info, performance = await asyncio.gather(
            _get_server_info(config),
            _get_tps_mspt(config),
        )

        version, online, maximum, latency_ms, players = server_info
        tps, mspt = performance

        return (
            f"{config.get('server_name', config.get('server_id', 'Minecraft服务器'))}"
            f"({version})\n"
            f"在线: {online}/{maximum} 出站延迟: {latency_ms}ms\n"
            f"TPS: {tps}, MSPT: {mspt}\n"
            f"{_format_players(players)}"
        )
    except Exception as error:
        return f"无法获取Minecraft服务器信息。\n错误信息：{error}\n"
