#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_notes.py — 公平对照：同一篇论文、同一解析结果下，比较两份笔记的结构性与可核验性。

用于"基础 Agent 输出 vs 加载 Skill 后的输出"（或任意两版笔记）的同口径比较。只度量可机器判定的指标，
不评判文采；锚点是否真的能回到原文，用与 check_notes.py 相同的核验逻辑。

用法:
  python3 compare_notes.py 基线笔记.md Skill笔记.md --paper /app/work/paper/paper.json [--json 对比.json]
输出: Markdown 对照表 + 各指标差值。退出码恒为 0（这是度量工具，不是验收工具）。
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paperlib import ANCHOR_RE, parse_anchor, verify_anchor, Paper  # noqa: E402

CARD_FIELDS = ["研究问题", "数据", "方法", "条件", "发现", "结论", "前提", "局限"]


def metrics(path, paper):
    text = open(path, encoding="utf-8").read()
    lines = text.splitlines()
    h2 = [l for l in lines if l.startswith("## ")]
    h3 = [l for l in lines if l.startswith("### ")]
    content = [l for l in lines if l.strip() and not l.startswith(("#", "| 字段", "- 元信息", "- 解析", "- 任务", "- 状态", "- 原因"))]
    with_anchor = [l for l in content if ANCHOR_RE.search(l)]
    anchors = []
    for m in ANCHOR_RE.finditer(text):
        a = parse_anchor(m.group(1))
        if a:
            anchors.append(a)
    quoted = [a for a in anchors if a.get("quote")]
    resolved = 0
    if paper:
        P = Paper(paper)
        resolved = sum(1 for a in anchors if verify_anchor(P, a)["ok"])
    card = [f for f in CARD_FIELDS if re.search(rf"^\|\s*{re.escape(f)}\s*\|", text, re.M)]
    kps = [l for l in h3 if re.match(r"^###\s+K\d+", l)]
    cats = [c for c in ("已报告", "未报告", "无法判断") if c in text]
    fields_filled = sum(1 for f in card if re.search(rf"^\|\s*{re.escape(f)}\s*\|\s*[^|\s][^|]*\|", text, re.M))
    return {
        "chars": len(text),
        "sections": len(h2),
        "claims": len(content),
        "claims_with_anchor": len(with_anchor),
        "claims_anchored_pct": round(100 * len(with_anchor) / len(content), 1) if content else 0.0,
        "anchors": len(anchors),
        "anchors_with_quote": len(quoted),
        "anchors_resolved": resolved,
        "anchors_resolved_pct": round(100 * resolved / len(anchors), 1) if anchors else 0.0,
        "card_fields_filled": f"{fields_filled}/{len(CARD_FIELDS)}",
        "knowledge_points": len(kps),
        "boundary_categories": f"{len(cats)}/3",
    }


ROWS = [("chars", "字数"), ("sections", "二级章节数"), ("claims", "陈述条数"), ("claims_with_anchor", "带锚点的陈述"),
        ("claims_anchored_pct", "陈述带锚点比例 %"), ("anchors", "锚点总数"), ("anchors_with_quote", "含逐字引文的锚点"),
        ("anchors_resolved", "可回到原文的锚点"), ("anchors_resolved_pct", "锚点可定位比例 %"), ("card_fields_filled", "论文卡片字段"),
        ("knowledge_points", "知识点条目"), ("boundary_categories", "边界三分类")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("skill")
    ap.add_argument("--paper", help="paper.json（给出时核验锚点能否回到原文）")
    ap.add_argument("--json", help="把结果写成 JSON")
    ap.add_argument("--names", default="基础输出,Skill 笔记")
    a = ap.parse_args()
    b, s = metrics(a.baseline, a.paper), metrics(a.skill, a.paper)
    nb, ns = [x.strip() for x in a.names.split(",", 1)] if "," in a.names else ("基础输出", "Skill 笔记")
    print(f"| 指标 | {nb} | {ns} | 差值 |")
    print("|---|---|---|---|")
    for k, label in ROWS:
        vb, vs = b[k], s[k]
        if isinstance(vb, (int, float)) and not isinstance(vb, bool):
            d = f"{+vs - vb:+g}"
        else:
            d = "—" if vb == vs else "≠"
        print(f"| {label} | {vb} | {vs} | {d} |")
    if a.paper:
        print(f"\n锚点核验使用 {a.paper}（与 check_notes.py 同一逻辑）。")
    else:
        print("\n未给 --paper：锚点数量已统计，但未核验能否回到原文。")
    if a.json:
        json.dump({"baseline": {"file": a.baseline, **b}, "skill": {"file": a.skill, **s}, "paper": a.paper},
                  open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("已写入", a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
