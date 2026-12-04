#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""finalize.py — 一条命令把当前 notes.md 变成可交付的 /app/output（解析 → 核验 → 按契约组装 → 拷贝证据）。

每次往 notes.md 追加一段后都可以重新运行：result.json 始终反映最新笔记，中途超时也有一份字段齐全、状态诚实的结果。
fields.md 可选：没有写或没写全的契约字段，由 build_result.py 从 notes.md 按语义自动映射，并在 verification 里标注。

用法:
  python3 $SKILL_DIR/scripts/finalize.py                      # 默认 /input/case.json、/app/work、/app/output
  python3 $SKILL_DIR/scripts/finalize.py --status 部分完成 --reason "附录 B 未读"
退出码: 0 契约必填字段齐全且类型正确；1 有缺失/类型错误/锚点 error（文件仍会写出）
"""
import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    p = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--pdf", help="原论文路径（写入 sources）")
    ap.add_argument("--status", help="成功|部分完成|无法判断|拒答|失败；不填则由校验决定")
    ap.add_argument("--reason", help="状态原因，例如未读的章节")
    ap.add_argument("--strict", action="store_true", help="anchor 有 warning 也返回 1")
    a = ap.parse_args()

    work, out = a.work, a.out
    paper_dir = os.path.join(work, "paper")
    paper_json = os.path.join(paper_dir, "paper.json")
    notes = os.path.join(work, "notes.md")
    notes_json = os.path.join(work, "notes.json")
    report = os.path.join(work, "anchor_report.json")
    fields = os.path.join(work, "fields.md")
    structure = os.path.join(paper_dir, "structure.json")
    result = os.path.join(out, "result.json")
    os.makedirs(out, exist_ok=True)

    if not os.path.exists(paper_json):
        cmd = [os.path.join(HERE, "build_result.py"), "--case", a.case, "--out", result, "--placeholder",
               "--reason", "材料尚未解析：先运行 extract_pdf.py"]
        if os.path.exists(a.case):
            rc, log = run(cmd)
        else:
            rc, log = 1, f"找不到 {a.case}"
        print(log.strip() or "占位结果已写出")
        print("FINALIZE status=未开始（材料未解析）")
        return rc

    if os.path.exists(notes):
        rc1, log1 = run([os.path.join(HERE, "notes_to_json.py"), notes, "--out", notes_json, "--paper", paper_json])
        rc2, log2 = run([os.path.join(HERE, "check_notes.py"), notes, "--paper", paper_json, "--report", report])
    else:
        rc2, log2 = 1, "还没有 notes.md（阅读尚未开始）"
    if a.strict and "WARN" in log2:
        rc2 = 1

    cmd = [os.path.join(HERE, "build_result.py"), "--case", a.case, "--out", result,
           "--paper", paper_json, "--structure", structure, "--reason", a.reason or ("" if os.path.exists(notes) else "阅读尚未开始")]
    if os.path.exists(fields):
        cmd += ["--fields", fields]
    if os.path.exists(notes):
        cmd += ["--notes", notes, "--notes-json", notes_json]
    if os.path.exists(report):
        cmd += ["--report", report]
    if os.path.exists(structure):
        cmd += ["--structure", structure]
    if a.status:
        cmd += ["--status", a.status]
    if a.pdf:
        cmd += ["--source", a.pdf]
    rc3, log3 = run(cmd)

    # ---- 拷贝可复核的中间产物
    for p in (notes, notes_json, fields, report):
        if os.path.exists(p):
            shutil.copy2(p, out)
    ev = os.path.join(out, "evidence")
    os.makedirs(ev, exist_ok=True)
    for name in ("paper.txt", "structure.txt", "headings.txt"):
        p = os.path.join(paper_dir, name)
        if os.path.exists(p):
            shutil.copy2(p, ev)

    # ---- 精简输出：只保留需要动手改的行
    for ln in log2.splitlines():
        if ln.startswith(("模式=", "ERROR", "检查项")) or (a.strict and ln.startswith("WARN")):
            print(ln)
    errs = [l for l in log2.splitlines() if l.startswith("ERROR")]
    for ln in log3.splitlines():
        if ln.startswith(("contract", "  ✗", "  ✓auto", "PROBLEM", "缺失", "核验项")):
            print(ln)
    status = [l for l in log3.splitlines() if l.startswith("contract")]
    print(f"FINALIZE result={result} notes={'yes' if os.path.exists(notes) else 'no'} "
          f"anchor_errors={len(errs)} exit={1 if (rc3 or errs) else 0}")
    return 1 if (rc3 or errs) else 0


if __name__ == "__main__":
    sys.exit(main())
