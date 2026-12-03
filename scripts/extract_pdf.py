#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract_pdf.py — 把论文 PDF 解析成"页码 + 段落编号"文本，供阅读与锚点核验。

用法:
  python3 extract_pdf.py <paper.pdf> --out <工作目录/paper> [--pages 1-30] [--no-tables] [--ocr]
输出（在 --out 目录下）:
  paper.json     机读：每页段落（id 形如 "3¶2"）、表格、标题候选、统计信息
  paper.txt      人读：=== p.N === 分页，段落前带 [N¶k] 标记，表格以 [N 表k] 给出
  headings.txt   标题候选（含 PDF 书签目录，若有）
退出码: 0 成功；2 文件无法解析；3 疑似扫描件且未开 --ocr
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys

SECTION_WORDS = [
    "abstract", "introduction", "background", "related work", "literature review", "methods",
    "methodology", "materials and methods", "materials", "experimental", "experiments", "results",
    "results and discussion", "discussion", "conclusions", "conclusion", "summary", "limitations",
    "acknowledg", "references", "bibliography", "supplementary", "appendix", "supporting information",
    "摘要", "引言", "绪论", "背景", "文献综述", "研究方法", "方法", "材料与方法", "实验", "结果",
    "结果与讨论", "讨论", "结论", "总结", "局限", "不足", "致谢", "参考文献", "附录", "补充材料",
]
NUM_HEAD_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(\S.*)$")


# ---------------------------------------------------------------- 后端：pdfplumber
def _line_info(line):
    chars = line.get("chars", [])
    size = max((c.get("size", 0) for c in chars), default=0)
    bold = any(re.search(r"bold|semibold|heavy|black|demi", (c.get("fontname") or ""), re.I) for c in chars)
    return {"text": line["text"].strip(), "x0": line["x0"], "x1": line["x1"],
            "top": line["top"], "bottom": line["bottom"], "size": round(size, 1), "bold": bold}


def _wordy(text):
    """去掉编号后是否还像标题：至少有一个 ≥3 字母的单词或 ≥2 个汉字，且数字/符号不超过 40%。"""
    body = NUM_HEAD_RE.sub(lambda m: m.group(2), text).strip()
    letters = re.findall(r"[A-Za-z]{3,}", body)
    han = re.findall(r"[\u4e00-\u9fff]{2,}", body)
    if not letters and not han:
        return False
    sig = re.sub(r"\s", "", body)
    if sig and len(re.findall(r"[\d=+\-−×*/()]", sig)) > 0.4 * len(sig):
        return False
    return True


def _group_paragraphs(lines, min_gap_factor=1.45):
    """按行距把行合并成段落；字号/加粗突变的行单独成段。"""
    paras = []
    heights = [l["bottom"] - l["top"] for l in lines if l["bottom"] > l["top"]]
    if not heights:
        return paras
    med_h = statistics.median(heights)
    cur = []
    for l in lines:
        if not l["text"]:
            continue
        if cur:
            prev = cur[-1]
            gap = l["top"] - prev["bottom"]
            size_jump = abs(l["size"] - prev["size"]) > max(0.8, 0.12 * prev["size"])
            style_jump = l["bold"] != prev["bold"] and (l["bold"] or len(l["text"]) < 80)
            short_prev = (prev["x1"] - prev["x0"]) < 0.45 * max(1.0, (l["x1"] - l["x0"]))
            is_head = bool(NUM_HEAD_RE.match(l["text"])) and len(l["text"]) < 120
            if gap > min_gap_factor * med_h or size_jump or style_jump or short_prev or is_head:
                paras.append(cur)
                cur = []
        cur.append(l)
    if cur:
        paras.append(cur)
    out = []
    for grp in paras:
        text = " ".join(x["text"] for x in grp)
        text = re.sub(r"(\w)- (\w)", r"\1\2", text)  # 行尾连字符
        out.append({"text": text.strip(), "bbox": [round(min(x["x0"] for x in grp), 1), round(grp[0]["top"], 1),
                                                     round(max(x["x1"] for x in grp), 1), round(grp[-1]["bottom"], 1)],
                    "size": max(x["size"] for x in grp), "bold": any(x["bold"] for x in grp),
                    "lines": len(grp)})
    return [p for p in out if p["text"]]


