# MoviePilot-Plugins

个人 MoviePilot 插件仓库：网盘订阅助手（CloudSubscribeX）、115 网盘 STRM 助手 X（P115StrmHelperX）与 115 网盘储存 X（P115DiskX）。

插件在 MoviePilot 的插件市场中安装和使用，版本与更新记录以 [`package.v3.json`](package.v3.json) 为准。

## 插件列表

| 插件 | 版本 | 适用 MoviePilot | 说明 |
| --- | --- | --- | --- |
| 网盘订阅助手（`CloudSubscribeX`） | 3.9.13 | ≥ 3.0.0 | 订阅缺失的影视，自动去网盘搜源、转存、整理入库 |
| 115网盘STRM助手 X（`P115StrmHelperX`） | 3.1.3 | ≥ 3.0.0 | 115 网盘 STRM 生成一条龙服务 |
| 115网盘储存 X（`P115DiskX`） | 3.2.2 | ≥ 3.2.12 | 更快更强的 115 网盘存储模块：文件列表、上传下载、快照 |

### 网盘订阅助手（CloudSubscribeX）

订阅缺失的影视，自动去网盘搜源、转存、整理入库。

- **自动补缺**：按媒体库缺集搜网盘资源，命中即转存，追更订阅持续补齐
- **多网盘**：115 / 夸克 / 阿里 / 天翼 / 移动 / 123 / UC / 迅雷资源，支持跨盘转存（如夸克 → 115）
- **秒传优先**：命中秒传零上传；未命中可配置为中止，不吃 115 流量
- **整理入库**：自动重命名、洗版择优、按媒体类型分层建目录
- **STRM + Emby 302**：全量/增量生成 `.strm`，播放时实时换 115 直链，流量不过 MoviePilot
- **多渠道**：TG 频道监控、手动粘贴分享链接、片名对话订阅
- **榜单订阅**：豆瓣 / TMDB / Bangumi / AniList / 猫眼 / Netflix / Mikan 自动订阅

### 115网盘STRM助手 X（P115StrmHelperX）

115 网盘 STRM 生成一条龙服务。首次启动自动从旧插件 `P115StrmHelper` 迁移配置、数据与同步数据库，迁移后为停用状态，需手动启用。

### 115网盘储存 X（P115DiskX）

更快更强的 115 网盘存储模块：文件列表、上传下载、快照，供 MoviePilot 与其它插件调用。首次启动自动从旧插件 `P115Disk` 迁移配置，迁移后为停用状态，需手动启用（两个插件同时注册同一存储会互相踩）。

## 安装

在 MoviePilot v3 的插件市场中添加以下仓库地址：

```text
https://github.com/xymhh/MoviePilot-Plugins
```

刷新市场后搜索“网盘订阅助手”、“115网盘STRM助手 X”或“115网盘储存 X”安装。从旧插件 `CloudSubscribe` 迁移过来的配置，首次启动会自动复制（`enabled` 会被强制置为 `False`，需手动启用）。

## 使用

使用指南见 [`docs/cloudsubscribe.md`](docs/cloudsubscribe.md)：运转流程、必填配置、网盘与搜索源设置、STRM 与整理、TG 频道监控、常见问题。指南按 CloudSubscribeX 的当前行为编写。

命令行客户端见 [`cli.py`](cli.py)（仅 CloudSubscribeX），例如 `python3 cli.py doctor`、`python3 cli.py history --size 20`。

## 仓库结构

```text
MoviePilot-Plugins/
├── plugins.v3/          # MoviePilot v3 插件（当前版本）
│   ├── cloudsubscribex/ # 网盘订阅助手（CloudSubscribeX）
│   ├── p115strmhelperx/ # 115网盘STRM助手 X（P115StrmHelperX）
│   └── p115diskx/       # 115网盘储存 X（P115DiskX）
├── frontend/            # 插件前端源码（Vue 模块联邦；仅 CloudSubscribeX 与 P115StrmHelperX 有前端）
├── icons/               # 插件图标
├── tests/               # 插件测试（平铺结构，见下）
├── scripts/             # lint、前端入口检查等脚本
├── docs/                # 用户指南与开发过程文档
├── package.v3.json      # v3 插件市场清单（版本、更新记录）
└── .github/workflows/   # lint、测试与自动发布
```

插件目录含 `__init__.py`（入口与元数据）、`version.py`（`VERSION`，`plugin_version` 引用它，不硬编码）、`pyproject.toml`（v3 依赖）；CloudSubscribeX 与 P115StrmHelperX 另有 `dist/`（前端构建产物），CloudSubscribeX 的目录另有 `README.md`（源码目录说明），P115DiskX 的目录另有 `tests/`（插件自带测试）。P115DiskX 没有前端，配置页是声明式页面，不走模块联邦。

## 开发与发布

- 发布一个版本时，版本号必须同时更新三处：插件 `version.py` 里的 `VERSION`（`__init__.py` 的 `plugin_version = VERSION`）、`package.v3.json` 里该插件的 `version`、以及 `package.v3.json` 里对应版本的 `history`（最新一条置顶，按语义版本降序）。
- 发布标签为 `<插件ID>_v<版本>`，例如 `CloudSubscribeX_v3.9.14`、`P115StrmHelperX_v3.1.3`、`P115DiskX_v3.2.2`；压缩包为 `<小写目录>_v<版本>.zip`，例如 `cloudsubscribex_v3.9.14.zip`。改动 `package.v3.json` 即触发自动发布。
- MoviePilot v2 线（CloudSubscribeX 1.36.1）已停发并下线：`package.v2.json` 与 `plugins.v2/` 源码目录均已删除，旧版本保留在 git 历史与 `legacy/2026-12-02/` 归档中，不再维护、不再接受修复。
- **版本规则**：V3 插件用 3.x.x，初始版本 3.0.0，不按“旧代主版本 +1”算；版本唯一来源是插件 `version.py` 里的 `VERSION`，`__init__.py` 写 `plugin_version = VERSION`，不硬编码；发布脚本 `.github/scripts/get_plugin_meta.py` 也是先读 `version.py`，读不到才回退到 `plugin_version`，并在检测发布时比对源码版本与清单版本，不一致就报错。V3 的 `history` 只记 V3 自己的发布线。`system_version` 是宿主最低版本，不是插件版本。跟这套规则冲突的旧门禁脚本 `check_plugin_versions.py` 和 `verify_plugin_versions.py` 都已删除，仓库里不再有独立的版本门禁脚本。
- 开发过程文档（方案、验收、复盘）见 [`docs/`](docs/)，索引见 [`docs/README.md`](docs/README.md)。这些是开发记录，不是用户指南。

## 文档

- 用户指南：[`docs/cloudsubscribe.md`](docs/cloudsubscribe.md)
- 开发过程文档索引：[`docs/README.md`](docs/README.md)
- 插件源码目录说明：[`plugins.v3/cloudsubscribex/README.md`](plugins.v3/cloudsubscribex/README.md)

## 许可证

本仓库根据 [GNU General Public License v3.0](LICENSE) 许可证进行许可。
