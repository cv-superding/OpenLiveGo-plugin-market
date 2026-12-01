# DaFeiYu-Live 插件

插件市场在桌面启动器侧边栏的「插件市场」。本市场源码按类别放在 `plugins/`；主项目的内置源码在 `plugins/builtin/<id>/`，由实际目录对应的 `plugins/catalog.json` 索引。用户安装后的副本与启用状态由主项目管理，分别位于 `plugins/installed/` 和 `plugins/state.json`，不属于市场源码，也不进 git。

私有仓库无需公开即可联调：在启动器高级区域选择包含 `catalog.json` 和相对 ZIP 包的本地目录，安装器按 `package` 与 `sha256` 校验后安装，不是手工把源码复制进 installed。新增源码不等于对应 catalog/ZIP 已发布；需要时显式构建到新的临时目录再选择该目录。发现候选、安装、启用、运行时加载是不同阶段，主播启动不会自动安装或启用插件。

## 当前源码分类

- 五个游戏包：`game-sts2`、`game-sdv`、`game-ets2`、`game-ats`、`game-minecraft`。
- 三个新增直播互动包：`stream-welcome`、`chat-milestones`、`break-reminder`；另保留 `hourly-chime`、`keyword-checkin` 与两个人格包。
- 四个主题：`theme-default`、`theme-dark`、`theme-forest`、`theme-high-contrast`。
- 三个启动预设：`startup-preview`、`startup-live-preview`、`startup-radio`。

ETS2、ATS、Minecraft 三个新增游戏适配器只读取独立桥接端或服务器状态，不安装、启动游戏，也不注入上游 Mod；SDV 同样依赖独立桥接。STS2 的可选 Mod 工具单独管理，不能把只读边界套用于它。主题和启动预设是声明式数据，不是主播 Python 插件。

## 插件清单

`plugin.json`：

```json
{
  "id": "my-plugin",
  "name": "我的插件",
  "version": "1.0.0",
  "apiVersion": 1,
  "author": "你的名字",
  "description": "一句话说明",
  "type": "python",
  "entry": "plugin.py",
  "tags": ["互动"],
  "homepage": "https://example.com",
  "repository": "https://github.com/you/your-plugin",
  "license": "MIT",
  "readmeFile": "README.md"
}
```

`repository` / `homepage` 会显示在插件详情里并可直接跳转浏览器；`readmeFile` 默认 `README.md`。

可选图标：`game` / `python` / `persona` / `theme` / `startup` 均可声明 `icon`，但值只能是字符串固定相对文件名 `"icon.png"`，引用包根目录随包提供的 PNG 常规文件，不接受 URL、其他路径或符号链接/junction。文件须为有效 PNG，大小 ≤ **128 KiB（131,072 字节）**，尺寸 ≤ **512 × 512 像素**。

图标缺省、缺失或无效不阻塞插件本身，启动器仅回退为文本首字。启动器使用 market API 返回且经过宿主专用图标校验的 `icon_data`（`data:image/png;base64,...`）渲染，不得直接把 manifest 的 `icon` 路径作为 URL。`theme` / `startup` 的文件白名单可包含已声明的 `icon.png`，但不放宽 `entry`、依赖或执行权限的禁令。市场构建与宿主读取的 `catalog.json` 总大小（含 `icon_data`）均不得超过 **2,000,000 字节**。

当前 `PLUGIN_API_VERSION = 1`。`apiVersion` 必须为整数 `1`（不是字符串或布尔值），未声明时按兼容默认值 `1` 处理。不兼容 API 的候选可以显示，但不能安装。`version` 必须是合法 SemVer；任何发布内容（包括 manifest/README）变化都需提升版本，不能覆盖相同 ID/版本。各包以自身 manifest 为准，不采用统一版本号。

可选 `permissions` 是不重复的字符串数组，仅接受 `speak`、`memory`、`status`，构建时原样透传。**不声明**保留可信旧插件的完整 ctx 兼容语义；显式 `[]` 会限制能力，不能将缺省字段自动补成空数组。权限声明不是进程级沙箱。

