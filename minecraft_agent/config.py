from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError("缺少 config.json，请复制 config.example.json 后修改。")

    with CONFIG_PATH.open("r", encoding="utf-8") as file:
        config = json.load(file)

    required = ("server_id", "server_name", "bot_ws_url", "server_dir")
    missing = [key for key in required if not config.get(key)]
    if missing:
        raise ValueError(f"config.json 缺少配置：{', '.join(missing)}")

    config["server_dir"] = str(Path(config["server_dir"]).expanduser().resolve())
    config.setdefault("token", "")
    config.setdefault("reconnect_seconds", 5)
    config.setdefault("screen_name", "MINECRAFT_SERVER")
    config.setdefault("start_from_end", True)
    config.setdefault("log_path", "logs/latest.log")
    config.setdefault("rcon", {})
    config.setdefault("ping_target", "test6.ustc.edu.cn")
    return config