def _reading_order(lines, width):
    """检测双栏：把行分到左/右栏，按 左栏→右栏 排序；跨栏行归左栏。"""
    mid = width / 2
    left = [l for l in lines if l["x1"] <= mid + 8]
    right = [l for l in lines if l["x0"] >= mid - 8]
    span = [l for l in lines if l not in left and l not in right]
    two_col = len(lines) >= 12 and len(left) >= 0.35 * len(lines) and len(right) >= 0.35 * len(lines) and len(span) <= 0.2 * len(lines)
    if two_col:
        ordered = sorted(left + span, key=lambda l: l["top"]) + sorted(right, key=lambda l: l["top"])
        return ordered, True
    return sorted(lines, key=lambda l: l["top"]), False


def _table_to_text(rows):
    rows = [[("" if c is None else re.sub(r"\s+", " ", str(c))).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    return "\n".join(" | ".join(r) for r in rows)


def _inside(bbox, boxes, tol=3):
    x0, top, x1, bottom = bbox
    for bx in boxes:
        if x0 >= bx[0] - tol and x1 <= bx[2] + tol and top >= bx[1] - tol and bottom <= bx[3] + tol:
            return True
    return False


def parse_with_pdfplumber(path, first, last, want_tables):
    import pdfplumber
    pages_out, two_col_pages = [], []
    with pdfplumber.open(path) as pdf:
        for idx, page in enumerate(pdf.pages, 1):
            if idx < first or idx > last:
                continue
            # x_tolerance=1.5：默认 3 会把正文中大量词间空格吞掉
            raw_lines = [_line_info(l) for l in page.extract_text_lines(x_tolerance=1.5)]
            raw_lines = [l for l in raw_lines if l["text"]]
            ordered, two_col = _reading_order(raw_lines, page.width)
            if two_col:
                two_col_pages.append(idx)
            paras = _group_paragraphs(ordered)
            tables = []
            if want_tables:
                try:
                    for t in page.find_tables()[:6]:
                        rows = t.extract()
                        if rows and len(rows) >= 2:
                            tables.append({"bbox": [round(v, 1) for v in t.bbox], "n_rows": len(rows),
                                          "n_cols": max(len(r) for r in rows), "text": _table_to_text(rows)})
                except Exception:
                    pass
            tboxes = [t["bbox"] for t in tables]
            for k, p in enumerate(paras, 1):
                p["id"] = f"{idx}¶{k}"
                p["in_table"] = _inside(p["bbox"], tboxes)
            pages_out.append({"page": idx, "label": str(idx), "width": round(page.width, 1),
                              "height": round(page.height, 1), "chars": sum(len(p["text"]) for p in paras),
                              "paragraphs": paras, "tables": tables, "two_column": two_col})
    return pages_out, two_col_pages, "pdfplumber"


# ---------------------------------------------------------------- 后端：PyMuPDF（科学镜像常见）
def parse_with_fitz(path, first, last):
    try:
        import pymupdf as fitz  # 新版包名
    except ImportError:
        import fitz  # PyMuPDF
    doc = fitz.open(path)
    if doc.needs_pass:
        try:
            doc.authenticate("")
        except Exception:
            pass
    pages_out, two_col_pages = [], []
    for idx, page in enumerate(doc, 1):
        if idx < first or idx > last:
            continue
        W, H = page.rect.width, page.rect.height
        raw = page.get_text("blocks")  # (x0,y0,x1,y1,text,block_no,block_type)
        items = []
        for b in raw:
            if len(b) >= 7 and b[6] != 0:
                continue  # 图片块
            text = re.sub(r"\s+", " ", (b[4] or "")).strip()
            if text:
                items.append({"text": text, "x0": b[0], "x1": b[2], "top": b[1], "bottom": b[3]})
        ordered, two_col = _reading_order(items, W)
        if two_col:
            two_col_pages.append(idx)
        paras = []
        for k, it in enumerate(ordered, 1):
            # 长块按句号/换行切成 ≤1200 字的段落，便于引用与阅读
            chunks = _split_long(it["text"], 1200)
            for j, ch in enumerate(chunks, 1):
                paras.append({"id": f"{idx}¶{k}" if len(chunks) == 1 else f"{idx}¶{k}.{j}", "text": ch, "size": 0, "bold": False,
                              "bbox": [round(it["x0"], 1), round(it["top"], 1), round(it["x1"], 1), round(it["bottom"], 1)],
                              "lines": max(1, ch.count("  ") + 1), "in_table": False})
        if not paras:
            paras = [{"id": f"{idx}¶1", "text": "", "size": 0, "bold": False, "bbox": [0, 0, 0, 0], "lines": 1, "in_table": False}]
        pages_out.append({"page": idx, "label": str(idx), "width": round(W, 1), "height": round(H, 1),
                          "chars": sum(len(p["text"]) for p in paras), "paragraphs": paras, "tables": [], "two_column": two_col})
    doc.close()
    return pages_out, two_col_pages, "pymupdf"


def _split_long(text, limit):
    if len(text) <= limit:
        return [text]
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?。！？])\s+", text):
        if cur and len(cur) + len(sent) > limit:
            out.append(cur.strip())
            cur = ""
        cur += " " + sent
    if cur.strip():
        out.append(cur.strip())
    return out


