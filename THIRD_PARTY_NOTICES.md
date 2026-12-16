# OpenLiveGo-plugin-market 第三方与素材授权

根目录 [MIT 许可证](LICENSE) 适用于本仓库有权授权的自有代码、文档和插件包。第三方服务、参考库、游戏名称和素材仍按各自条款处理；复制或分发时请保留相关版权声明与许可原文。

## 插件包许可

- 全部 17 个插件包均在 `plugin.json` 中声明 `license: MIT`，并随包提供 `LICENSE`。
- `stream-welcome`、`chat-milestones`、`break-reminder` 及七个 `theme-*` / `startup-*` 数据包保留 `DaFeiYu-Live contributors` 的原有 MIT 版权声明。
- 三个游戏适配器、`hourly-chime`、`keyword-checkin`、`persona-deepsea` 和 `persona-tsundere` 由 `cv-superding and OpenLiveGo contributors` 声明 MIT。

## 外部服务与参考库

- **ETS2 / ATS**：客户端读取用户自行运行的外部 [Funbit/ets2-telemetry-server](https://github.com/Funbit/ets2-telemetry-server)。该外部服务采用 [GNU GPL v3](https://github.com/Funbit/ets2-telemetry-server/blob/master/LICENSE)；市场包不包含其服务端源码、二进制或遥测 DLL，也不自动下载或启动它。
- **Minecraft**：适配器使用 Python 标准库独立实现 SLP 和 basic Query。参考库 [py-mine/mcstatus](https://github.com/py-mine/mcstatus) 采用 Apache-2.0；市场包不包含 mcstatus 源码，也不隐式安装它。

## 文档与截图

`docs/images/` 中的图片是主启动器在隔离、无密钥演示目录中的界面截图，用于说明插件市场、主题和启动预设的操作。截图中的第三方产品名称和界面元素属于各自权利人；发布或再分发截图时请自行核对适用条款。
