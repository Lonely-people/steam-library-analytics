# Steam 个人游戏库与游玩成本分析系统

课程实验三（数据库应用实践）项目。本地 Ubuntu 上运行 Flask，数据存储在华为云 ECS 上的 openGauss。

当前版本：**v1.0 基础版 + v1.1 购买记录批量导入 + v1.2 Steam 登录与元数据补全 + v1.3 Steam 成就进度替代**（S0–S11）。
旧版 README 存档为 `docs/README.v1.0-20261130.md`（`docs/` 仅本地保留、不入库，克隆仓库后不会存在）。

## 1. 运行环境

| 组件 | 版本 / 说明 |
|---|---|
| 操作系统 | Ubuntu 22.04 LTS |
| Python | 3.11，由 `uv` 独立管理（不改系统 Python） |
| Web 框架 | Flask 3.x + Jinja2 |
| 数据库驱动 | `psycopg2-binary`（已实测与 openGauss 7.0.0-RC3 兼容） |
| 数据库 | openGauss 7.0.0-RC3（华为云 ECS，Docker 容器，仅绑定 ECS 本机端口） |
| 前端 | Bootstrap 5.3.3 + 原生 JS + ECharts 5.6.0（均为本地静态资源，无 CDN） |

Python 依赖仅 `flask`、`requests`、`python-dotenv`、`psycopg2-binary`；开发依赖 `pytest`、`ruff`。v1.1 的导入解析全部使用 Python 标准库，**未新增任何第三方依赖**。

## 2. 首次运行

### 可选：管理员交互式初始化（实验性）

在新项目目录且尚无 `.env` 时，先建立指向目标 ECS 上数据库的 SSH 隧道，再运行：

```bash
uv sync
uv run python scripts/bootstrap_database.py
```

输入 SSH 目标（用户名和主机或已配置的别名）、openGauss 容器名、容器内数据库端口、本地隧道端口和新的数据库及业务账号名。确认两个连接指向**同一个实例**后，输入 `yes`。脚本通过 SSH 以容器内系统用户 `omm` 执行 `gsql`，检查名称并创建账号和 A 兼容数据库；随后通过隧道以业务账号连接建表，创建仅当前用户可读写的 `.env`。SSH 需支持密钥或 SSH 代理无交互认证，ECS 登录用户需有执行 Docker 容器命令的权限，容器中需有 `omm`、bash 和可用的 `gsql`。工具不会启动 SSH 隧道或修改服务器配置。

业务密码以隐藏方式输入，SQL 经 SSH 标准输入发送，不放在命令行参数中；数据库服务端审计配置仍可能记录 SQL，请遵守实例的密码保护策略。不会覆盖已有 `.env`；业务密码不能含 `${` 或控制字符。Steam API Key 仍需自行配置。

建库不能与创建账号放在同一事务中；失败时程序报告已知完成的对象，网络中断时结果可能不确定，不自动删除。请管理员检查后手动处理，再重新运行。请勿为验证移走或覆盖已有 `.env`，应使用独立目录。该命令已在现有 ECS Docker openGauss 实例验证：通过 SSH 在容器中创建独立测试账号和数据库，并通过隧道以业务账号连接，确认 `steam` schema 包含 6 张表。

```bash
# 依赖与环境
uv sync

# 配置（不要把真实密码提交进 Git）
cp .env.example .env
# 编辑 .env：替换 DB_NAME、DB_USER、DB_PASSWORD 三个数据库占位值
# Steam 同步需要 STEAM_API_KEY；STEAM_ID64 可选（未登录手动同步时使用）
# 另需 FLASK_SECRET_KEY（可用：uv run python -c "import secrets; print(secrets.token_hex(32))"）
```

`.env.example` 中 `DB_NAME`、`DB_USER`、`DB_PASSWORD` 的值是占位符，程序会拒绝用它们连接。首次配置时，请联系 openGauss 实例管理员或课程环境提供者，为你**单独创建数据库和非管理员业务账号**，并授予该账号连接数据库及在其中创建 schema、表和索引的权限。将分配给你的数据库名、账号名和密码分别填入这三个变量；不要复用他人的数据库或账号，也不要用超级用户运行应用。建表脚本由该业务账号执行，并由它拥有 `steam` schema。

### 2.1 建立数据库连接

数据库在 ECS 上通过 SSH 隧道访问：

```bash
# 在本地 Ubuntu 终端执行；替换为管理员提供的 ECS SSH 用户和公网地址，保持窗口打开
ssh -N -L 15432:127.0.0.1:15432 <ssh_user>@<ecs_public_ip>
```

