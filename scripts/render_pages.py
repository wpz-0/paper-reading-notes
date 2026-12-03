#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render_pages.py — 把论文的若干页（或页内区域）渲染成 PNG，用于读图/读表/读扫描页。

用法:
  python3 render_pages.py paper.pdf --pages 3,5-6 --out work/pages [--dpi 110]
  python3 render_pages.py paper.pdf --pages 8 --crop 70,380,540,640 --out work/pages   # bbox: x0,top,x1,bottom（与 paper.json 一致）
渲染后用能看图的工具打开 PNG；若模型不能看图，改用 paper.txt 中的 [N 表k] 表格文本，并在笔记里标 [?]。
"""
import argparse
import os
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", required=True, help="如 3,5-6")
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--crop", default=None, help="x0,top,x1,bottom（pt）")
    a = ap.parse_args()
    pages = []
    for part in a.pages.split(","):
        x, _, y = part.strip().partition("-")
        pages.extend(range(int(x), int(y or x) + 1))
    os.makedirs(a.out, exist_ok=True)
    outs = []
    try:
        import pdfplumber  # 依赖 pypdfium2，随 pdfplumber 安装
        with pdfplumber.open(a.pdf) as pdf:
            for n in pages:
                if n < 1 or n > len(pdf.pages):
                    print(f"跳过 p.{n}（超出 1-{len(pdf.pages)}）")
                    continue
                page = pdf.pages[n - 1]
                if a.crop:
                    x0, top, x1, bottom = [float(v) for v in a.crop.split(",")]
                    page = page.crop((x0, top, x1, bottom))
                fn = os.path.join(a.out, f"p{n}" + ("_crop" if a.crop else "") + ".png")
                page.to_image(resolution=a.dpi).save(fn, format="png")
                outs.append(fn)
    except Exception as e:
        print(f"pdfplumber 渲染失败（{e}），改用 pdftoppm", file=sys.stderr)
        for n in pages:
            base = os.path.join(a.out, f"p{n}")
            subprocess.run(["pdftoppm", "-r", str(a.dpi), "-f", str(n), "-l", str(n), "-png", "-singlefile", a.pdf, base],
                           check=False, timeout=300)
            if os.path.exists(base + ".png"):
                outs.append(base + ".png")
    for o in outs:
        print(o)
    return 0 if outs else 1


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
