#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_notes.py — 核验笔记：锚点是否回得到原文、数值是否在论文中出现、结构是否齐全。

用法:
  python3 check_notes.py notes.md --paper <paper.json> [--mode auto|summary|qa|verify|translate|extract|structure]
                                   [--report anchor_report.json] [--strict]
规则:
  error  : 锚点引文在指定页找不到 / 页码或段落不存在 / 必需章节缺失 / 原文章节未覆盖 / 章节顺序错乱 / 运行状态缺失
  warning: 模糊匹配(0.75–0.90) / 笔记中的数值在论文里找不到 / 知识点重复或别名冲突 / 节内缺字段
  info   : 无引文的弱锚点数量（不逐条打印）
退出码: 0 无 error；1 有 error；--strict 时 warning 也算失败
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paperlib import (Paper, ANCHOR_RE, normalize, iter_anchors, verify_anchor,  # noqa: E402
                      extract_numbers, check_number, parse_anchor)

REQUIRED = {
    "summary": ["一句话总结", "研究问题", "章节总结", "论文卡片", "知识点", "证据与边界", "复用说明", "运行状态"],
    "qa": ["答案", "骨架", "证据链", "边界", "复用说明", "运行状态"],
    "verify": ["结论", "骨架", "核验", "边界", "复用说明", "运行状态"],
    "translate": ["译文", "术语", "边界", "复用说明", "运行状态"],
    "extract": ["提取结果", "依据", "边界", "复用说明", "运行状态"],
    "structure": ["知识点", "证据与边界", "复用说明", "运行状态"],
}
STATUS_VALUES = ["成功", "部分完成", "无法判断", "拒绝", "失败", "success", "partial", "undetermined", "refused", "failed"]
MODE_ALIASES = {"总结": "summary", "问答": "qa", "qa": "qa", "核验": "verify", "verify": "verify", "翻译": "translate",
                "translate": "translate", "提取": "extract", "extract": "extract", "结构化": "structure", "structure": "structure"}


def parse_doc(text):
    """返回 [(level, title, lines)]，按 # 切分；lines 为该节正文（不含子节标题之后的内容）。"""
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*?)\s*$", line)
        if m:
            cur = [len(m.group(1)), m.group(2), []]
            out.append(cur)
        elif cur:
            cur[2].append(line)
    return out


def block_text(doc, pred, include_children=True):
    """取满足 pred(title) 的节的文本；include_children 时连同其后更高级别的子节。"""
    for i, (lv, t, lines) in enumerate(doc):
        if pred(t):
            txt = "\n".join(lines)
            if include_children:
                for lv2, t2, l2 in doc[i + 1:]:
                    if lv2 <= lv:
                        break
                    txt += "\n" + "# " * lv2 + " " + t2 + "\n" + "\n".join(l2)
            return txt
    return ""


def strip_numbering(title):
    """去掉标题前的编号（可能有两层：笔记编号 2.4.1 + 原文编号 3.1）。"""
    for _ in range(3):
        t = re.sub(r"^(?:\d+(?:\.\d+)*|[A-Z]|\(?[a-z]\)?)\.?\s+", "", title.strip())
        if t == title:
            break
        title = t
    return title.strip()


NEG_RE = re.compile(r"\b(?:not|no|never|cannot|can't|without|fails?|failed|unable|neither|nor|lack(?:s|ing)?)\b"
                    r"|不|未|无|没有|无法|不能|非|缺|失败", re.I)


