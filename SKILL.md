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

预算 64 次模型请求 / 900 秒，但推理模型每次请求（含思考）通常要 30–90 秒，**实际只能做 10–14 次**。
每步末尾看剩余时间（`date +%s` 对比 `START`）：**已用 > 480 s：停止读新内容，直接做第 6–7 步；> 700 s：只执行第 7 步的最终命令。**

核心做法：**每写一段笔记，就在同一条命令里运行 `finalize.py`**。它把当前 notes.md 变成完整的
`/app/output/result.json`（缺的契约字段自动从笔记映射），所以任何时刻超时，磁盘上都有一份字段齐全、状态诚实的结果。

```
SKILL_DIR=/skills/weekly-skill; [ -f "$SKILL_DIR/scripts/extract_pdf.py" ] || SKILL_DIR=$(dirname "$(find /skills /app /opt /root /home -name extract_pdf.py -path '*/scripts/*' 2>/dev/null | head -1)")/..
FIN="python3 $SKILL_DIR/scripts/finalize.py"      # 之后每条写入命令末尾加 ; $FIN（新 shell 里先重新执行这两行）
```

1. **读任务（1 次）**
   `START=$(date +%s); cat /input/task.md; echo ====; cat /input/case.json; echo ====; ls -la /input /app; find /input /app -maxdepth 3 -iname "*.pdf"`
   抄下：模式（总结/问答/翻译/提取/核验/结构化）、具体问题、case_id、契约字段（可能藏在任意层级，记下名字、类型、枚举）、PDF 路径。
   task.md 优先于 case.json；冲突时以 task.md 为准并在状态里说明。

2. **解析论文 + 占位结果（1 次）**
   `mkdir -p /app/work/paper /app/output && cd /app/work && python3 $SKILL_DIR/scripts/extract_pdf.py "<主文.pdf>" --out /app/work/paper --ocr; echo "exit=$?"; $FIN`
   产物：`paper.txt`（`=== p.N ===` 分页、`[N¶k]` 段落号、`[N 表k]` 表格文本）、`structure.txt`（章节树/题注/公式/参考文献，带页码）。
   后端依次 pdfplumber → PyMuPDF → pypdf → pdftotext，失败会打印原因。补充材料另跑到 `/app/work/si`，锚点用 `【SI p.N¶M "…"】`。
   **只读 paper.txt 里真实存在的文字**，不凭记忆写论文内容。

3. **读骨架，写第一段笔记（读 1 次 + 写 1 次）**
   `cat /app/work/paper/structure.txt; echo ====; sed -n '1,60p' /app/work/paper/paper.txt`
   按契约字段的**名字和说明**决定写什么：要"答案"先写答案，要"章节"先写章节骨架，要"卡片"先写卡片。
   新建 `/app/work/notes.md`：元信息三行（`- 元信息` 作者/标题、`- 解析` 文件/页数/解析器、`- 任务` 模式/问题/case_id）、
   一句话总结、论文卡片表（研究问题/数据/方法/条件/发现/结论/前提/局限）、证据与边界（已报告/未报告/无法判断）、运行状态。
   状态先写 `部分完成`。命令末尾 `; $FIN`。格式范例只看 `templates/example_notes.md` 前 60 行。

4. **分块读正文，边读边追加（读 2–3 次，写 2–3 次；每条命令末尾都 `; $FIN`）**
   `grep -n "=== p\." /app/work/paper/paper.txt` 取行号；每次 `sed -n 'a,bp'` 读 20–25k 字符（约 4–6 页）。
   `cat >> /app/work/notes.md <<'EOF' … EOF; $FIN`，每次追加 ≤ 2500 token。按原文章节顺序写，每节：目的 / 方法与条件 / 结果 / 结论 / 承接，
   **每条关键陈述后跟一个锚点**：

   ```
   【p.3¶4 "The encoder is composed of a stack of N = 6 identical layers"】   页+段+逐字引文（逐字复制 paper.txt，12 字以上，中间可省略用 …）
   【p.8 "achieves a BLEU score of 41.0"】                                       页+逐字引文（可）
   【p.6 表1】 【p.10 图3】 【p.4 式(1)】                                         图/表/公式（人工核对）
   ```
   页码一律用 PDF 页码；数值只抄原文，换算/推算的标 `(换算)`/`(推算)`；图表数值先看 `[N 表k]` 文本，缺失时
   `python3 $SKILL_DIR/scripts/render_pages.py <pdf> --pages 8 --out /app/work/pages` 渲染读图并标 `[?]`。
   写完章节后补：论证链、知识点条目（`### K1 规范名｜别名: …｜英文: …`）、复用说明。
   `$FIN` 输出里的 `ERROR` 行就是下一步要修的（锚点找不到、章节未覆盖、顺序错）；
   片段记错页时 `python3 $SKILL_DIR/scripts/locate.py "记得但不记得在哪页的原文片段" --paper /app/work/paper/paper.json`。

5. **补齐并修到 0 error（1–2 次）**：读 `$FIN` 打印的 ERROR/WARN 与"章节覆盖"缺失项，补写或改锚点。
   引文是否定句而陈述写成肯定会被 `negation_consistency` 标出，按原文改回。