# ---------------------------------------------------------------- 后端：pypdf
def parse_with_pypdf(path, first, last):
    try:
        from pypdf import PdfReader
    except ImportError:
        from PyPDF2 import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            pass
    pages_out = []
    for idx, page in enumerate(reader.pages, 1):
        if idx < first or idx > last:
            continue
        text = page.extract_text() or ""
        lines_ = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]
        lens = sorted(len(ln) for ln in lines_)
        med = lens[len(lens) // 2] if lens else 0
        blocks, cur = [], []
        for ln in lines_:
            cur.append(ln)
            if len(ln) < 0.7 * med or ln.endswith((".", "。", "?", "!")) and len(ln) < 0.85 * med:
                blocks.append(" ".join(cur))
                cur = []
        if cur:
            blocks.append(" ".join(cur))
        blocks = [b for b in blocks if b.strip()]
        paras = [{"id": f"{idx}¶{k}", "text": b, "size": 0, "bold": False, "bbox": [0, 0, 0, 0], "lines": 1, "in_table": False}
                 for k, b in enumerate(blocks, 1)]
        pages_out.append({"page": idx, "label": str(idx), "width": 0, "height": 0,
                          "chars": sum(len(p["text"]) for p in paras), "paragraphs": paras, "tables": [],
                          "two_column": False})
    return pages_out, [], "pypdf"


# ---------------------------------------------------------------- 后端：pdftotext
def parse_with_pdftotext(path, first, last):
    out = subprocess.run(["pdftotext", "-layout", "-f", str(first), "-l", str(last), path, "-"],
                         capture_output=True, text=True, timeout=600).stdout
    pages_out = []
    for idx, ptxt in enumerate(out.split("\f"), first):
        blocks = [re.sub(r"[ \t]+", " ", b).strip() for b in re.split(r"\n\s*\n", ptxt)]
        paras = [{"id": f"{idx}¶{k}", "text": b, "size": 0, "bold": False, "bbox": [0, 0, 0, 0], "lines": 1}
                 for k, b in enumerate([b for b in blocks if b.strip()], 1)]
        if paras or idx == first:
            pages_out.append({"page": idx, "label": str(idx), "width": 0, "height": 0,
                              "chars": sum(len(p["text"]) for p in paras), "paragraphs": paras, "tables": [],
                              "two_column": False})
    return pages_out, [], "pdftotext"


# ---------------------------------------------------------------- OCR 兜底
def ocr_pages(path, pages, dpi=200):
    """对指定页用 pdftoppm + tesseract 做 OCR。返回 {page: text}。"""
    tmp = path + ".ocr"
    os.makedirs(tmp, exist_ok=True)
    langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout
    lang = "chi_sim+eng" if "chi_sim" in langs else "eng"
    out = {}
    for p in pages:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(p), "-l", str(p), "-png", path, os.path.join(tmp, "pg")],
                       check=False, timeout=600)
        for fn in sorted(os.listdir(tmp)):
            if fn.startswith("pg") and fn.endswith(".png"):
                res = subprocess.run(["tesseract", os.path.join(tmp, fn), "stdout", "-l", lang, "--psm", "1"],
                                     capture_output=True, text=True, timeout=600)
                out[p] = res.stdout
                os.remove(os.path.join(tmp, fn))
    return out