也可以使用自己配置在 `~/.ssh/config` 中的主机别名；`my-ecs` 只是别名示例，未配置时不能直接使用。SSH 用户、公网地址和认证方式应向 ECS 管理员取得。若连接的是托管数据库而非 ECS，向管理员确认实际连接地址、端口和 TLS 要求，不使用上面的 ECS 隧道命令。隧道建立后，`.env` 使用 `DB_HOST=127.0.0.1`、`DB_PORT=15432`。

准备连接信息时，需从管理员/课程环境提供者取得：独享数据库名、独享业务账号及密码、数据库连接权限，以及 ECS SSH 登录信息（若使用 ECS）。不要把密码放入聊天、截图或 Git。

验证连接与版本：

```bash
uv run python tests/db_check.py     # 期望输出 SELECT 1 -> 1 与 openGauss 版本
```

### 2.2 初始化表结构

```bash
uv run python tests/schema_check.py  # 应用 schema.sql 并验证约束（幂等，不删数据）
```

6 张表建在专用 schema `steam` 内。首次运行建表脚本时，执行脚本的 `.env` 数据库角色会成为该 schema 的所有者；每位使用者应配置自己的数据库和角色。
设计说明与 E-R 图见 [`database/SCHEMA.md`](database/SCHEMA.md)。

### 2.3 启动

```bash
uv run python app.py
# 浏览器访问 http://127.0.0.1:5000
```

首页会重定向到游戏库。四个页面：`/library`、`/purchases`、`/dashboard`、`/analytics`。
右上角可切换 简体中文 / English，选择保存在 `localStorage`。

## 3. 功能概览

| 页面 | 能力 |
|---|---|
| 游戏库 `/library` | 搜索、按来源/获取方式筛选、分页；手动添加游戏；编辑名称/开发商/获取方式/消费完整性/隐藏；隐藏或删除；手动触发 Steam 同步、补全开发商与题材（v1.2）、分批同步成就进度（v1.3） |
| 购买记录 `/purchases` | 按游戏筛选；新增/编辑/删除购买记录；成本面板（净支出、已退款、记录数、每小时成本）；**批量导入**（见 §5） |
| 总览 `/dashboard` | 游戏数、总时长、已知消费、未启动率、消费记录不完整数、最近同步状态 |
| 统计分析 `/analytics` | 题材时长占比、每小时成本排行（升降序）、付费吃灰榜、零成本游戏、年度消费趋势 |

## 4. Steam 登录、元数据补全与成就同步（v1.2 / v1.3）

- **登录**：点击导航栏「通过 Steam 登录」，在 Steam 官方页完成授权后回调 `/auth/steam/callback`。应用只使用 Steam **OpenID 2.0** 官方断言确认身份，不接触密码或 Cookie；回调验签成功后把 SteamID64 与公开资料（昵称、头像、个人页）写入会话。
- **自动同步**：登录成功即调用 `GetOwnedGames` 同步游戏与游玩时长；若个人资料「游戏详情」未公开或 API Key 未配置，会友好提示并**保留本地数据**。
- **元数据与题材补全（v1.2）**：在游戏库点击「补全开发商与题材」，前端每批约 10 款调用公开商店 `appdetails` 接口，补全 `games.developer`、`games.is_free_to_play` 与 `genres`/`game_genres`，使 `/analytics` 题材饼图出现真实分类。遇到 HTTP 429 立即暂停并提示稍后继续；下架 / 锁区游戏跳过。
- **成就进度同步（v1.3）**：在游戏库点击「同步成就进度」，前端每批约 10 款调用 `GetPlayerAchievements/v1/` 同步已解锁数与总数（`achievements_unlocked / achievements_total`），替代手填通关状态与进度；自动跳过 `play_minutes = 0`（未启动）游戏与已知无成就游戏（`0 / 0`，展示“无成就”）；手动添加游戏展示 `—`；遇 HTTP 429 或隐私受限安全中止并保留已写入进度。
- **边界**：单用户本地库模式（同一数据库先后登录不同账号会合并），无多人隔离；保持 6 张表结构；不新增 Python 依赖；不引入后台线程/Celery 或定时任务。历史购买金额与日期仍无法从 Steam 获取，需在「购买记录」页导入消费历史。
- `STEAM_ID64` 不再是登录前置条件，仅作为未登录手动同步与单元测试的兜底。

## 5. 购买记录批量导入（v1.1）

Steam 公共 API 不返回历史订单金额与日期，逐条录入成本高，因此提供导入流水线：**解析 → 预览校对 → 单事务落库**。

### 5.1 支持的输入

1. **标准模板**：页面内「下载 CSV 模板 / JSON 模板」。CSV 为 UTF-8 with BOM（Excel/LibreOffice 打开中文不乱码）；表头兼容英文规范名与常见中文别名。
2. **Steam 消费历史网页**：登录 Steam 后打开账户消费历史页，点“加载更多”展开全部记录，`Ctrl+S` 保存为 `.html` 后上传。
3. **粘贴文本 / JSON**：从消费历史页复制的 Tab 分隔表格文本，或只读脚本导出的同结构 JSON。

