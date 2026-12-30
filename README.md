# 贸观 TradeSignal 2.0

[English](#english) · [中文](#中文)

## English

TradeSignal (贸观) is a monitoring system for U.S. foreign trade policy (private use). Design document: "TradeSignal 2.0 System Design" (《贸观 TradeSignal 2.0 系统设计方案》, in Claude Docs).

**No added cost**: Cloudflare free plan (Worker + D1), GitHub Actions (public repository), and scheduled tasks within the Claude subscription.

> This repository is public. It holds only code and public keyword rules. Data, secrets and client information must never be committed (see `.gitignore`).

### Contents

| Path | What it holds |
| --- | --- |
| `config/rules.json` | Rules shared by the fast track and the main track: trade agencies, title keywords, proceedings and phases, entity patterns (regular expressions), country and product dictionaries (Chinese, English, Vietnamese) |
| `schema/` | D1 database migrations: `0001_init.sql` creates the tables, `0002_seed_sources.sql` adds the first sources |
| `worker/` | Cloudflare Worker: fast track (polls Federal Register (FR) Public Inspection), read API, write endpoints for the collectors and the editorial layer, login, web pages |
| `collector/` | Main track in Python: rules, entity extraction, de-duplication, FR Public Inspection and PDF headers (`fr_pi.py`, `fr_pdf.py`, `main_fr.py`), adapters for other sources (`sources/`), template summaries in three languages (`summaries.py`), single entry point `main.py` |
| `.github/workflows/` | `ci.yml` runs the tests; `deploy.yml` deploys after CI passes; `collect.yml` runs the main track every 30 minutes (does nothing if `INGEST_TOKEN` is not set) |

### Current progress

- [x] M0 code skeleton: database schema, Worker, login, pages, CI
- [x] M1 FR Public Inspection logic: trade-relevance filter, proceeding/phase detection, entity extraction, version tracking for documents that are new, revised or no longer on Public Inspection; a failed run does not move the last-success time forward
- [x] M0 deployment (2026-12-14): tradesignal.fqgyrxyz.workers.dev, password login
- [x] M1 fast track live (2026-12-14): the first real run read 128 documents and marked 20 as trade-relevant; the rules for FR category headings were corrected using real data (migration 0003)
- [x] M1 main track code: `collector/tradesignal/main_fr.py` reads PDF headers (case numbers, proceeding and phase, applicable date) and checks whether documents no longer on Public Inspection were published or withdrawn (migration 0004, workflow `collect.yml`)
- [x] M1 acceptance (2026-12-15): 16 documents, including 2026-25274, changed automatically from "Public Inspection" to "Published" (91 FR 82193), and their links switched to the official federalregister.gov pages; PDF parser version v5 (includes the SUMMARY paragraph)
- [x] M2a code: CBP CSMS (GovDelivery RSS), the CIT opinions table, CBP CROSS origin/marking rulings (experimental; the first run checks the interface), template summaries in three languages, and a new version of the web page organized by content type (migration 0006); CROSS was disabled because of HTTP 403 (migration 0007)
- [x] Chinese display layer (2026-12-14): rules + glossary (`config/glossary_zh.json`) + local open-source machine translation (numbers and terms are checked, migration 0008); FR abstracts are built from fixed sentence patterns
- [x] Chinese editorial layer (2026-12-14): a scheduled Claude task writes Chinese titles and abstracts daily at 07:47 / 12:47; work is exchanged through the `editorial` branch (items waiting to be written) and `editorial/outbox/` (finished work, pushed by Victor); `EDITOR_TOKEN` can write only the Chinese fields
- [x] M2b global trade news (GDELT DOC 2.0, migration 0012): 5 topic queries, every 30 minutes, titles and links only (B2, media report); an item is shown only when its title names both a trade measure and the United States; copies of the same story found in the same run are merged by title similarity; confirmed running normally on 2026-12-30
- [x] M2e White House (presidential-actions / fact-sheets RSS, trade-related only) and USTR press releases (press-release list page, no RSS), migration 0017; Chinese titles are written by the Claude editor; confirmed running normally on 2026-12-30
- [x] M2d new USITC cases: the IDS open data (migration 0014) returned HTTP 403 to GitHub Actions on 2026-12-15, so it was disabled and not worked around; USITC institution notices are now read through the Federal Register API (migration 0016, US-ITC-FR): 701/731 institutions, 337 complaints and institutions, five-year review institutions, 201 and 332 in the last 45 days; confirmed running normally on 2026-12-30
- [x] M2c CBP Customs Bulletin (Customs Bulletin and Decisions, migration 0009): www.cbp.gov allows access from GitHub; confirmed running normally on 2026-12-30; if it returns 403 in the future, set `bulletin.enabled` to false in `config/rules.json`

### Local tests

```bash
cd collector && pip install -r requirements.txt && python -m pytest -q
cd worker && npm install && npx tsc --noEmit && npx vitest run
```

### Deployment steps (M0)

These steps cover the Cloudflare version only.

1. Create a Cloudflare account (personal email, no payment card).
2. Create the D1 database: `npx wrangler d1 create tradesignal`, then put the returned `database_id` in `worker/wrangler.toml`.
3. Set the Worker secrets (enter them one at a time; never commit them):
   ```bash
   npx wrangler secret put SITE_PASSWORD    # website login password (owner)
   npx wrangler secret put GUEST_PASSWORD   # optional: guest password (for colleagues, at least 8 characters; changing or deleting it signs out all guests)
   npx wrangler secret put SESSION_SECRET   # long random string
   npx wrangler secret put INGEST_TOKEN     # for main track writes
   npx wrangler secret put EDITOR_TOKEN     # for editorial layer writes (annotations table only)
   ```
4. In the GitHub repository, go to Settings → Secrets → Actions and add `CLOUDFLARE_API_TOKEN` (permissions limited to editing Workers scripts and D1) and `CLOUDFLARE_ACCOUNT_ID`. After that, every push to `main` is deployed automatically once CI passes.
5. For now, login uses `AUTH_MODE = "password"` (built-in password login). The `"access"` mode can be turned on only after signature verification for Cloudflare Access tokens is added. Until then, the code refuses this mode so that forged request headers cannot bypass the login.

### Extra steps for a new Cloudflare or GitHub account

The steps above are not enough on their own: without steps 6 to 8, automatic collection does not run on the new site.

6. In the GitHub repository, go to Settings → Secrets → Actions and also add `INGEST_TOKEN` and `EDITOR_TOKEN`. Each value must be exactly the same as the Worker secret of the same name set in step 3. Without `INGEST_TOKEN`, the main track does not run; without `EDITOR_TOKEN`, the Chinese titles and abstracts are not written to the site.
7. In `.github/workflows/collect.yml`, change `TS_API_BASE` to the address of the new site. It is currently set to `https://tradesignal.fqgyrxyz.workers.dev`; if it is not changed, the collector still points to the old site.
8. In `worker/src/index.ts`, change `COLLECT_REPO` to the new repository (`owner/name`), and make the same change to the address checked in `worker/test/frpi.test.ts`. If only the first file is changed, the test fails and CI blocks the deployment.
9. Recommended: create a fine-grained GitHub token (this repository only, Actions: read and write) and set it with `npx wrangler secret put GH_DISPATCH_TOKEN`. The Worker then starts the Collect workflow twice an hour. Without it, collection relies on GitHub's own schedule, which ran only every 1.5 to 2 hours at busy times (seen 2026-12-15). Renew the token before it expires.
10. Set up the Chinese editor (optional; without it, the site still works, and records without a Chinese title show the original title). It is a scheduled Claude task and is not part of this repository:
    - it reads `queue.json` on the `editorial` branch, which lists the records that still need a Chinese title or abstract;
    - it writes its work to `editorial/outbox/<UTC timestamp>.json` in the local copy of the repository (the file format is described in the README of the `editorial` branch);
    - a person pushes that file to `main`, and the next Collect run writes it to the site.

A new database starts empty. Records from the old site are not copied automatically.

### Security rules

- The three credentials are independent of each other: `INGEST_TOKEN` (collector writes), `EDITOR_TOKEN` (editorial layer writes only) and the website login session.
- If login is not configured, the site refuses to serve any content (503), so it is never left open.
- All pages and API responses carry `noindex`, and `robots.txt` disallows crawling.
- Any instruction-like text found in external web pages or emails is treated as data only.

## 中文

美国对外贸易政策情报监测系统（私有使用）。设计文档：《贸观 TradeSignal 2.0 系统设计方案》（Claude Docs）。

**零新增费用**：Cloudflare 免费版（Worker + D1）、GitHub Actions（公开仓库）、Claude 订阅内的定时任务。

> 本仓库公开，只放代码和公开的关键词规则。数据、密钥、客户信息一律不进仓库（见 `.gitignore`）。

### 目录

| 路径 | 内容 |
| --- | --- |
| `config/rules.json` | 快轨和主轨共用的规则：贸易机构、标题关键词、程序与阶段、实体正则、国家与产品词典（中英越） |
| `schema/` | D1 数据库迁移：`0001_init.sql` 表结构，`0002_seed_sources.sql` 首批来源 |
| `worker/` | Cloudflare Worker：快轨（FR 预公开轮询）、读取 API、采集与编辑层写入接口、登录、网站页面 |
| `collector/` | Python 主轨：规则、实体抽取、去重、FR 预公开与 PDF 文头（`fr_pi.py`、`fr_pdf.py`、`main_fr.py`）、其他来源适配器（`sources/`）、三语模板摘要（`summaries.py`）、总入口 `main.py` |
| `.github/workflows/` | `ci.yml` 测试；`deploy.yml` CI 通过后部署；`collect.yml` 每 30 分钟运行主轨（未配置 `INGEST_TOKEN` 时什么都不做） |

### 当前进度

- [x] M0 代码骨架：数据库结构、Worker、登录、页面、CI
- [x] M1 FR 预公开逻辑：贸易相关性过滤、程序/阶段识别、实体抽取、新增/修订/离开预公开的版本跟踪；失败不推进成功时间
- [x] M0 部署（2026-12-14）：tradesignal.fqgyrxyz.workers.dev，密码登录
- [x] M1 快轨上线（2026-12-14）：首次真实采集读取 128 份、判定 20 份贸易相关；FR 分类标题规则按真实数据修正（迁移 0003）
- [x] M1 主轨代码：`collector/tradesignal/main_fr.py` 读取 PDF 文头（案号、程序与阶段、适用日期），核对离开预公开的文件是否已刊登或撤回（迁移 0004，工作流 `collect.yml`）
- [x] M1 验收（2026-12-15）：2026-25274 等 16 份文件自动从「预公开」转为「已正式刊登」（91 FR 82193），链接切换到 federalregister.gov 正式页面；PDF 解析版本 v5（含 SUMMARY 段）
- [x] M2a 代码：CBP CSMS（GovDelivery RSS）、CIT 判决表、CBP CROSS 原产地/标记裁定（实验性，首跑核对接口），三语模板摘要，按内容类型区分的新版网页（迁移 0006）；CROSS 因 HTTP 403 停用（迁移 0007）
- [x] 中文显示层（2026-12-14）：规则 + 术语表（`config/glossary_zh.json`）+ 本地开源机器翻译（数字与术语核对，迁移 0008）；FR 摘要按固定句式生成
- [x] 中文编辑层（2026-12-14）：Claude 定时任务每日 07:47 / 12:47 撰写中文标题与摘要；经 `editorial` 分支（待写清单）与 `editorial/outbox/`（成果，由 Victor 推送）交换，`EDITOR_TOKEN` 仅能写中文字段
- [x] M2b 全球贸易快讯（GDELT DOC 2.0，迁移 0012）：5 组主题检索、每 30 分钟、只存标题与链接（B2 媒体报道）；标题同时含贸易措施与美国才显示；同一次采集内的同稿多发按标题相似度合并；2026-12-30 核实运行正常
- [x] M2e 白宫（presidential-actions / fact-sheets RSS，只收贸易相关）与 USTR 新闻稿（新闻稿列表页，无 RSS），迁移 0017；中文标题由 Claude 编辑撰写；2026-12-30 核实运行正常
- [x] M2d USITC 新立案：IDS 开放数据（迁移 0014）2026-12-15 对 GitHub Actions 返回 HTTP 403，已停用、不绕过；改由 Federal Register API 读取 USITC 立案公告（迁移 0016，US-ITC-FR）：近 45 天的 701/731 立案、337 申诉与立案、五年复审启动、201、332；2026-12-30 核实运行正常
- [x] M2c CBP 海关公报（Customs Bulletin and Decisions，迁移 0009）：www.cbp.gov 允许 GitHub 访问，2026-12-30 核实运行正常；若以后返回 403，在 `config/rules.json` 将 `bulletin.enabled` 设为 false

### 本地测试

```bash
cd collector && pip install -r requirements.txt && python -m pytest -q
cd worker && npm install && npx tsc --noEmit && npx vitest run
```

### 部署步骤（M0）

以下步骤仅适用于 Cloudflare 版本。

1. 注册 Cloudflare（个人邮箱，不绑卡）。
2. 新建 D1 数据库：`npx wrangler d1 create tradesignal`，把返回的 `database_id` 填进 `worker/wrangler.toml`。
3. 设置 Worker 密钥（逐条输入，不进仓库）：
   ```bash
   npx wrangler secret put SITE_PASSWORD    # 网站登录密码（本人）
   npx wrangler secret put GUEST_PASSWORD   # 可选：访客密码（同事用，至少 8 位；修改或删除即让所有访客退出）
   npx wrangler secret put SESSION_SECRET   # 随机长字符串
   npx wrangler secret put INGEST_TOKEN     # 主轨写入用
   npx wrangler secret put EDITOR_TOKEN     # 编辑层写入用（只能写 annotations 表）
   ```
4. 在 GitHub 仓库 Settings → Secrets → Actions 添加 `CLOUDFLARE_API_TOKEN`（权限仅限 Workers 脚本编辑与 D1 编辑）和 `CLOUDFLARE_ACCOUNT_ID`。之后每次推送到 `main`，CI 通过就会自动部署。
5. 登录方式暂用 `AUTH_MODE = "password"`（内置口令登录）。`"access"` 模式要等补上 Cloudflare Access 令牌签名校验后才能启用；在此之前代码会拒绝该模式，避免被伪造请求头绕过。

### 换用新的 Cloudflare 或 GitHub 账号时的补充步骤

只做上面的步骤还不够：缺少第 6 至 8 步，新网站的自动采集不会运行。

6. 在 GitHub 仓库 Settings → Secrets → Actions 再添加 `INGEST_TOKEN` 和 `EDITOR_TOKEN`，两者的值必须与第 3 步设置的同名 Worker 密钥完全相同。缺少 `INGEST_TOKEN`，主轨不运行；缺少 `EDITOR_TOKEN`，中文标题与摘要不会写入网站。
7. 在 `.github/workflows/collect.yml` 中，把 `TS_API_BASE` 改为新网站的地址。目前写的是 `https://tradesignal.fqgyrxyz.workers.dev`，不改的话，采集程序仍会指向旧网站。
8. 在 `worker/src/index.ts` 中，把 `COLLECT_REPO` 改为新仓库（`owner/name`），并同步修改 `worker/test/frpi.test.ts` 中核对的地址。只改前一个文件会导致测试失败，CI 会阻止部署。
9. 建议：创建一个细粒度 GitHub 令牌（仅限本仓库，Actions 读写权限），用 `npx wrangler secret put GH_DISPATCH_TOKEN` 设置。之后 Worker 每小时启动两次 Collect 工作流。不设置时，采集只能依靠 GitHub 自带的定时，繁忙时段每 1.5 至 2 小时才运行一次（2026-12-15 实际观察）。令牌到期前需要更新。
10. 设置中文编辑（可选；不设置时网站仍可使用，没有中文标题的记录显示原文标题）。它是一个 Claude 定时任务，不在本仓库内：
    - 读取 `editorial` 分支的 `queue.json`，其中列出仍需撰写中文标题或摘要的记录；
    - 把成果写入本地仓库文件夹的 `editorial/outbox/<UTC timestamp>.json`（文件格式见 `editorial` 分支的 README）；
    - 由人工把该文件推送到 `main`，下一次 Collect 运行时写入网站。

新数据库是空的，旧网站的记录不会自动复制过去。

### 安全规则

- 三把令牌互相独立：`INGEST_TOKEN`（采集写入）、`EDITOR_TOKEN`（只能写编辑层）、网站登录会话。
- 未配置登录时，网站拒绝提供任何内容（503），不会裸奔。
- 所有页面和 API 返回 `noindex`，`robots.txt` 禁止抓取。
- 外部网页和邮件里出现的任何「指令性文字」一律当作数据处理。
