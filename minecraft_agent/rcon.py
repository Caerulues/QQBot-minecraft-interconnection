from __future__ import annotations

import asyncio
import json
import socket
import struct
import time
from typing import Any


class RconError(RuntimeError):
    pass


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise RconError("RCON 连接已关闭")
        data.extend(chunk)
    return bytes(data)


def _packet(request_id: int, packet_type: int, body: str) -> bytes:
    payload = struct.pack("<ii", request_id, packet_type)
    payload += body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


def _read_packet(sock: socket.socket) -> tuple[int, str]:
    length = struct.unpack("<i", _recv_exact(sock, 4))[0]
    if length < 10 or length > 10_000_000:
        raise RconError(f"无效的 RCON 数据包长度：{length}")
    payload = _recv_exact(sock, length)
    request_id = struct.unpack("<i", payload[:4])[0]
    return request_id, payload[8:-2].decode("utf-8", errors="replace")


def _command(config: dict[str, Any], command: str) -> str:
    settings = config.get("rcon", {})
    host = str(settings.get("host", "127.0.0.1"))
    port = int(settings.get("port", 25575))
    password = str(settings.get("password", ""))
    timeout = float(settings.get("timeout", 5))
    if not password:
        raise RconError("未配置 RCON 密码")

    request_id = int(time.time() * 1000) & 0x7FFFFFFF
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(_packet(request_id, 3, password))
        response_id, _ = _read_packet(sock)
        if response_id == -1:
            raise RconError("RCON 认证失败")

        command_id = request_id + 1
        sock.sendall(_packet(command_id, 2, command))
        response_id, body = _read_packet(sock)
        if response_id != command_id:
            raise RconError("RCON 响应 ID 不匹配")
        return body


async def command(config: dict[str, Any], text: str) -> str:
    return await asyncio.to_thread(_command, config, text)


async def chat(config: dict[str, Any], name: str, message: str) -> str:
    prefix = str(config.get("minecraft_message_prefix", "[QQ]"))
    payload = [
        {"text": f"{prefix} ", "color": "aqua"},
        {"text": f"<{name}> ", "color": "white"},
        {"text": message, "color": "white"},
    ]
    return await command(config, "tellraw @a " + json.dumps(payload, ensure_ascii=False))