> 安全边界：不索取 Steam 密码、不代理登录态 Cookie、不抓取需登录页面、不以商店现价推算历史成交价。

### 5.2 解析与安全规则

- **自动跳过**：Steam 钱包充值、社区市场交易（在预览摘要中计数说明），避免“充值 + 钱包消费”重复计账。
- **退款**：识别为退款或负金额的条目 → `status = refunded`，金额取绝对值（满足 `paid_amount >= 0`）。
- **捆绑包**：一笔订单含**一个本体和任意个 DLC**（原声、资料片、Season Pass 等）时，合并为**一条**记录：绑定本体游戏，`purchase_type = bundle`，金额取该订单总额，DLC 名记入备注。
- **合单多款游戏**：一笔订单含**多款完整游戏**（如多款游戏打包）时，拆成每个游戏一行，金额**按订单总额平均预填**（总额 ÷ 数量，四舍五入到分，尾差计入最后一条，保证合计等于订单总额）；用户可在预览中按实际支付情况修改。
- **页面结构兼容**：同时支持商品名为 `<a>` 链接与真实 Steam 页面的 `<div>` 纯文本块；退款行按交易类型“退款/Refund”识别，内购的支付方式说明与“已购买 ¥… 钱包资金”不会被当作游戏名。
- **外币**：识别 `$`/`US$`/`HK$`/`NT$`/`€`/`£`/`JPY` 等为非 CNY，保留原币种与原金额，`paid_amount` 置空、**不可勾选**；用户在预览中手工填入人民币金额后方可导入。系统不做汇率计算。
- **游戏匹配**：先按 `steam_appid` 精确匹配，再按规范化名称（忽略大小写、商标符号、标点）匹配；命中多个为“多候选”，未命中为“未在库”，均需用户手动绑定或跳过，**不会自动新建游戏**。
- **去重**：按 `(game_id, purchase_date, paid_amount, purchase_type, status)` 与库中已有记录及本批次内比对；疑似重复**默认不勾选**，可人工复核后重新勾选。
- **提交**：单事务写入 `steam.purchases`；任一条校验失败则整批回滚，不会出现“导入一半”。预览中每行默认勾选“标记完整”，可用总开关或将某行关闭；点击“确认导入”时可一并把涉及游戏标记为 `purchase_records_complete = TRUE`。

### 5.3 相关接口

| 方法及路径 | 作用 |
|---|---|
| `GET /api/purchases/import/template?format=csv\|json` | 下载模板 |
| `POST /api/purchases/import/preview` | 接收 `multipart` 文件或 `{"content","source_hint"}`，返回解析、匹配、去重结果，**不写库** |
| `POST /api/purchases/import/commit` | 接收 `{"items":[...]}`，单事务导入，返回 `{"imported_count","updated_complete_games"}` |

## 6. 测试与验证脚本

```bash
uv run pytest              # 单元测试 + 静态一致性检查（页面/接口用例需数据库）
uv run ruff check .        # 静态检查
```

当前基线：`uv run pytest` 在 SSH 隧道连通、真实 openGauss 可访问时全部通过（含需数据库的页面/接口一致性用例）；未连库时仅这两类数据库用例会因连接被拒失败。`uv run ruff check .` 通过。

需要真实数据库的验证脚本（每个都会在结束时清理自己创建的测试数据）：

| 脚本 | 验证内容 |
|---|---|
| `tests/db_check.py` | openGauss 连接、`SELECT 1`、服务端版本 |
| `tests/schema_check.py` | 建表、主外键、CHECK、唯一约束真的拒绝非法数据 |
| `tests/sync_check.py` | 首次/重复同步幂等、用户字段保留、失败不清空、批量原子性 |
| `tests/games_api_check.py` | 游戏 CRUD、搜索筛选、隐藏/删除规则 |
| `tests/purchases_check.py` | 购买记录 CRUD、退款/零成本/未知成本口径 |
| `tests/stats_check.py` | 统计口径与 SQL 交叉校验（多题材均分、吃灰、年度） |
| `tests/steam_check.py` | 真实 Steam API（需凭据；未配置时会明确提示） |
| `tests/purchase_import_check.py` | 导入解析/匹配/去重/单事务落库与回滚 |
| `tests/purchases_import_check.py` | 导入 HTTP 接口（模板、预览、提交、回滚） |
| `tests/complete_defaults_check.py` | 记录完整标记的默认与手动路径（新增记录同事务、导入默认勾选、手动改回） |

## 7. 统计口径（摘要）

完整定义见 `PLAN.md` §7，实现见 `services/stats_service.py`。

