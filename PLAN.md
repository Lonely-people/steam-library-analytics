# Steam 个人游戏库与游玩成本分析系统 — 开发计划（PLAN.md）

> 项目版本：v1.0（课程实验三基础版）+ v1.1 购买记录批量导入 + v1.2 Steam OpenID 登录与商店元数据补全 + v1.3 Steam 成就进度替代 + **v1.4 获取方式便捷填充与自动推导**；S0–S12 均已通过用户验收，详见 §9。
>
> 开发方式：单人完成；本地 Ubuntu 22.04 LTS 运行 Flask，远程连接华为云 openGauss。技术栈：Python 3.11 + uv + Flask + psycopg2 + HTML + Bootstrap + JavaScript + ECharts。
>
> 数据来源：Steam Web API 为主；v1.2 增加 Steam OpenID 2.0 登录与公共商店 `appdetails` 元数据；v1.3 以 Steam 成就进度（`GetPlayerAchievements`）替代手填通关状态与进度；真实购买信息仍由用户选择性补充（v1.1 支持导入用户自行导出的 Steam 消费历史）。
>
> 本文件与同目录 `CLAUDE.md` 配套使用，开发 Agent 必须同时遵守；Git 规则以 `.agents/skills/git-commit-rules/SKILL.md` 原文为准。

## 0. 最高优先级：分步实现、逐步审查

**每完成一个可独立验收的步骤，Agent 必须停止开发并提交审查。未经用户明确回复“通过，继续下一步”或表达同等明确授权，不得继续下一步骤、提前实现其他模块或顺便重构无关代码。**

每次审查至少提供：

1. 本步目标和实际完成的文件/功能（附文件路径）。
2. 实际运行或测试命令、结果；失败必须如实披露。
3. 可供用户观察的效果：页面截图、实际页面访问地址、终端输出、SQL 查询结果之一或多个。若无截图工具，不得假称已截图，提供准确复现方式。
4. 用户应当检查什么（含预期输出和边界条件）。
5. 未完成事项、风险和下一步候选任务。
6. 末尾明确提问：**“请审查本步效果。回复‘通过，继续下一步’或列出需要修改的问题。”**

如审查未通过，只修复当前步骤并重新提交审查。不要在一次任务中连做多个已排定的阶段。

### 0.1 Git 版本管理与用户审查门禁

**Git 是项目必需工具，不再只是推荐工具。严格遵守用户提供的 `git-commit-rules` 技能。** 原版技能放入项目 `.agents/skills/git-commit-rules/SKILL.md`；该文件应保持与用户上传版本一致。无论 Agent 平台是否自动发现技能，**在每一次执行 `git add` 或 `git commit` 之前，都必须重新打开并完整阅读该文件**。

统一工作顺序：

```text
开始当前获准的单一阶段
  → 仅修改本阶段范围内的文件
  → 执行相关测试、git diff --check、git status
  → 向用户展示效果、测试与未提交 diff，暂停
  → 用户明确批准
  → 将本阶段验收框更新为 [x]（并入本阶段提交）
  → 再次阅读 git-commit-rules/SKILL.md
  → git status
  → git add <本阶段具体路径>（逐项列出）
  → git diff --cached --stat（必须核对）
  → 检查 staged diff 与敏感文件
  → 创建一个完整、可用的原子 commit
  → git status 核查
  → 按授权开始下一阶段
```

- 初次启动 S0 时，在**真正的项目根目录**检查 `git rev-parse --is-inside-work-tree`；如未处于 Git 仓库，可执行 `git init -b main`。若已经是仓库，沿用原仓库，**不得重新初始化或覆盖历史**。
- Git 作者姓名、邮箱由用户自行设置；Agent 不得猜测、伪造或自动修改全局 `user.name` / `user.email`。
- **审查前禁止 `git add`、`git commit` 和自动 push**，保留工作区差异方便用户确认。用户明确批准后方可暂存/提交。
- 始终先 `git status`；只允许 `git add <明确路径>`，**禁止** `git add .`、`git add -A`、`git add --all`、`git add *`；暂存后必须执行 `git diff --cached --stat`。
- 一项不可分割的任务对应一个原子、完整、可运行的提交；多项独立任务分别提交；严禁提交已知损坏的代码和制造 fix-up commits。
- 提交标题为英文祈使句、**≤72 字符、无结尾句号**，概括行为变化而非文件名称；正文原则上解释为什么更改，标题已完全自明的简单变更可省略正文。
- 不在提交正文中重复构建步骤、明显实现细节、测试通过等信息；只描述相对父提交的最终状态及非显然约束。
- 若本地新改动只是“补全/修复上一提交”，根据技能要求应合并进上一原子提交，**不能另起修补提交**。若相关历史已经推送，任何 reset/--amend/强制推送之前必须先征求用户明确批准。
- 探索性实验使用 `temp/`、`wip/` 或 `scratch/` 分支；禁止直接合并这些实验分支，应整理成干净的原子提交。
- `git push`、添加远端、创建远程仓库、发布均非基础阶段的自动动作，只有用户明确要求才执行；默认使用本地 Git。
- 若用户未批准本阶段，继续修改未提交的当前阶段代码，**不得提前提交再以 fix-up 补救**。

**审查和 Git 提交是两个不同的门禁**：自动化测试通过不代表用户批准；用户批准前不得将改动提交。只有获得明确批准后才能创建相应原子提交。

## 1. 项目目标与范围

### 1.1 项目目标

实现一个能自动导入 Steam 游戏库、管理个人游戏和实际消费、分析“买了没玩”等趣味指标的 B/S 数据库应用。满足《数据库应用实践》实验三中的需求分析、E-R 图、关系表设计、插入/删除/修改/查询/统计查询、前后端数据库连接和界面截图要求。

### 1.2 必须实现（MVP）

- Steam 游戏库同步：AppID、游戏名称、图标（若接口返回）、累计游玩分钟数；支持重复同步、失败记录和隐私/网络异常提示。
- 本地游戏 CRUD：新增手动游戏、查询/搜索/筛选、修改用户可编辑字段、删除手动游戏或隐藏已同步游戏。
- 购买记录 CRUD：游戏对应多笔购买记录；购买日期、实际支付金额、退款状态、基础游戏/DLC。
- 免费游戏：区分永久免费、免费领取、礼物、付费、获取方式未知；处理 0 元与“价格未知”的差异。
- 中英文界面：简体中文与 English，所有导航/按钮/表头/筛选/状态/空状态/错误文案/图表标题和图例可切换，记住语言选择。
- 统计分析：未启动率、每小时成本排行榜、付费吃灰榜、年度消费趋势、题材时长占比（v1.3 起移除依赖手填通关状态的“未通关率”与“状态待确认”指标）。
- 数据库：华为云 openGauss；6 张关系表；主外键、唯一性、非空、默认值、CHECK、索引、参数化 SQL 和事务。
- 测试与课程报告材料：运行说明、E-R 图、表说明、关键 SQL、真实功能截图、结果分析和个人开发总结。

> **实现状态（当前代码）**：v1.0–v1.2 各项均已实现并通过验收；v1.2 通过 Steam OpenID 登录及商店 `appdetails` 自动补全开发商与题材。商店未提供题材的游戏保留“未分类”，手动分类不在本版本范围。
>
> v1.1 另已实现购买记录批量导入（§9 S9）；v1.2（S10）增加 Steam 官方登录；v1.3（S11）将原有的手填 `completion_status` 与 `progress_percent` 替换为 Steam 成就进度（`GetPlayerAchievements` 分批同步），并同步精简游戏库列表与总览页指标（见 §1.3 例外说明与 §9.3）；**v1.4（S12）新增获取方式（`acquisition_type`）消费自动推导、游戏库行内/批量编辑与商店免费候选一键填充**（见 §9.4）。

### 1.3 明确不在 v1.0 范围

- ~~Steam 登录/密码托管~~（v1.2 修订，见下方例外）、多人账户系统、社交/好友、云部署 Flask。
- 自动读取真实历史购买金额（Steam 游戏库 API 不提供）、绕过隐私限制。
- ~~Steam 成就同步~~（v1.3 修订，见下方例外）、后台定时任务、游玩快照时间序列、复杂推荐算法。
- React/Vue、Node.js/npm 构建系统、Redis、Celery、SQLAlchemy/Alembic。
- 未经批准的网页爬虫、自动抓取 Steam 账号隐私页面。

