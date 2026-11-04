# DaFeiYu-Live-Plugin-market

DaFeiYu-Live 的插件市场源，包含 **2 个游戏插件**和若干通用/人设插件。

## 目录

```text
plugins/
  games/            游戏插件：game-sts2、game-sdv
  general/          通用功能插件：hourly-chime、keyword-checkin
  personas/         人设扩展包：persona-deepsea、persona-tsundere
dist/               打包好的 .zip（catalog.json 的下载地址指向这里）
catalog.json        远程插件目录（download + sha256）
tools/build_catalog.py  重新打包并生成 catalog.json
PLUGINS.md          插件清单/钩子/游戏适配器开发说明
```

## 游戏插件

| id | 游戏 | 能力 |
|---|---|---|
| `game-sts2` | 杀戮尖塔 2 | 牌局状态、SSE、牌局解说、Mod 工具 |
| `game-sdv` | 星露谷物语 | 本地状态轮询、时间/地点/天气播报 |

其他 `general/`、`personas/` 目录不是游戏，是原项目延续下来的通用插件。

## 安装

- 启动器「插件市场」可以安装随主仓库提供的插件；本仓库是插件源码和更新源。
- 本仓库当前是 **Private**。如果要让启动器直接通过远程插件源安装，需要把仓库改为 Public，或在本地克隆后把插件目录复制到运行目录的 `plugins/installed/<id>/`。
- 游戏插件安装并启用后，重启主播程序，在「游戏」页选择对应游戏。
- 插件以本机权限运行，只从可信来源安装。

## 重新打包

```bash
python tools/build_catalog.py
```

生成后提交 `dist/*.zip` 和 `catalog.json`。如果仓库改为 Public，启动器可以加载：
`https://raw.githubusercontent.com/cv-superding/DaFeiYu-Live-Plugin-market/main/catalog.json`
