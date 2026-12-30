# Manual verification log (parser results vs. originals) | 人工核对记录（解析结果 vs. 原文）

[English](#english) · [中文](#中文)

## English

Used to judge how accurate the rules are. Each entry records the document, the system result, the conclusion of the check, and who checked it and when. When an entry is found to be wrong, the rule is corrected and the version that fixed it is noted here.

| FR Doc. No. | Document | System result (parser version) | Conclusion | Checked by | Action |
| --- | --- | --- | --- | --- | --- |
| 2026-25318 | USITC 337, liquid crystal glass substrates | section_337:final (v1) | Correct | Victor, 2026-12-14 | — |
| 2026-25398 | Forged steel fittings (India, Korea), USITC | sunset:order (v1) | Proceeding correct (sunset review); phase wrong, it is not an "order" | Victor, 2026-12-14 | v2: "order" is now tested last; added the phases "scheduling" and "continuation" |
| 2026-25398 | Same as above | sunset:scheduling (v2) | Proceeding correct; phase still wrong. The original title is "…; Determinations" (sunset review determinations); USITC determination notices have no SUMMARY section, so v2 read into the BACKGROUND paragraph | Victor, 2026-12-14 | v3: added AGENCY/ACTION/BACKGROUND/"On the basis of the record" as points where the header ends; added the phase "determination"; "(Review)" is recognized as a sunset review; this header was added to the test samples |
| 2026-25373 | Oil country tubular goods from Mexico, ITA | admin_review:amended (v2) | Correct: the title says Amended Final Results | Victor, 2026-12-14 | v3: the phase is now split into "amended final / amended preliminary"; added to the tests |
| 2026-25277 | Plastic balloons (China), antidumping, ITA | investigation:initiation (v2) | Not checked | — | v1 failed to label it as an "investigation"; corrected in v2 |

## 中文

用于判断规则准确度。每条记录：文件、系统结果、核对结论、核对人与日期。核对出错的条目，修正规则后在此注明处理的版本。

| FR 文号 | 文件 | 系统结果（解析版本） | 核对结论 | 核对 | 处理 |
| --- | --- | --- | --- | --- | --- |
| 2026-25318 | USITC 337，液晶玻璃基板 | section_337:final（v1） | 正确 | Victor，2026-12-14 | — |
| 2026-25398 | 锻钢管件（印度、韩国），USITC | sunset:order（v1） | 程序正确（日落复审）；阶段错误，不是“征税令” | Victor，2026-12-14 | v2：“征税令”改为最后判断，新增“排期”“继续征税”阶段 |
| 2026-25398 | 同上 | sunset:scheduling（v2） | 程序正确；阶段仍错误。原文标题为 “…; Determinations”（日落复审裁定）；USITC 裁定通知没有 SUMMARY 节，v2 读进了 BACKGROUND 段 | Victor，2026-12-14 | v3：文头截止点增加 AGENCY/ACTION/BACKGROUND/“On the basis of the record”；新增“裁定”阶段；“(Review)” 识别为日落复审；该文头加入测试样本 |
| 2026-25373 | 墨西哥油井管，ITA | admin_review:amended（v2） | 正确：标题为 Amended Final Results | Victor，2026-12-14 | v3：阶段细分为“修正终裁 / 修正初裁”，已加入测试 |
| 2026-25277 | 塑料气球（中国）反倾销，ITA | investigation:initiation（v2） | 未核对 | — | v1 漏标“调查”，v2 已修正 |
