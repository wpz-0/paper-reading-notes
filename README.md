# paper-reading-notes — 科研阅读：回答问题，也给出依据

一个可被 Agent 调用的 Skill：把真实论文变成与原文章节对齐、每条关键笔记可回链到页码/段落/图表、
可机读复用的结构化笔记，并按案例的 `output_contract` 交付 `result.json`（含 case_id、解析状态、核验记录、运行状态）。

## 用法（一次"给论文，出笔记"）

```bash
SKILL_DIR=/skills/weekly-skill                       # 本 Skill 的安装目录
# 1 解析：页码+段落编号、标题/书签、文档结构（标题/作者/摘要/章节树/题注/公式/参考文献/页眉页脚）
python3 $SKILL_DIR/scripts/extract_pdf.py paper.pdf --out work/paper --ocr
# 2 一条命令出结果（解析完即可运行：没有 notes.md 时写占位结果；有 notes.md 时自动 核验 → 转机读 → 按契约组装 → 拷贝证据）
python3 $SKILL_DIR/scripts/finalize.py --case input/case.json
# 3 按 SKILL.md 工作流读 work/paper/paper.txt，边读边往 work/notes.md 追加；每次追加后重跑第 2 步，result.json 始终反映最新笔记
# 4 （可选）写 work/fields.md 逐字段精修契约字段；没写的字段由 finalize 从 notes.md 按语义映射，并在 verification 标注
# 5 收尾：全部完成写"成功"，否则如实写原因
python3 $SKILL_DIR/scripts/finalize.py --case input/case.json --status 部分完成 --reason "附录 B 未读"
```

`finalize.py` 内部依次运行 `check_notes.py`（11 项检查：锚点回链、逐字引文、章节覆盖与顺序、知识点、边界三分类、数值溯源、
状态行、否定一致性）→ `notes_to_json.py` → `build_result.py`（契约字段 + 类型/枚举校验 + `parse_status` + `verification` +
`document_structure` + `evidence_check` + `run_stats`；校验不过时自动把"成功"降为"部分完成"）。三个脚本也可以单独调用。

输入：论文 PDF（或 txt/md）+ `/input/task.md` + `/input/case.json`。输出：`result.json`、`notes.md`、`notes.json`、
`anchor_report.json`、`evidence/paper.txt`、`evidence/structure.txt`（有 `fields.md` 时一并拷贝）。

## 公平对照（基础输出 vs Skill 笔记）

`compare_notes.py` 在**同一份解析结果**上比较两份笔记的可机器判定指标，用于验证加载 Skill 后的增益：

```bash
python3 scripts/compare_notes.py 基础Agent输出.md Skill笔记.md --paper work/paper/paper.json --json compare.json
```

| 指标 | 通读摘要示意 | Skill 笔记（范例） | 差值 |
|---|---|---|---|
| 二级章节数 | 0 | 8 | +8 |
| 陈述条数 / 带锚点比例 | 7 / 0% | 105 / 58.1% | +98 / +58.1 |
| 锚点总数 / 含逐字引文 / 可回到原文 | 0 / 0 / 0 | 105 / 43 / 105 | +105 / +43 / +105 |
| 论文卡片字段 | 0/8 | 7/8 | — |
| 知识点条目 | 0 | 4 | +4 |
| 边界三分类 | 0/3 | 3/3 | — |

上表是 `templates/baseline_summary_example.md`（手写的通读摘要示意，**不是模型运行结果**）与 `templates/example_notes.md`
在 arXiv:1706.03762 上的对照，只用于说明度量口径；正式的增益以平台在同一论文、同一解析、同一预算下运行的基础 Agent 与 Skill Agent 结果为准。
`result.json` 的 `run_stats` 记录"解析完成 → 结果落盘"的秒数与笔记规模，可作为效率对照的原始数据。

## 目录

- `SKILL.md` — Workflow（7 步，带时间检查点，每写一段就 finalize）、Validation（8 项）、Failure modes、模式差异、硬规则、调用预算
- `references/` — `fields.md`（笔记格式/锚点语法/字段字典）、`method.md`（阅读与写作方法）、
  `output-contract.md`（case.json/fields.md/自动映射/状态规则）、`edge-cases.md`（异常与降级）
- `scripts/` — `finalize.py`（一键组装）、`extract_pdf.py`（4 后端 + OCR）、`check_notes.py`（11 项核验）、`notes_to_json.py`、
  `build_result.py`（按契约组装、字段自动映射、状态降级）、`compare_notes.py`（同口径对照）、`locate.py`、`render_pages.py`、`paperlib.py`、`requirements.txt`
- `templates/` — 总结范例（真实论文 arXiv:1706.03762，105 个锚点全部核验通过、11/11 检查通过）、问答范例（30 锚点）、
  通读摘要示意（对照用）、总结/问答骨架、字段映射骨架

## 依赖

Python ≥3.9。解析后端依次尝试 pdfplumber → PyMuPDF → pypdf → pdftotext（poppler），任一可用即可；缺依赖自动回退并打印原因。
可选：tesseract（扫描件 OCR，含 chi_sim）、pypdfium2/poppler（渲染页面读图）、rapidfuzz（模糊匹配加速）。

## 自查

```bash
python3 scripts/extract_pdf.py <paper.pdf> --out /tmp/p && \
python3 scripts/check_notes.py templates/example_notes.md --paper /tmp/p/paper.json   # 对同一篇论文应为 105/105、0 error
```

## 适用范围与限制

- 页码基准是 PDF 页码；印刷页码偏移写在笔记"解析"行。
- 作者行由启发式识别，结果里标"需人工确认"；图表读数与公式只做定位，需要时渲染页面人工确认。
- 补充材料单独解析，其锚点（`【SI p.N …】`）不经脚本核验。
- 本 Skill 不替读者下结论：原文未报告、无法判断、材料冲突的内容按类别明示。

## 维护

修改笔记格式时同步改 `check_notes.py` 与 `notes_to_json.py`，并用 `templates/example_notes.md` 回归。
更新方法说明时保持 `references/method.md` 与 `SKILL.md` 的硬规则一致。