入口/Markdown/README 路径必须是包内相对 POSIX 路径，文件必须存在且未被发布过滤器排除；禁止绝对路径、`..`、反斜杠、symlink/junction。构建检查不导入插件或执行 probe。详见根 [README](README.md#验证与构建)。

`type`：

- `python`：`entry` 指向 Python 文件，由主播程序加载钩子。
- `persona`：`file` 指向 Markdown，启用后追加到角色卡提示词。
- `game`：`entry` 指向 Python 文件，入口暴露 `create_game(ctx)`，由核心按 `games.json` 的 `kind` 加载游戏适配器；`game` 段声明 `kind`、名称、默认地址和能力。

## 启动器 JSON 数据包

此外支持 `type: "theme"` 与 `type: "startup"`，均通过 manifest 的 `file` 相对路径引用 JSON（如 `theme.json`、`startup.json`）；完整约束见 [DATA_PLUGIN_SCHEMA.md](DATA_PLUGIN_SCHEMA.md)。两类 payload 都使用整数 `schema: 1`，不接受 Python 入口、依赖或执行权限，不进入主播插件管理器、不导入代码、不运行 pip，也不会改变主播的运行时插件签名。

- 四个主题：默认、深色、森林、高对比度，分别对应上述四个 `theme-*` ID；只应用经过校验的颜色 token，不接受脚本、HTML 或任意样式。
- `startup-preview`：预览模式主播 + 预览页，不打开 OBS。
- `startup-live-preview`：LIVE 模式主播 + OBS + 预览页；打开 OBS 不等于开始推流。
- `startup-radio`：LIVE 模式主播，不打开 OBS 或预览页；不替用户关闭游戏配置。

启动预设只允许白名单字段 `hostMode`（`none` / `preview` / `live`）、`openObs` 与 `openPreview`，不是任意命令执行器。应用前必须先准备并展示动作，再由用户确认；确认凭据五分钟内单次有效。取消、超时、包内容或设置变化、模式冲突都会使旧确认失效，不能重放。执行部分失败不代表自动回滚已启动的进程，需查看结果后处理。

## Python 钩子

钩子可以同步或 async，`ctx` 始终是最后一个参数：

```python
def on_tick(now, ctx): ...
def on_danmaku(item, ctx): ...
def on_stream_start(source, ctx): ...
def on_stream_end(source, ctx): ...
def on_game_event(kind, data, ctx): ...
def on_speech(text, ctx): ...
```

常用 `ctx` 能力：

- `ctx.offer(text, kind='plugin', priority=55, key=None, ttl=None, reply_uid='', reply_names=(), reply_text='')`
  给调度器排一条台词话题，让主播模型用当前人设说出来。
- `ctx.log(text)` 写日志；调用方不得写入密钥、原始配置或不必要的观众隐私，不能假定日志会自动脱敏。
- `ctx.status` / `ctx.memory` 读取当前状态和记忆。

插件抛异常或异步钩子超过 3 秒只会跳过该插件，不影响直播主流程。

## 游戏插件

游戏插件使用 `type: "game"`，并在 `plugin.json` 额外写：

```json
{
  "type": "game",
  "entry": "plugin.py",
  "game": {
    "kind": "my-game",
    "name": "我的游戏",
    "defaultBaseUrl": "http://127.0.0.1:9000",
    "capabilities": ["mod"]
  }
}
```

`plugin.py` 暴露 `create_game(ctx)`，返回 `host.game_api.GameAdapter` 子类。核心会调用 `create_topics()` 和 `create_reader(topics)`；有 `mod` 能力时，控制台的 Mod 工具会转发到适配器。

官方游戏插件源码见 [DaFeiYu-Live-Plugin-market](https://github.com/cv-superding/DaFeiYu-Live-Plugin-market)。

游戏运行由三层门禁共同约束：全局 `config['game']['enabled']`、当前游戏配置 `enabled`、已安装游戏插件的 enabled。没有安装或已停用的插件不创建适配器、Topics 或 reader；核心启动不补装插件，环境/Mod 安装必须使用启动器明确的对应操作。

启动器显示安装、启用、适配器创建、reader 与连接诊断，缺失依赖、超时、离线或过期都与“已连接”分开。reader 任务存在不证明外部游戏已在线；诊断只允许受限枚举、布尔和有限数值，不传播 URL、原始错误正文或配置。`demo_state()` 返回 `state`/`projection` 或 `None`；演示必须标记 demo，纯内存/fixture 路径不得访问网络，`--offline` 禁止真实 reader，不因附加 `--live-game` 而联网。

## 外部服务与许可

- ETS2/ATS：客户端读取外置 [Funbit/ets2-telemetry-server](https://github.com/Funbit/ets2-telemetry-server)，该外部服务为 [GNU GPL v3](https://github.com/Funbit/ets2-telemetry-server/blob/master/LICENSE)。插件不下载、安装或捆绑其服务端/遥测 DLL。两款游戏共用 `/api/ets2/telemetry` 路径，分别校验 ETS2/ATS 标志，不能猜造美卡专用接口。
- SDV：通过本机 HTTP 读取 NagiBridge-Remix；其 [PolyForm Noncommercial License 1.0.0](https://github.com/pendel001/NagiBridge-Remix/blob/master/LICENSE) **不可默认商业使用**。商业直播、收费或再分发桥接 Mod 前需取得与用途相符的上游许可。时间按已核验 HHMM 契约处理，缺天气布尔标志/仅有数字枚举时留空，不跨版本猜测。
- Minecraft：面向 Java 服务端当前 SLP/basic Query；标准库实现，不隐式 pip 安装 `mcstatus`。参考库的 Apache-2.0 与本插件实现许可分开。不支持 Bedrock、1.7 前 legacy ping、TLS、代理和 SRV 自动发现；UDP Query 默认关闭，还需操作者在真实服务端手动开启并开放对应端口。MOTD 是不可信公告，不作为指令执行，不请求 full-stat 玩家名单。
- 新增三个直播互动包和七个数据包各附 MIT LICENSE；其他包沿用各自清单/许可。能安装或发现不代表已发布、已连接或获得外部依赖的商业许可。

## 离线验证边界

已有验证包括固定时钟、合成 fixture、mock HTTP、回环 TCP/UDP、临时安装目录及离线 DOM/API 行为。真实游戏客户端、Funbit 外部服务、NagiBridge 实例、真实 Minecraft 服务器/Query、防火墙、OBS GUI、主播进程、直播间和实际语音播放端到端验收：本轮未执行。fixture/demo 不能描述为生产环境实测成功。

构建器 `--check` 为只读校验；测试可能在临时目录构建/安装或运行离线 Node，但不启动真实主播/游戏/OBS。主项目 `test_builtin_catalog_integrity.py` 另验证全部实有 builtin 可发现、候选不等于安装启用、数据包不进主播/pip，以及本轮新集成包的主/市场字节一致；可用 `DAFEIYU_MARKET_ROOT` 指定市场 checkout。只有通过显式构建、审核并由维护者决定发布后，源码变更才对应发布制品。

## 远程插件源

「插件市场」可以加载一个 JSON 清单（必须是 https，或本机 http）：

```json
{
  "schema": 1,
  "plugins": [
    {
      "id": "my-remote-plugin",
      "name": "远程插件",
      "version": "1.0.0",
      "author": "作者",
      "description": "说明",
      "type": "python",
      "apiVersion": 1,
      "package": "dist/my-remote-plugin/1.0.0/<sha256>.zip",
      "download": "https://raw.githubusercontent.com/cv-superding/DaFeiYu-Live-Plugin-market/main/dist/my-remote-plugin/1.0.0/<sha256>.zip",
      "sha256": "<64位小写十六进制SHA-256>",
      "tags": ["互动"]
    }
  ]
}
```

新构建产物保留 schema 1 展示字段，并透传 `game` / 已声明 `permissions`。`package` 是相对 catalog 根目录的 ZIP 路径，本地市场源以相同包和 `sha256` 安装，不直接复制 `plugins/` 源码；`download` 是这个包的远程 HTTPS 地址。示例尖括号内容需替换为构建器计算出的真实哈希。

zip 根目录（或唯一一级子目录）里要有 `plugin.json`。安装时会校验清单、拒绝路径穿越；
本地 ZIP 必须校验 `sha256`，官方构建的远程包也始终带有哈希。插件以本机权限运行，没有沙箱，只安装你信任的来源。
Python、人格和游戏插件安装、启停或卸载后，需要重启主播程序才能刷新相应运行时。主题和启动预设由启动器读取，不要求为此重启主播；安装预设不等于执行预设，列在 catalog 中也不代表已经安装或启用。

## 安全

- 插件代码和主播程序同权限运行，能读本机文件；不要安装来源不明的插件。
- 插件不会自动拿到 `.env`；但代码本身可以主动读取，因此信任是前提。
- 安装副本、启用状态和远程源缓存在 `plugins/installed/`、`plugins/state.json`、
  `plugins/remote_catalog.json`，均已加入 `.gitignore`。
