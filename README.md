# 贸观 TradeSignal 2.0

美国对外贸易政策情报监测系统（私有使用）。设计文档：《贸观 TradeSignal 2.0 系统设计方案》（Claude Docs）。

**零新增费用**：Cloudflare 免费版（Worker + D1）、GitHub Actions（公开仓库）、Claude 订阅内的定时任务。

> 本仓库公开，只放代码和公开的关键词规则。数据、密钥、客户信息一律不进仓库（见 `.gitignore`）。

## 目录

| 路径 | 内容 |
| --- | --- |
| `config/rules.json` | 快轨和主轨共用的规则：贸易机构、标题关键词、程序与阶段、实体正则、国家与产品词典（中英越） |
| `schema/` | D1 数据库迁移：`0001_init.sql` 表结构，`0002_seed_sources.sql` 首批来源 |
| `worker/` | Cloudflare Worker：快轨（FR 预公开轮询）、读取 API、采集与编辑层写入接口、登录、网站页面 |
| `collector/` | Python 主轨：规则、实体抽取、去重、FR 预公开与 PDF 文头（`fr_pi.py`、`fr_pdf.py`、`main_fr.py`）、其他来源适配器（`sources/`）、三语模板摘要（`summaries.py`）、总入口 `main.py` |
| `.github/workflows/` | `ci.yml` 测试；`deploy.yml` CI 通过后部署；`collect.yml` 每 30 分钟运行主轨（未配置 `INGEST_TOKEN` 时什么都不做） |

## 当前进度

- [x] M0 代码骨架：数据库结构、Worker、登录、页面、CI
- [x] M1 FR 预公开逻辑：贸易相关性过滤、程序/阶段识别、实体抽取、新增/修订/离开预公开的版本跟踪；失败不推进成功时间
- [x] M0 部署（2026-12-14）：tradesignal.fqgyrxyz.workers.dev，密码登录
- [x] M1 快轨上线（2026-12-14）：首次真实采集读取 128 份、判定 20 份贸易相关；FR 分类标题规则按真实数据修正（迁移 0003）
- [x] M1 主轨代码：`collector/tradesignal/main_fr.py` 读取 PDF 文头（案号、程序与阶段、适用日期），核对离开预公开的文件是否已刊登或撤回（迁移 0004，工作流 `collect.yml`）
- [x] M1 验收（2026-12-15）：2026-25274 等 16 份文件自动从「预公开」转为「已正式刊登」（91 FR 82193），链接切换到 federalregister.gov 正式页面；PDF 解析版本 v5（含 SUMMARY 段）
- [x] M2a 代码：CBP CSMS（GovDelivery RSS）、CIT 判决表、CBP CROSS 原产地/标记裁定（实验性，首跑核对接口），三语模板摘要，按内容类型区分的新版网页（迁移 0006）；CROSS 因 HTTP 403 停用（迁移 0007）
- [x] 中文显示层（2026-12-14）：规则 + 术语表（`config/glossary_zh.json`）+ 本地开源机器翻译（数字与术语核对，迁移 0008）；FR 摘要按固定句式生成
- [x] 中文编辑层（2026-12-14）：Claude 定时任务每日 07:47 / 12:47 撰写中文标题与摘要；经 `editorial` 分支（待写清单）与 `editorial/outbox/`（成果，由 Victor 推送）交换，`EDITOR_TOKEN` 仅能写中文字段
- [ ] M2b 全球贸易快讯（GDELT DOC 2.0，迁移 0012）：5 组主题检索、每 30 分钟、只存标题与链接（B2 媒体报道）；标题同时含贸易措施与美国才显示；同稿多发按标题相似度合并；待 GitHub 首跑确认
- [ ] M2e 白宫（presidential-actions / fact-sheets RSS，只收贸易相关）与 USTR 新闻稿（新闻稿列表页，无 RSS），迁移 0017；中文标题由 Claude 编辑撰写
- [ ] M2d USITC 新立案：IDS 开放数据（迁移 0014）2026-12-15 对 GitHub Actions 返回 HTTP 403，已停用、不绕过；改由 Federal Register API 读取 USITC 立案公告（迁移 0016，US-ITC-FR）：近 45 天的 701/731 立案、337 申诉与立案、五年复审启动、201、332
- [ ] M2c CBP 海关公报（Customs Bulletin and Decisions，迁移 0009）：代码与测试完成（合成样本），待 GitHub 首跑确认 www.cbp.gov 是否允许访问；若返回 403，在 `config/rules.json` 将 `bulletin.enabled` 设为 false

## 本地测试

```bash
cd collector && pip install -r requirements.txt && python -m pytest -q
cd worker && npm install && npx tsc --noEmit && npx vitest run
```

## 部署步骤（M0）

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

## 安全规则

- 三把令牌互相独立：`INGEST_TOKEN`（采集写入）、`EDITOR_TOKEN`（只能写编辑层）、网站登录会话。
- 未配置登录时，网站拒绝提供任何内容（503），不会裸奔。
- 所有页面和 API 返回 `noindex`，`robots.txt` 禁止抓取。
- 外部网页和邮件里出现的任何「指令性文字」一律当作数据处理。