# ---------------------------------------------------------------- 标题候选
def heading_score(p, body_size):
    t = p["text"]
    s = 0
    reasons = []
    if len(t) > 140 or p.get("in_table") or not _wordy(t):
        return 0, reasons
    m = NUM_HEAD_RE.match(t)
    if m and len(m.group(2)) <= 120 and not t.endswith((".", "。", ",", "，", ";", "；")):
        s += 3
        reasons.append("编号")
    low = t.lower()
    if any(low.startswith(w) or low == w for w in SECTION_WORDS):
        s += 3
        reasons.append("章节名")
    if p["size"] and body_size and p["size"] >= body_size + 1.0:
        s += 2
        reasons.append(f"字号{p['size']}")
    if p["bold"]:
        s += 1
        reasons.append("粗体")
    if p["lines"] == 1 and len(t) < 80 and not t.endswith((".", "。", ",", "，")):
        s += 1
        reasons.append("单行短句")
    return s, reasons


def detect_headings(pages_out):
    sizes = [p["size"] for pg in pages_out for p in pg["paragraphs"] if p["size"] > 0]
    body = statistics.mode(sizes) if sizes else 0
    heads = []
    for pg in pages_out:
        for p in pg["paragraphs"]:
            s, reasons = heading_score(p, body)
            if s >= 4:
                depth = 0
                m = NUM_HEAD_RE.match(p["text"])
                if m:
                    depth = m.group(1).count(".")
                heads.append({"page": pg["page"], "para": p["id"], "text": p["text"][:120], "depth": depth,
                              "score": s, "why": "+".join(reasons)})
    # 过滤：同一页中相邻的重复行、参考文献里的编号条目（通常在 References 之后）
    return heads, body


