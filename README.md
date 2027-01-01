# WPKO2

**Werewolves Personal Kits Only & Wolf People Kill Online**

一套基于 PySide6 的桌面端狼人杀工具：角色与板子管理、完整对局模拟、游戏记录与回放，以及局域网联机房间。

[![Tests](https://github.com/TROWTruewhite/WPKO2/actions/workflows/tests.yml/badge.svg)](https://github.com/TROWTruewhite/WPKO2/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![PySide6](https://img.shields.io/badge/PySide6-%E2%89%A56.8-41cd52)
![License](https://img.shields.io/badge/License-MIT-green)

## 界面预览

| 主界面 · 白天 | 主界面 · 黑夜 |
| --- | --- |
| <img src="docs/screenshots/main-light.png" width="420" /> | <img src="docs/screenshots/main-dark.png" width="420" /> |

| Kits · 角色管理 | Kill · 联机主页 |
| --- | --- |
| <img src="docs/screenshots/kits-light.png" width="420" /> | <img src="docs/screenshots/kill-light.png" width="420" /> |

<img src="docs/screenshots/settings-dark.png" width="700" alt="设置弹窗（黑夜主题）" />

## 功能特性

### Kits · 狼人杀工坊

- **角色管理（CHA）**：创建、编辑、删除、导入导出角色；支持标签筛选与排序；可在角色编辑弹窗的「角色特性默认值」里直接调整该角色的默认技能参数。
- **板子管理（CON）**：创建与编辑板子、配置角色数量与难度星级；支持按板子单独调整角色特性与对局规则（胜负模式、平票处理、同守同救等）。
- **游戏记录（LOG）**：记录对局结果、玩家、完整步骤；支持筛选排序、编辑详情与复盘。
- **模拟器（RUN）**：交互式推进完整对局流程——夜晚行动 → 白天技能（骑士决斗） → 投票放逐；支持随机分配或手动分配身份、记录模式、上帝视角步骤流水。
- **游戏回放（VIEW）**：逐步回放历史记录，支持自动下一步与间隔设置；可录制为 MP4（需要 FFmpeg）并导出可导入的 JSON。

### 角色与规则

- 内置角色：狼人、村民、预言家、女巫、猎人、守卫、白痴、骑士。
- 已实现技能：狼人袭击、预言家查验、女巫解药/毒药、守卫守护、猎人开枪、白痴翻牌、骑士决斗。
- 支持板子规则：`win.mode`（`parity` 人数劣势判负 / `side` 屠边 / `all` 屠城）、投票规则（能否自投、能否弃票、平票处理：再投 / 随机出局 / 无人出局）、同守同救是否死亡。
- 首夜特殊规则：女巫解药为「首夜可自救」（`first_night_self_heal`），第 2 夜起一律不可自救；狼人团队每晚固定只能开一刀，额外击杀需要拥有不同击杀技能的狼人。
- 警长规则：板子可配置启用警长竞选（`rules.sheriff`）；首日先进行上警与警长投票，平票进入 PK 台，仅台下玩家可投票，仍平票则本局无警长；警长放逐投票计 1.5 票。
- 模组（`.wpkm`）格式：支持导入角色包、板子与规则；详见 [模组格式说明](docs/MODDING.md)。

### Kill · 局域网联机

- 创建房间：自定义房间名、端口与可选 PIN，展示本机可连接地址。
- 加入房间：按 IP / 端口 / PIN 连接房间。
- 搜索房间：按 IPv4 前缀、IP 范围与端口范围扫描局域网房间；搜索结果支持点击整行或「加入」按钮直接加入，带 PIN 的房间会跳转到加入页补填 PIN。
- 统一顶部返回逻辑：子页返回联机首页，首页返回主界面。

### 外观与体验

- 三套颜色主题：**白天 / 黑夜 / 跟随系统**（Windows 下读取系统外观设置），支持设置页切换并持久化。
- 中英文双语界面。
- 统一的视觉规范（`ui/theme.py`）：列表卡片、详情卡片、胶囊按钮、自绘带对勾复选框、胶囊开关、数字步进器（支持直接输入数值）等全项目统一。
- 可配置：退出前确认、窗口置顶、启动时最大化、记住窗口位置与大小、FFmpeg 路径、默认录制保存位置、回放默认自动播放与间隔。
- 账号系统：支持离线账号与邮箱账号，可切换账号或登出。

## 快速开始

### 环境要求

- Windows 10 / 11
- Python 3.10 及以上
- PySide6 ≥ 6.8

### 安装与运行

```bash
git clone https://github.com/TROWTruewhite/WPKO2.git
cd WPKO2
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

首次运行会自动在项目根目录生成本地数据文件（`characters.json`、`boards.json`、`logs.json`、`config.json` 等），这些文件属于运行时数据，已加入 `.gitignore`，不会提交到仓库。

## 项目结构

```text
WPKO2/
├─ main.py                 # 程序入口：语言、主题初始化与主窗口启动
├─ requirements.txt
├─ account/                # 账号、会话、安全与登录渠道（离线 / 邮箱 / 预留第三方）
├─ common/                 # 日志、国际化文案（lang/zh.json, en.json）、角色与步骤工具
├─ core/                   # 游戏核心：状态、角色技能注册表、规则、结算与模组格式
├─ mods/                   # 内置模组 builtin_standard.wpkm
├─ net/                    # 联机网络：房间服务端、客户端、局域网扫描与协议
├─ ui/
│  ├─ main_window.py       # 主窗口、Stage 布局与面板展开/切换动画
│  ├─ theme.py             # 颜色主题（白天/黑夜/跟随系统）与统一视觉规范
│  ├─ constants.py         # 字体、尺寸、通用 QSS 与默认数据
│  ├─ storage.py           # 本地数据与配置读写
│  ├─ pages/               # CHA / CON / LOG / RUN / VIEW 与 Kill 联机页
│  └─ widgets/             # 公共控件：复选框、胶囊开关、步进器、弹窗、编辑器等
├─ tests/                  # 核心规则单元测试
├─ docs/                   # 文档与界面截图
└─ .github/workflows/      # GitHub Actions 测试工作流
```

## 测试

核心规则测试不依赖图形界面，可直接运行：

```bash
python -m unittest discover tests
```

GitHub Actions 会在每次 push / pull request 时自动运行测试与语法检查。

## 模组格式

内置模组位于 `mods/builtin_standard.wpkm`，本质为 UTF-8 JSON，包含 `magic = "WPKM"`、`version`、`meta`、`characters`、`boards` 以及可选的模组级 `rules`。详见 [docs/MODDING.md](docs/MODDING.md)。

## 数据与隐私

以下文件仅保存在本地、不纳入版本管理：`accounts.json`、`config.json`、`characters.json`、`boards.json`、`logs.json`、`logs/`、`*.log`。联机房间 PIN 仅用于本机局域网房间校验；请勿在公开场合分享包含个人路径或账号信息的本地数据文件。

## License

[MIT](LICENSE) © 2027 True white