- **范围**：统计只覆盖非隐藏游戏。
- **未启动率**：时长 0 的游戏 ÷ 全部可见游戏。
- **题材占比**：多题材游戏的时长按题材数均分，避免重复计数；无题材归“未分类”。
  > v1.2 起可在游戏库点击「补全开发商与题材」，由公开商店 `appdetails` 分批写入题材；补全前仍显示“未分类”。
- **每小时成本**：仅消费记录完整、净支出 > 0、时长 > 0 的游戏参与；0 时长不参与（不除零）。
- **年度消费**：按购买日期年份分组，退款金额扣除；范围仅限非隐藏游戏；无日期记录不计入并单独提示。
- **免费 vs 未知**：没有购买记录 **不等于** 0 元。必须由用户标记 `purchase_records_complete`
  才算已知成本。新增购买记录与批量导入默认勾选“记录完整”（可在保存/导入前取消），
  并可随时在游戏库编辑弹窗中手动修改。

## 8. openGauss 平台差异（写报告时注意）

| 现象 | 处理 |
|---|---|
| `DATE` 在 A 兼容模式下实为 `timestamp(0)`，不截断时分秒 | 列仍用 `DATE`，另加 `CHECK (purchase_date = date_trunc('day', purchase_date))` 强制日粒度 |
| 不支持 PostgreSQL 的 `ON CONFLICT` | 改用 `ON DUPLICATE KEY UPDATE`（见 `services/sync_service.py`） |
| 应用业务角色对共享 `public` schema 无 CREATE 权限 | 首次初始化时由该角色创建专用 schema `steam`，对象放在其中 |

## 9. 安全注意

- `.env` 已在 `.gitignore` 中；版本控制里只有 `.env.example` 占位符。
- Flask 只绑定 `127.0.0.1`；数据库端口不向公网开放，仅经 SSH 隧道访问。
- 数据库使用为当前部署单独配置的非超管业务账户，不使用 `omm` 超级用户。
- API 错误信息不包含密码或 API Key；已由测试 `test_pages_do_not_leak_credentials` 守护。
- 导入不接触 Steam 登录凭据；上传内容在内存中解析，不落盘保存。

## 10. 目录结构

```text
app.py                  启动入口、蓝图注册
config.py               环境变量配置
database/db.py          连接、事务、参数化查询
database/schema.sql     6 张表、约束、索引
database/SCHEMA.md      E-R 图与设计说明
routes/                 pages / auth / games / purchases / statistics
services/               steam_api / steam_auth / sync_service / game_service /
                        purchase_service / purchase_import_service / stats_service
templates/              base + 四个页面
static/js/              i18n.js（中英字典）+ account（登录态/登出/登录提示）+
                        dashboard / library / purchases / charts
static/vendor/          Bootstrap、ECharts（本地化）
tests/                  单元测试 + 真实库验证脚本 + 模拟样本
docs/                   本地设计笔记与旧版 README 存档（.gitignore 忽略，不入库）
```

## 11. 报告素材清单

| 材料 | 位置 |
|---|---|
| E-R 图（Mermaid） | `database/SCHEMA.md` §1 |
| 表结构与约束说明 | `database/SCHEMA.md` §2 |
| 建表 SQL | `database/schema.sql` |
| 关键查询（聚合） | `services/stats_service.py` |
| 界面截图 | 运行 `app.py` 后访问四个页面；中英文各截一次；另截一张导入预览界面 |
| 测试证据 | 第 6 节各脚本的终端输出 |
| 平台差异说明 | 本文 §8 |

## 12. 已知限制

- 购买金额仅支持人民币，不做汇率换算（v1.1 外币需手工折算）；部分退款不支持。
- 捆绑包识别按商品名称关键词判断 DLC（DLC/Soundtrack/Season Pass/资料片等）；名称不含关键词的扩展内容会被当作独立游戏拆分，由用户在预览中处理。
- Steam API 不提供历史购买金额与日期，需手工补录或导入用户导出的消费历史；无记录时显示“消费未知”。
- 导入只解析用户自行保存/粘贴的内容，不支持自动抓取；Steam 页面改版可能导致解析需调整。
- Steam 同步不保证覆盖所有未玩过的免费游戏；隐私设置可能导致空结果。
- 题材由商店 `appdetails` 自动补全（v1.2）；商店无详情/限流时该游戏保持“未分类”，不会伪造题材。
- 商店 `appdetails` 与 `GetPlayerAchievements` 均有频控，均为手动分批触发，不做后台定时；遇到 429 需稍后继续。
- 未启动游戏（`play_minutes = 0`）与手动游戏不请求 Steam 成就；无成就游戏展示“无成就”。
- 单用户本地库：同一数据库先后登录不同 Steam 账号会合并数据，不做账号隔离。
- 同步日志中的失败记录会保留，用于追溯。
