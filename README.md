# paper-reading-notes — 科研阅读：回答问题，也给出依据

一个可被 Agent 调用的 Skill：把真实论文变成与原文章节对齐、每条关键笔记可回链到页码/段落/图表、
可机读复用的结构化笔记，并按案例的 `output_contract` 交付 `result.json`（含 case_id、解析状态、核验记录、运行状态）。

## 用法（一次"给论文，出笔记"）

```bash
SKILL_DIR=/skills/weekly-skill                       # 本 Skill 的安装目录
# 1 解析：页码+段落编号、标题/书签、文档结构（标题/作者/摘要/章节树/题注/公式/参考文献/页眉页脚）
python3 $SKILL_DIR/scripts/extract_pdf.py paper.pdf --out work/paper --ocr
# 2 先写占位结果（中途超时也有一份诚实的 partial）
python3 $SKILL_DIR/scripts/build_result.py --case input/case.json --out output/result.json --placeholder
# 3 按 SKILL.md 工作流读 work/paper/paper.txt，边读边写 work/notes.md（格式见 references/fields.md，范例见 templates/）
# 4 核验：锚点逐字回链、章节覆盖与顺序、数值溯源、边界三分类 → 10 项检查 pass/fail
python3 $SKILL_DIR/scripts/check_notes.py work/notes.md --paper work/paper/paper.json --report work/anchor_report.json
# 5 转机读
python3 $SKILL_DIR/scripts/notes_to_json.py work/notes.md --out work/notes.json --paper work/paper/paper.json
# 6 组装：按契约字段 + parse_status + verification + document_structure + evidence_check；校验不过时自动把"成功"降为"部分完成"
python3 $SKILL_DIR/scripts/build_result.py --case input/case.json --fields work/fields.md --notes work/notes.md \
   --notes-json work/notes.json --report work/anchor_report.json --paper work/paper/paper.json \
   --structure work/paper/structure.json --source paper.pdf --out output/result.json
```

输入：论文 PDF（或 txt/md）+ `/input/task.md` + `/input/case.json`。输出：`result.json`、`notes.md`、`notes.json`、
`fields.md`、`anchor_report.json`、`evidence/paper.txt`、`evidence/structure.txt`。

## 目录

- `SKILL.md` — Workflow（7 步，带时间检查点）、Validation（7 项）、Failure modes、模式差异、硬规则、调用预算
- `references/` — `fields.md`（笔记格式/锚点语法/字段字典）、`method.md`（阅读与写作方法）、
  `output-contract.md`（case.json/fields.md/result.json/状态规则）、`edge-cases.md`（异常与降级）
- `scripts/` — `extract_pdf.py`（4 后端 + OCR）、`check_notes.py`（核验，输出检查项）、`notes_to_json.py`、
  `build_result.py`（按契约组装、状态降级、核验记录）、`locate.py`、`render_pages.py`、`paperlib.py`、`requirements.txt`
- `templates/` — 总结范例（真实论文 arXiv:1706.03762，105 个锚点全部核验通过、10/10 检查通过）、问答范例（30 锚点）、
  总结/问答骨架、字段映射骨架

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
