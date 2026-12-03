# -*- coding: utf-8 -*-
"""paperlib.py — 阅读笔记工具的公共函数：文本归一化、引文定位、paper.json 读取。

paper.json 由 extract_pdf.py 生成：
{
  "file": "...", "backend": "pdfplumber", "pages": [
    {"page": 1, "label": "1", "width": ..., "height": ..., "chars": 1234,
     "paragraphs": [{"id": "1¶1", "text": "...", "size": 10.5, "bold": false, "bbox": [..]}],
     "tables": [{"id": "表A", "rows": [[...]], "text": "..."}]}
  ],
  "headings": [...], "stats": {...}
}
"""
import difflib
import json
import re
import unicodedata

try:
    from rapidfuzz import fuzz as _fuzz  # 可选加速
except Exception:  # pragma: no cover
    _fuzz = None

PUNCT = {
    "，": ",", "；": ";", "：": ":", "（": "(", "）": ")", "【": "[", "】": "]",
    "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "－": "-", "‐": "-",
    "‑": "-", "～": "~", "．": ".", "、": ",", "。": ".", "《": "<", "》": ">",
    "×": "x", "≈": "=", "±": "±", "µ": "μ",
}
ANCHOR_RE = re.compile(r"【([^】]*)】")
ANCHOR_INNER_RE = re.compile(
    r'^\s*(?P<doc>[A-Za-z\u4e00-\u9fff]{0,8}(?:\s*\d+)?)?\s*'   # 可选文档前缀：SI / 附录A / Fig.S1 等
    r'p\.(?P<start>\d+)(?:\s*-\s*(?P<end>\d+))?'      # p.N 或 p.N-M
    r'(?:\s*¶\s*(?P<para>\d+))?'                             # ¶M
    r'(?:\s*(?:"(?P<q1>[^"]*)"|“(?P<q2>[^”]*)”|\'(?P<q3>[^\']*)\'))?'  # 引文
    r'\s*(?P<label>[^"“”]*)$'                                 # 表2 / 图3 / 式(4) 等
)

# 匹配分数阈值：>= 0.90 视为通过；0.75–0.90 为弱匹配（需人工看）；< 0.75 不通过
PASS, WEAK = 0.90, 0.75


def normalize(s: str) -> str:
    """归一化：NFKC、统一标点、去掉行尾连字符与所有空白、小写。用于引文比对。"""
    s = unicodedata.normalize("NFKC", s or "")
    s = "".join(PUNCT.get(ch, ch) for ch in s)
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", "", s)
    return s.lower()


class Paper:
    def __init__(self, paper_json_path):
        with open(paper_json_path, encoding="utf-8") as f:
            self.data = json.load(f)
        self.pages = {p["page"]: p for p in self.data["pages"]}
        self._norm_cache = {}
        self._para_index = {}
        for p in self.data["pages"]:
            for para in p.get("paragraphs", []):
                self._para_index[para["id"]] = para["text"]

    @property
    def n_pages(self):
        return len(self.pages)

    def page_text(self, n):
        return "\n".join(par["text"] for par in self.pages[n].get("paragraphs", []))

    def page_norm(self, n):
        if n not in self._norm_cache:
            self._norm_cache[n] = normalize(self.page_text(n))
        return self._norm_cache[n]

    def page_label(self, n):
        return self.pages[n].get("label") or str(n)

    def para_text(self, pid):
        return self._para_index.get(pid)


def best_match(quote: str, text_norm: str):
    """在归一化文本中为引文找最佳窗口。返回 (score, start, end)。完全包含返回 1.0。"""
    q = normalize(quote)
    if not q:
        return 0.0, -1, -1
    if q in text_norm:
        i = text_norm.index(q)
        return 1.0, i, i + len(q)
    if _fuzz is not None:
        try:
            res = _fuzz.partial_ratio_alignment(q, text_norm)
            if res is None:
                return 0.0, -1, -1
            return res.score / 100.0, res.dest_start, res.dest_end
        except Exception:
            pass
    best, bi = 0.0, -1
    ql = len(q)
    sm = difflib.SequenceMatcher(None, q, "", autojunk=False)
    for i in range(0, max(1, len(text_norm) - ql + 1)):
        w = text_norm[i:i + ql]
        if sm.real_quick_ratio() < PASS and i % 3:
            continue
        sm.set_seq2(w)
        if sm.quick_ratio() <= best:
            continue
        r = sm.ratio()
        if r > best:
            best, bi = r, i
    return best, bi, bi + ql


