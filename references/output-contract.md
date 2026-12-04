# 读 case.json、写 fields.md、组装 result.json

## 1. case.json 里要找什么

`case.json` 的结构因案例而异，用递归查找，不要假设顶层字段名：

| 要找的 | 可能的键名 | 没找到时 |
|---|---|---|
| case_id | `case_id` / `caseId` / `input_id` / `instance_id` / `id` | 用 task.md 里的编号；都没有则写 `unknown` |
| 任务说明 | `task` / `instruction` / `prompt` / `question` / `description` | 以 task.md 为准 |
| 材料路径 | `material` / `paper` / `pdf` / `file` / `input` / `attachment` / `resources` | `find /input -iname "*.pdf"` |
| 输出契约 | `output_contract` / `outputContract` / `required_outputs` / `expected_outputs` / `contract` / `outputs` / `schema` | 用默认字段集 |

快速查看：

```bash
python3 - <<'EOF'
import json,re
c=json.load(open('/input/case.json'))
def walk(o,path=''):
    if isinstance(o,dict):
        for k,v in o.items():
            if re.search(r'contract|output|required|case_id|material|paper|pdf|file',k,re.I): print(path+'/'+k,'=',json.dumps(v,ensure_ascii=False)[:300])
            walk(v,path+'/'+k)
    elif isinstance(o,list):
        for i,v in enumerate(o[:5]): walk(v,f'{path}[{i}]')
walk(c)
EOF
```

`build_result.py` 内置同样的递归查找，并会把契约统一成 `{name, type, required, allowed}` 列表打印出来。

## 2. output_contract 的常见形态

- 字符串数组：`["answer", "evidence"]` → 都是必需的 string。
- 对象数组：`[{"name": "answer", "type": "string", "required": true, "description": "..."}]`
- 字典：`{"answer": {"type": "string"}, "status": {"enum": ["success", "partial"]}}`
- JSON Schema：`{"type": "object", "properties": {...}, "required": [...]}`

类型关键字：string/text、number/integer、boolean、array/list、object/dict、enum/allowed。

## 3. 从笔记到字段：先自动映射，再按需写 fields.md

`finalize.py` 组装时，**fields.md 没有给出的契约字段会自动从 notes.md / notes.json 按字段名和说明的语义取值**
（例如名字或说明含 evidence/证据 → 笔记里全部锚点整理成 `[{claim, location, page, quote, label}]`；
含 sections/章节 → 各节标题、起始页、正文、锚点数；含 card/研究问题/方法/局限 → 论文卡片表对应行；
含 knowledge/知识点 → 知识点条目；含 not_reported/未报告 → 边界块对应分类；含 uncertain → `[?]` 行与"不确定"块；
answer/结论 → "答案/结论/一句话"块；summary → "一句话总结"块）。自动映射的字段在字段表里标 `✓auto`，
并在 `verification` 里记一条 `contract.autofilled_from_notes`，说明内容来自笔记、未经逐字段改写。

时间充足时再写 fields.md 精修：每个字段一节，标题写成 `## field: <字段名>`（字段名必须与契约完全一致，含大小写）。
fields.md 里给了值的字段优先，不会被自动映射覆盖。

| 契约字段类型 | fields.md 写法 |
|---|---|
| string | 纯文本段落 |
| array of string | `- ` 列表 |
| array of object（如 evidence） | ```json 数组，每个元素带 claim / location / quote（quote 用笔记里已核验的引文） |
| object | ```json 对象 |
| number / boolean | 直接写 `0.95` / `true` |
| enum | 写枚举值之一（状态枚举由脚本映射：成功→success，部分完成→partial，无法判断→undetermined，拒绝→refused，失败→failed） |

常见字段的内容来源：