def pdf_outline(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        return []
    try:
        reader = PdfReader(path)
        out = []

        def walk(items, depth):
            for it in items:
                if isinstance(it, list):
                    walk(it, depth + 1)
                else:
                    try:
                        out.append({"title": str(it.title), "page": reader.get_destination_page_number(it) + 1, "depth": depth})
                    except Exception:
                        pass
        walk(reader.outline, 0)
        return out
    except Exception:
        return []


def build_structure(pages_out, heads, outline, backend):
    """抽取文档结构（全部带页码/段落号）：标题、作者、摘要、章节树、图/表题注、公式编号、参考文献、页眉页脚。"""
    paras = [(pg["page"], p) for pg in pages_out for p in pg["paragraphs"] if p["text"].strip()]
    s = {"backend": backend, "n_pages": len(pages_out), "title": None, "authors": None, "abstract": None,
         "sections": [], "figure_captions": [], "table_captions": [], "equations": [], "references": None,
         "headers_footers": [], "notes": []}
    # 标题：第 1 页字号最大/加粗的短段落；无字号信息时取第 1 页前 3 段中最短的
    p1 = [(pg, p) for pg, p in paras if pg == 1][:12]
    cand = [(p["size"], p) for _, p in p1 if 8 <= len(p["text"]) <= 300 and (p.get("size") or 0) > 0]
    if cand:
        s["title"] = {"text": max(cand, key=lambda x: x[0])[1]["text"], "page": 1, "id": max(cand, key=lambda x: x[0])[1]["id"], "how": "largest-font"}
    elif p1:
        # 无字号信息：取第 1 页前 6 段里"像标题"的（短、不以句号结尾、不是版权/arXiv/许可证行）
        bad = re.compile(r"(arxiv|doi|license|licence|provided proper|copyright|©|reserved|journalistic|submitted|accepted|proceedings|conference)", re.I)
        pick = None
        for _, p in p1[:6]:
            t = p["text"].strip()
            if 12 <= len(t) <= 220 and not t.endswith((".", "。")) and not bad.search(t) and not re.match(r"^[\[\(†*]", t) \
                    and re.search(r"[A-Za-z\u4e00-\u9fff]{3,}", t):
                pick = p
                break
        pick = pick or p1[0][1]
        s["title"] = {"text": pick["text"], "page": 1, "id": pick["id"], "how": "first-title-like-paragraph"}
    # 作者：标题段之后 1–3 段里"像作者行"的（带上标标记/多个大写人名），再跟一行机构；否则取含机构关键词的行
    AFF = r"(University|Universit|Institute|Laborator|College|School|Department|大学|学院|研究所|实验室|Center|Academy|Research)"
    p1_paras = [(pg, p) for pg, p in paras if pg == 1][:12]
    title_idx = next((k for k, (_, p) in enumerate(p1_paras) if s["title"] and p["id"] == s["title"]["id"]), None)
    how = "heuristic-author-line-after-title"
    if title_idx is not None:
        for k in range(title_idx + 1, min(title_idx + 4, len(p1_paras))):
            t = p1_paras[k][1]["text"]
            if re.match(r"^(abstract|summary|摘要)", t, re.I):
                break
            names = len(re.findall(r"\b[A-Z][a-z]{2,}\b", t))
            if (re.search(r"[∗†*¹²³¹²³]|\d", t) and names >= 2) or names >= 4 or ("," in t and names >= 3):
                aff = ""
                for k2 in range(k + 1, min(k + 3, len(p1_paras))):
                    t2 = p1_paras[k2][1]["text"]
                    if re.search(AFF, t2, re.I) and len(t2) < 400:
                        aff = t2
                        break
                s["authors"] = {"text": (t[:300] + (" | 机构: " + aff) if aff else t[:300]), "page": 1, "id": p1_paras[k][1]["id"], "how": how}
                break
    if not s["authors"]:
        for pg, p in paras[:8]:
            t = p["text"]
            if re.search(AFF, t, re.I) and not re.search(r"^(abstract|summary|摘要)", t, re.I):
                s["authors"] = {"text": t[:400], "page": pg, "id": p["id"], "how": "heuristic-affiliation-line"}
                break
    # 摘要：标签段过短时，向后拼接正文段（跳过 arXiv 侧边竖排水印、页码等碎片）
    for i, (pg, p) in enumerate(paras[:20]):
        m = re.match(r"^(abstract|summary|摘要)\b[:：\.]?\s*(.*)$", p["text"], re.I)
        if m:
            text = m.group(2).strip()
            j = i + 1
            while len(text) < 250 and j < len(paras) and j < i + 5 and paras[j][0] == pg:
                nxt = paras[j][1]["text"].strip()
                digits = sum(ch.isdigit() for ch in nxt)
                if len(nxt) >= 25 and digits / max(1, len(nxt)) < 0.3:
                    text = (text + " " + nxt).strip()
                j += 1
            s["abstract"] = {"text": text[:1500], "page": pg, "id": p["id"]}
            break
    # 章节树：书签优先，否则标题候选
    if outline:
        s["sections"] = [{"title": o["title"], "page": o["page"], "depth": o["depth"], "source": "pdf-outline"} for o in outline]
    else:
        for h in heads:
            if h["score"] >= 4:
                s["sections"].append({"title": h["text"], "page": h["page"], "id": h["para"], "depth": h["depth"], "source": "heading-candidate"})
    # 题注 / 公式 / 参考文献 / 页眉页脚
    for pg, p in paras:
        t = p["text"].strip()
        m = re.match(r"^(fig(?:ure)?\.?|图)\s*([A-Z]?\d+[A-Za-z]?)\s*[:.．—–-]?\s*(.{0,200})", t, re.I)
        if m and len(m.group(3).strip()) > 8:
            s["figure_captions"].append({"label": m.group(1) + " " + m.group(2), "text": (m.group(3).strip())[:200], "page": pg, "id": p["id"]})
            continue
        m = re.match(r"^(table|表)\s*([A-Z]?\d+[A-Za-z]?)\s*[:.．—–-]?\s*(.{0,200})", t, re.I)
        if m and len(m.group(3).strip()) > 3:
            s["table_captions"].append({"label": m.group(1) + " " + m.group(2), "text": (m.group(3).strip())[:200], "page": pg, "id": p["id"]})
            continue
        if re.search(r"[=∑∫×÷±≤≥≈√^_\\]", t) and re.search(r"\([A-Z]?\d{1,3}[a-z]?\)\s*$", t) and len(t) < 400:
            s["equations"].append({"label": "(" + re.search(r"\(([A-Z]?\d{1,3}[a-z]?)\)\s*$", t).group(1) + ")", "page": pg, "id": p["id"]})
        if re.match(r"^(references?|bibliography|参考文献|引用文献)\s*$", t, re.I):
            s["references"] = {"page": pg, "id": p["id"]}
    # 参考文献条目数（粗略）
    if s["references"]:
        refp = s["references"]["page"]
        cnt = 0
        for pg, p in paras:
            if (pg > refp) and re.match(r"^\[?\d{1,3}[\].]\s", p["text"].strip()):
                cnt += 1
        s["references"]["entries_detected"] = cnt
        s["references"]["count_method"] = "paragraphs starting with [n]/n. after the heading (approx.)"
    # 页眉页脚：跨页重复的短行
    firsts, lasts = {}, {}
    for pg in pages_out:
        ps = [p for p in pg["paragraphs"] if p["text"].strip()]
        if not ps:
            continue
        f, l = ps[0]["text"].strip(), ps[-1]["text"].strip()
        if 2 <= len(f) <= 120:
            firsts.setdefault(re.sub(r"\d+", "#", f), set()).add(pg["page"])
        if 2 <= len(l) <= 120:
            lasts.setdefault(re.sub(r"\d+", "#", l), set()).add(pg["page"])
    for name, d in (("header", firsts), ("footer", lasts)):
        for k, pgs in d.items():
            if len(pgs) >= max(3, 0.5 * len(pages_out)):
                s["headers_footers"].append({"kind": name, "text_pattern": k, "pages": sorted(pgs)[:12], "n_pages": len(pgs)})
    if not s["title"]:
        s["notes"].append("标题未能识别，请人工看第 1 页")
    if s["authors"]:
        s["notes"].append("作者行是按机构关键词猜的，需人工确认")
    if not s["sections"]:
        s["notes"].append("未识别到章节标题，请人工看 headings.txt 或第 1–2 页")
    return s


def write_structure(s, out_dir):
    with open(os.path.join(out_dir, "structure.json"), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    L = [f"# 文档结构（自动抽取，{s['n_pages']} 页，后端 {s['backend']}）",
         f"- 标题【p.1¶{s['title']['id'].split('¶')[-1] if s['title'] else '?'}】 {s['title']['text'] if s['title'] else '未识别'}",
         f"- 作者【p.{s['authors']['page'] if s['authors'] else '?'}】 {s['authors']['text'][:160] if s['authors'] else '未识别（启发式）'}",
         f"- 摘要【p.{s['abstract']['page'] if s['abstract'] else '?'}】 {(s['abstract']['text'][:160] + '…') if s['abstract'] and len(s['abstract']['text']) > 160 else (s['abstract']['text'] if s['abstract'] else '未识别')}",
         "- 章节树（写笔记第 2 节时照此顺序）："]
    for sec in s["sections"]:
        L.append(f"  {'  ' * sec['depth']}- 【p.{sec['page']}】 {sec['title']}")
    L.append(f"- 图题注 {len(s['figure_captions'])} 条：" + "；".join(f"{c['label']}(p.{c['page']})" for c in s["figure_captions"][:30]))
    L.append(f"- 表题注 {len(s['table_captions'])} 条：" + "；".join(f"{c['label']}(p.{c['page']})" for c in s["table_captions"][:30]))
    L.append(f"- 公式编号 {len(s['equations'])} 个：" + "；".join(f"{e['label']} p.{e['page']}" for e in s["equations"][:40]))
    if s["references"]:
        L.append(f"- 参考文献：起 p.{s['references']['page']}，约 {s['references'].get('entries_detected', '?')} 条")
    for h in s["headers_footers"]:
        L.append(f"- {h['kind']}：'{h['text_pattern']}' 出现在 {h['n_pages']} 页")
    for n in s["notes"]:
        L.append(f"- 注意：{n}")
    with open(os.path.join(out_dir, "structure.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="把 PDF 解析成带页码/段落编号的 paper.json 与 paper.txt")
    ap.add_argument("pdf")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", default=None, help="只解析这些页，如 1-20")
    ap.add_argument("--no-tables", action="store_true")
    ap.add_argument("--ocr", action="store_true", help="对无文字层的页面调用 tesseract")
    ap.add_argument("--ocr-pages", default=None, help="只对这些页 OCR，如 3,5-7")
    ap.add_argument("--backend", default=None, choices=["pdfplumber", "pymupdf", "pypdf", "pdftotext"], help="强制指定后端（默认按顺序回退）")
    args = ap.parse_args()

    first, last = 1, 10 ** 6
    if args.pages:
        a, _, b = args.pages.partition("-")
        first, last = int(a), int(b or a)
    os.makedirs(args.out, exist_ok=True)

    # 纯文本材料（txt/md）：按空行分段，整体作为第 1 页
    if args.pdf.lower().endswith((".txt", ".md")):
        raw = open(args.pdf, encoding="utf-8", errors="replace").read()
        blocks = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*\n", raw)]
        paras = [{"id": f"1¶{k}", "text": b, "size": 0, "bold": False, "bbox": [0, 0, 0, 0], "lines": 1, "in_table": False}
                 for k, b in enumerate([b for b in blocks if b], 1)]
        pages_out = [{"page": 1, "label": "1", "width": 0, "height": 0, "chars": sum(len(p["text"]) for p in paras),
                      "paragraphs": paras, "tables": [], "two_column": False}]
        two_col, backend = [], "text"
        heads, outline, body = [], [], 0
    else:
        pages_out, two_col, backend, heads, outline, body = [], [], None, None, [], 0

    backend_errors = []
    if not pages_out:
        chain = {"pdfplumber": [parse_with_pdfplumber], "pymupdf": [parse_with_fitz], "pypdf": [parse_with_pypdf], "pdftotext": [parse_with_pdftotext]} \
            .get(args.backend) if args.backend else (parse_with_pdfplumber, parse_with_fitz, parse_with_pypdf, parse_with_pdftotext)
        for fn in chain:
            try:
                if fn is parse_with_pdfplumber:
                    pages_out, two_col, backend = fn(args.pdf, first, last, not args.no_tables)
                else:
                    pages_out, two_col, backend = fn(args.pdf, first, last)
                if pages_out:
                    break
            except Exception as e:  # 换下一个后端
                backend_errors.append(f"{fn.__name__}: {type(e).__name__}: {e}")
    if not pages_out:
        print("解析失败：", "; ".join(backend_errors), file=sys.stderr)
        return 2

    # 扫描件检测与 OCR
    empty_pages = [pg["page"] for pg in pages_out if pg["chars"] < 40]
    ocr_done = []
    if empty_pages and args.ocr:
        targets = empty_pages
        if args.ocr_pages:
            sel = set()
            for part in args.ocr_pages.split(","):
                a, _, b = part.partition("-")
                sel.update(range(int(a), int(b or a) + 1))
            targets = [p for p in empty_pages if p in sel]
        try:
            texts = ocr_pages(args.pdf, targets)
            for pg in pages_out:
                if pg["page"] in texts and texts[pg["page"]].strip():
                    blocks = [b.strip() for b in texts[pg["page"]].split("\n\n") if b.strip()]
                    pg["paragraphs"] = [{"id": f"{pg['page']}¶{k}", "text": re.sub(r"\s+", " ", b), "size": 0, "bold": False,
                                         "bbox": [0, 0, 0, 0], "lines": 1} for k, b in enumerate(blocks, 1)]
                    pg["chars"] = sum(len(p["text"]) for p in pg["paragraphs"])
                    pg["ocr"] = True
                    ocr_done.append(pg["page"])
        except Exception as e:
            print(f"OCR 失败：{e}", file=sys.stderr)
    still_empty = [pg["page"] for pg in pages_out if pg["chars"] < 40]

    if heads is None:
        heads, body = detect_headings(pages_out)
        outline = pdf_outline(args.pdf)
    stats = {"backend": backend, "n_pages": len(pages_out), "total_chars": sum(pg["chars"] for pg in pages_out),
             "empty_pages": still_empty, "ocr_pages": ocr_done, "two_column_pages": two_col,
             "body_font_size": body, "n_tables": sum(len(pg["tables"]) for pg in pages_out), "backend_errors": backend_errors}
    data = {"file": os.path.abspath(args.pdf), "pages": pages_out, "headings": heads, "outline": outline, "stats": stats}
    with open(os.path.join(args.out, "paper.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    # paper.txt
    lines = []
    for pg in pages_out:
        lines.append(f"\n=== p.{pg['page']}{' (双栏)' if pg.get('two_column') else ''}{' (OCR)' if pg.get('ocr') else ''} ===")
        for p in pg["paragraphs"]:
            lines.append(f"[{p['id']}] {p['text']}")
        for k, t in enumerate(pg["tables"], 1):
            lines.append(f"[{pg['page']} 表{k}] {t['n_rows']}行×{t['n_cols']}列\n{t['text']}")
    with open(os.path.join(args.out, "paper.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    with open(os.path.join(args.out, "headings.txt"), "w", encoding="utf-8") as f:
        if outline:
            f.write("# PDF 书签目录（最可靠的章节结构）\n")
            for o in outline:
                f.write(f"{'  ' * o['depth']}- p.{o['page']} {o['title']}\n")
        f.write(f"\n# 标题候选（正文字号 {body}；分数≥4）\n")
        for h in heads:
            f.write(f"- p.{h['page']} [{h['para']}] 分{h['score']} 深{h['depth']} ({h['why']}) {h['text']}\n")

    print(f"后端={backend} 页数={len(pages_out)} 字符={stats['total_chars']} 表格={stats['n_tables']} "
          f"双栏页={len(two_col)} 空页={still_empty or '无'} OCR页={ocr_done or '无'}")
    print(f"每页字符数：", " ".join(f"{pg['page']}:{pg['chars']}" for pg in pages_out))
    print("标题候选数：", len(heads), "；书签目录条目：", len(outline))
    for h in heads[:60]:
        print(f"  p.{h['page']} [{h['para']}] {h['text']}")
    structure = build_structure(pages_out, heads, outline, backend)
    txt = write_structure(structure, args.out)
    print("---- 文档结构（structure.txt / structure.json）----")
    print(txt)
    if still_empty and not args.ocr:
        print(f"提示：第 {still_empty} 页几乎没有文字层（可能是扫描件/图片页）。用 --ocr 或渲染页面后人工读图，并在状态中说明。")
    return 3 if (still_empty and not ocr_done and stats["total_chars"] < 200 * len(pages_out)) else 0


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
