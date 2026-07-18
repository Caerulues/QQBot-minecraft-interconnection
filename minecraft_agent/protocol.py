from __future__ import annotations

import json
import time
from typing import Any


def encode(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def decode(raw: str | bytes) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("WebSocket 消息必须是 JSON 对象")
    return data


def event(name: str, config: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "event",
        "event": name,
        "server_id": config["server_id"],
        "server_name": config["server_name"],
        "timestamp": int(time.time()),
        "data": data,
    }