6. **精修契约字段（可选，0–1 次）**：若时间充足，写 `/app/work/fields.md`（契约每个字段一节，写法见 `references/output-contract.md`），
   证据用 `[{claim, location, page, quote}]`，数字必须出现在引文里。没写的字段由 `finalize.py` 从 notes.md 按语义映射，并在 `verification` 标注 `autofilled_from_notes`。

7. **最终落盘（1 次）**
   `$FIN --status "<成功|部分完成>" --reason "<未读章节/未核图表；全部完成则留空>"`
   输出 `/app/output/`：`result.json`（case_id + 契约字段 + `verification` + `document_structure` + `evidence_check` + `run_stats`）、
   `notes.md`、`notes.json`、`anchor_report.json`、`evidence/paper.txt`、`evidence/structure.txt`。
   **状态由校验决定**：必填缺失 / 类型错 / 锚点 error 时写"成功"会被降为"部分完成"。最后 `ls -la /app/output`。

## Validation（全部通过才写成功）

| # | 检查 | 怎么查 |
|---|---|---|
| 1 | 契约每个必填字段有值、类型/枚举正确 | finalize 输出无 `✗ 缺失`/`PROBLEM`，退出码 0；`✓auto` 表示该字段由笔记自动映射 |
| 2 | 锚点全部可定位，关键结论 ≥ 8 条逐字引文 | `notes.anchor_resolution`、`notes.verbatim_quotes` ✓ |
| 3 | 章节覆盖：论文每个主要章节在笔记里都有对应节与 ≥1 锚点，顺序一致 | `notes.section_coverage`、`notes.section_order` ✓ |
| 4 | 研究问题、数据、方法条件、发现、结论、前提、局限都在卡片里 | 人工对照卡片 8 字段 |
| 5 | 答案里的数字能追溯到引文/原文 | `notes.number_trace` ✓；换算/推算有标注 |
| 6 | 已报告 / 未报告 / 无法判断 三类边界都写了 | `notes.evidence_boundaries` ✓ |
| 7 | 没有把原文的否定写成肯定 | `notes.negation_consistency` ✓（引文含否定词而陈述没有时会标出） |
| 8 | 状态诚实：`parse_status` 与案例状态分开；有未读页/未核图表/冲突 → 部分完成并写原因 | 看 `status_reason` 与 `handoff` |

## Failure modes

| 症状 | 动作 |
|---|---|
| 第 N 页字符数 <40（扫描/图片页） | 已带 `--ocr`；仍空的页渲染读图、数值标 `[?]`，状态"部分完成：p.N 仅视觉读取" |
| 解析失败（加密/损坏/无文字层） | 看打印的后端错误；`pdftotext -layout` 手动试一次；仍失败 → parse_status=failed，状态"失败"写原因，不编造 |
| 双栏错序 | extract 已按栏排序；仍乱则按栏手动读 paper.txt 并在"解析"行说明 |
| 公式/上下标拆行 | 以渲染页为准，转述并标 `【p.N 式(k)】`，归"需人工确认" |
| 篇幅 >40 页 | 先读摘要/引言/结果/讨论/结论，方法与附录按需；未读页列入状态 |
| 契约字段找不到或很奇怪 | 用默认字段集（answer/evidence/not_reported/uncertainties/status），按字段说明填，不按名字猜；状态里说明 |
| 时间/调用快耗尽 | 停止阅读，直接 `$FIN --status 部分完成 --reason "未读：…"`；已写的笔记都会进入结果 |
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
7. 先保交付再求精：第一段笔记写完就 `finalize`，之后的每次追加都让结果更完整，而不是最后一步才组装。

## 调用预算

64 次模型请求 / 900 s / 单次回复 16k token（含推理）。推理模型每次请求通常 30–90 秒，按 **10–14 次**规划：
读任务 1、解析 1、读骨架 1、写首段 1、读正文 2–3、追加 2–3、修补 1–2、最终落盘 1。
读 paper.txt 每次 ≤ 25k 字符；写 notes.md 每次 ≤ 2500 token；480 秒后不再读新内容。

## 文件

- `SKILL.md`；`references/fields.md`（笔记格式、锚点语法、字段字典）、`references/method.md`（阅读与写法）、
  `references/output-contract.md`（case.json 读法、fields.md、自动映射与状态规则）、`references/edge-cases.md`（异常与降级）
- `scripts/finalize.py`（一条命令：notes → 核验 → 按契约组装 → 拷贝证据）、`extract_pdf.py`（4 后端 + OCR）、
  `check_notes.py`（11 项检查，含否定一致性）、`notes_to_json.py`、`build_result.py`（契约组装、字段自动映射、状态降级）、
  `compare_notes.py`（基础输出 vs Skill 笔记的同口径对照）、`locate.py`、`render_pages.py`、`paperlib.py`、`requirements.txt`
- `templates/`：`example_notes.md`（真实论文范例，105 锚点全部通过、11/11 检查）、`example_qa.md`（30 锚点）、
  `baseline_summary_example.md`（通读摘要示意，用于对照演示）、`notes_template.md`、`qa_template.md`、`fields_template.md`
- `README.md`：安装、依赖、调用示例、自查方法、公平对照
