from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, AsyncIterator

from .config import ROOT

LOG_PREFIX = re.compile(r"^\[[^\]]+\]\s+\[[^\]]+\](?:\s+\[[^\]]+\])?:\s*(.*)$")
CHAT = re.compile(r"^(?:\[Not Secure\]\s*)?<([^>]+)>\s(.*)$")
JOIN = re.compile(r"^(.+) joined the game$")
LEAVE = re.compile(r"^(.+) left the game$")
ONLINE_PLAYERS: set[str] = set()


def _load_assets() -> tuple[dict[str, str], dict[str, str]]:
    with (ROOT / "assets" / "creature.json").open("r", encoding="utf-8") as file:
        creatures = json.load(file)
    with (ROOT / "assets" / "death_messages.json").open("r", encoding="utf-8") as file:
        deaths = json.load(file)
    return creatures, deaths


def _death_pattern(template: str) -> re.Pattern[str]:
    escaped = re.escape(template)
    escaped = escaped.replace(re.escape("%1$s"), "(?P<p1>.+?)")
    escaped = escaped.replace(re.escape("%2$s"), "(?P<p2>.+?)")
    escaped = escaped.replace(re.escape("%3$s"), "(?P<p3>.+?)")
    return re.compile(f"^{escaped}$")


def _parse_death(
    message: str,
    creatures: dict[str, str],
    deaths: dict[str, str],
    translate: bool,
) -> tuple[str, str] | None:
    for source, target in deaths.items():
        match = _death_pattern(source).match(message)
        if not match:
            continue

        victim = match.groupdict().get("p1", "")
        if not translate:
            return message, victim

        translated = target
        for key, value in match.groupdict().items():
            number = key[1:]
            translated = translated.replace(f"%{number}$s", creatures.get(value, value))
        return translated, victim

    return None


def _ignored(name: str, config: dict[str, Any]) -> bool:
    ignored = {
        str(item)
        for item in config.get("bot_ids", []) + config.get("ignore_player_ids", [])
    }
    return name in ignored


def parse(
    line: str,
    config: dict[str, Any],
    creatures: dict[str, str],
    deaths: dict[str, str],
) -> tuple[str, dict[str, Any]] | None:
    line = line.rstrip("\r\n")
    match = LOG_PREFIX.match(line)
    if not match:
        return None

    message = match.group(1)

    if chat := CHAT.match(message):
        name = chat.group(1)
        if _ignored(name, config):
            return None
        return "chat", {"player": name, "message": chat.group(2)}

    if joined := JOIN.match(message):
        name = joined.group(1)
        if _ignored(name, config):
            return None
        ONLINE_PLAYERS.add(name)
        return "join", {"player": name}

    if left := LEAVE.match(message):
        name = left.group(1)
        if _ignored(name, config):
            return None
        ONLINE_PLAYERS.discard(name)
        return "leave", {"player": name}

    death = _parse_death(
        message,
        creatures,
        deaths,
        bool(config.get("translate_death_message", True)),
    )
    if death:
        text, victim = death
        if victim in ONLINE_PLAYERS:
            if _ignored(victim, config):
                return None
            return "death", {"message": text, "raw": message, "player": victim}

    return None


async def lines(config: dict[str, Any]) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    path = Path(config["server_dir"]) / str(config.get("log_path", "logs/latest.log"))
    creatures, deaths = _load_assets()
    position = 0
    identity: tuple[int, int] | None = None

    while True:
        if not path.exists():
            await asyncio.sleep(1)
            continue

        stat = path.stat()
        current_identity = (stat.st_dev, stat.st_ino)
        if current_identity != identity or stat.st_size < position:
            identity = current_identity
            position = stat.st_size if config.get("start_from_end", True) else 0

        with path.open("r", encoding="utf-8", errors="replace") as file:
            file.seek(position)
            for line in file:
                parsed = parse(line, config, creatures, deaths)
                if parsed:
                    yield parsed
            position = file.tell()

        await asyncio.sleep(float(config.get("log_poll_seconds", 0.5)))