> 例外（v1.1 扩展，见 §9 S9）：允许用户**自行导出/保存** Steam 消费历史页面或粘贴文本后由后端解析，不涉及登录凭据托管、不发起需要登录的抓取请求；该扩展不改动 6 张表结构，也不新增第三方依赖。
>
> 例外（v1.2 扩展，见 §9 S10）：允许通过 **Steam OpenID 2.0** 完成官方登录与身份确认。应用**不接触 Steam 密码、不托管 Cookie、不代理任何需登录的页面请求**；回调仅验签 OpenID 断言并获得 SteamID64，再调用公开 Web API。该扩展**不改动 6 张表结构**、不引入 users 表或 user_id 隔离（单用户模式），不新增 Python 第三方依赖（仅用标准库 + 已安装的 `requests`），也不引入后台线程/Celery。
>
> 例外（v1.3 扩展，见 §9.3 S11）：允许通过公开 Web API `ISteamUserStats/GetPlayerAchievements/v1/` 分批同步单款游戏的成就解锁数与总数，替代原 `library_entries` 的手填 `completion_status` 与 `progress_percent`。**保持 6 张核心表数量不变、单用户本地库模式不变、不新增 Python 依赖、不引入后台线程/定时任务**；默认跳过 `play_minutes = 0`（从未启动）的游戏，非 Steam 手动游戏展示 `—`，无成就游戏记为 `0 / 0`（无成就）并在后续批次跳过。
>
> 补充（v1.4 扩展，见 §9.4 S12）：在不改变 6 张表结构、不新增 Python 依赖且不混淆商店免费标记与个人获取方式的前提下，支持由购买记录/导入消费自动将 `unknown` 升级为 `paid`/`gift`，并在游戏库提供行内快速切换、多选批量设置及商店免费候选一键确认填充。
>
> 说明：华为云 ECS 上以 Docker 容器运行 openGauss 属于**云端服务部署方式**，不属于本项目 Python 侧的 Docker 依赖；本地开发环境不引入 Docker。

**课程演示优先保证“可用 CRUD + 真实数据库统计 + 同步链路”，避免超出单人 16 学时的工作量。**

## 2. 部署与架构

```mermaid
flowchart TB
    UI["Local Browser\nHTML / Bootstrap / ECharts"]
    API["Local Flask App\nREST API + Jinja2"]
    STEAM["Steam Public Web API"]
    TUNNEL["SSH Tunnel / Approved Secure Connection"]
    GAUSS["Huawei Cloud openGauss"]
    UI <-->|"localhost HTTP / JSON"| API
    API -->|"HTTPS"| STEAM
    API <-->|"psycopg2"| TUNNEL
    TUNNEL <-->|"Secure Network"| GAUSS
```

- **开发机固定为 Ubuntu 22.04 LTS**，命令使用 Bash；项目 Python 3.11 由 uv 独立管理，不替换系统默认 Python。
- 统一从本地 `127.0.0.1:5000` 访问 Flask，前后端同源，原则上不需要 CORS 依赖。
- Steam API Key 仅放在后端 `.env`，不得出现在浏览器资源、日志、报错、提交文件中。
- 若数据库在华为云 ECS，优先 SSH 端口转发：本地 `127.0.0.1:15432` → ECS 内网数据库监听地址/端口（本项目实际为 ECS 的 `127.0.0.1:15432`，见 §3.4.2）。
- 若数据库是托管实例，依实例连接方式配置安全访问；**不得在未确认实例类型之前修改服务器网络规则**。
- 不对公网监听 Flask，不开放 openGauss 数据库端口到 `0.0.0.0/0`。
- 完成实际数据库连接验证前，不假定 Python 驱动与 openGauss 完全兼容。

## 3. 完整依赖清单与安装方式

### 3.1 本地必须具备的软件

| 名称 | 用途 | 安装方式/备注 |
|---|---|---|
| `uv` | Python、虚拟环境和依赖管理 | Ubuntu 22.04 使用官方 Linux 安装器 |
| Python 3.11 | 项目运行环境 | `uv python install 3.11`；不修改 Ubuntu 系统 Python |
| 浏览器（Edge/Chrome/Firefox） | 打开前端页面 | 通常已安装 |
| `openssh-client` | ECS SSH 隧道 | Ubuntu 可通过 `sudo apt install openssh-client` 安装 |
| VS Code 或其他编辑器 | 编写和审查代码 | 推荐，非运行时依赖 |
| gsql / Data Studio 等数据库客户端 | 管理数据库、截图 SQL 结果 | 建议安装其一；Python 连接成功后并非程序运行必需 |
| Git | 本地仓库、阶段差异审查、原子提交、回滚 | **必须安装**；Ubuntu 使用 `sudo apt install git` |
| openGauss | 关系数据库服务 | **已在华为云运行，本地不重复安装** |

### 3.1.1 Ubuntu 22.04 LTS 首次环境准备

> 以下命令仅用于**你自己的 Ubuntu 开发机**，不要在华为云服务器上盲目执行。需要 `sudo` 的命令可能提示输入本机账户密码。若工具已安装，先检查版本，不需要重复安装。

```bash
# 1. 验证操作系统与基础工具
lsb_release -ds
uname -m
ssh -V
git --version

# 2. 仅在缺少工具时安装基础依赖
sudo apt update
sudo apt install -y curl ca-certificates openssh-client git

# 3. 安装 uv（官方 Linux/macOS 安装方式）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 4. 如果新开终端后仍找不到 uv，可临时补充 PATH
export PATH="$HOME/.local/bin:$PATH"

# 5. 验证 uv，再用 uv 安装项目使用的 Python 3.11
uv --version
uv python install 3.11
uv python list
```

安装器来自 uv 官方文档。Ubuntu 22.04 系统自带的 Python 版本与项目要求的 3.11 可能不同，**无需修改 `/usr/bin/python3`，也不要执行 `sudo pip install ...`**。之后按 3.4 节初始化项目。

若 `curl` 下载失败，先检查 DNS、HTTPS 访问和网络代理，不擅自换用不明第三方安装源。

### 3.2 Python 直接依赖（由 uv 管理）

| 包 | 分类 | 作用 | 是否必须 |
|---|---|---|---|
| `flask` | 运行依赖 | Web 路由、模板渲染、API | 是 |
| `requests` | 运行依赖 | Steam HTTPS 请求 | 是 |
| `python-dotenv` | 运行依赖 | 从 `.env` 加载私密配置 | 是 |
| `psycopg2-binary` | 运行依赖（候选驱动） | Python ↔ openGauss 连接 | 先安装、必须实测兼容；不兼容时停止并申请替代方案 |
| `pytest` | 开发依赖 | 单元测试、接口/服务测试 | 是 |
| `ruff` | 开发依赖 | Python 静态检查和格式化 | 是 |

说明：

- `jinja2`、`werkzeug` 等通常随 Flask 作为传递依赖自动安装，**无需重复手动添加**。
- Python 标准库 `os`、`json`、`datetime`、`decimal`、`logging`、`pathlib` 等无需安装。
- 当前范围不需额外安装 `Flask-CORS`、`Flask-SQLAlchemy`、`SQLAlchemy`、`pandas`、`matplotlib`、`beautifulsoup4` 等。
- openGauss 官方文档的部分预编译 psycopg2 包对应旧 Python 版本；先测试 `psycopg2-binary` 能否真实执行 `SELECT 1`。如果失败，记录具体错误并经用户批准后选择兼容驱动/编译策略，**不可自行降级 Python 或更换数据库**。
- 如果需要从源码编译数据库驱动，可能额外需要 C 编译器、`pg_config`/对应 libpq 开发文件等系统依赖，具体依操作系统再决定，不预装。

### 3.3 前端第三方资源（无需 npm）

| 资源 | 用途 | 获取建议 |
|---|---|---|
| Bootstrap 5（编译好的 CSS/JS） | 布局、表单、表格、按钮、模态框 | 下载官方发行版放进 `static/vendor/bootstrap/` |
| Apache ECharts（JS 文件） | 饼图、柱形图、折线图 | 下载官方构建放进 `static/vendor/echarts/` |
| 系统字体 / 浏览器内置图标方案 | 基础显示 | 无需额外下载字体 |

- 优先本地静态资源，确保页面不依赖 CDN；保留资源版本及必要许可声明。
- 不通过 `uv` 安装 Bootstrap/ECharts，也不需要 Node.js/npm。

### 3.4 推荐初始化命令

先完成 3.1.1 节中的 Ubuntu 环境准备，然后：

```bash
uv --version
uv python install 3.11
uv init --no-package steam-library
cd steam-library
uv python pin 3.11

uv add flask requests python-dotenv psycopg2-binary
uv add --dev pytest ruff

uv sync
uv run python -c "import flask, requests, dotenv, psycopg2; print('dependencies ok')"
uv run pytest
uv run ruff check .
```

> 首次没有测试文件时，`pytest` 可能返回“没有收集到测试”；不能将其表述为“所有测试通过”。初始化阶段应先加入一个简单的 smoke test。

以后统一采用 `uv run python app.py` 启动程序，使用 `uv add`/`uv remove` 管理依赖、提交 `pyproject.toml` 与 `uv.lock`，不要在项目内直接手动 `pip install`。

### 3.4.1 Git 初始化和技能接入（属于 S0）

