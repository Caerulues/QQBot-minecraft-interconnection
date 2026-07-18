from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Any

import websockets

from .config import load_config
from .logs import lines
from .protocol import decode, encode, event
from .rcon import chat, command
from .server import start, stop
from .status import status

LOGGER = logging.getLogger("mc_agent")


async def _send_logs(websocket: Any, config: dict[str, Any]) -> None:
    async for name, data in lines(config):
        await websocket.send(encode(event(name, config, data)))


async def _handle_request(
    config: dict[str, Any], message: dict[str, Any]
) -> dict[str, Any]:
    action = message.get("action")
    if action == "status":
        data = {"text": await status(config)}
    elif action == "start_server":
        data = {"message": await start(config)}
    elif action == "stop_server":
        data = {"message": await stop(config)}
    elif action == "command":
        data = {
            "message": await command(
                config, str(message.get("data", {}).get("command", ""))
            )
        }
    else:
        raise ValueError(f"unknown action: {action}")

    return {
        "type": "response",
        "request_id": message.get("request_id"),
        "ok": True,
        "data": data,
        "error": None,
    }


async def _receive(websocket: Any, config: dict[str, Any]) -> None:
    async for raw in websocket:
        message = decode(raw)
        message_type = message.get("type")

        if message_type == "register_ok":
            LOGGER.info("registered %s", config["server_id"])
            continue

        if message_type == "command" and message.get("action") == "chat":
            data = message.get("data", {})
            try:
                await chat(
                    config,
                    str(data.get("player") or data.get("name") or "QQ"),
                    str(data.get("message", "")),
                )
            except Exception:
                LOGGER.exception("QQ -> Minecraft 转发失败")
            continue

        if message_type != "request":
            continue

        try:
            response = await _handle_request(config, message)
        except Exception as error:
            LOGGER.exception("处理请求失败")
            response = {
                "type": "response",
                "request_id": message.get("request_id"),
                "ok": False,
                "data": {"message": str(error)},
                "error": str(error),
            }
        await websocket.send(encode(response))


async def _once(config: dict[str, Any]) -> None:
    async with websockets.connect(
        config["bot_ws_url"],
        open_timeout=10,
        ping_interval=20,
        ping_timeout=20,
        close_timeout=5,
        max_size=2**20,
    ) as websocket:
        await websocket.send(
            encode(
                {
                    "type": "register",
                    "server_id": config["server_id"],
                    "server_name": config["server_name"],
                    "token": config.get("token", ""),
                }
            )
        )

        tasks = {
            asyncio.create_task(_send_logs(websocket, config)),
            asyncio.create_task(_receive(websocket, config)),
        }
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for task in pending:
            task.cancel()
        for task in pending:
            with suppress(asyncio.CancelledError):
                await task
        for task in done:
            task.result()


async def run() -> None:
    config = load_config()
    LOGGER.info(
        "启动 Minecraft Server Agent: server_id=%s, Bot=%s",
        config["server_id"],
        config["bot_ws_url"],
    )

    while True:
        try:
            await _once(config)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("连接中断")
            await asyncio.sleep(float(config.get("reconnect_seconds", 5)))
