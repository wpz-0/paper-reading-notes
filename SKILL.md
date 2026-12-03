---
name: paper-reading-notes
description: 科研文献阅读与结构化笔记。对真实论文（PDF/文本）按论文自身章节骨架产出章节总结、论证链、论文卡片、知识点条目与"已报告/未报告/无法判断"的证据边界，每条关键笔记用页码+段落+逐字引文回链原文并用脚本核验；再按案例 output_contract 的确切字段写出带 case_id、解析状态、核验记录与运行状态的 result.json。当任务要求阅读论文并做总结、问答、翻译、提取、核验或知识结构化时使用。
---

# 科研阅读：回答问题，也给出依据

**第一件事：逐条读 output contract，抠出确切的 JSON key、类型、枚举和必填标记。** 不要按字段名猜语义
（名字含 page 不等于填页数）。`result.json` 必须含 case_id + 契约全部字段，缺一个必填字段 = 未完成。

三条判断标准：笔记骨架与论文章节、论证顺序一致；研究问题、数据、方法条件、主要发现、局限和
"让结论成立的前提"都在；每条关键笔记能回到原文的页码/段落/图表，并由脚本逐字核验。

## Workflow

每步末尾看一眼剩余时间（预算 64 次模型请求 / 900 秒；`date +%s` 对比 `START`）。
**已用 > 560 s：停止读新内容，直接做第 6–7 步；> 760 s：立刻执行第 7 步的最终命令。**

1. **读任务（1 次）**
   `START=$(date +%s); cat /input/task.md; echo ====; cat /input/case.json; echo ====; ls -la /input /app; find /input /app -maxdepth 3 -iname "*.pdf"`
   抄下：模式（总结/问答/翻译/提取/核验/结构化）、具体问题、case_id、契约字段（可能藏在任意层级）、PDF 路径（主文 + 补充材料）。
   task.md 优先于 case.json；冲突时以 task.md 为准并在状态里说明。

2. **解析论文 + 占位结果（1 次）**
   ```
   SKILL_DIR=/skills/weekly-skill; [ -f "$SKILL_DIR/scripts/extract_pdf.py" ] || SKILL_DIR=$(dirname "$(find /skills /app /opt /root /home -name extract_pdf.py -path '*/scripts/*' 2>/dev/null | head -1)")/..
   mkdir -p /app/work/paper /app/output && cd /app/work && python3 $SKILL_DIR/scripts/extract_pdf.py "<主文.pdf>" --out /app/work/paper --ocr; echo "exit=$?"
   python3 $SKILL_DIR/scripts/build_result.py --case /input/case.json --out /app/output/result.json --placeholder
   ```
   产物：`paper.txt`（`=== p.N ===` 分页、`[N¶k]` 段落号、`[N 表k]` 表格文本）、`headings.txt`（书签目录 + 标题候选）、
   `structure.txt/json`（标题、作者、摘要、章节树、图/表题注、公式编号、参考文献、页眉页脚，全部带页码）。
   后端依次 pdfplumber → PyMuPDF → pypdf → pdftotext，失败会打印原因。补充材料另跑一次到 `/app/work/si`，锚点用 `【SI p.N¶M "…"】`。
   **只读 paper.txt 里真实存在的文字**，不凭记忆写论文内容。

3. **读骨架并写第一版结果（2 次）**
   `cat /app/work/paper/structure.txt; echo ====; sed -n '1,80p' /app/work/paper/paper.txt`
   据此写 `/app/work/fields.md`（契约每个字段一节，格式见 `references/output-contract.md`）：章节字段按 structure 的章节树填，
   总结先只用摘要写 2–3 句并锚到摘要段落，状态写 `部分完成`。然后
   `python3 $SKILL_DIR/scripts/build_result.py --case /input/case.json --fields /app/work/fields.md --paper /app/work/paper/paper.json --structure /app/work/paper/structure.json --out /app/output/result.json`
   —— 这样即使中途超时，`/app/output/result.json` 也是"字段齐全、状态诚实"的结果，而不是空壳。