下列操作只在**用户真实的项目目录**执行一次；如果目录已有 Git 仓库则跳过 `git init`：

```bash
git rev-parse --is-inside-work-tree
# 仅当上面的命令表明当前不是 Git 仓库：
git init -b main

git status
git check-ignore .env
```

将用户上传的原版技能放在：

```text
.agents/skills/git-commit-rules/SKILL.md
```

`CLAUDE.md` 与本节规则要求所有后续开发 Agent 在**每次 `git add` / `git commit` 前**重新阅读该文件。S0 开发完成后，先给用户检查实际运行结果和工作区 diff，**获得明确批准才允许首个提交**。不在初始化时自动执行 `git add`、`git commit` 或 `git push`。

### 3.4.2 Ubuntu 上的 SSH 隧道示例（本项目实际用法）

当前部署：华为云 ECS 上用 Docker 运行 openGauss，容器端口仅绑定 ECS 的 `127.0.0.1:15432`；本地通过 SSH 隧道转发到同名本地端口。

```bash
# 在本地 Ubuntu 终端执行，保持窗口打开
ssh -N -L 15432:127.0.0.1:15432 my-ecs
```

（`my-ecs` 为 `~/.ssh/config` 中的主机别名；等价写法是 `ssh -N -L 15432:127.0.0.1:15432 <ssh_user>@<ecs_public_ip>`。）

- 这条命令要在**本地 Ubuntu 终端**执行，运行时保持终端连接。
- 左侧 `15432` 是本地端口（对应 `.env` 的 `DB_PORT`）；右侧 `127.0.0.1:15432` 是**从 ECS 角度看到的**数据库监听地址与端口，不能照抄到其他部署。
- SSH 连接建议使用密钥并在云端安全组中限制来源 IP；不要开放数据库端口给所有公网地址。
- 如数据库是托管实例、使用跳板机或采用 SSL 直连，**应先确认架构并改用相应的安全连接方式**。
- 隧道建立后，用 `uv run python tests/db_check.py` 做真实 `SELECT 1` 验证；不能把 SSH 建立成功等同于数据库登录成功。

### 3.5 外部账号/服务与配置（不是 Python 依赖）

- 有效的 SteamID64；v1.2（S10）后可由 Steam OpenID 登录自动获取，手填项仅作未登录兜底。
- 可用于公共 Web API 的 Steam Web API Key（由用户自行获得，勿让用户提供明文给 Agent）。
- 可访问的 Steam 游戏详情隐私设置；需正确处理不公开导致的缺失。**Steam OpenID 登录要求个人资料“游戏详情”公开，否则同步只返回空/受限结果。**
- 本地 Flask 的 `FLASK_SECRET_KEY`（v1.2 起必需，用于签名会话）；由用户自行生成并写入 `.env`。
- 华为云数据库类型、实例/主机地址、实际端口、数据库名称、**最小权限业务账户**。
- 若走 ECS 隧道，需要 SSH 访问条件；不要把 SSH 私钥、数据库口令或密钥提交进仓库。

`.env.example`（只放占位符）：

```dotenv
FLASK_HOST=127.0.0.1
FLASK_PORT=5000
FLASK_DEBUG=false

DB_HOST=127.0.0.1
DB_PORT=15432
DB_NAME=steam_library
DB_USER=steam_app
DB_PASSWORD=REPLACE_ME
DB_SSLMODE=prefer

STEAM_API_KEY=REPLACE_ME
STEAM_ID64=REPLACE_ME
STEAM_HTTP_TIMEOUT=20

# v1.2（S10）：Flask 会话签名密钥；未配置时本地生成进程级临时密钥
FLASK_SECRET_KEY=REPLACE_ME
# 可选：覆盖 Steam OpenID 回调基址（默认按请求域名构造，回环开发无需填写）
APP_BASE_URL=
```

- `STEAM_ID64` 在 v1.2 后**不再是登录前置条件**：登录后由 OpenID 回调提供 SteamID64；保留该项作为未登录手动同步与单元测试的兜底。
- `FLASK_SECRET_KEY` 必须由用户自行填写为随机值并保存在 `.env`；若为空或 `REPLACE_ME`，应用在开发模式下回退为进程级随机密钥（重启后登录态失效），不得把该回退用于任何公开部署。
- Steam OpenID 的 `return_to` 由 `APP_BASE_URL`（若设置）或请求的 scheme/host 构造；Steam 要求 `return_to` 与 `realm` 一致，本应用固定使用 `https://steamcommunity.com/openid/login` 作为 `openid.op_endpoint`。

