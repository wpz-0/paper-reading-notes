#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""locate.py — 在论文里找一句话在哪一页哪一段，用来给笔记补锚点或修锚点。

用法:
  python3 locate.py "要找的原文片段" --paper <paper.json> [--all] [--min 0.6]
  python3 locate.py --heading "Results" --paper paper.json      # 找标题/章节所在位置
输出: 每个命中：相似度  p.N¶M  段落开头片段  → 可直接粘贴的锚点
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paperlib import Paper, best_match, normalize  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?")
    ap.add_argument("--heading", help="按标题文本查找（在书签目录/标题候选里）")
    ap.add_argument("--paper", required=True)
    ap.add_argument("--all", action="store_true", help="列出所有 ≥ --min 的命中")
    ap.add_argument("--min", type=float, default=0.6)
    a = ap.parse_args()
    paper = Paper(a.paper)
    if a.heading:
        q = normalize(a.heading)
        for h in paper.data.get("outline", []):
            if q in normalize(h["title"]):
                print(f"书签  p.{h['page']}  {h['title']}")
        for h in paper.data.get("headings", []):
            if q in normalize(h["text"]):
                print(f"候选  p.{h['page']} [{h['para']}] 分{h['score']}  {h['text']}")
        return 0
    if not a.query:
        ap.error("需要 query 或 --heading")
    hits = []
    for pg in paper.pages.values():
        for p in pg["paragraphs"]:
            s, i, j = best_match(a.query, normalize(p["text"]))
            if s >= a.min:
                hits.append((s, pg["page"], p["id"], p["text"]))
    hits.sort(key=lambda x: -x[0])
    hits = hits if a.all else hits[:1]
    if not hits:
        print(f"没有 ≥{a.min} 的命中；换更短的逐字片段再试")
        return 1
    for s, page, pid, text in hits:
        print(f"{s:.2f}  [{pid}]  {text[:160]}")
        print(f"      锚点: 【p.{page}¶{pid.split('¶')[1]} \"{a.query.strip()[:80]}\"】")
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