def parse_anchor(inner: str):
    """解析 【...】 内部文本。返回 dict 或 None（不是合法锚点）。"""
    m = ANCHOR_INNER_RE.match(inner.strip())
    if not m:
        return None
    d = m.groupdict()
    quote = d.get("q1") or d.get("q2") or d.get("q3") or ""
    return {
        "raw": inner.strip(),
        "doc": (d.get("doc") or "").strip(),
        "page": int(d["start"]),
        "page_end": int(d["end"]) if d.get("end") else None,
        "para": int(d["para"]) if d.get("para") else None,
        "quote": quote.strip(),
        "label": (d.get("label") or "").strip(),
    }


def iter_anchors(text):
    """遍历文本中的所有锚点。返回 (line_no, anchor_dict, is_valid_syntax)。"""
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in ANCHOR_RE.finditer(line):
            a = parse_anchor(m.group(1))
            out.append((ln, a, a is not None))
    return out


def verify_anchor(paper: Paper, a):
    """核验一个锚点。返回 dict：ok, score, kind, found_on, detail。"""
    res = {"raw": a["raw"], "page": a["page"], "para": a["para"], "quote": a["quote"],
           "label": a["label"], "ok": False, "score": 0.0, "kind": "invalid", "detail": ""}
    if a.get("doc"):  # 补充材料/附录等其他文档的锚点：本脚本不核验，标为 external
        res.update(ok=True, kind="external", detail=f"外部文档锚点（{a['doc']}），未经脚本核验，人工确认")
        return res
    if a["page"] not in paper.pages:
        res["detail"] = f"页码 {a['page']} 超出范围（1-{paper.n_pages}）"
        return res
    pages = [a["page"]] if not a["page_end"] else list(range(a["page"], a["page_end"] + 1))
    pages = [p for p in pages if p in paper.pages]
    if a["quote"]:
        best = (0.0, -1, -1, None)
        for p in pages:
            s, i, j = best_match(a["quote"], paper.page_norm(p))
            if s > best[0]:
                best = (s, i, j, p)
        score, _, _, found = best
        res["score"] = round(score, 3)
        res["kind"] = "quote"
        if a["para"] is not None:
            pid = f'{a["page"]}¶{a["para"]}'
            if pid not in paper._para_index:
                res["detail"] = f"段落 {pid} 不存在（该页共 {len(paper.pages[a['page']].get('paragraphs', []))} 段）"
                # 引文仍可能正确，继续按引文判断
        if score >= PASS:
            res["ok"] = True
            res["found_on"] = found
            res["detail"] = "引文逐字匹配" if score >= 0.999 else f"模糊匹配 {score:.2f}（p.{found}）"
        else:
            # 在全文找引文实际所在页，给出修改建议
            hit = None
            for p in range(1, paper.n_pages + 1):
                s, _, _ = best_match(a["quote"], paper.page_norm(p))
                if s >= PASS:
                    hit = (p, s)
                    break
            if hit:
                res["kind"] = "wrong_page"
                res["found_on"] = hit[0]
                res["detail"] = f"引文实际在 p.{hit[0]}（相似度 {hit[1]:.2f}），请改页码"
            else:
                res["detail"] = f"全文未找到该引文（最高相似度 {score:.2f}）；请改为逐字引文或删除锚点"
    else:
        res["kind"] = "label" if a["label"] else "page"
        if a["label"]:
            res["detail"] = f"定位到 p.{a['page']} 的 {a['label']}（无引文，人工核对）"
        else:
            res["detail"] = f"仅定位到 p.{a['page']}（无引文，弱锚点）"
        if a["para"] is not None and f"{a['page']}¶{a['para']}" not in paper._para_index:
            res["detail"] += f"；段落 {a['page']}¶{a['para']} 不存在"
            return res
        res["ok"] = True
    return res


NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+%?|\d+%|\d{4,})(?![\w])")


def extract_numbers(line: str):
    """提取需要核对的数值：小数、百分比、带千分位、≥4 位整数。页码/编号不核对。"""
    line = ANCHOR_RE.sub("", line)  # 去掉锚点里的数字
    line = re.sub(r"\bK\d+\b|\b(?:p|式|图|表|Table|Fig\.?|Figure|Equation|Eq\.?)\s*\d+", "", line)
    return NUM_RE.findall(line)


def check_number(num: str, paper: Paper):
    """数值是否出现在论文中（去千分位逗号后比对）。"""
    cands = {num.replace(",", ""), num}
    for c in list(cands):
        if c.endswith("%"):
            cands.add(c[:-1] + " %")
            cands.add(c[:-1] + "%")
    for p in range(1, paper.n_pages + 1):
        tn = paper.page_norm(p)
        for c in cands:
            if normalize(c) in tn:
                return p
    return None
