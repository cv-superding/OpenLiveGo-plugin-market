# DaFeiYu-Live-Plugin-market

私有插件市场源码仓库。仓库包含游戏适配器、直播互动 Python 插件、启动器主题与启动预设、通用插件和人设包。该仓库当前是 **Private**；本地使用时，在桌面启动器「插件市场」高级区域选择包含 `catalog.json` 及其相对 ZIP 包的本地市场目录，由启动器读取并校验。

选择本地 catalog 并不要求公开仓库，也不需要把源码复制到主项目的 `plugins/installed/`。本地安装按 `package` 相对路径取得版本化 ZIP 并校验 `sha256`；`download` 是该包的远程地址。源码中新出现的包不等于已有对应发布 ZIP，以实际 catalog 与包文件为准；维护者可先显式构建到新的临时目录，再选择那个目录联调。用户安装副本、启用状态和运行配置属于启动器所管理的本机数据，不由本文创建或修改。

## 仓库布局

```text
plugins/
  games/       5 个游戏适配器
  general/     5 个通用/直播互动插件
  personas/    人设扩展包
  themes/      4 个启动器主题 JSON 包
  startup/     3 个启动器固定动作 JSON 预设
catalog.json     市场发布 catalog（仅显式 build 才更新）
dist/            已有不可变发布 ZIP；旧版本保留
PLUGINS.md       清单、类型、验证和许可说明
tools/build_catalog.py
```

市场源码按类别存放；主项目的对应内置源码位于 `plugins/builtin/<id>/`，由主项目的 `plugins/catalog.json` 索引。源码目录不代替 installed/state/settings，也不表示某项已安装或启用。文档描述的是源码与集成契约，不代表 catalog/ZIP 已发布。

## 当前插件分类

| 分类 | 数量 | 当前目录 ID |
|---|---:|---|
| 游戏 | 5 | `game-sts2`、`game-sdv`、`game-ets2`、`game-ats`、`game-minecraft` |
| 直播互动 | 3 | `stream-welcome`、`chat-milestones`、`break-reminder` |
| 启动器主题 | 4 | `theme-default`、`theme-dark`、`theme-forest`、`theme-high-contrast` |
| 启动预设 | 3 | `startup-preview`、`startup-live-preview`、`startup-radio` |

另含既有人设和通用插件；具体候选以当前 `plugins/` 源码目录和 catalog 校验结果为准。

## 安装与启用语义

- 主项目内置插件由其内置 catalog 发现；catalog 条目仅指示源码目录，不代表用户安装、enabled 或主播已加载。
- 私有市场通过启动器本地目录入口选择本仓库 checkout；该入口消费 catalog 和相对 ZIP，不直接复制源码树到 installed。
- 游戏适配器只有在全局游戏开关、当前游戏 per-game 开关、游戏插件安装副本 enabled 三者均允许时才会创建/运行。启动器另显示适配器、reader 和受限诊断状态；任务已创建不等于真实连接成功。
- 主题与启动预设是受限 JSON，由启动器读取，不进入主播 PluginManager，不安装 Python/pip 依赖。
- 主题加载损坏、停用或不可用时回退默认主题；预览与应用只更新允许的颜色 token，不重建未保存的 Settings/人格草稿。
- 启动预设仅可选择固定的主播模式、OBS 和本机预览步骤。必须先看计划、再明确确认；一次性确认最长 **5 分钟**，更改 payload/设置、模式冲突或取消都会使旧确认失效。JSON 不可指定命令、shell、脚本、参数或任意 URL。

## 外部服务、范围与许可

### ETS2 / ATS

两款卡车游戏适配器读取独立的 Funbit/ets2-telemetry-server 本机 HTTP API。该外部项目为 **GNU GPL v3**；本仓库适配器是客户端，**不会复制、捆绑或安装该外部服务**。用户若需要真实遥测，应自行取得、安装、配置并运行兼容版本的服务。离线 demo 和 fixture 不需要该服务。

### Minecraft Java

Minecraft 插件只做服务端状态探测：SLP 提供可达性、版本、MOTD 和玩家数；UDP Query 默认关闭，只有操作者明确启用且服务端配置 `enable-query=true` 后才查询数量，不索取 Query 玩家名单。MOTD 是不可信展示文本，不作为指令执行。当前协议实现使用 Python 标准库；Apache-2.0 的 mcstatus 是参考，不是自动安装依赖。

**支持范围**：Minecraft Java 当前 SLP/basic Query 契约；不承诺 Bedrock、1.7 以前 legacy ping、TLS、代理或 SRV 自动发现。真实外部服务器和 Query 配置端到端验收是否执行，应以相应测试记录为准；fixture/demo 不证明真实服务器可达。

### 星露谷物语

适配器读取 NagiBridge-Remix 本地 HTTP 状态。该上游许可证为 **PolyForm Noncommercial License 1.0.0**，不可默认商业使用。商业直播、收费场景或再分发该 Mod 前须另行取得合适的上游许可。上游 schema 的天气数字枚举不跨版本猜测；未取得的字段/枚举保留为空。

### 其他边界

各插件自身许可证与外部依赖许可证分开。目录存在、manifest 有效或 catalog 可发现都不意味着已发布、已安装、已启用、已连接或获得第三方许可。

## 验证与构建

构建器仅使用 Python 标准库；测试按相应套件使用已有宿主依赖或 Node。构建器 `--check` 只验证，不写 catalog/ZIP，不导入插件入口、不运行开发 probe、不安装依赖或读取密钥配置。测试在临时目录和受控 mock/fixture 中验证行为，结果需列明宿主缺失、系统权限或外部环境造成的跳过；不能将 fixture 结果描述为生产环境实测。

```bash
# 只读结构、文件和发布历史校验
python -I -B tools/build_catalog.py --check

# 全市场单元/集成测试；真实 host integration 需显式提供 host root
python -I -B -m unittest discover -s tests -v

# 若要本地试构建，必须提供空的临时输出目录；不改此目录的 catalog/dist
python -I -B tools/build_catalog.py --build --output-dir /path/to/empty-temp-output
```

真正发布前另行完成版本审核、制品审核及授权决定；本 README 不声称当前发布制品已构建或发布。不要用主项目内置目录替代已发布远程 ZIP，不要覆写同版本不可变包，不要修改旧 ZIP。