| 字段 | 来源 |
|---|---|
| answer / summary | 笔记第 0 节 |
| evidence / sources / citations | 第 2 节与第 5.1 节里的锚点，整理成 [{claim, location, quote}] |
| not_reported / limitations / boundaries | 第 5.2 + 5.3 + 5.4 节 |
| uncertainties | 第 7 节"不确定" |
| chapter_summaries / structure | 第 2 节各节的"结论"行（可用 notes.json 的 sections） |
| paper_card / metadata | 第 3 节卡片 |
| knowledge_points / glossary | 第 4 节（可用 notes.json 的 knowledge_points） |
| status / run_status | 第 7 节状态 |
| case_id | case.json |

## 4. 组装

日常只用一条命令（自动带上工作目录里的 notes.md / notes.json / anchor_report.json / fields.md / paper.json / structure.json）：

```bash
python3 $SKILL_DIR/scripts/finalize.py --case /input/case.json [--status "<状态>" --reason "<原因>"] [--pdf "<pdf>"]
```

需要单独控制参数时再直接调用：

```bash
python3 $SKILL_DIR/scripts/build_result.py --case /input/case.json --fields /app/work/fields.md \
  --notes /app/work/notes.md --notes-json /app/work/notes.json --report /app/work/anchor_report.json \
  --paper /app/work/paper/paper.json --source "<pdf>" --status "<状态>" --reason "<原因>" --out /app/output/result.json
```

脚本做的事：填齐契约字段（fields.md → 自动映射）；类型/枚举校验；补 case_id、status_reason、sources（含 sha256）、uncertainties、
evidence_check、run_stats、artifacts、handoff、generated_at；打印字段表。退出码 1 表示有必需字段缺失或类型错误——
文件仍会写出，但必须修好再结束。

契约没有的字段（信封）默认追加；若契约明确要求"只能有这些字段"（task.md 说明），加 `--no-envelope`（见脚本 -h）。

脚本自动加入、不要手写的字段：

| 字段 | 内容 | 来源 |
|---|---|---|
| `parse_status` | `{status: ok/partial/failed, detail}`：文档能不能读（空页、OCR 页、回退后端） | paper.json 的 stats |
| `verification` | `{checks_run, checks_failed, items:[{check, criterion, result: pass/fail, detail}]}`：实际执行了哪些检查 | anchor_report.json 的 `checks` + 契约字段/类型检查 |
| `document_structure` | 标题、作者、摘要、章节树（带页码）、图/表题注、公式编号、参考文献、页眉页脚 | `--structure paper/structure.json` |
| `evidence_check` | 锚点总数/通过数/带引文数、核对数值数、章节覆盖表、errors/warnings | anchor_report.json |
| `status_reason` | 校验未通过时自动写明"哪些检查失败，按规则降为部分完成" | 脚本 |

**状态由校验决定，不由乐观决定**：必填字段缺失、类型错误或 check_notes 有 error 时，fields.md 里写"成功"也会被降为"部分完成"。
案例状态（成功/部分完成/无法判断/拒绝/失败）与 `parse_status` 分开：解析完美不等于任务完成，解析部分失败也不等于无法回答。

## 5. 占位结果与增量更新

- 解析完立刻运行 `finalize.py`：没有 notes.md 时写占位结果（状态 partial，handoff 说明"阅读尚未开始"）。
- 之后**每追加一段笔记就重跑 `finalize.py`**：结果随笔记逐步变完整，中途超时也保留已写内容。
- 最后一次用 `--status` / `--reason` 如实收尾；fields.md 可选。

## 6. 状态判定规则（与 references/fields.md 第 7 节一致）

| 条件 | 状态 |
|---|---|
| 全部页可读、必需字段全填、check_notes 0 error、边界三类齐全、无未解决冲突 | 成功 |
| 有未读页 / OCR 页仅视觉读取 / 图表读数未核验 / 可选字段未填 / 冲突未解决 / 部分 WARN 未清 | 部分完成 |
| 材料可读但不足以回答问题 | 无法判断（写清缺什么） |
| 任务要求与材料范围冲突或要求编造 | 拒绝 |
| 材料无法解析 | 失败 |

状态值若契约用英文枚举，脚本自动映射；原因一行写清"读了什么、没读什么、核验结果、冲突"。
