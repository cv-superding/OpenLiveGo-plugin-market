# 插件目录

- `games/`：游戏插件，核心按 `games.json` 的 `kind` 加载。
- `general/`：通用功能插件（整点报时、关键词打卡等）。
- `personas/`：人设扩展包。

每个插件目录必须包含 `plugin.json`；游戏插件额外包含 `game` 段和 `create_game(ctx)` 入口。
