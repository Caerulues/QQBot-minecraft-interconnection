# Minecraft Server Agent

QQBot 的 Minecraft 服务器侧代理。

## 文件结构

```text
Minecraft Server Agent Simple Modular/
├── run.py
├── config.example.json
├── requirements.txt
├── assets/
│   ├── creature.json
│   └── death_messages.json
└── minecraft_agent/
    ├── agent.py
    ├── config.py
    ├── logs.py
    ├── protocol.py
    ├── rcon.py
    └── server.py
```

## 配置

复制配置文件：

```bash
cp config.example.json config.json
```

日志过滤与翻译配置：

```json
{
  "bot_ids": ["bot_1", "bot_2"],
  "ignore_player_ids": ["PlayerA"],
  "translate_death_message": true
}
```

- `bot_ids`：忽略 Carpet 假人的聊天、加入、离开和死亡信息。
- `ignore_player_ids`：忽略指定玩家的聊天、加入、离开和死亡信息。
- `translate_death_message`：为 `true` 时使用 `assets/` 翻译死亡信息和生物名称；为 `false` 时发送原始英文死亡信息。

## 启动

```bash
python3 -m pip install -r requirements.txt
python3 run_agent.py
```