def negation_cues(s):
    """返回文本里出现的否定词（去重，最多 3 个）；没有则返回空串。"""
    found = []
    for m in NEG_RE.finditer(s or ""):
        w = m.group(0).lower()
        if w not in found:
            found.append(w)
    return "、".join(found[:3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes")
    ap.add_argument("--paper", required=True)
    ap.add_argument("--mode", default="auto")
    ap.add_argument("--report")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    text = open(a.notes, encoding="utf-8").read()
    paper = Paper(a.paper)
    doc = parse_doc(text)
    h2 = [(t, l) for lv, t, l in doc if lv == 2]
    errors, warnings, infos = [], [], []

    # ---- 元信息与模式
    mode = a.mode
    m = re.search(r"模式[:：]\s*([A-Za-z\u4e00-\u9fff]+)", text)
    if mode == "auto":
        mode = MODE_ALIASES.get(m.group(1).lower(), "summary") if m else "summary"
    for key in ("元信息", "解析", "任务"):
        if not re.search(rf"^- {key}", text, re.M):
            errors.append(f"元信息缺少「- {key}」行")
    if not re.search(r"case_id[:：]", text):
        warnings.append("任务行没有 case_id")

    # ---- 必需章节
    titles = [t for t, _ in h2]
    for req in REQUIRED[mode]:
        if not any(req in t for t in titles):
            errors.append(f"模式={mode} 缺少章节「{req}」")

    # ---- 锚点
    anchors = iter_anchors(text)
    results = []
    n_weak = 0
    lines_all = text.splitlines()
    n_neg = 0
    for raw in ANCHOR_RE.finditer(text):
        anc = parse_anchor(raw.group(1))
        ln = text.count("\n", 0, raw.start()) + 1
        if anc is None:
            errors.append(f"L{ln}: 锚点语法无法解析「{raw.group(0)[:80]}」（检查 ¶/引号格式；引文内不要含双引号）")
            continue
        r = verify_anchor(paper, anc)
        r["line"] = ln
        results.append(r)
        if not r["ok"]:
            errors.append(f"L{ln}: 【{r['raw'][:60]}】 {r['detail']}")
        elif r["kind"] == "quote" and r["score"] < 0.999:
            warnings.append(f"L{ln}: 【{r['raw'][:50]}】 {r['detail']}，建议改为逐字引文")
        elif r["kind"] in ("page", "label"):
            n_weak += 1
        # ---- 否定一致性：引文是否定句而笔记陈述不是（意义反转）
        if anc.get("quote") and r["ok"]:
            claim = ANCHOR_RE.sub("", lines_all[ln - 1] if ln - 1 < len(lines_all) else "")
            nq = negation_cues(anc["quote"])
            if nq and not negation_cues(claim):
                n_neg += 1
                warnings.append(f"L{ln}: 引文含否定表述「{nq}」但笔记陈述没有否定，核对是否把结论写反了：{claim.strip()[:50]}")
    n_quote = sum(1 for r in results if r["kind"] == "quote" and r["ok"])
    if n_weak:
        infos.append(f"{n_weak} 个锚点没有引文（仅页码/段落/图表号），属弱锚点；关键结论请补逐字引文")
    if mode in ("summary", "qa", "verify") and n_quote < 8:
        warnings.append(f"带引文的有效锚点只有 {n_quote} 个，关键结论的证据偏少")

    # ---- 章节覆盖与顺序
    coverage = []
    if mode in ("summary", "qa", "verify"):
        chap = next((i for i, (lv, t, _) in enumerate(doc) if lv == 2 and ("章节总结" in t or "骨架" in t)), None)
        note_heads = []
        if chap is not None:
            base_lv = doc[chap][0]
            for lv, t, l in doc[chap + 1:]:
                if lv <= base_lv:
                    break
                if t.startswith("K"):
                    continue
                nums = [int(x) for x in re.findall(r"p\.(\d+)", t)]
                note_heads.append((t, min(nums) if nums else None, len(ANCHOR_RE.findall("\n".join(l))), "\n".join(l), lv))
            # 问答/核验模式的骨架是表格：每行 "原文标题【p.N】 | 目的 | 关系 | 锚点"
            if not note_heads:
                for row in "\n".join(doc[chap][2]).splitlines():
                    if not row.strip().startswith("|"):
                        continue
                    cells = [c.strip() for c in row.strip().strip("|").split("|")]
                    if len(cells) < 2 or all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) or "章节" in cells[0]:
                        continue
                    nums = [int(x) for x in re.findall(r"p\.(\d+)", cells[0])]
                    note_heads.append((cells[0], min(nums) if nums else None,
                                       len(ANCHOR_RE.findall(" ".join(cells))), " ".join(cells), base_lv + 1))
        outline = paper.data.get("outline") or []
        if outline:
            paper_heads = [{"text": o["title"], "page": o["page"]} for o in outline]
        else:
            paper_heads = [{"text": h["text"], "page": h["page"]} for h in paper.data.get("headings", []) if h["score"] >= 4]
        skip = re.compile(r"reference|acknowledg|appendix|supplement|参考文献|致谢|附录|补充|^abstract$|^摘要$", re.I)
        for h in paper_heads:
            key = normalize(strip_numbering(h["text"]))
            hit = None
            for nh in note_heads:
                nt = normalize(strip_numbering(re.sub(r"【.*?】", "", nh[0])))
                if key and (nt == key or nt.startswith(key) or (len(key) >= 8 and key in nt)):
                    hit = nh
                    break
            if hit is None and outline:
                # 子节标题可能被合并进父节笔记：只要在该页范围内有笔记节也算覆盖（弱）
                hit = next((nh for nh in note_heads if nh[1] == h["page"] and nh[4] <= 3), None)
            coverage.append({"paper_heading": h["text"], "page": h["page"], "note_heading": hit[0] if hit else None,
                             "anchors": hit[2] if hit else 0, "weak": bool(hit and normalize(strip_numbering(re.sub(r"【.*?】", "", hit[0]))) != key)})
        missing = [c for c in coverage if c["note_heading"] is None and len(c["paper_heading"]) > 3 and not skip.search(c["paper_heading"])]
        if mode == "summary" and missing:
            errors.append("章节总结未覆盖原文章节：" + "；".join(f"{c['paper_heading']}(p.{c['page']})" for c in missing))
        elif missing:
            infos.append("骨架未列出原文章节（问答模式可只列相关章节）：" + "；".join(c["paper_heading"] for c in missing))
        top = [nh for nh in note_heads if nh[4] == note_heads[0][4]] if note_heads else []
        no_anchor = [nh[0] for nh in top if nh[2] == 0]
        if no_anchor:
            errors.append("以下章节没有任何锚点：" + "；".join(no_anchor))
        pages = [nh[1] for nh in top if nh[1]]
        if pages != sorted(pages):
            errors.append("章节顺序与原文不一致（按页码判断）：" + " → ".join(str(p) for p in pages))
        if mode == "summary":
            for t, _, _, body, _ in top:
                if re.search(r"^\d+\s", t) or re.match(r"^[A-Z]?\.?\s", t):
                    if not re.search(r"^- (结论|要点|发现|贡献)", body, re.M):
                        warnings.append(f"「{t}」缺少「- 结论」字段")
                    if not re.search(r"^- (承接|与上节关系)", body, re.M):
                        warnings.append(f"「{t}」缺少「- 承接」字段")

    # ---- 论文卡片字段
    if mode == "summary":
        card = block_text(doc, lambda t: "论文卡片" in t, include_children=False)
        if card:
            for field in ["研究问题", "数据", "方法", "条件", "发现", "结论", "前提", "局限"]:
                if field not in card:
                    warnings.append(f"论文卡片缺少字段「{field}」")

    # ---- 知识点
    ks = [(t, "\n".join(l)) for lv, t, l in doc if lv >= 3 and re.match(r"^K\d+", t)]
    seen_alias, seen_def = {}, {}
    for t, b in ks:
        if "出处" not in b:
            warnings.append(f"{t} 没有「- 出处」")
        for d in re.findall(r"^- 定义[:：]\s*(.+)", b, re.M):
            k = normalize(d)[:40]
            if k in seen_def:
                warnings.append(f"{t} 的定义与 {seen_def[k]} 基本相同，考虑合并")
            seen_def[k] = t
        m2 = re.search(r"别名[:：]\s*([^\n|｜]+)", t + b)
        if m2:
            for al in re.split(r"[、,，/;；]", m2.group(1)):
                al = al.strip()
                if len(al) >= 2:
                    kk = normalize(al)
                    if kk in seen_alias and seen_alias[kk] != t:
                        warnings.append(f"别名「{al}」同时属于 {seen_alias[kk]} 与 {t}，确认是否同义")
                    seen_alias[kk] = t
    if mode in ("summary", "structure") and not ks:
        errors.append("没有知识点条目（### K1 ...）")

    # ---- 边界三分类
    if mode in ("summary", "translate", "extract"):
        ev = block_text(doc, lambda t: "边界" in t)
        if ev:
            for sub_ in ["已报告", "未报告", "无法判断"]:
                if sub_ not in ev:
                    warnings.append(f"证据与边界 缺少「{sub_}」分类")
        elif "边界" not in "".join(titles):
            errors.append("缺少「证据与边界」章节")

    # ---- 数值核对（跳过标题行、元信息行、锚点内容）
    checked = 0
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("#") or s.startswith(("- 元信息", "- 解析", "| 字段")):
            continue
        if "推算" in s or "换算" in s:
            continue
        for num in extract_numbers(ln):
            checked += 1
            if check_number(num, paper) is None:
                warnings.append(f"数值 {num} 未在论文文本中找到：{s[:70]}")

    # ---- 运行状态
    st = re.search(r"^- 状态[:：]\s*([^\n｜|]+)", text, re.M)
    if not st:
        errors.append("缺少「- 状态:」行")
    else:
        val = st.group(1).strip()
        if not any(v in val for v in STATUS_VALUES):
            errors.append(f"状态值「{val}」不在允许集合 {STATUS_VALUES}")
        if not re.search(r"^- (原因|说明)[:：]", text, re.M):
            warnings.append("运行状态缺少「- 原因」")
    n_unc = len(re.findall(r"\[\?\]", text))
    if n_unc and not re.search(r"^- (不确定|存疑)[:：]", text, re.M) and not block_text(doc, lambda t: "无法判断" in t).strip():
        warnings.append(f"正文有 {n_unc} 处 [?] 标记，但没有在「无法判断/不确定」中列出")

    # ---- 命名检查项（写进 result.json 的 verification，评委可直接看到做了什么、是否通过）
    def has_err(word):
        return any(word in e for e in errors)
    n_ok = sum(1 for r in results if r["ok"])
    checks = [
        {"check": "anchor_resolution", "criterion": "每个锚点都能在解析文本中定位（页码+段落+逐字引文）",
         "result": "pass" if anchors and not has_err("锚点") else "fail",
         "detail": f"{n_ok}/{len(anchors)} 个锚点通过，其中带逐字引文 {n_quote} 个"},
        {"check": "verbatim_quotes", "criterion": "关键结论至少 8 条逐字引文锚点",
         "result": "pass" if n_quote >= 8 else "fail", "detail": f"{n_quote} 条逐字引文"},
        {"check": "section_coverage", "criterion": "笔记第 2 节覆盖论文每个主要章节",
         "result": "pass" if (mode not in ("summary", "qa", "verify") or not has_err("未覆盖")) else "fail",
         "detail": f"{sum(1 for c in coverage if c['note_heading'])}/{len(coverage)} 个原文章节已覆盖" if coverage else "本模式不要求"},
        {"check": "section_order", "criterion": "章节顺序与原文一致（按页码）",
         "result": "pass" if not has_err("顺序") else "fail", "detail": "按锚点页码单调递增" if not has_err("顺序") else "见 errors"},
        {"check": "sections_anchored", "criterion": "每个笔记章节至少 1 个锚点",
         "result": "pass" if not has_err("没有任何锚点") else "fail", "detail": "见 errors" if has_err("没有任何锚点") else "全部有锚点"},
        {"check": "required_blocks", "criterion": "本模式必需板块齐全（模式元信息、章节、边界、运行状态）",
         "result": "pass" if not (has_err("缺少章节") or has_err("元信息缺少") or has_err("缺少「- 状态")) else "fail",
         "detail": "见 errors" if (has_err("缺少章节") or has_err("元信息缺少") or has_err("缺少「- 状态")) else "齐全"},
        {"check": "knowledge_points", "criterion": "有知识点条目且无重复/别名冲突",
         "result": "pass" if (mode not in ("summary", "structure") or ks) and not any("同时属于" in w or "基本相同" in w for w in warnings) else "fail",
         "detail": f"{len(ks)} 条知识点"},
        {"check": "evidence_boundaries", "criterion": "证据边界分「已报告 / 未报告 / 无法判断」三类",
         "result": "pass" if mode not in ("summary", "translate", "extract") or not any("缺少「" in w and "分类" in w for w in warnings) else "fail",
         "detail": "三类齐全" if not any("分类" in w for w in warnings) else "见 warnings"},
        {"check": "number_trace", "criterion": "笔记中的数值都能在论文文本中找到（换算/推算除外）",
         "result": "pass" if not any("数值" in w for w in warnings) else "fail",
         "detail": f"核对 {checked} 个数值，{sum(1 for w in warnings if '数值' in w)} 个未找到"},
        {"check": "status_line", "criterion": "运行状态行取值合法且有原因",
         "result": "pass" if st and any(v in st.group(1) for v in STATUS_VALUES) and not any("缺少「- 原因」" in w for w in warnings) else "fail",
         "detail": st.group(1).strip()[:60] if st else "缺少状态行"},
        {"check": "negation_consistency", "criterion": "带引文锚点的否定表述与笔记陈述一致（没有把原文否定写成肯定）",
         "result": "pass" if n_neg == 0 else "fail",
         "detail": "未发现意义反转" if n_neg == 0 else f"{n_neg} 处引文为否定句而陈述为肯定，见 warnings"},
    ]
    for c in checks:
        c["result"] = c["result"] if c["result"] in ("pass", "fail") else "fail"

    report = {"notes": os.path.abspath(a.notes), "paper": a.paper, "mode": mode, "pages_in_paper": paper.n_pages,
              "summary": {"anchors_total": len(anchors), "anchors_ok": sum(1 for r in results if r["ok"]),
                          "anchors_with_quote": sum(1 for r in results if r["kind"] == "quote"),
                          "numbers_checked": checked, "errors": len(errors), "warnings": len(warnings),
                          "checks_passed": sum(1 for c in checks if c["result"] == "pass"), "checks_total": len(checks)},
              "checks": checks,
              "coverage": coverage, "anchors": results, "errors": errors, "warnings": warnings, "infos": infos}
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    s = report["summary"]
    print(f"模式={mode} 页数={paper.n_pages} 锚点={s['anchors_total']} 通过={s['anchors_ok']} "
          f"带引文={s['anchors_with_quote']} 核对数值={checked} error={len(errors)} warning={len(warnings)}")
    if coverage:
        print("章节覆盖：")
        for c in coverage:
            mark = "✓" if c["note_heading"] and not c.get("weak") else ("~" if c["note_heading"] else "✗")
            print(f"  {mark} p.{c['page']} {c['paper_heading']} → {c['note_heading'] or '未覆盖'}（锚点 {c['anchors']}）")
    for e in errors:
        print("ERROR  ", e)
    for w in warnings:
        print("WARN   ", w)
    for i in infos:
        print("INFO   ", i)
    print(f"检查项 {s['checks_passed']}/{s['checks_total']} 通过：" + "，".join(f"{c['check']}={'✓' if c['result'] == 'pass' else '✗'}" for c in checks))
    if a.report:
        print("报告已写入", a.report)
    return 1 if errors or (a.strict and warnings) else 0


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
