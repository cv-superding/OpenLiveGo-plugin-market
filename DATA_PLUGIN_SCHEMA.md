# 启动器数据插件 schema 1

`theme` 和 `startup` 是 JSON 数据包，不是 Python 插件。构建器只解析清单和数据，不导入插件目录、不执行包内文件、不下载资源。宿主规则对应 DaFeiYu-Live 的 `host/plugin_data.py`；本仓库的纯标准库镜像为 `tools/plugin_data.py`。

## 目录与清单

源码目录为 `plugins/themes/<id>/` 和 `plugins/startup/<id>/`。builder 递归扫描 `plugins/`，新增分组不需要注册扫描列表。

```json
{
  "id": "theme-default",
  "name": "默认浅色",
  "version": "1.0.0",
  "apiVersion": 1,
  "author": "DaFeiYu-Live",
  "description": "默认浅色配色",
  "type": "theme",
  "file": "theme.json",
  "tags": ["数据插件", "主题"]
}
```

- `type` 必须是 `theme` 或 `startup`；`file` 必须引用包内已存在的安全相对 POSIX `.json` 文件。
- API 当前为整数 `1`，`true` 和字符串 `"1"` 不接受。版本遵循 builder 的 SemVer 规则；随附七包初始版本都是 `1.0.0`。
- 清单字段白名单为 `id/name/version/apiVersion/author/description/type/file/tags/homepage/repository/license/readmeFile/icon`（`icon` 可选）。
- `entry`、`requirements`、`permissions`、`game`、命令、脚本、URL 动作以及其他未知字段均拒绝；即使这些禁止字段为空也不接受。
- 发布成员仅允许 `plugin.json`、被 `file` 引用的载荷、`README.md`（或 `readmeFile` 引用的 Markdown）、`LICENSE`、`LICENSE.txt`、`LICENSE.md`；文件白名单还可包含已声明的包根 `icon.png`。除该图标外，其他 JSON、Python、JS、CSS、二进制或额外文件不会作为数据包发布。
- 沿用 builder 的符号链接/junction、路径越界、重复 ID 和 Windows 不安全文件名检查；私有、生成和开发文件仍按既有规则排除。

可选 `icon` 只能是字符串固定相对文件名 `"icon.png"`，引用随包 PNG 常规文件，不接受 URL、其他路径或符号链接/junction。文件须为有效 PNG，大小 ≤ **128 KiB（131,072 字节）**，尺寸 ≤ **512 × 512 像素**；相同协议适用于 `game` / `python` / `persona` / `theme` / `startup`，不放宽数据包的 `entry`、依赖或执行权限禁令。

图标缺省、缺失或无效不阻塞插件本身，启动器仅回退为文本首字。启动器使用 market API 返回且经过宿主专用图标校验的 `icon_data`（`data:image/png;base64,...`）渲染，不得直接把 manifest 的 `icon` 路径作为 URL；`icon_data` 是展示数据，不是数据包 manifest 或 JSON 载荷字段。市场构建与宿主读取的 `catalog.json` 总大小（含 `icon_data`）均不得超过 **2,000,000 字节**。

## JSON 载荷通用规则

载荷必须为 UTF-8 JSON 对象，原始文件至多 **32,768 字节（32 KiB）**，恰好 32,768 字节可接受。任意层级的重复 JSON 字段、错误编码、无效 JSON、超限数据及未知顶层字段均拒绝。`schema` 必须是整数 `1`，不是布尔值或字符串。

构建时先验证全部源码，再校验即将写入 ZIP 的确切载荷字节，防止验证和打包之间的改写绕过 schema；清单改写也会中止构建。载荷与清单保留原始 UTF-8 字节，ZIP 路径、时间、权限和排序遵循既有确定性规则。

## theme

```json
{"schema": 1, "tokens": {"accent": "#245bb9"}}
```

仅接受 `schema` 和 `tokens`。`tokens` 必须是对象，值只能是六位十六进制 `#RRGGBB` 字符串；不接受 CSS、URL、表达式、透明度、短写颜色或任意样式。验证后转为小写；未指定的令牌继承宿主默认值。

完整颜色令牌共 24 个：

| 用途 | 令牌 |
|---|---|
| 背景 | `bg`, `sidebar`, `surface`, `sunk`, `sunk-2` |
| 边界 | `line`, `line-soft`, `line-strong` |
| 文字 | `text`, `text-2`, `text-3` |
| 强调 | `accent`, `accent-hover`, `accent-soft`, `accent-line` |
| 成功 | `ok`, `ok-soft`, `ok-line` |
| 提醒 | `warn`, `warn-soft`, `warn-line` |
| 错误 | `bad`, `bad-soft`, `bad-line` |

宿主强制以 sRGB 相对亮度计算 WCAG 对比度：三档文字分别对五档背景的全部 15 个组合均需 **至少 4.5:1**。本市场保持相同的 schema 接受规则，不另加令牌。

随附四包比最低 schema 要求更严格：全部显式提供 24 个令牌；测试三档文字、`accent/accent-hover/ok/warn/bad` 对五档基础背景及四档软背景（`accent-soft/ok-soft/warn-soft/bad-soft`）的全部组合，要求不低于 4.5:1。按钮及成功步骤标记的前景由新版启动器从黑/白选取较高对比者，派生变量不是载荷字段；强调按钮悬停仍需与同一前景达到 4.5:1。

| ID | 配色 |
|---|---|
| `theme-default` | 默认浅色和蓝色强调 |
| `theme-dark` | 深灰背景、浅色文字和强调/语义色 |
| `theme-forest` | 浅绿背景、深绿强调 |
| `theme-high-contrast` | 黑色文字、清晰边界和高对比语义色 |

## startup

```json
{"schema": 1, "hostMode": "preview", "openObs": false, "openPreview": true}
```

仅接受 `schema/hostMode/openObs/openPreview`。

- `hostMode` 只能为 `none`、`preview` 或 `live`，缺省为 `none`。
- `openObs` 和 `openPreview` 只能为布尔值，缺省为 `false`。
- 至少有一个动作；`hostMode=none` 且两个打开项都为 `false` 无效。
- 动作只是声明，不启动外部命令、不携带路径、凭据、网络地址或游戏启动指令。实际启动由启动器按正常环境检查、忙碌锁和失败处理流程执行；安装、验证和构建不会执行预设。

| ID | hostMode | openObs | openPreview |
|---|---|---|---|
| `startup-preview` | `preview` | `false` | `true` |
| `startup-live-preview` | `live` | `true` | `true` |
| `startup-radio` | `live` | `false` | `false` |

## 验证与临时构建

```bash
python -I -B tools/build_catalog.py --check
python -I -B -m unittest discover -s tests -p test_data_plugins.py -v
python -I -B tools/build_catalog.py --build --output-dir /path/to/empty-temporary-output
```

`--check` 不写文件，包括不生成 schema helper 的字节码缓存；输出目录只允许用于显式 `--build`。临时构建仍校验所选源码市场已有的发布历史：相同 ID/版本内容改变必须提升版本，不能借临时目录绕过。

`catalog.schema` 仍为 `1`，数据条目包含 `type`、`file`、`apiVersion`、`package`、`download` 和 `sha256`，不引入可执行入口。需要验证主端契约时，将 `DAFEIYU_HOST_PLUGIN_DATA` 指向主仓库的 `host/plugin_data.py` 后运行数据测试；未设置时仅跳过这项跨仓对照，市场本身不依赖主仓库路径。
