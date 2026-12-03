#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""notes_to_json.py — 把 notes.md 转成 notes.json（机读、可检索、可被下一次写作直接引用）。

用法:
  python3 notes_to_json.py notes.md --out notes.json [--paper paper.json]
规则:
  - 首行 "# 标题" 为 title；其后的 "- 键｜值" / "- 键: 值" 行为 meta
  - "## 标题" → 顶层 sections；"### / #### 标题" → 嵌套 sections
  - "- 键: 值" → fields[键] = [值, ...]（同名键多条则累积）
  - "- 其他" → bullets；"| a | b |" → table（header + rows）；其余非空行 → paragraphs
  - 所有 【...】 锚点收集到 anchors（给 --paper 时附核验结果）
  - "### K1 名称｜别名: ..." → knowledge_points，并生成 terms 倒排索引（别名/英文/规范名）
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paperlib import Paper, ANCHOR_RE, iter_anchors, verify_anchor, normalize  # noqa: E402

FIELD_RE = re.compile(r"^[-*]\s*([^:：\n]{1,30})[:：]\s*(.*)$")
META_RE = re.compile(r"^[-*]\s*([^｜|:：\n]{1,30})[｜|:：]\s*(.*)$")
HEAD_RE = re.compile(r"^(#{1,4})\s+(.*?)\s*$")


def parse_table(lines):
    rows = []
    for ln in lines:
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append(cells)
    if not rows:
        return None
    return {"header": rows[0], "rows": rows[1:]}


def parse_body(lines):
    fields, bullets, paragraphs, table_lines = {}, [], [], []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("|"):
            table_lines.append(ln)
            continue
        m = FIELD_RE.match(s)
        if m:
            fields.setdefault(m.group(1).strip(), []).append(m.group(2).strip())
        elif s.startswith(("-", "*")):
            bullets.append(s[1:].strip())
        else:
            paragraphs.append(s)
    return fields, bullets, paragraphs, parse_table(table_lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paper", help="给定时附上锚点核验结果")
    a = ap.parse_args()
    text = open(a.notes, encoding="utf-8").read()
    paper = Paper(a.paper) if a.paper else None

    lines = text.splitlines()
    title = ""
    idx = 0
    if lines and lines[0].startswith("# "):
        title, idx = lines[0][2:].strip(), 1
    root = {"title": title, "meta": {}, "sections": []}
    stack = [(-1, root)]
    in_meta = True
    for ln in lines[idx:]:
        m = HEAD_RE.match(ln)
        if m:
            in_meta = False
            level, heading = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            sec = {"level": level, "title": heading, "anchors": [x[1] for x in iter_anchors(heading) if x[1]], "_lines": []}
            stack[-1][1].setdefault("sections", []).append(sec)
            stack.append((level, sec))
            continue
        if in_meta:
            mm = META_RE.match(ln.strip())
            if mm:
                root["meta"][mm.group(1).strip()] = mm.group(2).strip()
            continue
        stack[-1][1]["_lines"].append(ln)

    def finalize(sec):
        lines_ = sec.pop("_lines")
        fields, bullets, paragraphs, table = parse_body(lines_)
        anchors = [x[1] for x in iter_anchors("\n".join(lines_)) if x[1]]
        sec["anchors"] = (sec.get("anchors") or []) + anchors
        sec["n_anchors"] = len(sec["anchors"])
        if fields:
            sec["fields"] = fields
        if bullets:
            sec["bullets"] = bullets
        if paragraphs:
            sec["paragraphs"] = paragraphs
        if table:
            sec["table"] = table
        for s in sec.get("sections", []):
            finalize(s)
        return sec

    for s in root["sections"]:
        finalize(s)

    # 知识点与术语索引
    kps, terms = [], {}
    for sec in root["sections"]:
        for sub in sec.get("sections", []):
            if not re.match(r"^K\d+", sub["title"]):
                continue
            title_ = sub["title"]
            kid = title_.split()[0]
            name = re.sub(r"^K\d+\s*", "", re.split(r"[｜|]", title_, 1)[0]).strip()
            alias_m = re.search(r"别名[:：]\s*([^｜|\n]+)", title_)
            aliases = [x.strip() for x in re.split(r"[、,，/;；]", alias_m.group(1))] if alias_m else []
            en_m = re.search(r"英文[:：]\s*([^｜|\n]+)", title_)
            f = sub.get("fields", {})
            kp = {"id": kid, "name": name, "aliases": [x for x in aliases if x],
                  "english": en_m.group(1).strip() if en_m else None,
                  "definition": " ".join(f.get("定义", [])), "source": f.get("出处", []),
                  "related": f.get("关联", []), "anchors": sub.get("anchors", [])}
            kps.append(kp)
            for t in [kp["name"]] + kp["aliases"] + [kp["english"] or ""]:
                if t:
                    terms.setdefault(normalize(t), [])
                    if kid not in terms[normalize(t)]:
                        terms[normalize(t)].append(kid)

    all_anchors = [x[1] for x in iter_anchors(text) if x[1]]
    if paper:
        res = [verify_anchor(paper, x) for x in all_anchors]
        root["anchor_check"] = {"total": len(res), "ok": sum(1 for r in res if r["ok"]), "failed": [r for r in res if not r["ok"]]}
    st = re.search(r"^- 状态[:：]\s*([^\n｜|]+)", text, re.M)
    reason = re.search(r"^- 原因[:：]\s*(.+)", text, re.M)
    root["status"] = {"value": st.group(1).strip() if st else None, "reason": reason.group(1).strip() if reason else None}
    root["knowledge_points"] = kps
    root["terms_index"] = terms
    root["n_anchors"] = len(all_anchors)

    def count(sec):
        return 1 + sum(count(s) for s in sec.get("sections", []))
    root["n_sections"] = sum(count(s) for s in root["sections"])

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(root, f, ensure_ascii=False, indent=1)
    print(f"写入 {a.out}：章节 {root['n_sections']}，知识点 {len(kps)}，锚点 {root['n_anchors']}"
          + (f"，核验通过 {root['anchor_check']['ok']}/{root['anchor_check']['total']}" if paper else ""))
    return 0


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
