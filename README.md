# OpenLiveGo-plugin-market · 大肥鱼插件市场

这里维护 [OpenLiveGo 直播助手](https://github.com/cv-superding/OpenLiveGo) 的 **17 个插件包**，包括 5 个直播互动插件、3 个游戏适配器、2 个人设包、4 个主题和 3 个启动预设。每个包都能在 [catalog.json](catalog.json) 中查到版本、ZIP 路径和 SHA256。

[插件清单](#插件清单) · [首次安装](#首次安装) · [插件开发指南](PLUGINS.md) · [主题与预设规范](DATA_PLUGIN_SCHEMA.md) · [验证与构建](#验证与构建)

## 先看你使用的启动器

| 入口 | 如何使用插件 |
|---|---|
| **Go 桌面版** | 打开主程序的「插件市场」，选择内置项，依次点击「安装」和「启用」。无需下载本仓库。桌面版另有 [LiveGo 本机中转](https://github.com/cv-superding/OpenLiveGo/tree/main/plugins/go/livego)，共 18 个内置项。 |
| **Go 网页控制室** | 在「工具与设置」中管理 17 个内置项。LiveGo 由桌面启动器管理。 |
| **Python 版 DaFeiYu-Live** | 使用下方的本地市场步骤。启动器从 `catalog.json` 读取候选版本，校验并安装 `dist/` 中对应的 ZIP。 |

Go 版的互动和游戏逻辑由 Go 实现，不会执行这里的 `plugin.py`。例如，Go 版 Minecraft 接收本机 HTTP JSON，市场里的 Python 适配器直接查询 Minecraft Java 服务端。下文的安装、更新、游戏协议和启动预设执行步骤均适用于 **Python 版**。

**本仓库为私有仓库。** 有权限的用户可以运行 `git clone https://github.com/cv-superding/OpenLiveGo-plugin-market.git`，再在 Python 启动器的「插件市场 → 选择本地市场」中选中克隆目录。请保留 `catalog.json` 和 `dist/` 的相对位置。不要把访问令牌写入 URL、索引或截图。

下方截图来自无密钥的 Python 启动器演示目录。市场图展示候选列表，主题图展示已保存的深色主题，预设图展示执行前的确认框。示例没有连接直播间、OBS 或游戏。

## 阅读导航

- [插件清单](#插件清单)：17 包用途与当前源码版本。
- [首次安装](#首次安装)：选择 catalog 所在目录、安装、启用。
- [更新与日常管理](#更新与日常管理)：更新、回滚、停用、卸载。
- [本地源与远程源](#本地源与远程源)：Private 与 `main` 静态地址的区别。
- [主题与启动预设](#主题与启动预设)：配色应用与执行前确认。
- [游戏接入与外部依赖](#游戏接入与外部依赖)：真实连接需要哪些组件。
- [插件开发](#插件开发)：manifest、宿主原生入口与许可归属。
- [验证与构建](#验证与构建)：只读检查、临时双构建、不可变发布。
- [排错](#排错)：安装、连接、主题与构建常见问题。

## 仓库布局

```text
plugins/games/<id>/       3 个游戏适配器
plugins/general/<id>/    5 个 Python 互动插件
plugins/personas/<id>/   2 个人设包
plugins/themes/<id>/     4 个主题数据包
plugins/startup/<id>/    3 个启动预设数据包
catalog.json             当前市场索引（schema 1）
dist/<id>/<version>/     内容寻址 ZIP，保留旧版本
PLUGINS.md               插件 API、清单与运行时契约
DATA_PLUGIN_SCHEMA.md    theme/startup 的完整数据约束
tools/build_catalog.py   只读验证与显式构建入口
tests/                   市场侧离线测试
```

市场源码不等于用户安装副本。主项目的内置候选位于 `plugins/builtin/<id>/`；用户副本、启用状态和源缓存由启动器管理，不能用市场源码覆盖用户的 installed、state 或设置。

## 插件清单

下图汇总本次重新生成的 17 个插件图标；每个图标以 PNG 资源随对应插件包发布，不依赖外部图片地址。

![17 个插件全新图标总览](docs/images/plugin-icons.jpg)

下表列的是当前**源码版本**；实际可安装版本以所选 `catalog.json` 和对应 ZIP 为准。五种 `type` 分别为 `game`、`python`、`persona`、`theme`、`startup`。

| 类型 | 名称 / ID | 版本 | 用途与主要前提 |
|---|---|---|---|
| `game` | [欧洲卡车模拟 2](plugins/games/game-ets2/) · `game-ets2` | 1.0.5 | 读取外置 Funbit 遥测，校验游戏为 ETS2 |
| `game` | [美国卡车模拟](plugins/games/game-ats/) · `game-ats` | 1.0.5 | 使用同一 Funbit API，校验游戏为 ATS |
| `game` | [Minecraft Java 服务端状态](plugins/games/game-minecraft/) · `game-minecraft` | 1.0.3 | TCP SLP；UDP basic Query 默认关闭，不读玩家客户端 |
| `python` | [整点报时](plugins/general/hourly-chime/) · `hourly-chime` | 1.0.5 | 整点提供一次报时候选；显式 `speak` 权限 |
| `python` | [打卡回应](plugins/general/keyword-checkin/) · `keyword-checkin` | 1.0.5 | 观众冷却 60 秒、成功消息 ID 去重 300 秒 |
| `python` | [开播轻问候](plugins/general/stream-welcome/) · `stream-welcome` | 1.0.3 | 开播 30 秒后短暂问候，每场至多成功一次 |
| `python` | [弹幕互动里程碑](plugins/general/chat-milestones/) · `chat-milestones` | 1.0.3 | 统计本场弹幕阈值，去重限频，不统计消费 |
| `python` | [直播休息提醒](plugins/general/break-reminder/) · `break-reminder` | 1.0.3 | 每持续直播 45 分钟提供喝水或活动提醒 |
| `persona` | [深海深夜电台](plugins/personas/persona-deepsea/) · `persona-deepsea` | 1.0.4 | 将深夜电台语气追加到角色卡提示词 |
| `persona` | [傲娇加强包](plugins/personas/persona-tsundere/) · `persona-tsundere` | 1.0.4 | 增强嘴硬与吐槽语气，不替换用户原角色卡 |
| `theme` | [默认浅色](plugins/themes/theme-default/) · `theme-default` | 1.0.2 | 明亮背景与蓝色强调 |
| `theme` | [深色](plugins/themes/theme-dark/) · `theme-dark` | 1.0.2 | 深灰背景与浅色文字 |
| `theme` | [森林绿](plugins/themes/theme-forest/) · `theme-forest` | 1.0.2 | 浅绿背景与深绿强调 |
| `theme` | [高对比度](plugins/themes/theme-high-contrast/) · `theme-high-contrast` | 1.0.2 | 清晰边界和高对比语义色 |
| `startup` | [离线预览](plugins/startup/startup-preview/) · `startup-preview` | 1.0.2 | 预览模式主播 + 本机预览页，不打开 OBS |
| `startup` | [开播与画面预览](plugins/startup/startup-live-preview/) · `startup-live-preview` | 1.0.2 | LIVE 主播 + OBS + 本机预览页；打开 OBS 不等于推流 |
| `startup` | [电台模式](plugins/startup/startup-radio/) · `startup-radio` | 1.0.2 | LIVE 主播，不打开 OBS 或预览页，不替用户关闭游戏配置 |

Python 插件提交的是调度候选，不保证立即说话；主播的优先级、冷却、队列和语音状态仍然生效。打卡回应仅在 `ctx.offer()` 接受后记录冷却与去重，拒绝或异常后可重试，缓存只在内存中。

## 首次安装

1. 准备支持当前插件契约的主启动器；先完成所需基础环境配置。旧启动器缺少主题或预设入口时，应先更新主程序，不靠修改 JSON 绕过兼容检查。
2. 通过自己的 Git 客户端或 GitHub 登录取得私有仓库，或取得维护者提供的本地市场制品目录；保留 `catalog.json` 与 `dist/` 的相对位置。
3. 打开主启动器，进入侧边栏 **「插件市场」**，点击 **「选择本地市场」**。
4. 在目录选择器中选中**直接包含 `catalog.json` 的目录**；不要选 `plugins/`、单包源码目录、`dist/` 或某个 ZIP，也不要在此输入 URL。
5. 检查页面的当前来源、分类与候选版本，点卡片或「详情」阅读用途、来源和依赖，再点击 **「安装」** 并确认。
6. 启动器读取 catalog 的 `package` 相对路径，核验 `sha256`、ZIP 路径及包清单后安装；它不是把 `plugins/` 源码树直接复制进 installed。
7. 安装后核对「已安装」与启用状态；首次安装通常启用，但已保存的停用状态可能保留。未启用时点击 **「启用」**，以操作结果为准。
8. Python、人设和游戏插件的变动按提示**重启主播程序**后生效；不是仅刷新市场页面。主题与启动预设的后续操作见下文。

![真实本地市场来源与插件卡片，非安装成功结果](docs/images/market-install.png)

本地市场目录需要持续可读：刷新和后续安装仍需访问 catalog 与包文件。源码新增、目录可见、catalog 列出、安装完成、启用及运行时加载是不同阶段，不会因启动主播而自动补装。

## 更新与日常管理

| 操作 | 实操步骤 | 需要确认的结果 |
|---|---|---|
| 刷新本地源 | 更新市场目录后点「重新读取本地源」 | 当前来源正确，候选版本已变化；刷新不等于更新安装副本 |
| 更新 | 有可用更新时点「更新」，核对来源后确认 | 安装版本变为候选版本；原停用状态不会被更新强制打开 |
| 回滚 | 详情中有「回滚」时点击，确认恢复上一个备份版本 | 仅有可用备份时可回滚；查看恢复版本与重启提示 |
| 禁用 | 点击卡片或详情中的「停用」 | 保留安装文件；Python/人设/游戏需重启主播后停止加载 |
| 重新启用 | 点击「启用」 | 包有效且 API 兼容；损坏包不会因切开关而修复 |
| 卸载 | 打开详情，点「卸载」并确认 | 删除安装副本及其启用记录；不是删除市场源码或游戏本体 |

更新前宿主会备份有效的当前副本，再切换经过校验的候选；回滚恢复的是宿主保留的备份，不是任意选择 Git 历史，也不承诺恢复用户的全局配置。没有备份时应从可信来源重新安装合适版本。

若提示文件已切换但状态保存失败，属于部分完成：保留提示，检查目录权限并重新核对状态，不要当成完整成功。损坏安装包仍应显示为已安装/损坏，可停用或卸载，但不能启用。

## 本地源与远程源

| 项目 | 本地市场目录 | 远程 `main` 静态源 |
|---|---|---|
| 入口 | 「选择本地市场」；变化后「重新读取本地源」 | 展开「高级：远程插件源与本地目录」，粘贴 catalog URL 后点「加载插件源」 |
| 索引与包 | 本地 `catalog.json` + `package` 相对 ZIP + `sha256` | 下载 catalog，再按条目 `download` 取包并核验哈希 |
| 私有仓库 | Git 客户端负责认证；启动器直接读取已有本地文件 | 启动器没有 GitHub 私有仓库登录流程，不继承浏览器或 Git 登录态 |
| 更新方式 | 同步新 catalog 与全部引用 ZIP，再重新读取 | 维护者发布到 `main` 后重新加载；只合并源码不会自动生成 ZIP |
| 恢复来源 | 高级区域点「恢复内置源」 | 同一按钮清除外部来源选择，不卸载已装插件 |

构建器当前生成的静态根地址为：

```text
https://raw.githubusercontent.com/cv-superding/OpenLiveGo-plugin-market/main/catalog.json
```

这是分支静态文件地址，不是 Release API、自动更新服务或私有仓库认证接口。**仓库保持 Private 时，未经认证的 raw 读取可能返回 404/403；把内容合并到 `main` 不会使该地址自动公开可用。** 本次仍以本地源为使用路径。

不要将 PAT、短期下载凭据、账号密码或带密钥查询串写入源地址、catalog、README、日志或截图，也不要把网页登录页面当作 JSON 源。宿主远程源接受 HTTPS 或受限的本机 HTTP；公网明文 HTTP 不是发布方式。

## 主题与启动预设

### 应用启动器主题

1. 在市场按「主题」筛选，安装并启用目标 `theme-*` 包。
2. 进入 **「设置」→「启动器主题」**，从下拉框选择已安装主题，点 **「预览」** 查看配色；预览不保存选择。
3. 满意后点 **「应用」** 保存；也可在插件详情点「应用主题」。无需重启主播。
4. 点 **「恢复默认」** 可撤回选择；所选主题被停用、卸载、损坏或不兼容时回退宿主默认主题。

![设置页深色主题已应用，并显示主题已保存](docs/images/theme-apply.png)

主题只改变启动器允许的颜色 token，不改变 OBS 画面、直播素材、模型或语音，也不重建未保存的设置/人格草稿。当前随附四主题提供完整 24 色 token；自定义主题还须通过 schema 与对比度校验。

### 预览并确认启动预设

1. 安装并启用 `startup-*` 包，在插件详情点击 **「预览并执行」**。
2. 仔细阅读确认框中的主播模式、OBS 和预览页动作；**展示计划时尚未执行启动动作**。
3. 不执行就取消；要执行再明确确认。确认最长 **5 分钟内单次有效**，取消、超时、包/设置变化后必须重新预览。
4. 当前主播模式与预设不同时，先手动停止主播，再重新选择；预设不会暗中替换运行模式。
5. 执行后检查逐步结果；某一步失败会停止后续步骤，但**已经启动的程序会保留，不自动回滚或关闭**。

![启动预设执行前确认框，随后取消且未执行](docs/images/startup-confirm.png)

预设只声明固定的 `hostMode`、`openObs`、`openPreview`。它不能携带 shell、脚本、任意命令、参数、凭据或 URL。安装、启用与校验都不等于执行；LIVE 仍使用用户已配置的模型与直播间，不能靠预设补齐环境。

## 游戏接入与外部依赖

安装并启用游戏包后，在主启动器「游戏」页选择对应游戏和数据地址。**全局游戏开关、当前游戏开关、已安装插件启用状态**三者都要允许；适配器创建、reader 任务存在和外部连接成功也要分别核对。

| 插件 | 真实读取需要什么 | 不随市场包提供 / 不应误解为 |
|---|---|---|
| `game-ets2` / `game-ats` | 用户另行配置 Funbit/ets2-telemetry-server；默认本机 `25555` | 两者都只 GET `/api/ets2/telemetry`，按 `game.gameName` 区分；没有猜造的 ATS 专用路径 |
| `game-minecraft` | Java 1.7+ 服务端 TCP SLP；Query 需插件显式开启、服务端 `enable-query=true` 及对应 UDP 可达 | 不读玩家坐标/背包，不控制游戏，不支持 Bedrock、legacy ping、TLS、代理或 SRV 自动发现 |

- **卡车遥测**：只接受本机回环 HTTP origin；不下载、安装、启动 Funbit server 或遥测 DLL。暂停、断线、冻结/过期会停止使用动态状态，demo 不代表真实游戏连接。
- **Minecraft 地址**：默认 `http://127.0.0.1:25565` 中的 `http://` 仅沿用地址栏契约，实际发送 TCP/UDP，不发送 HTTP；Query 默认关闭，不索取玩家名单。
- **状态排查**：先看缺失依赖、disabled、offline、stale 或连接错误等诊断；不要仅凭 reader 已启动就判断游戏在线。各包 README 列有更细的协议、参数与限制。

## 插件开发

### 最小开发流程与原生入口

1. 在 `plugins/<分类>/<id>/` 新建独立目录，使用全市场唯一的安全小写 ID；构建器递归发现 `plugin.json`，无需修改扫描分类列表。
2. manifest 声明名称、SemVer 版本、类型与作者等元数据；当前 `apiVersion` 为整数 `1`，不是字符串或布尔值。
3. 按类型提供宿主原生入口，不另造通用执行器、启动脚本或平行加载链路：

| 类型 | manifest 引用 | 宿主消费方式 |
|---|---|---|
| `python` | `entry: "plugin.py"` | 提供同步/async 钩子，`ctx` 在最后；通过 `ctx.offer()` 提交候选 |
| `persona` | `file: "persona.md"` | 读取 Markdown 并追加到角色卡提示词，不执行代码 |
| `game` | `entry: "plugin.py"` + `game.kind` | 暴露 `create_game(ctx)`，返回 `host.game_api.GameAdapter` 子类 |
| `theme` | `file: "theme.json"` | 启动器校验 JSON 后应用颜色，不进入主播 PluginManager |
| `startup` | `file: "startup.json"` | 启动器先准备动作计划，再以一次性确认执行固定步骤 |

游戏适配器沿用 `GameContext`、`create_topics()`、`create_reader(topics)` 与可选 `demo_state()`；Mod 能力须明确声明。实现轮询/SSE 时按核心生命周期管理任务，离线 demo 不访问网络。

Python 包按需要显式声明 `permissions`，当前只接受不重复的 `speak`、`memory`、`status`；现有五个互动包均为 `["speak"]`。省略权限保持可信旧插件完整 ctx 兼容语义，**不等于空权限**；权限声明也不是进程级沙箱。

完整钩子、manifest 示例与远程 catalog 字段见 [PLUGINS.md](PLUGINS.md)，此处不重复整份 schema。theme/startup 还必须遵循 [DATA_PLUGIN_SCHEMA.md](DATA_PLUGIN_SCHEMA.md)：UTF-8 JSON、整数 `schema: 1`、最多 32 KiB、拒绝重复键和未知字段；数据包禁止 `entry`、依赖和执行权限。

路径必须为包内相对 POSIX 路径，拒绝绝对路径、`..`、反斜杠、符号链接/junction 和不安全文件名。构建器不导入插件入口、不运行开发 probe、不安装依赖；缓存、测试、日志和私密文件按规则排除，不能把过滤器当成密钥扫描器。

### 许可与来源归属

- 三个新增互动包 `stream-welcome`、`chat-milestones`、`break-reminder` 与七个 theme/startup 数据包，各有 MIT 声明和随包 `LICENSE`；保留其作者及许可文件。
- 其余七包当前没有在 manifest 声明 `license` 或附包内 LICENSE；不能把上面十包的 MIT 自动套用于全市场，也不在本次文档整理中重新授权。
- Funbit 外部 server 的 GPL-3.0 与本仓库客户端代码分开；外部服务的源码、二进制不因此进入市场包。
- Minecraft 当前用标准库独立实现；mcstatus 的 Apache-2.0 是参考上游的许可，不是本插件新的许可声明；来源说明见各包 README。

## 验证与构建

以下命令在市场仓库根目录、选定的 Python 环境中执行；CI 使用 Python 3.12，在 Windows/Ubuntu 验证。命令是维护操作说明，不表示读者环境或真实直播链路已经测试通过。

### 只读校验与测试依赖

```bash
# 标准库构建器：不改 catalog/dist，不导入插件、不生成字节码缓存
python -I -B tools/build_catalog.py --check

# 离线 HTTP/SSE 适配器测试需要 aiohttp；不是构建器依赖
python -m pip install "aiohttp>=3.10,<4"
python -I -B -m unittest discover -s tests -v
```

`--check` 同时核对源码和已有发布历史；失败时先解决具体包的 manifest、payload 或同版本冲突，不应删除历史 ZIP 来让它通过。`-B` 避免新增字节码，`-I` 避免环境搜索路径污染。

市场测试不要求自动克隆私有主仓库。要增加真实宿主类契约覆盖，可先将 `DAFEIYU_HOST_ROOT` 设为**包含 `host/` 的 `dafeiyu-vtuber` 目录**，将 `DAFEIYU_HOST_PLUGIN_DATA` 设为主仓库 `host/plugin_data.py` 文件；宿主相关依赖须在同一测试环境可导入。

未提供宿主、缺可选依赖或操作系统不允许链接时，相应测试可能 skip；应记录具体原因，不能写成全部宿主集成已通过。ETS2/ATS 套件保留 `tests_game_ets2_ats.py` 文件名，默认 discover 也会收集；部分契约仅在主仓库执行。

### 临时双构建

使用显式 `--build --output-dir`，不要为试验直接运行无输出目录的 `--build`。下面在两个新临时目录构建并比较 catalog、ZIP 字节和哈希，结束后清理输出；适用于 Git Bash/Bash，PowerShell 可将代码块交给 Python 执行。

```bash
python -I -B - <<'PY'
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path.cwd()
with tempfile.TemporaryDirectory(prefix="market-repro-") as temporary:
    a, b = (Path(temporary) / name for name in ("a", "b"))
    for output in (a, b):
        subprocess.run([sys.executable, "-I", "-B", str(root / "tools/build_catalog.py"),
                        "--build", "--output-dir", str(output)], check=True)
    assert (a / "catalog.json").read_bytes() == (b / "catalog.json").read_bytes()
    catalog = json.loads((a / "catalog.json").read_text(encoding="utf-8"))
    expected = set()
    for item in catalog["plugins"]:
        relative = item["package"]
        assert relative == f'dist/{item["id"]}/{item["version"]}/{item["sha256"]}.zip'
        expected.add(relative)
        content = (a / relative).read_bytes()
        assert content == (b / relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == item["sha256"]
    for output in (a, b):
        assert {p.relative_to(output).as_posix() for p in output.rglob("*.zip")} == expected
    print(f'已核对 {len(catalog["plugins"])} 个确定性包；未改仓库制品')
PY
```

临时输出**仍会检查源码市场原有发布历史**，不能用空目录绕过“同 ID/版本内容改变必须升版”。更全面的 ZIP 成员排序、清单身份、固定时间/权限和五类型覆盖由现有 CI 校验；双构建不是实机游戏测试。

### 不可变版本、内容寻址与跨平台字节

- 任何**进入包内的内容**变化，包括插件 README、manifest、代码、fixture 或 payload，都要提升该包 SemVer；根 README 变更不等于每个包都要升版。
- 发布路径为 `dist/<id>/<version>/<sha256>.zip`，哈希基于完整 ZIP 字节；catalog 的 `package`、`download` 和 `sha256` 必须对应同一制品，不手工拼填哈希。
- ZIP 使用排序成员、固定时间、固定权限及无压缩存储，保留源文件原始字节；同版本新内容不能覆盖旧包，旧 ZIP 要保留，便于旧 catalog/用户继续下载。
- `.gitattributes` 的 `plugins/** -text`、`dist/** -text` 禁止 Git 自动换行转换，**不是强制全部 LF**。Windows/Linux checkout 必须保留相同字节，不要为“统一换行”重写全包或执行全库 renormalize。
- 两次构建一致只能证明当前输入可复现；还须审核版本、许可、catalog 与 ZIP 清单一致性，并在干净工作树/CI 核对跨平台 checkout，不能靠改旧 ZIP 修复冲突。

### 合并 `main` 与发布检查

维护者先审查源码、说明、测试与许可，再运行只读校验、离线测试及临时双构建；之后单独审核并决定是否生成正式 catalog/ZIP。发布提交必须同时包含所需新 ZIP 和匹配 catalog，保留旧 ZIP，不能只上传源码。

合并 `main` 后仍保持 Private；本地用户同步完整市场目录再重新读取。README 图片只使用独立无密钥环境取得的真实主启动器截图；不得把界面展示写成真实开播、OBS 推流、语音播放或外部游戏服务已验收。

## 排错

| 现象 | 处理方式 |
|---|---|
| 本地源没有插件/目录选择失败 | 选直接含 `catalog.json` 的目录；确认不是 URL、单包源码或 `dist/`，并保留相对 ZIP |
| 源码有新包但市场仍是旧版 | 源码不等于制品；维护者先校验/升版/构建，用户再同步 catalog + ZIP 并重新读取 |
| Private raw 地址 404/403 | 不嵌 token、不切公开；使用已认证取得的本地完整市场目录 |
| `sha256` 不一致或 ZIP 缺失 | 重新取得与 catalog 匹配的原始 ZIP；不跳过校验、不手改哈希迁就损坏包 |
| `content changed; bump version` | 提升报错包版本并重做校验；保留旧 ZIP，检查是否意外改了包内 README 或换行 |
| API 不兼容/JSON 校验失败 | 更新配套宿主或修正源码 schema 后正常升版；不要把整数 `1` 写成字符串/布尔值 |
| 已安装但损坏、无法启用 | 停用或卸载后从可信源重装；不要用候选清单冒充实际安装版本 |
| 已启用但不说话/运行状态未变 | 重启主播；再查调度队列、冷却、语音与游戏三层门禁，安装本身不触发播报 |
| 游戏离线/暂停/过期 | 先核对真实桥接/服务端、游戏种类、地址与协议；fixture/demo 不是连接证据 |
| 主题没变或恢复默认 | 确认主题已安装启用并点「应用」；检查损坏/对比度/API，主题不改 OBS 画面 |
| 预设要求重新确认/只完成部分步骤 | 重新预览新计划；模式冲突先手动停主播，按结果处理已启动程序，不重放旧确认 |
| `No module named aiohttp` / host 相关 skip | 在选定测试环境安装 aiohttp；需要宿主契约时设置正确 host 路径并准备其依赖 |
| 没有回滚按钮或备份 | 仅有有效备份时提供回滚；不要把保留发布 ZIP 等同于已有本机安装备份 |

排查时提供插件 ID、候选/安装版本、来源种类、固定错误提示与必要的脱敏日志即可；不贴完整配置、API Key、token、观众隐私或真实用户 installed/state。离线 fixture、mock、回环服务与桌面截图各自说明范围，均不替代真实直播和外部服务端到端验收。
