# 人工核对记录（解析结果 vs. 原文）

用于判断规则准确度。每条记录：文件、系统结果、核对结论、核对人与日期。核对出错的条目，修正规则后在此注明处理的版本。

| FR 文号 | 文件 | 系统结果（解析版本） | 核对结论 | 核对 | 处理 |
| --- | --- | --- | --- | --- | --- |
| 2026-25318 | USITC 337，液晶玻璃基板 | section_337:final（v1） | 正确 | Victor，2026-12-14 | — |
| 2026-25398 | 锻钢管件（印度、韩国），USITC | sunset:order（v1） | 程序正确（日落复审）；阶段错误，不是“征税令” | Victor，2026-12-14 | v2：“征税令”改为最后判断，新增“排期”“继续征税”阶段 |
| 2026-25398 | 同上 | sunset:scheduling（v2） | 程序正确；阶段仍错误。原文标题为 “…; Determinations”（日落复审裁定）；USITC 裁定通知没有 SUMMARY 节，v2 读进了 BACKGROUND 段 | Victor，2026-12-14 | v3：文头截止点增加 AGENCY/ACTION/BACKGROUND/“On the basis of the record”；新增“裁定”阶段；“(Review)” 识别为日落复审；该文头加入测试样本 |
| 2026-25373 | 墨西哥油井管，ITA | admin_review:amended（v2） | 正确：标题为 Amended Final Results | Victor，2026-12-14 | v3：阶段细分为“修正终裁 / 修正初裁”，已加入测试 |
| 2026-25277 | 塑料气球（中国）反倾销，ITA | investigation:initiation（v2） | 未核对 | — | v1 漏标“调查”，v2 已修正 |
