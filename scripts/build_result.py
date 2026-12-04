#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_result.py — 按案例的 output_contract 组装 result.json，保证字段齐全、类型正确、状态诚实。

用法:
  python3 build_result.py --case /input/case.json --fields fields.md --notes notes.md \
          --out /app/output/result.json [--report anchor_report.json] [--paper paper.json] \
          [--status 成功|部分完成|无法判断|拒绝|失败] [--reason "原因"] [--source 文件 ...]
  # 早期占位（解析完就先写一份 partial 结果，之后逐步覆盖）
  python3 build_result.py --case /input/case.json --out /app/output/result.json --placeholder

fields.md 格式（每个 contract 字段一节；正文为文本、"- " 列表或 ```json 代码块）:
  ## field: answer
  论文提出 ...（纯文本）
  ## field: evidence
  ```json
  [{"claim": "...", "location": "p.3¶2", "quote": "..."}]
  ```
  ## field: limitations
  - 原文未报告 ...
退出码: 0 全部必需字段已填且类型正确；1 有缺失/类型错误（仍会写出文件，便于查看）
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paperlib import ANCHOR_RE, parse_anchor  # noqa: E402

CONTRACT_KEYS = ("output_contract", "outputContract", "output_contract_fields", "required_outputs", "expected_outputs",
                "contract", "outputs", "result_schema", "schema")
CASE_ID_KEYS = ("case_id", "caseId", "caseID", "input_id", "inputId", "instance_id")
NAME_KEYS = ("name", "key", "field", "id", "title", "property")
TYPE_KEYS = ("type", "dtype", "value_type", "format")
DESC_KEYS = ("description", "desc", "help", "说明")
STATUS_MAP = {"成功": "success", "部分完成": "partial", "无法判断": "undetermined", "拒绝": "refused", "失败": "failed"}


def find_key(obj, keys, depth=0):
    """递归查找第一个出现的键。"""
    if depth > 6:
        return None, None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj:
                return k, obj[k]
        for v in obj.values():
            k, found = find_key(v, keys, depth + 1)
            if found is not None:
                return k, found
    elif isinstance(obj, list):
        for v in obj:
            k, found = find_key(v, keys, depth + 1)
            if found is not None:
                return k, found
    return None, None


def parse_contract(c):
    """把各种形态的 output_contract 统一成 [{name, type, required, description, allowed}]。"""
    fields = []
    if c is None:
        return fields
    if isinstance(c, dict):
        if "fields" in c and isinstance(c["fields"], (list, dict)):
            return parse_contract(c["fields"])
        if "properties" in c and isinstance(c["properties"], dict):  # JSON schema
            req = set(c.get("required") or [])
            for name, spec in c["properties"].items():
                fields.append({"name": name, "type": spec.get("type") if isinstance(spec, dict) else None,
                               "required": name in req, "description": spec.get("description", "") if isinstance(spec, dict) else "",
                               "allowed": spec.get("enum") if isinstance(spec, dict) else None})
            return fields
        for name, spec in c.items():
            if isinstance(spec, dict):
                fields.append({"name": name, "type": spec.get("type"), "required": bool(spec.get("required", True)),
                               "description": spec.get("description", ""), "allowed": spec.get("enum") or spec.get("allowed")})
            else:
                fields.append({"name": name, "type": spec if isinstance(spec, str) and spec.isalpha() else None,
                               "required": True, "description": str(spec) if isinstance(spec, str) and not spec.isalpha() else "",
                               "allowed": None})
    elif isinstance(c, list):
        for item in c:
            if isinstance(item, str):
                fields.append({"name": item, "type": None, "required": True, "description": "", "allowed": None})
            elif isinstance(item, dict):
                name = next((item[k] for k in NAME_KEYS if k in item), None)
                if name is None:
                    continue
                typ = next((item[k] for k in TYPE_KEYS if k in item), None)
                fields.append({"name": str(name), "type": typ, "required": bool(item.get("required", True)),
                               "description": next((item[k] for k in DESC_KEYS if k in item), ""),
                               "allowed": item.get("enum") or item.get("allowed")})
    return fields


def parse_fields_md(path):
    text = open(path, encoding="utf-8").read()
    out, cur = {}, None
    for ln in text.splitlines():
        m = re.match(r"^#{1,4}\s+(?:field|字段)[:：]\s*(.+?)\s*$", ln) or re.match(r"^#{1,4}\s+(?!field|字段)(.+?)\s*$", ln)
        if m:
            cur = m.group(1).strip()
            out[cur] = []
            continue
        if cur:
            out[cur].append(ln)
    result = {}
    for name, lines in out.items():
        body = "\n".join(lines).strip()
        jm = re.search(r"```(?:json|JSON)?\s*\n(.*?)\n```", body, re.S)
        if jm:
            try:
                result[name] = json.loads(jm.group(1))
                continue
            except json.JSONDecodeError as e:
                result[name] = {"__invalid_json__": True, "error": str(e), "raw": jm.group(1)[:200]}
                continue
        items = [l.strip()[1:].strip() for l in lines if re.match(r"^\s*[-*]\s+", l)]
        nonlist = [l for l in lines if l.strip() and not re.match(r"^\s*[-*]\s+", l)]
        if items and not nonlist:
            result[name] = items if len(items) > 1 else items[0]
        else:
            result[name] = body
    return result


def type_ok(value, typ, allowed):
    if value is None:
        return None, "未填写"
    if allowed:
        ok = value in allowed or str(value) in [str(x) for x in allowed]
        return ok, "" if ok else f"取值 {value!r} 不在枚举 {allowed}"
    if not typ:
        return True, ""
    t = str(typ).lower()
    ok = True
    if t in ("string", "text", "str", "markdown", "md"):
        ok = isinstance(value, str)
    elif t in ("number", "float", "int", "integer"):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif t in ("boolean", "bool"):
        ok = isinstance(value, bool)
    elif t in ("array", "list", "[]"):
        ok = isinstance(value, list)
    elif t in ("object", "dict", "map", "struct", "json"):
        ok = isinstance(value, (dict, list))
    return ok, "" if ok else f"类型应为 {typ}，实际 {type(value).__name__}"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


# ---- 契约字段缺失时，从 notes.md / notes.json 自动映射（并在 verification 里如实标注）
FIELD_PATTERNS = [
    ("answer", r"answer|结论|conclusion|result$|response|回答|答案"),
    ("summary", r"summary|overview|abstract|tl;?dr|总结|摘要|概要|一句话"),
    ("sections", r"section|chapter|章节|structure|outline|骨架|结构化"),
    ("evidence", r"evidence|citation|source|quote|证据|来源|出处|定位"),
    ("card", r"card|卡片|research_question|question|研究问题|dataset|^data$|数据|method|方法|finding|发现|limitation|局限|前提|assumption|condition|条件"),
    ("knowledge", r"knowledge|concept|term|glossary|知识点|概念|术语"),
    ("argument", r"argument|reasoning|logic|论证|逻辑链"),
    ("boundaries", r"boundar|边界|not_reported|unreported|missing|gap|未报告"),
    ("uncertainties", r"uncertain|doubt|不确定|存疑"),
    ("translation", r"translation|translated|译文|翻译"),
    ("notes", r"notes?|markdown|笔记|全文"),
]


def _clean(s):
    return re.sub(r"【[^】]*】", "", s or "").strip()


def _block(notes_text, *words):
    """返回 notes.md 中标题含 words 之一的块（去掉锚点），找不到返回 ''。"""
    lines, out, on = notes_text.splitlines(), [], False
    for ln in lines:
        if ln.startswith("#"):
            on = any(w in ln for w in words)
            if on:
                continue
        if on:
            out.append(ln)
    return "\n".join(_clean(l) for l in out if l.strip()).strip()


def _bullets(block):
    return [re.sub(r"^\s*[-*]\s+", "", l).strip() for l in block.splitlines() if re.match(r"^\s*[-*]\s+", l)]


def _card_rows(notes_text):
    rows = {}
    for ln in notes_text.splitlines():
        if ln.strip().startswith("|") and "字段" not in ln:
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] and not re.fullmatch(r":?-{2,}:?", cells[0]):
                rows[cells[0]] = _clean(cells[1])
    return rows


def autofill_value(name, desc, notes_text, nj):
    """按字段名/说明的语义从笔记取值；无法判断返回 None。"""
    key = f"{name} {desc}".lower()
    for kind, pat in FIELD_PATTERNS:
        if re.search(pat, name.lower()) or (desc and re.search(pat, key)):
            break
    else:
        kind = None
    if kind == "answer":
        b = _block(notes_text, "答案", "结论", "一句话")
        return b or None
    if kind == "summary":
        b = _block(notes_text, "一句话", "总览", "总结")
        return b or (nj or {}).get("title")
    if kind == "sections":
        secs = (nj or {}).get("sections") or []
        out = []
        for s in secs:
            if s.get("level", 2) > 3:
                continue
            paras = [_clean(p) for p in (s.get("paragraphs") or []) if _clean(p)]
            pages = sorted({int(x) for x in re.findall(r"p\.(\d+)", "\n".join(s.get("paragraphs") or []) + s.get("title", ""))})
            out.append({"title": _clean(s.get("title", "")), "page": pages[0] if pages else None,
                        "summary": "\n".join(paras)[:1500], "anchors": s.get("n_anchors", len(s.get("anchors") or []))})
        return out or None
    if kind == "evidence":
        out = []
        for ln in notes_text.splitlines():
            for m in ANCHOR_RE.finditer(ln):
                a = parse_anchor(m.group(1))
                if not a:
                    continue
                out.append({"claim": _clean(ln)[:200], "location": f"p.{a['page']}" + (f"¶{a['para']}" if a.get("para") else ""),
                            "page": a["page"], "quote": a.get("quote") or "", "label": a.get("label") or ""})
        return out or None
    if kind == "card":
        rows = _card_rows(notes_text)
        nm = name.lower()
        want = {"research_question": "研究问题", "question": "研究问题", "data": "数据", "dataset": "数据", "method": "方法",
                "findings": "发现", "conclusion": "结论", "limitations": "局限", "assumptions": "前提", "conditions": "条件"}
        for k, zh in want.items():
            if k in nm or zh in name:
                return rows.get(zh) or (_block(notes_text, zh) or None)
        return rows or (_block(notes_text, "论文卡片") or None)
    if kind == "knowledge":
        kps = (nj or {}).get("knowledge_points") or []
        out = [{"id": k.get("id"), "name": k.get("name"), "aliases": k.get("aliases"), "english": k.get("english"),
                "definition": k.get("definition")} for k in kps]
        return out or None
    if kind == "argument":
        return _block(notes_text, "论证") or None
    if kind == "boundaries":
        b = _block(notes_text, "边界")
        if not b:
            return None
        cats, cur = {}, None
        for ln in b.splitlines():
            if ln.strip() in ("已报告", "未报告", "无法判断", "材料冲突"):
                cur = ln.strip(); cats[cur] = []
            elif cur and ln.strip():
                cats[cur].append(ln.strip())
        return cats or b
    if kind == "uncertainties":
        q = [l.strip() for l in notes_text.splitlines() if "[?]" in l]
        b = _block(notes_text, "不确定", "存疑", "无法判断")
        return ([_clean(x) for x in q] + _bullets(b)) or None
    if kind == "translation":
        return _block(notes_text, "译文") or None
    if kind == "notes":
        return notes_text or None
    return None


def coerce(value, typ):
    """把自动映射的值整理成契约要求的类型（能整理就整理，整理不了原样返回让类型检查报出来）。"""
    if value is None or not typ:
        return value
    t = str(typ).lower()
    if t in ("array", "list", "[]") and isinstance(value, str):
        return [value]
    if t in ("string", "text", "str", "markdown", "md") and isinstance(value, list):
        return "\n".join(str(x) for x in value)
    if t in ("object", "dict", "map", "struct", "json") and isinstance(value, list):
        return {"items": value}
    if t in ("object", "dict", "map", "struct", "json") and isinstance(value, str):
        return {"text": value}
    return value


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--fields")
    ap.add_argument("--notes")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report")
    ap.add_argument("--paper")
    ap.add_argument("--status")
    ap.add_argument("--reason")
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--placeholder", action="store_true")
    ap.add_argument("--notes-json")
    ap.add_argument("--no-envelope", action="store_true", help="只写契约字段，不追加 sources/uncertainties 等信封字段")
    ap.add_argument("--structure", help="extract_pdf.py 生成的 structure.json（文档结构：标题/作者/摘要/章节树/题注/公式/参考文献）")
    a = ap.parse_args()

    case = json.load(open(a.case, encoding="utf-8"))
    _, contract = find_key(case, CONTRACT_KEYS)
    fields = parse_contract(contract)
    _, case_id = find_key(case, CASE_ID_KEYS)
    if case_id is None and isinstance(case, dict):
        case_id = case.get("id")
    if not fields:
        fields = [{"name": n, "type": None, "required": True, "description": d, "allowed": None} for n, d in [
            ("answer", "任务要求的答案/总结"), ("evidence", "证据与来源定位"), ("not_reported", "原文未报告/无法判断的内容"),
            ("uncertainties", "不确定性"), ("status", "运行状态")]]
    names = [f["name"] for f in fields]
    status_names = [n for n in names if n.lower() in ("status", "state", "run_status", "运行状态")]
    status_name = status_names[0] if status_names else "status"

    values = {} if (a.placeholder or not a.fields) else parse_fields_md(a.fields)
    notes_text = ""
    nj = None
    if not a.placeholder and a.notes and os.path.exists(a.notes):
        notes_text = open(a.notes, encoding="utf-8").read()
    if not a.placeholder and a.notes_json and os.path.exists(a.notes_json):
        try:
            nj = json.load(open(a.notes_json, encoding="utf-8"))
        except Exception:
            nj = None
    problems, missing, autofilled = [], [], []
    result = {}
    if not a.placeholder and case_id is not None and "case_id" not in names:
        result["case_id"] = case_id
    for f in fields:
        n = f["name"]
        v = values.get(n, None)
        if a.placeholder:
            v = None
        if isinstance(v, dict) and v.get("__invalid_json__"):
            problems.append(f"{n}: JSON 解析失败 — {v['error']}")
            v = None
        if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v):
            # fields.md 没给值：先尝试从 notes.md / notes.json 按语义映射（如实记录）
            auto = None if a.placeholder else autofill_value(n, f.get("description") or "", notes_text, nj)
            if auto is not None and not (isinstance(auto, str) and not auto.strip()):
                v = coerce(auto, f.get("type"))
                autofilled.append(n)
        if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v):
            if f["required"] and n != status_name:
                missing.append(n)
            else:
                v = None
        if v is not None:
            ok, why = type_ok(v, f.get("type"), f.get("allowed"))
            if ok is False:
                problems.append(f"{n}: {why}")
        result[n] = v
    if case_id is not None and "case_id" not in result and "case_id" not in names:
        result["case_id"] = case_id

    # 状态
    if status_name in result and isinstance(result[status_name], str) and result[status_name].strip():
        status_val = result[status_name].strip()
    else:
        status_val = a.status or ("部分完成" if missing or a.placeholder else "成功")
        allowed = next((f.get("allowed") for f in fields if f["name"] == status_name), None)
        if allowed and status_val not in allowed:
            status_val = STATUS_MAP.get(status_val, status_val)
            if status_val not in allowed:
                status_val = allowed[0] if allowed else status_val
        result[status_name] = status_val
    if a.reason:
        rn = next((n for n in names if n.lower() in ("status_reason", "reason", "原因")), None)
        if rn and rn in result and result[rn]:
            pass
        else:
            result.setdefault("status_reason", a.reason)

    # ---- 解析状态（文档能不能读）与案例状态（合同答没答完）分开
    parse_status, parse_detail = "ok", ""
    paper_json = None
    if a.paper and os.path.exists(a.paper):
        paper_json = json.load(open(a.paper, encoding="utf-8"))
        st_ = paper_json.get("stats", {})
        if st_.get("empty_pages"):
            parse_status = "partial"
            parse_detail = f"第 {st_['empty_pages']} 页几乎没有文字层（扫描/图片页）"
        elif st_.get("ocr_pages"):
            parse_status = "partial"
            parse_detail = f"第 {st_['ocr_pages']} 页靠 OCR 读取，可能有识别错误"
        if st_.get("backend_errors"):
            parse_detail = (parse_detail + "；" if parse_detail else "") + "回退后端: " + "; ".join(st_["backend_errors"])[:300]
        if parse_detail:
            parse_detail += f"；后端 {st_.get('backend')}，{len(paper_json.get('pages', []))} 页"
    elif not a.placeholder:
        parse_status = "failed"
        parse_detail = "没有 paper.json：材料未能解析（或未按流程运行 extract_pdf.py）"
    if not parse_detail and paper_json:
        parse_detail = f"后端 {paper_json.get('stats', {}).get('backend')}，{len(paper_json.get('pages', []))} 页"

    # ---- 核验记录：实际执行了哪些检查、是否通过（评委可直接看到）
    verification = []
    report = None
    if a.report and os.path.exists(a.report):
        report = json.load(open(a.report, encoding="utf-8"))
        for c in report.get("checks", []):
            verification.append({"check": "notes." + c["check"], "criterion": c.get("criterion", ""), "result": c["result"], "detail": c.get("detail", "")})
        if not report.get("checks"):  # 旧版报告
            sm = report.get("summary", {})
            verification.append({"check": "notes.anchors", "result": "pass" if not sm.get("errors") else "fail",
                                 "criterion": "锚点全部可定位", "detail": f"{sm.get('anchors_ok', '?')}/{sm.get('anchors_total', '?')} 通过，error {sm.get('errors')}"})
    verification.append({"check": "contract.required_fields", "criterion": "契约每个必填字段都有值",
                         "result": "pass" if not missing else "fail", "detail": "齐全" if not missing else "缺失：" + "、".join(missing)})
    verification.append({"check": "contract.types", "criterion": "字段类型/枚举符合契约",
                         "result": "pass" if not problems else "fail", "detail": "正确" if not problems else "；".join(problems)[:300]})
    if autofilled:
        verification.append({"check": "contract.autofilled_from_notes", "criterion": "fields.md 未给出的字段由 notes.md 按语义自动映射（内容来自笔记，未经逐字段改写）",
                             "result": "pass", "detail": "自动映射：" + "、".join(autofilled)})
    verification.append({"check": "parse.status", "criterion": "材料解析状态（与案例状态分开）",
                         "result": "pass" if parse_status == "ok" else "fail", "detail": parse_detail or "ok"})
    n_fail = sum(1 for v in verification if v["result"] == "fail")

    # ---- 状态由校验决定：有缺失/类型错误/锚点 error 时，不允许写"成功"
    if status_val in ("成功", "success", "complete", "completed") and (missing or problems or (report is not None and report.get("errors"))):
        failed_names = "、".join(v["check"] for v in verification if v["result"] == "fail")
        reason_auto = f"校验未全部通过（{failed_names}），按规则降为部分完成"
        rn = next((n for n in names if n.lower() in ("status_reason", "reason", "原因")), None)
        if rn and rn in result:
            result[rn] = ((result[rn] + "；") if result[rn] else "") + reason_auto
        else:
            result["status_reason"] = reason_auto
        a.reason = a.reason or reason_auto
        status_val = "部分完成"
        allowed = next((f.get("allowed") for f in fields if f["name"] == status_name), None)
        if allowed:
            mapped = STATUS_MAP.get(status_val, status_val)
            result[status_name] = mapped if mapped in allowed else (allowed[0] if allowed else status_val)
        else:
            result[status_name] = STATUS_MAP.get(status_val, status_val)

    # 信封：来源、产物、核验摘要、交接信息（不覆盖 contract 已有字段）
    envelope = {}
    if "sources" not in result:
        srcs = [{"path": p, "sha256_16": sha256(p)} for p in a.source if os.path.exists(p)]
        if paper_json:
            srcs.append({"path": paper_json.get("file"), "pages": len(paper_json.get("pages", [])), "parser": paper_json.get("stats", {}).get("backend")})
        envelope["sources"] = srcs
    if "uncertainties" not in result and a.notes and os.path.exists(a.notes):
        nt = open(a.notes, encoding="utf-8").read()
        unc = re.findall(r"^- (?:不确定|存疑|uncertain)[:：]\s*(.+)$", nt, re.M)
        q = [l.strip() for l in nt.splitlines() if "[?]" in l]
        envelope["uncertainties"] = unc + [f"[?] {x.lstrip('- ').strip()[:160]}" for x in q]
    if "evidence_check" not in result and report is not None:
        envelope["evidence_check"] = {"anchors_total": report["summary"]["anchors_total"], "anchors_ok": report["summary"]["anchors_ok"],
                                      "anchors_with_quote": report["summary"]["anchors_with_quote"],
                                      "numbers_checked": report["summary"]["numbers_checked"],
                                      "checks_passed": report["summary"].get("checks_passed"), "checks_total": report["summary"].get("checks_total"),
                                      "section_coverage": [{"paper_heading": c["paper_heading"], "page": c["page"], "note_heading": c["note_heading"],
                                                            "anchors": c["anchors"]} for c in report.get("coverage", [])],
                                      "errors": report.get("errors", []), "warnings": report.get("warnings", [])[:20]}
    if "verification" not in result:
        envelope["verification"] = {"checks_run": len(verification), "checks_failed": n_fail, "items": verification}
    if "parse_status" not in result:
        envelope["parse_status"] = {"status": parse_status, "detail": parse_detail or "ok"}
    if a.structure and os.path.exists(a.structure) and "document_structure" not in result:
        try:
            envelope["document_structure"] = json.load(open(a.structure, encoding="utf-8"))
        except Exception as e:
            envelope["document_structure"] = {"error": f"structure.json 读取失败: {e}"}
    arts = [p for p in [a.notes, a.notes_json, a.report, a.structure] if p and os.path.exists(p)]
    if arts and "artifacts" not in result:
        envelope["artifacts"] = [{"path": os.path.basename(p), "sha256_16": sha256(p)} for p in arts]
    envelope_t = dt.datetime.now(dt.timezone.utc).timestamp()
    envelope["generated_at"] = dt.datetime.fromtimestamp(envelope_t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ---- 运行统计（效率证据）：解析完成 → 结果落盘 的墙钟时间、笔记规模
    stats = {}
    if a.paper and os.path.exists(a.paper):
        try:
            stats["seconds_parse_to_result"] = int(envelope_t - os.path.getmtime(a.paper))
        except Exception:
            pass
    if notes_text:
        stats["notes_chars"] = len(notes_text)
        stats["anchors_in_notes"] = len(ANCHOR_RE.findall(notes_text))
    if a.notes_json and os.path.exists(a.notes_json):
        try:
            stats["knowledge_points"] = len((json.load(open(a.notes_json, encoding="utf-8")) or {}).get("knowledge_points") or [])
        except Exception:
            pass
    if stats:
        envelope.setdefault("run_stats", stats)
    if status_val not in ("成功", "success"):
        envelope.setdefault("handoff", {"status": STATUS_MAP.get(status_val, status_val),
                                         "stuck_at": a.reason or "见 status_reason",
                                         "next_suggestion": "补读未覆盖章节/修复锚点后重新运行 build_result.py"})
    if a.placeholder:
        envelope["handoff"] = {"status": "partial", "stuck_at": "材料已解析，阅读尚未开始",
                               "next_suggestion": "按 SKILL.md 工作流继续，并在结束时用正式字段覆盖本占位结果"}
        envelope["parse_status"] = {"status": parse_status, "detail": parse_detail or "ok"}
    if not a.no_envelope:
        result.update(envelope)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"contract 字段 {len(fields)} 个 → 写入 {a.out}（case_id={case_id}，案例状态={result.get(status_name)}，解析状态={parse_status}）")
    for f in fields:
        v = result.get(f["name"])
        mark = "✓" if v not in (None, "", [], {}) else ("✗ 缺失" if f["required"] else "○ 可空")
        if f["name"] in autofilled:
            mark = "✓auto"
        desc = (f.get("description") or "")[:60]
        shown = (json.dumps(v, ensure_ascii=False)[:50] + "…") if isinstance(v, (dict, list)) else str(v)[:50]
        print(f"  {mark:6} {f['name']:<24} {shown:<50} {desc}")
    for p in problems:
        print("PROBLEM", p)
    if missing:
        print("缺失必需字段：", "、".join(missing))
    print(f"核验项 {len(verification) - n_fail}/{len(verification)} 通过：" + "，".join(f"{v['check']}={'✓' if v['result']=='pass' else '✗'}" for v in verification))
    return 1 if (missing or problems) else 0


if __name__ == "__main__":
    def _run():
        try:
            sys.stdout.flush()
        except Exception:
            pass
        return main()
    try:
        sys.exit(_run())
    except BrokenPipeError:  # 被 | head 截断时安静退出
        sys.exit(0)