`.gitignore` 至少包含：`.env`、`.env.*`（但保留 `.env.example`）、`.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`*.pyc`、`*.log`、私密数据与密钥目录；不要忽略 `uv.lock`、`PLAN.md`、`CLAUDE.md` 和 `.agents/skills/git-commit-rules/SKILL.md`。技能文件进入版本控制，确保新 Agent 可以读到相同规则。

## 4. 数据库设计（6 张核心表）

以下是已实施的结构（`database/schema.sql`，openGauss 7.0.0-RC3 实测通过），所有对象位于专用 schema `steam`。**不要直接在有重要数据的库里运行 DROP/重建脚本**；`schema.sql` 本身幂等、不删数据。

### 4.1 E-R 概念图

```mermaid
erDiagram
    GAMES ||--o| LIBRARY_ENTRIES : "in library"
    GAMES ||--o{ GAME_GENRES : "categorized"
    GENRES ||--o{ GAME_GENRES : "tags"
    LIBRARY_ENTRIES ||--o{ PURCHASES : "purchases"

    GAMES {
        bigint game_id PK
        bigint steam_appid UK
        varchar game_name
        boolean is_free_to_play
        varchar developer
        text image_url
    }
    GENRES {
        bigint genre_id PK
        varchar steam_genre_id UK
        varchar name_zh
        varchar name_en
    }
    GAME_GENRES {
        bigint game_id PK,FK
        bigint genre_id PK,FK
    }
    LIBRARY_ENTRIES {
        bigint library_id PK
        bigint game_id FK,UK
        bigint play_minutes
        varchar acquisition_type
        integer achievements_unlocked
        integer achievements_total
        timestamp achievements_synced_at
        boolean purchase_records_complete
        boolean is_hidden
    }
    PURCHASES {
        bigint purchase_id PK
        bigint library_id FK
        date purchase_date
        numeric paid_amount
        varchar purchase_type
        varchar status
    }
    SYNC_LOGS {
        bigint sync_id PK
        timestamp sync_started_at
        varchar status
        integer fetched_count
    }
```

### 4.2 各表的必需字段与约束

1. `games`：`game_id` PK、`steam_appid BIGINT UNIQUE NULL`、`game_name NOT NULL`、`developer`、`image_url`、`is_free_to_play BOOLEAN NULL`（NULL 表示商店分类未知）、`source`（steam/manual）；`steam_appid` 是同步去重键。
2. `genres`：`genre_id` PK、`steam_genre_id VARCHAR UNIQUE NULL`、`name_zh`、`name_en`；题材双语显示，不复制两套数据。（表结构已建；S10 之前无写入数据的接口或界面，故统计中游戏均为“未分类”；S10 通过商店 `appdetails` 补全题材后，统计将出现真实分类。）
3. `game_genres`：`game_id`+`genre_id` 联合 PK，均 FK；允许一款游戏有多个题材。
4. `library_entries`：`library_id` PK、`game_id UNIQUE FK`、`play_minutes BIGINT DEFAULT 0 CHECK >= 0`、`acquisition_type`、`achievements_unlocked INTEGER NULL`、`achievements_total INTEGER NULL`、`achievements_synced_at TIMESTAMP NULL`（v1.3 起替代原 `completion_status` 与 `progress_percent`；联合 `CHECK` 要求解锁数与总数同为 `NULL` 或均 `>= 0` 且 `achievements_unlocked <= achievements_total`）、`purchase_records_complete BOOLEAN DEFAULT FALSE`、`is_hidden BOOLEAN DEFAULT FALSE`、`last_synced_at`。Steam `GetOwnedGames` 不返回成就进度，由用户触发 `GetPlayerAchievements` 分批同步（跳过 `play_minutes = 0`；无成就游戏记为 `0 / 0`；手动游戏保留 `NULL` 并显示 `—`）。
5. `purchases`：`purchase_id` PK、`library_id FK`、`purchase_date`（`DATE`，另有 `CHECK (purchase_date = date_trunc('day', purchase_date))` 强制日粒度）、`paid_amount NUMERIC(10,2) CHECK >= 0`、`purchase_type(base/dlc/bundle)`、`status(paid/refunded)`、`notes`；一个游戏可对应多条记录。仅处理人民币、完整退款；部分退款暂不支持。v1.1 批量导入亦沿用该约束（外币需先折算为 CNY）；v1.1 新增 `bundle`，表示“本体+DLC”等捆绑包购买：一笔订单含一个本体与任意个 DLC 时合并为一条捆绑包记录（金额取订单总额）；含多款完整游戏的订单按游戏拆成多条，金额按订单总额平均预填（尾差计入最后一条，合计仍等于总额），用户可在预览中修改。
6. `sync_logs`：`sync_id` PK、`sync_started_at`、`sync_finished_at`、`status(running/success/failed)`、`fetched_count`、`message`；独立日志表，不强造游戏外键。

枚举值作为稳定英文代码存储，而不是中文界面词：
- `acquisition_type`: `unknown`, `paid`, `free_to_play`, `free_claimed`, `gift`。
- `purchases.status`: `paid`, `refunded`。
- `purchase_type`: `base`, `dlc`, `bundle`。

索引重点：购买日期、`game_genres.genre_id`、Steam AppID（唯一索引自动实现）；不要无根据增加大量索引。

### 4.3 免费/未知成本口径

**绝不把缺失的购买记录自动当成 0 元。**

- `games.is_free_to_play = TRUE` 只表示商店的永久免费标记，不保证该用户从未付费购买 DLC/内容；系统不会在后台静默将其写入 `library_entries.acquisition_type`，仅在游戏库提供显式候选提示，由用户一键确认后转为 `free_to_play`。
- `library_entries.acquisition_type` 描述用户如何获得本体；F2P、免费领取、礼物与未知分开。新增或批量导入购买记录时，仅在原值为 `unknown` 时按消费线索自动升级（`status = 'paid'` 且 `paid_amount > 0` 的 `base`/`bundle` 设为 `paid`；批量导入中 `status = 'paid'`、`paid_amount = 0` 且含礼物备注的设为 `gift`），绝不覆盖用户已手动设置的值。
- `purchase_records_complete = FALSE` 时，不将现有记录视为“全部支出”；成本结果标记“待补全/不参与精确成本排行”。
- 该标记由用户声明：批量导入、手动新增购买记录、以及显式批量/一键设置免费获取方式（`free_to_play`、`free_claimed`、`gift`）时默认勾选“记录完整”（执行前可取消），并可在游戏库编辑弹窗中随时手动改为完整或不完整。这是交互默认值，不改变“缺数据不推算”的口径。
- `purchase_records_complete = TRUE` 且有效净购买额 > 0、游玩时长 > 0：参与**付费每小时成本排名**。
- 完整消费记录为 0 且已确认获取方式免费：列入“零成本游戏”，单独展示。
- 消费完整、净支出 > 0、游玩时长为 0：进入“付费吃灰金额榜”，不可除以 0。
- 退款记录不计入当前净消费；不从未有的数据推测购买日期。

### 4.4 自动同步与本地字段冲突

- `GetOwnedGames` 获取 AppID、名称（若开启 appinfo）、游玩分钟数；对已存在 `steam_appid` 使用 Upsert。
- 同步更新只覆盖 `GetOwnedGames` 拥有的字段（名称、图标、游玩时长）；保留用户填写的获取方式、消费记录以及已同步的成就进度。
- 只有 API 成功且返回可验证数据时才提交；失败不覆盖或删除现有库。
- 对 Steam 数据允许“隐藏”，而非永久删除后下次自动复活；手动游戏可以安全删除或限制删除（如有购买记录先提示）。
- 采用事务处理批量同步；记录 `sync_logs` 成败，报错中不得包含 API Key 或口令。
- Steam 所有权接口可能因为隐私设置而返回空/不完整数据；**绝不对缺失记录做自动批量删除**。

## 5. Steam 数据采集的边界

- 官方公开接口首选 `https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/`；**不要把仅面向发行商的 `partner.steam-api.com` 当成普通账户 API 入口**。
- `include_appinfo=true`；`include_played_free_games=true`。
- `include_played_free_games=true` 只说明“玩过的免费游戏可返回”，**不能保证全部未启动的免费游戏被同步**。
- 若接口无权限、密钥无效、账号资料不可见或请求失败，应显示友好提示并保留本地数据。
- Steam API 无个人真实历史购买价格/日期；这两项必须由用户在购买管理中补录，绝不以商店现价冒充。
- 游戏题材需要额外数据源。**当前版本尚未接入题材来源，也没有题材编辑入口**，题材占比只会落到“未分类”；后续若补全，优先商店详情并允许手动分类。官方接口的稳定性不能与非官方商店详情接口混为一谈。
- **v1.2（S10）实现题材自动补全**：通过公开商店 `https://store.steampowered.com/api/appdetails` 为已入库 Steam 游戏补全 `games.developer`、`games.is_free_to_play` 与 `genres` / `game_genres`。
  - 该接口是公开商店页面接口（非 Partner API），**按单 AppID 请求、有 IP 频控（约 200 次 / 5 分钟）**；因此只在登录后的 `/library` 页面由前端分批（默认每批 10 款）触发，遇 HTTP 429 立即停止本批并提示稍后继续，**不引入后台线程、Celery 或定时任务**。
  - `success: false`（下架、锁区、无详情）记为“不可用/跳过”，绝不伪造开发商或题材，也不因此删除本地数据。
  - 题材名称优先复用内置的 Steam 官方题材 ID 中英映射；映射表外的新 ID 再补一次 `l=english` 请求，仍失败则降级保留单语并保证 `name_zh`/`name_en` 均非空。
  - **字段覆盖规则**：`games.is_free_to_play` 属商店字段，可随补全刷新；`games.developer` 仅在原值为空时填充，**不覆盖用户已在游戏库手工修改的开发商**（§4.4 保留用户维护字段）。
  - **重复补全**：以“尚无题材关联”作为待补全条件；商店确无题材（下架/无详情）的游戏会在后续手动运行中再次尝试，本批通过响应中的 `skipped_appids` 让前端在当前会话内跳过，不构成无界循环（每批限量 + 429 中止）。
- **v1.2 登录边界**：仅使用 Steam OpenID 2.0 官方断言做身份确认，应用不接触密码/Cookie；登录成功后由 `GetPlayerSummaries` 取公开昵称与头像，并通过 `GetOwnedGames` 同步游戏库。隐私设置为“游戏详情不公开”时须友好提示并保留本地数据，不得把空结果当作清空依据。
- **v1.3（S11）成就进度同步边界**：通过 `https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/` 按单 AppID 分批拉取玩家成就。
  - **跳过规则**：只选择 `source = 'steam'`、有 `steam_appid`、未隐藏且 `play_minutes > 0` 的游戏；**`play_minutes = 0` 的未启动游戏不发请求**；手动添加游戏（`source = 'manual'`）保留 `NULL` 并显示 `—`。
  - **无成就游戏**：Steam 返回 `Requested app has no stats`（常见 HTTP 400 + `success: false`）或空成就列表时，写入 `achievements_unlocked = 0`、`achievements_total = 0`、`achievements_synced_at = now()`，前端展示“无成就”，后续自动批次将其排除不再重复查询。
  - **限流与异常**：遇 HTTP 429 立即中止本批并保留已持久化条目；遇隐私受限（`Profile is not public` / HTTP 403）或 API Key 被拒（401）中止并提示用户；请求节流间隔沿用 `APP_DETAILS_PAUSE_SECONDS`，批间通过 `skip_appids` 避免单次连续运行重复扫描同一批游戏。
- 测试允许使用本地固定 JSON 样本，但页面/日志必须明确标为“模拟数据”，不得宣称真实 Steam 同步成功。

## 6. 前后端分层与接口

### 6.1 前端：四个页面

| 页面 | 功能 |
|---|---|
| Dashboard `/dashboard` | 总游戏数、总游玩时长、已知消费、未启动率、消费记录不完整数、最近一次同步状态（v1.3 起移除“未通关率”与“状态待确认”） |
| Library `/library` | 游戏列表、按名称搜索、按来源/获取方式筛选、分页、手动添加、编辑（名称、开发商、获取方式、消费记录完整性、隐藏）、隐藏/取消隐藏、删除手动游戏、手动同步 Steam、分批补全元数据与题材、分批同步成就进度（表格展示“成就进度”列） |
| Purchases `/purchases` | 按游戏筛选；新增/编辑/删除购买记录；成本面板（净支出、已退款、记录数、每小时成本、是否完整）；v1.1 批量导入（模板下载、Steam 历史解析、预览校对、单事务提交） |
| Analytics `/analytics` | 题材游玩时长占比、付费每小时成本排行（可切换升降序）、付费吃灰榜、零成本游戏、年度消费趋势 |

路由落点：`/dashboard`、`/analytics` 在 `routes/statistics.py`，`/library` 在 `routes/pages.py`，`/purchases` 在 `routes/purchases.py`。

双语：默认简体中文；中文/English 一键切换；`localStorage` 记住语言；`data-i18n` 或等效字典统一维护字符串；ECharts 标题、图例和 tooltip 也要翻译。数据状态、外键和 SQL 逻辑不随语言变化。

### 6.2 Flask API 约定

| 方法及路径 | 作用 |
|---|---|
| `GET /api/games` | 游戏列表、分页/搜索/筛选（v1.3 移除 `completion_status` 过滤，返回成就字段） |
| `POST /api/games` | 新增手动游戏 |
| `GET /api/games/<id>` | 获取详情 |
| `PUT /api/games/<id>` | 修改用户维护字段（v1.3 移除 `completion_status` 与 `progress_percent`） |
| `DELETE /api/games/<id>` | 手动游戏删除/Steam 游戏隐藏 |
| `POST /api/steam/sync` | 用户手动触发 Steam 同步；已登录时优先使用会话中的 SteamID64 |
| `POST /api/steam/enrich` | v1.2：调用商店 `appdetails` 分批补全开发商与题材，返回处理/补全/失败/剩余/限流标记 |
| `POST /api/steam/achievements` | v1.3：调用 `GetPlayerAchievements` 分批同步已启动 Steam 游戏的成就解锁数与总数 |
| `GET /auth/steam/login` | v1.2：生成 nonce 后跳转 Steam OpenID 登录页 |
| `GET /auth/steam/callback` | v1.2：验证 OpenID 断言，写入会话并自动同步游戏库，返回 `/library` |
| `POST /auth/logout` | v1.2：清除会话中的 Steam 登录态 |
| `GET /api/auth/me` | v1.2：返回当前登录状态与玩家公开资料（未登录返回 `authenticated: false`） |
| `GET /api/steam/sync-logs` | 查看同步结果 |
| `GET /api/purchases` | 查询购买记录 |
| `POST /api/purchases` | 新增购买记录 |
| `PUT /api/purchases/<id>` | 修改购买记录 |
| `DELETE /api/purchases/<id>` | 删除购买记录 |
| `GET /api/games/<id>/cost` | 单款游戏成本汇总 |
| `GET /api/purchases/import/template` | 下载 CSV/JSON 导入模板（v1.1） |
| `POST /api/purchases/import/preview` | 解析并预检、不写库（v1.1） |
| `POST /api/purchases/import/commit` | 单事务导入（v1.1） |
| `GET /api/stats/overview` | 总览 KPI |
| `GET /api/stats/genres` | 题材时长占比 |
| `GET /api/stats/costs` | 每小时成本排行榜、吃灰榜、零成本 |
| `GET /api/stats/yearly` | 年度消费 |

另有页面路由：`GET /`（重定向到 `/library`）、`GET /library`、`GET /purchases`、`GET /dashboard`、`GET /analytics`。

统一返回 JSON；成功/失败 HTTP 状态码合理；异常内容脱敏；所有 SQL 参数化；不直接将异常堆栈返回浏览器。

## 7. 统计定义（避免统计口径争议）

1. **游戏库范围**：当前非隐藏的本地游戏库；由 API 可能漏报的免费游戏，不纳入未发现数据。
2. **未启动率**：`play_minutes = 0` 的非隐藏游戏数 / 非隐藏游戏总数；分母为零时显示“暂无数据”。
3. **成就进度（v1.3）**：`achievements_unlocked / achievements_total`，取代原手填通关状态与完成进度；仅作库内展示，不再计算“未通关率”或“状态待确认”。
4. **题材时长占比**：多题材游戏的时长按它拥有的题材数量均分，避免总量重复；无题材归“未分类”。
5. **每小时成本**：`SUM(有效已支付购买额) × 60 / play_minutes`，仅消费记录完整、支出 > 0、时长 > 0 的游戏参与付费排名。按升序最划算、降序最贵。
6. **年度消费趋势**：按 `purchase_date` 所在年分组、使用有效已支付金额；范围与其余统计一致，仅统计当前非隐藏游戏；仅反映已记录的数据，界面说明“实际账目可能不完整”。
7. **付费吃灰金额**：消费记录完整、有效支出 > 0 且 `play_minutes = 0` 的游戏支出合计。
8. **免费游戏**：参与数量/游玩时长/未启动率分析；零成本游戏与未知消费游戏均不混入付费成本排行。
9. **人民币**：v1.0 及 v1.1 导入均只写入 CNY；外币记录须由用户在导入预览中手工折算为 CNY 后才能入库，系统不做汇率计算（§9 S9）。

- **v1.2（S10）题材自动补全**：`store.steampowered.com/api/appdetails` 只用于补全开发商、商店免费标记与题材，不据此推算购买价格/日期；多题材游戏的时长仍按题材数均分，无题材仍归“未分类”；补全失败不改动统计口径。

## 8. 实际项目结构

```text
steam-library/                     # 当前 lab3/ 目录
├── PLAN.md
├── CLAUDE.md
├── .agents/
│   └── skills/
│       └── git-commit-rules/
│           └── SKILL.md
├── docs/                  # 本地设计笔记，已加入 .gitignore，不纳入版本控制
├── README.md
├── .python-version
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
├── app.py
├── config.py
├── database/
│   ├── db.py
│   ├── schema.sql
│   └── SCHEMA.md
├── routes/
│   ├── pages.py
│   ├── auth.py                        # v1.2：Steam OpenID 登录/回调/退出/会话信息
│   ├── games.py
│   ├── purchases.py
│   └── statistics.py
├── services/
│   ├── steam_api.py
│   ├── steam_auth.py                  # v1.2：OpenID 2.0 登录 URL 构造与断言验签
│   ├── sync_service.py
│   ├── game_service.py
│   ├── purchase_service.py
│   ├── purchase_import_service.py   # v1.1：购买记录批量导入解析/预检/落库
│   └── stats_service.py
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── library.html
│   ├── purchases.html
│   └── analytics.html
├── static/
│   ├── vendor/bootstrap/
│   ├── vendor/echarts/
│   ├── css/style.css
│   └── js/
│       ├── i18n.js
│       ├── account.js                # v1.2：全站登出与登录提示
│       ├── dashboard.js
│       ├── library.js
│       ├── purchases.js
│       └── charts.js
└── tests/
    ├── test_smoke.py
    ├── test_db.py
    ├── test_steam_api.py
    ├── test_steam_auth.py             # v1.2：OpenID 登录 URL/验签/会话用例
    ├── test_steam_auth_routes.py      # v1.2：登录路由/会话/重定向用例
    ├── test_steam_enrich.py           # v1.2：appdetails 解析与分批补全用例
    ├── test_steam_achievements.py     # v1.3：GetPlayerAchievements 解析与分批同步用例
    ├── test_sync_service.py
    ├── test_game_service.py
    ├── test_purchase_service.py
    ├── test_purchase_import.py        # v1.1：导入解析/匹配/事务测试
    ├── test_purchase_import_api.py    # v1.1：导入 HTTP 接口测试
    ├── test_stats_service.py
    ├── test_i18n_parity.py
    ├── *_check.py                     # 连接真实数据库的校验脚本
    └── fixtures/
        ├── steam_owned_games.json
        ├── steam_private.json
        ├── steam_player_summaries.json  # v1.2：SIMULATED 玩家资料
        ├── steam_appdetails.json        # v1.2：SIMULATED 商店详情
        ├── steam_player_achievements.json  # v1.3：SIMULATED 玩家成就
        └── purchase_import/           # v1.1：SIMULATED 解析样本（CSV/JSON/HTML）
```

本清单已对照仓库实际文件校订，即为当前真实结构：Steam 同步路由由 `routes/pages.py` 与 `routes/games.py` 承担，当前没有独立的 `routes/steam.py` 或 `database/queries.sql`；`static/js/dashboard.js` 负责总览页，`charts.js` 为图表公共逻辑。

## 9. 分阶段实施和审查门禁

> 目标为单人课程项目，参考 16 学时；实际耗时受云端网络、数据库版本、Steam 授权影响。**每一行都是独立审查点**。初始状态均为未验收，只有用户通过后才能标记 `[x]`。

| 阶段 | 内容 | 建议时间 | 必交审查证据 |
|---|---|---:|---|
| S0 | Ubuntu 22.04 上用 uv 初始化、创建/复用本地 Git 仓库、接入原版技能、最小 Flask 页面 | 1h | uv/Flask 运行、首页、`.gitignore` 忽略私密文件、`git status` 与未提交差异；获批准后才首个 commit |
| S1 | 从 Ubuntu 到华为云 openGauss 的安全连接及 `SELECT 1` | 2h | SSH/安全连接方式、脱敏 `SELECT 1` 输出、服务端版本、失败排查记录 |
| S2 | 6 张表、外键/约束/索引与 E-R 图 | 2h | 完整 schema.sql、实际表结构和约束查询结果 |
| S3 | Steam API 请求及本地样本测试 | 1.5h | 脱敏响应字段、对免费游戏/接口失败的测试 |
| S4 | API → 数据库同步、去重、日志 | 2h | 第一次/第二次同步记录、SQL 行数一致性 |
| S5 | 游戏库页面及游戏 CRUD、隐藏规则 | 2h | 页面截图/访问路径、CRUD 前后记录变化 |
| S6 | 购买记录 CRUD、免费/未知消费标记 | 1.5h | 已知/未知/免费/退款数据操作与结果 |
| S7 | SQL 统计接口 + ECharts 仪表盘 | 2h | SQL 查询结果、页面图表与数值核对 |
| S8 | 中英文完整切换与测试、实验报告材料 | 2h | 双语对应界面、测试记录、报告截图清单 |
| S9 | **v1.1 扩展**：购买记录批量导入（模板/Steam 导出解析 → 预检去重 → 单事务落库）+ 双语导入 UI | 3h | 解析样本测试与实际导入前后记录比对；重复导入默认不选中；未匹配/外币行受保护；`pytest`/`ruff` 通过 |
| S10 | **v1.2 扩展**：Steam OpenID 2.0 登录 + 公开 Store `appdetails` 元数据/题材补全 + 访客引导与登录态 UI | 4h | 验签成功/失败/篡改用例、真实 Steam 登录回调与自动同步、分批补全进度与 429 中止、题材图表真实分类、双语完赛 |
| S11 | **v1.3 扩展**：以 `GetPlayerAchievements` 分批同步的成就进度替代手填通关状态与进度，精简总览与游戏库页 | 3h | 两阶段幂等迁移（实库验证）、分批成就同步/跳过未启动/无成就/429 中止、移除通关状态与旧统计字段、双语界面及全量测试通过 |
| S12 | **v1.4 扩展**：获取方式便捷填充（消费自动推导 `paid`/`gift`、游戏库行内直选与多选批量设置、商店免费候选一键填充） | 2.5h | 购买/导入事务自动推导不覆盖人工值、游戏库行内与批量操作（免费项默认勾选完整）、商店免费候选筛选与一键确认、`pytest`/`ruff` 与双语通过 |
| **合计** | | **16h（v1.0）** | |

- [x] S0 已由用户审查通过
- [x] S1 已由用户审查通过
- [x] S2 已由用户审查通过
- [x] S3 已由用户审查通过
- [x] S4 已由用户审查通过
- [x] S5 已由用户审查通过
- [x] S6 已由用户审查通过
- [x] S7 已由用户审查通过
- [x] S8 已由用户审查通过
- [x] S9（v1.1 扩展）已由用户审查通过，fast-forward 合并入 `main`（`4ca61ed`、`80ecc7c`、`19c1ae9`）
- [x] S10（v1.2 扩展）已通过用户整体验收，用户同意合并至本地 `main`。
- [x] S11（v1.3 扩展）已通过用户整体验收，用户同意合并至本地 `main`。
- [x] S12（v1.4 扩展）已通过用户整体验收，用户同意合并至本地 `main`。

> S9 属于 v1.0 课程交付之后的增量功能，在独立 `feature/purchase-import` 分支上完成三个原子任务后合并；不影响 S0–S8 的 v1.0 交付状态。实现与验收记录见下方 §9.1。
>
> **S10 也必须在独立 `feature/steam-openid-login` 分支上按原子任务实现**，完成整个阶段的功能级测试与用户审查后才合并；S10 的 `[ ]` 只有在三个阶段原子任务全部通过、且用户明确通过整个 S10 后才可改为 `[x]`。

### 9.1 S9 购买记录批量导入（v1.1）任务拆分

S9 在独立的 `feature/purchase-import` 分支上实现，并拆为三个分别审查、分别提交的原子任务：

| 原子任务 | 交付范围 | 验收要点 |
|---|---|---|
| S9-1 解析与预检服务 | `services/purchase_import_service.py`；`tests/fixtures/purchase_import/`（标注 SIMULATED）；`tests/test_purchase_import.py` | CSV/JSON/Steam HTML/粘贴文本解析；多语言日期与币种识别；钱包充值、社区市场过滤；退款映射；游戏匹配（精确/规范化/歧义/未命中）；批内与库内指纹去重；单事务落库与回滚 |
| S9-2 导入 API | `routes/purchases.py` 新增 `/api/purchases/import/template`、`/preview`、`/commit`；扩大 API 测试 | 模板下载、文件与粘贴文本预检、`400` 参数校验、事务回滚、实库写入与清理验证 |
| S9-3 导入 UI 与双语 | `templates/purchases.html`、`static/js/purchases.js`、`static/js/i18n.js`（必要时 `static/css/style.css`） | 导入向导 + 预览校对表；未匹配/外币行不可误勾选；疑似重复默认取消勾选；双方言与图表/文案一致；`tests/test_i18n_parity.py` 通过；`/api/games?limit=200` 截断问题在导入与购买页下拉中修复 |

**关键约束（来自设计稿，须在实现中遵守）**：不索取 Steam 密码、不代理登录态、不抓取需登录页面、不以商店现价推算历史成交价；不改动 `steam.purchases` 等 6 张表结构；仅用 Python 标准库解析；最终导入使用单事务且具备去重幂等；所有新增前端文案中英双语齐备。

完整设计细节见本地 `docs/purchase-import-plan.md`（`docs/` 已在 `.gitignore` 中，不纳入仓库）。

**完成状态**：S9-1、S9-2、S9-3 均已完成并分别提交，功能级验证通过（`uv run pytest` 144 passed、`uv run ruff check .` 通过、两个实库校验脚本通过、Headless Chrome 端到端 14 项通过），已 fast-forward 合并入 `main`。

### 9.2 S10 Steam OpenID 登录与元数据补全（v1.2）任务拆分

> 状态：**已通过用户整体验收**。S10-1 至 S10-3 在 `feature/steam-openid-login` 上分别提交，用户已同意合并到本地 `main`。S10 不改动 6 张表结构、不新增 `users` 表或 `user_id` 隔离，不新增 Python 依赖。

**范围目标**：在单用户本地库模式下接入 Steam OpenID 2.0 官方登录；登录后自动同步头像/昵称/游戏库/时长；再通过公开 Store `appdetails` 分批补全开发商、商店免费标记与题材，使 `/analytics` 的题材占比反映真实分类。未登录时保留完整访客浏览与编辑体验。

**非目标**：多人账户与数据隔离；托管 Steam 密码/Cookie；自动获取历史购买金额/日期（仍走 `/purchases` 导入）；后台常驻任务/定时同步；手动题材分类编辑器（本版本仅自动补全）。

| 原子任务 | 交付范围 | 验收要点 |
|---|---|---|
| S10-1 会话与 OpenID 认证 | `config.py`、`.env.example`（`FLASK_SECRET_KEY`、`APP_BASE_URL`）；`app.py`（secret_key、cookie 安全属性、注册 `routes.auth` 蓝图与上下文）；`services/steam_auth.py`（登录 URL 构造 + `check_authentication` 验签）；`services/steam_api.py`（`steam_id64` 显式参数 + `fetch_player_summary`）；`routes/auth.py`（`/auth/steam/login`、`/auth/steam/callback`、`POST /auth/logout`、`GET /api/auth/me`）；`tests/test_steam_auth.py`、`tests/fixtures/steam_player_summaries.json`（SIMULATED） | `openid.mode=id_res` 与 `return_to`/nonce 一致性校验；向 Steam POST `check_authentication` 并逐行严格匹配 `is_valid:true`；正则提取 17 位 SteamID64；篡改 nonce/return_to/无效 claimed_id 均拒绝；回调成功后 session 写入玩家公开资料并自动同步；**同步或数据库失败仍保留登录态并给出友好提示，不因自动同步失败导致登录回滚**；错误文案与页面不泄露 API Key/secret key；`SESSION_COOKIE_HTTPONLY=True`、`SAMESITE=Lax`、仅回环 HTTP 下不强制 `Secure` |
| S10-2 同步联动与 appdetails 补全 | `services/steam_api.py`（`AppDetails` 数据类、双语题材映射、`fetch_app_details`、`SteamRateLimitError`）；`services/sync_service.py`（`sync_steam_library(steam_id64=...)`、`enrich_steam_metadata(limit=10)`，单款事务、`ON DUPLICATE KEY UPDATE`、先查后插 `game_genres`）；`services/game_service.py`（返回题材列表）；`routes/games.py`（`/api/steam/sync` 优先会话 SteamID64、新增 `POST /api/steam/enrich`）；`tests/test_sync_service.py`、`tests/fixtures/steam_appdetails.json`（SIMULATED） | 选择“steam 来源 + 有 AppID + 尚无题材关联”的游戏；`developer`/`is_free_to_play` 写入；题材字典按 `steam_genre_id` 幂等去重；HTTP 429 抛专用异常并安全中止本批、保留已保存进度；`success:false` 记为跳过并在响应返回 `skipped_appids`；SQL 检查不含 `ON CONFLICT`；未登录手动同步仍回退 `Config.STEAM_ID64`，两者皆空返回 400 并引导登录 |
| S10-3 访客引导、登录态 UI 与双语 | `templates/base.html`（导航登录态：头像+昵称+退出 / 「通过 Steam 登录」）；`templates/library.html` + `static/js/library.js`（访客引导卡、登录同步结果横幅、分批补全按钮与进度、行内开发商与题材标签）；`templates/purchases.html`（消费历史导入引导补充）；`static/js/i18n.js`；`tests/test_i18n_parity.py`（密钥不泄露用例纳入 `FLASK_SECRET_KEY`）；`README.md`、`PLAN.md` 文档收尾 | 未登录访问 `/`、`/library`、`/dashboard`、`/purchases`、`/analytics` 不被拦截；导航与引导随登录态切换；退出后恢复访客视图；分批补全实时显示剩余数、429 时暂停并提示；题材标签随语言切换；`pytest`/`ruff` 通过；所有新增文案中英双语齐备；页面/接口不泄露密钥 |

**关键约束（须在实现中遵守）**：

- **单用户模式**：同库先后登录不同 Steam 账号会合并到同一 `library_entries`；界面须明确标注“单用户本地库模式”，不做静默账号隔离。
- **不接触凭据**：只走 Steam OpenID 2.0 官方断言，不索取密码、不代理登录态、不抓取需登录页面。
- **OpenID 验签**：`check_authentication` 的响应用 `\n` 逐行解析，必须存在且仅接受 `is_valid:true`；`claimed_id` 必须匹配 `https://steamcommunity.com/openid/id/<17位数字>`；`return_to` 与登录时保存值、`openid.claimed_id` 与实际域名须一致。
- **限流与幂等**：`appdetails` 按单 AppID 请求并节流；429 立即停止本批且不丢失已处理进度；重复补全不得产生重复题材行（`game_genres` 复合主键 + 先查后插）。
- **隐私与失败**：`GetOwnedGames` 返回空/403 时提示隐私限制并保留本地数据；空结果绝不触发删除。
- **费率与显示**：`appdetails` 仅补全元数据，不参与任何成本口径；题材名称按当前界面语言显示，数据库只存中英两列。
- **不新增依赖**：OpenID 仅用标准库（`urllib.parse`、`secrets`、`hmac`/`hashlib` 视需要）与已安装 `requests`。
- **验证计划**：单元与静态测试无需外网；真实链路需 SSH 隧道 + `STEAM_API_KEY` + 公开的游戏详情隐私设置；无真实 Steam 登录环境时只报告“模拟样本通过”，不得冒充真实登录成功。

### 9.3 S11 Steam 成就进度替代（v1.3）任务拆分

> 状态：**已通过用户整体验收**。S11-1 至 S11-3 在 `feature/achievement-progress` 上分别提交，用户已同意合并到本地 `main`。

**范围目标**：用 Steam 公开接口 `ISteamUserStats/GetPlayerAchievements/v1/` 的分批同步结果（`achievements_unlocked`、`achievements_total`、`achievements_synced_at`）替代原有的手填 `completion_status` 与 `progress_percent`；游戏库只展示「成就进度」列，总览页移除「未通关率」与「状态待确认」指标。

**非目标**：不支持手工填写/修改成就进度（手动游戏直接展示 `—`）；不请求 `play_minutes = 0`（从未启动）的游戏；不引入新表、新 Python 依赖或后台定时任务。

| 原子任务 | 交付范围 | 验收要点 |
|---|---|---|
| S11-1 计划修订与扩展期 Schema 迁移 | `PLAN.md`、`AGENTS.md`、`database/SCHEMA.md`、`database/schema.sql`（幂等 `ADD COLUMN IF NOT EXISTS` 与 `library_entries_achievements_ck` 约束）、`tests/schema_check.py` | 记录 v1.3 变更依据；保持过渡期旧列不中断现有服务；实库 `schema_check.py` 验证新旧约束均拒绝非法数据并接受 `(0,0)` 与部分解锁数据；现有 `pytest` 全部保持通过 |
| S11-2 后端成就接口、同步与旧字段清理 | `services/steam_api.py`（`PlayerAchievements` 与 `fetch_player_achievements`）、`services/sync_service.py`（`sync_steam_achievements(limit=10)`）、`services/game_service.py`、`services/stats_service.py`、`routes/games.py`（`POST /api/steam/achievements`）、`database/schema.sql`（清理旧列 `DROP COLUMN IF EXISTS`）、相关单元测试、真实库校验脚本与模拟样本（标注 SIMULATED） | 跳过 `play_minutes = 0`、手动、已隐藏和已知 `achievements_total = 0` 的游戏；`Requested app has no stats` 记为 `0 / 0`；HTTP 429 安全中止并保留已写入进度；`Profile is not public`/403/401 中止并报明确错误；`/api/games` 与 `/api/stats/overview` 契约切换并清除旧列；所有后端与实库测试通过 |
| S11-3 前端界面、双语与功能级验收 | `templates/library.html`、`static/js/library.js`、`static/js/dashboard.js`、`static/js/i18n.js`、`README.md`、`tests/test_i18n_parity.py`、`PLAN.md` 阶段记录 | `/library` 移除通关状态/进度列、筛选框及编辑项，改为“成就进度”列与分批同步按钮/进度条（手动/未启动显示 `—`，无成就显示“无成就”，其余显示 `x / y (p%)`）；`/dashboard` 移除未通关率与状态待确认；中英文对照完整；`pytest` 与 `ruff` 全量通过 |

**迁移安全说明**：为保证每个原子提交自身都可构建、可运行且通过全部测试，数据库采用“先扩后删（Expand-and-Contract）”两步法：`S11-1` 先添加成就列与约束，`S11-2` 在后端 SQL 全部不再引用 `completion_status` 与 `progress_percent` 后再执行 `DROP COLUMN IF EXISTS`。

### 9.4 S12 获取方式便捷填充与自动推导（v1.4）任务拆分

> 状态：**已通过用户整体验收**。S12-1 至 S12-4 在 `feature/acquisition-autofill`（基于 `feature/frontend-ui-polish`）上分别提交，用户已同意合并到本地 `main`。不修改 6 张表结构、不新增 Python 依赖。

**范围目标**：消除游戏库「获取方式（`acquisition_type`）」只能逐条弹框手填的痛点，结合消费流水推导、游戏库高效批量交互与商店免费标记建议，实现低摩擦、可追溯的数据补全。

**非目标**：不静默覆盖用户已手动声明的非 `unknown` 获取方式；不把 `games.is_free_to_play` 在后台静默等同于 `library_entries.acquisition_type`；不新增表或第三方依赖。

| 原子任务 | 交付范围 | 验收要点 |
|---|---|---|
| S12-1 计划文档更新 | `PLAN.md`、`AGENTS.md` | 将已确认的 v1.4 分步方案、消费推导规则（`paid` 与 `gift`）、默认勾选策略及分支说明写入项目文档 |
| S12-2 消费驱动自动推导 | `services/purchase_service.py`、`services/purchase_import_service.py`、`routes/purchases.py`、`static/js/purchases.js`、`static/js/i18n.js`、相关单元测试与导入/购买校验 | 单条新增及批量导入 `status='paid'`、`paid_amount > 0`、`purchase_type IN ('base', 'bundle')` 时，同事务将 `acquisition_type = 'unknown'` 升级为 `'paid'`；批量导入中 `status='paid'`、`paid_amount = 0` 且含 `gift` 线索的记录将 `unknown` 升级为 `'gift'`；绝不覆盖已有非 `unknown` 值，亦不因 `dlc`/`refunded` 误改；返回更新数量并在界面提示 |
| S12-3 游戏库行内快速切换与多选批量设置 | `services/game_service.py`、`routes/games.py`、`templates/library.html`、`static/js/library.js`、`static/css/style.css`、`static/js/i18n.js`、相关单测与 `test_i18n_parity.py` | 表格「获取方式」列支持行内下拉直接保存（局部刷新状态与配色，失败回滚）；支持行勾选/本页全选与顶部批量操作条（`POST /api/games/bulk`，单次上限 200）；批量设为 `free_to_play`/`free_claimed`/`gift` 时「同时标记购买记录已完整」复选框**默认勾选**（可取消），设为 `paid`/`unknown` 时默认不勾选 |
| S12-4 商店免费候选提示与一键填充 | `services/game_service.py`、`routes/games.py`、`templates/library.html`、`static/js/library.js`、`static/js/i18n.js`、相关单测与功能级验收 | 识别并支持筛选 `is_free_to_play = TRUE`、`acquisition_type = 'unknown'` 且无购买记录的候选游戏；`/library` 显示可关闭的轻量提示条，用户确认后调用 `POST /api/games/apply-store-free` 批量设为 `free_to_play`（可选「同时标记购买记录已完整」**默认勾选**，可取消）；行内/编辑弹窗补充「商店免费」辅助提示；`pytest`、`ruff` 与双语全量通过 |

### 阶段交付统一模板

```markdown
### 本阶段交付审查：Sx - 阶段名称
- 完成内容：
- 修改/新增文件：
- 实际运行命令：
- 测试结果（通过 / 失败 / 未运行及原因）：
- Git 审查证据（未提交）：`git status`、`git diff --stat`、`git diff --check`；如有未追踪文件，明确列出路径：
- 界面/SQL/日志效果：
- 请你重点审查：
- 已知问题与限制：
- 下一阶段（仅说明，不执行）：

请审查本阶段效果。回复“通过，继续下一步”或给出修改意见。
```

## 10. 测试矩阵与验收标准

| 测试 | 预期 |
|---|---|
| openGauss 连接 | Python 真实执行 `SELECT 1` 返回 1 |
| 数据约束 | 负数时长/价格、重复 AppID、无效外键被拒绝 |
| Steam 第一次同步 | 新游戏进入 `games` 和 `library_entries`，记录成功日志 |
| Steam 重复同步 | 行数不重复，时长得到更新 |
| Steam 网络失败/无权限 | 前端提示错误、日志记录失败、本地游戏数据保留 |
| 免费游戏 | F2P 可分类；0 元不等于未知金额 |
| 未启动时长 | 每小时成本无除零错误 |
| 退款 | 退款记录不计有效净支出 |
| 未填写购买价格 | 显示“消费未知”，不能冒充 0 元 |
| 多题材游戏 | 时长均分，题材占比合计合理（S10 之前无题材写入入口，实际数据均为“未分类”；S10 后由商店补全产生真实分类） |
| CRUD | 各完成一次新增、修改、查询、删除/隐藏 |
| 双语 | 四页以及图表、异常/空状态均可切换（含 v1.1 导入弹窗） |
| 购买导入（v1.1） | 模板下载；CSV/JSON/Steam HTML/粘贴文本解析；钱包充值、社区市场被跳过；外币行须手工折算；未绑定行不可提交；库内/批内重复默认不勾选；提交单事务且失败整批回滚 |
| Steam 登录（v1.2，S10） | OpenID 验签成功/篡改拒绝；回调写入会话并自动同步；未登录访客仍可浏览；退出恢复访客视图 |
| 元数据补全（v1.2，S10） | 开发商/免费标记/题材写入；题材行幂等不重复；429 中止且保留进度；下架游戏跳过；题材图表出现真实分类 |
| 成就进度替代（v1.3，S11） | 移除通关状态/手填进度及总览未通关率；仅对已启动 Steam 游戏分批拉取成就；`0 / 0` 标为无成就并跳过后续批次；手动游戏显示 `—`；429 中止且保留进度 |
| 获取方式便捷填充（v1.4，S12） | 购买/导入付费记录自动将 `unknown` 升级为 `paid`（`0` 元礼物升级为 `gift`），不覆盖人工值；游戏库支持行内直选与多选批量设置（免费项默认勾选完整）；商店免费候选经用户确认后一键设为 `free_to_play` |
| 启动/刷新 | `uv run python app.py` 可本地访问 |
| 安全 | 代码与日志无密钥；数据库无公网不受控暴露 |
| Git 纪律 | 审查前无暂存/提交；批准后只暂存具体路径，检查 staged stat，commit 原子、可用；无自动 push |

当前自动化测试基线：`uv run pytest` 全部通过（S12 合并基线共 313 项；其中页面/接口一致性用例需 SSH 隧道连通真实 openGauss 后运行），`uv run ruff check .` 通过；真实库校验脚本见 `tests/*_check.py`（含 v1.1 的 `purchase_import_check.py`、`purchases_import_check.py`）。

测试数据至少覆盖：付费游戏、永久免费、免费领取、礼物、消费未知、已退款、未启动（跳过成就）、有成就、无成就、多题材等。真实 Steam 连通前先用模拟 JSON 测试，模拟测试和真实同步分别说明。

## 11. 安全与数据完整性约束

- `.env` 不提交；日志/API 返回值不能泄露 Key、密码、SSH 私钥或完整密钥型请求 URL。
- Git 必须遵循 `.agents/skills/git-commit-rules/SKILL.md`；所有提交在用户审查通过之后，禁止自动 push、无授权历史重写或批量暂存。
- 使用数据库专用业务账户，尽量只授予应用所需表权限，不使用超级用户。
- SQL 一律使用参数绑定；对前端输入做类型、长度、范围检查；前端展示外部游戏文本时转义以避免 XSS。
- 服务器端请求 Steam 使用 HTTPS、超时、有限重试；不得在循环中无限请求。
- Steam OpenID 登录：会话 Cookie 至少 `HttpOnly` + `SameSite=Lax`；登录 nonce 存入会话并一次性校验；回调重定向目标须为同源相对路径，拒绝开放重定向；`FLASK_SECRET_KEY` 仅来自环境变量，不写入日志/页面。
- 商店 `appdetails` 仅用于元数据补全，须按单 AppID 节流并在 429 时停止，不参与成本统计，不以商店现价推算个人成交价。
- 不执行破坏性数据库操作，尤其不针对已有远端数据库执行 `DROP DATABASE`、`TRUNCATE` 或无 WHERE 的 DELETE。
- Flask 只绑定本机回环地址；SSH 隧道或批准的安全连接之外，不建议暴露 openGauss 公网端口。
- 向云端写入模拟数据前告知用户用途和数量，避免覆盖现有重要数据；优先使用专用数据库/schema。

## 12. 课程报告交付目录

依据实验三报告要求准备：

1. 系统选题、需求和**个人独立开发**说明；
2. E-R 图（概念数据模型）；
3. 每张表的字段、主外键、约束和用途；
4. 硬件/操作系统/openGauss/uv/Flask 环境、安装过程、关键数据库连接代码；
5. 主要功能界面实际截图及 CRUD/统计结果；
6. 实验结果、优缺点和改进方向；
7. 不少于 500 字的编程工作总结（仅记录本人实际完成和遇到的问题）。

最终材料建议保留：源代码、`pyproject.toml`、`uv.lock`、数据库 SQL、E-R 图、真实界面截图、README、`PLAN.md`、`CLAUDE.md`、原版 Git 技能和报告。Git 的 `.git/` 历史可留在本地用于开发审查；课程最终提交打包规则以教师要求为准，不随意包含真实密钥。提交前移除真实密钥/口令与未经授权的个人数据。

## 13. 外部参考（优先官方文档）

- uv 安装：https://docs.astral.sh/uv/getting-started/installation/
- uv 项目与依赖：https://docs.astral.sh/uv/guides/projects/
- openGauss Python：https://docs.opengauss.org/zh/docs/latest/getting_started/python.html
- Steam Web API 总览：https://partner.steamgames.com/doc/webapi_overview
- Steam GetOwnedGames：https://partner.steamgames.com/doc/webapi/IPlayerService
- Bootstrap 下载：https://getbootstrap.com/docs/5.3/getting-started/download/
- ECharts 下载：https://echarts.apache.org/handbook/en/basics/download/

## 14. 实际环境信息

- 开发机：**Ubuntu 22.04 LTS**（已确认）。
- 数据库：华为云 ECS 上以 Docker 容器运行的 **openGauss 7.0.0-RC3**，容器端口只绑定 ECS 的 `127.0.0.1:15432`；本地经 SSH 隧道 `ssh -N -L 15432:127.0.0.1:15432 my-ecs` 访问（见 §3.4.2）。
- 业务账户：`steam_app`（非超管），业务库 `steam_library`，全部对象位于 schema `steam`。
- 驱动：`psycopg2-binary` 已实测兼容该 openGauss 版本。
- **不要要求用户在聊天中发送明文密钥、数据库密码或私钥**；`.env` 由用户自行填写。

## 15. 当前进度

S0–S8（v1.0）与 S9（v1.1 购买记录批量导入）均已完成、经用户审查并按原子提交合并入本地 `main`。

**S10（v1.2 Steam OpenID 登录 + Store `appdetails` 元数据/题材补全）已通过用户整体验收（`[x]`）**：三个原子任务已在 `feature/steam-openid-login` 上提交，用户同意按 §0.2 合并到本地 `main`。

**S11（v1.3 Steam 成就进度替代）已通过用户整体验收（`[x]`）**：三个原子任务已在 `feature/achievement-progress` 上提交，用户同意按 §0.2 合并到本地 `main`。

**S12（v1.4 获取方式便捷填充与自动推导）已通过用户整体验收（`[x]`）**：四个原子任务已在 `feature/acquisition-autofill` 上提交，用户同意与 `feature/frontend-ui-polish` 一并按 §0.2 合并到本地 `main`。后续开发需先确认任务范围；推送仍需单独授权。