4. **分块读全文，边读边记（读 2–3 次，写 3–4 次）**
   `grep -n "=== p\." /app/work/paper/paper.txt`  取行号；每次 `sed -n 'a,bp'` 读 25–30k 字符（约 5–7 页）。
   每读完一块，立刻用 `cat >> /app/work/notes.md <<'EOF'` 追加这一块的章节总结（**每次写入 ≤ 3000 token**，防止单次回复超限）。
   每节按 目的 / 材料数据 / 方法与条件 / 结果 / 结论 / 局限 / 承接 写，**每条关键陈述后跟一个锚点**：

   ```
   【p.3¶4 "The encoder is composed of a stack of N = 6 identical layers"】   页+段+逐字引文（必须逐字复制 paper.txt，12 字以上，中间可省略用 …）
   【p.8 "achieves a BLEU score of 41.0"】                                       页+逐字引文（可）
   【p.6 表1】 【p.10 图3】 【p.4 式(1)】                                         图/表/公式（人工核对）
   ```
   页码一律用 PDF 页码；数值只抄原文，换算/推算的标 `(换算)`/`(推算)`；图表数值先看 `[N 表k]` 文本，缺失时
   `python3 $SKILL_DIR/scripts/render_pages.py <pdf> --pages 8 --out /app/work/pages` 渲染读图并标 `[?]`。
   笔记格式与字段字典：`references/fields.md`；真实范例：`templates/example_notes.md`（只看前 60 行即可）。

5. **写完其余板块（1–2 次）**：论文卡片（表）、知识点条目（`### K1 规范名｜别名: …｜英文: …`）、
   证据与边界（已报告 / 未报告 / 无法判断 / 材料冲突）、复用说明、运行状态。各模式要求见下表，写法见 `references/method.md`。

6. **脚本核验，修到 0 error（2–3 次）**
   ```
   python3 $SKILL_DIR/scripts/check_notes.py /app/work/notes.md --paper /app/work/paper/paper.json --report /app/work/anchor_report.json
   python3 $SKILL_DIR/scripts/locate.py "记得但不记得在哪页的原文片段" --paper /app/work/paper/paper.json
   ```
   `ERROR` 清零（锚点找不到 → locate 找正确页码或改逐字引文；章节未覆盖 → 补写；顺序错 → 按页码重排）。
   打印的"章节覆盖"表（原文章节 → 笔记位置 → 锚点数）和"检查项 ✓/✗"就是可核验记录。

7. **组装结果并落盘（2 次）**
   ```
   python3 $SKILL_DIR/scripts/notes_to_json.py /app/work/notes.md --out /app/work/notes.json --paper /app/work/paper/paper.json
   ```
   更新 `/app/work/fields.md`（每个契约字段有值，证据用 `[{claim, location, page, quote}]`，数字必须出现在引文里），然后
   ```
   python3 $SKILL_DIR/scripts/build_result.py --case /input/case.json --fields /app/work/fields.md --notes /app/work/notes.md --notes-json /app/work/notes.json --report /app/work/anchor_report.json --paper /app/work/paper/paper.json --structure /app/work/paper/structure.json --source "<pdf>" --reason "<原因>" --out /app/output/result.json && cp /app/work/notes.md /app/work/notes.json /app/work/fields.md /app/work/anchor_report.json /app/output/ && mkdir -p /app/output/evidence && cp /app/work/paper/paper.txt /app/work/paper/structure.txt /app/output/evidence/ && ls -la /app/output
   ```
   脚本自动加入：`parse_status`（文档能否读）、`verification`（实际执行的检查项 pass/fail）、`document_structure`、
   `evidence_check`（锚点数、章节覆盖表）、`uncertainties`、`sources`。**状态由校验决定**：必填缺失 / 类型错 / 锚点 error 时写"成功"会被降为"部分完成"。

## Validation（全部通过才写成功）

| # | 检查 | 怎么查 |
|---|---|---|
| 1 | 契约每个必填字段有值、类型/枚举正确 | build_result 表格无 ✗，退出码 0 |
| 2 | 锚点全部可定位，关键结论 ≥ 8 条逐字引文 | check_notes `anchor_resolution`、`verbatim_quotes` ✓ |
| 3 | 章节覆盖：论文每个主要章节在笔记里都有对应节与 ≥1 锚点，顺序一致 | check_notes 覆盖表无 ✗，`section_coverage`/`section_order` ✓ |
| 4 | 研究问题、数据、方法条件、发现、结论、前提、局限都在卡片里 | 人工对照卡片 8 字段 |
| 5 | 答案里的数字能追溯到引文/原文 | check_notes `number_trace` ✓；换算/推算有标注 |
| 6 | 已报告 / 未报告 / 无法判断 三类边界都写了 | check_notes `evidence_boundaries` ✓ |
| 7 | 状态诚实：`parse_status` 与案例状态分开；有未读页/未核图表/冲突 → 部分完成并写原因 | 看 `status_reason` 与 `handoff` |

## Failure modes

| 症状 | 动作 |
|---|---|
| 第 N 页字符数 <40（扫描/图片页） | 已带 `--ocr`；仍空的页渲染读图、数值标 `[?]`，状态"部分完成：p.N 仅视觉读取" |
| 解析失败（加密/损坏/无文字层） | 看打印的后端错误；`pdftotext -layout` 手动试一次；仍失败 → parse_status=failed，状态"失败"写原因，不编造 |
| 双栏错序 | extract 已按栏排序；仍乱则按栏手动读 paper.txt 并在"解析"行说明 |
| 公式/上下标拆行 | 以渲染页为准，转述并标 `【p.N 式(k)】`，归"需人工确认" |
| 篇幅 >40 页 | 先读摘要/引言/结果/讨论/结论，方法与附录按需；未读页列入状态 |
| 契约字段找不到或很奇怪 | 用默认字段集（answer/evidence/not_reported/uncertainties/status），按字段说明填，不按名字猜；状态里说明 |
| 时间/调用快耗尽 | 停止阅读，执行第 7 步；status_reason 写清未读章节与已完成的检查 |
| 非论文材料（报告/数据说明/网页） | 仍按其标题层级做骨架，不套"方法/结果"；状态里说明材料类型 |

## 任务模式差异

| 模式 | 第 1 节 | 必须有 | 可省 |
|---|---|---|---|
| 总结 summary | 一句话总结 | 章节总结、论证链、论文卡片、知识点、边界 | — |
| 问答 qa | **答案**（先直接答案，再适用范围） | 骨架表（章节→目的→与问题关系）、每条主张的证据链、边界 | 完整章节总结、卡片 |
| 核验 verify | **结论**（支持/矛盾/未报告 + 置信度） | 对方主张逐条拆解、每条的原文证据、边界 | 完整章节总结 |
| 翻译 translate | 译文（按原文段落编号对齐） | 术语表（原文→译名→出处）、边界 | 章节总结 |
| 提取 extract | 提取结果（字段来自 task.md） | 每个值的出处锚点、边界 | 章节总结 |

问答/核验同样先读骨架；答案里每个数字、每个因果判断都要有锚点；"原文未报告"与"无法判断"分开写。

## 硬规则

1. 不编造：没写的写"未报告"，判断不了的写"无法判断"并说缺什么；不存在的锚点比没有锚点更糟。
2. 章节即骨架：原文章节顺序、标题、论证顺序就是笔记顺序，不套通用摘要模板。
3. 每条结论旁写让它成立的条件（任务、数据规模、硬件、超参、假设）。
4. 单一来源：notes.md → notes.json → result.json 由脚本生成，不手改 JSON。
5. 术语一致：同一概念一个规范名，别名/缩写在知识点条目登记。
6. 两套状态：`parse_status`（ok/partial/failed，脚本判定）与案例状态（成功/部分完成/无法判断/拒答/失败 + 原因）。

## 调用预算

64 次模型请求 / 900 s / 单次回复 16k token（含推理）。本流程 15–22 次：读 4–6 次、写 5–7 次、脚本 6–8 次。
读 paper.txt 每次 ≤ 30k 字符；写 notes.md 每次 ≤ 3000 token；至少留 10 次给核验与组装。

## 文件

- `SKILL.md`；`references/fields.md`（笔记格式、锚点语法、字段字典）、`references/method.md`（阅读与写法）、
  `references/output-contract.md`（case.json 读法、fields.md、状态规则）、`references/edge-cases.md`（异常与降级）
- `scripts/extract_pdf.py`（4 后端 + OCR，输出 paper/txt/headings/structure）、`check_notes.py`（锚点/数值/结构/覆盖核验，输出检查项）、
  `notes_to_json.py`、`build_result.py`（按契约组装，含状态降级与核验记录）、`locate.py`、`render_pages.py`、`paperlib.py`、`requirements.txt`
- `templates/`：`example_notes.md`（真实论文范例，105 锚点全部通过）、`example_qa.md`（30 锚点）、`notes_template.md`、`qa_template.md`、`fields_template.md`
- `README.md`：安装、依赖、调用示例、自查方法
