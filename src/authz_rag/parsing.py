"""Document parsing and cleaning (PRD L2.1-L2.3).

Every format becomes a ``ParsedDoc``: an ordered list of typed blocks (heading, para, step, table)
with page numbers where the format has pages. The structure-aware chunker works on these blocks.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

OCR_REVIEW_CONFIDENCE = 60.0          # mean Tesseract word confidence below this -> page goes to review

_STEP = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]\s+(.*\S)")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)")
_PAGE_NO = re.compile(r"^(page\s*)?\d+(\s*(of|/)\s*\d+)?$", re.I)


@dataclass
class Block:
    kind: str                      # heading | para | step | table
    text: str
    level: int = 0                 # heading level (1 = title)
    page: Optional[int] = None     # 1-based, None for formats without pages
    step: Optional[str] = None     # "4" or "2.1" for numbered SOP steps


@dataclass
class ParsedDoc:
    title: str
    blocks: list[Block]
    ocr: bool = False
    ocr_confidence: Optional[float] = None
    review_pages: list[int] = field(default_factory=list)   # empty or low-confidence pages (L2.2)

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


class ParseError(ValueError):
    """Unsupported format, bad encoding or no extractable text (L2.7: reject, never index)."""


# ------------------------------------------------------------------------------------------ cleaning
def normalize(text: str) -> str:
    """Unicode NFC, de-hyphenate words split across lines, collapse runs of spaces (L2.3)."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\u00ad", "")
    text = re.sub(r"(\w)-\n([a-z])", r"\1\2", text)
    return re.sub(r"[ \t]+", " ", text)


def strip_headers_footers(pages: list[str]) -> list[str]:
    """Drop page-number lines, and first/last lines repeated on >= 60% of pages (L2.3)."""
    split = [[ln.strip() for ln in p.splitlines() if ln.strip()] for p in pages]
    key = lambda ln: re.sub(r"\d+", "#", ln.lower())  # noqa: E731  "Page 3" == "Page 7"
    repeated: set[str] = set()
    if len(pages) >= 3:
        edges = Counter(key(ln) for lines in split for ln in {*lines[:1], *lines[-1:]})
        repeated = {k for k, n in edges.items() if n >= 0.6 * len(pages)}
    out = []
    for lines in split:
        kept = [ln for i, ln in enumerate(lines)
                if not _PAGE_NO.match(ln) and not ((i == 0 or i == len(lines) - 1) and key(ln) in repeated)]
        out.append("\n".join(kept))
    return out


def table_to_markdown(rows: list[list[str]]) -> str:
    rows = [[(c or "").strip().replace("|", "\\|").replace("\n", " ") for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------- text-like
def _blocks_from_lines(lines: list[str], page: Optional[int], guess_headings: bool) -> list[Block]:
    """Markdown/plain-text line grammar: '#' headings, numbered steps, '|' tables, paragraphs."""
    out: list[Block] = []
    para: list[str] = []
    table: list[str] = []

    def flush() -> None:
        if para:
            out.append(Block("para", " ".join(para), page=page))
            para.clear()
        if table:
            out.append(Block("table", "\n".join(table), page=page))
            table.clear()

    for raw in lines:
        ln = raw.strip()
        if not ln:
            flush()
            continue
        if ln.startswith("|"):
            if para:
                flush()
            table.append(ln)
            continue
        if table:
            flush()
        m = _MD_HEADING.match(ln)
        if m:
            flush()
            out.append(Block("heading", m.group(2), level=len(m.group(1)), page=page))
            continue
        m = _STEP.match(ln)
        if m:
            flush()
            out.append(Block("step", ln, page=page, step=m.group(1)))
            continue
        if guess_headings and not para and _looks_like_heading(ln):
            out.append(Block("heading", ln, level=2, page=page))
            continue
        if out and out[-1].kind == "step" and not para:
            out[-1].text += " " + ln      # wrapped continuation of a numbered step
            continue
        para.append(ln)
    flush()
    return out


def _looks_like_heading(ln: str) -> bool:
    """PDF text has no styles: a short line with no closing punctuation that starts uppercase."""
    return len(ln.split()) <= 8 and ln[0].isupper() and ln[-1] not in ".,;:)" and not _PAGE_NO.match(ln)


def parse_markdown(text: str) -> list[Block]:
    return _blocks_from_lines(normalize(text).splitlines(), None, guess_headings=False)


# ------------------------------------------------------------------------------------------- PDF
def parse_pdf(data: bytes) -> tuple[list[Block], bool, Optional[float], list[int]]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = [normalize(p.extract_text() or "") for p in reader.pages]
    ocr_used, confs, review = False, [], []
    for i, txt in enumerate(pages):
        if txt.strip():
            continue
        ocr = _ocr_page(data, i)                       # scanned page (L2.2)
        if ocr is None:
            review.append(i + 1)                       # OCR unavailable: no text, flag for review
            continue
        pages[i], conf = normalize(ocr[0]), ocr[1]
        ocr_used = True
        confs.append(conf)
        if conf < OCR_REVIEW_CONFIDENCE:
            review.append(i + 1)
    blocks = []
    for i, txt in enumerate(strip_headers_footers(pages)):
        blocks += _blocks_from_lines(txt.splitlines(), i + 1, guess_headings=True)
    return blocks, ocr_used, (sum(confs) / len(confs) if confs else None), review


def _ocr_page(data: bytes, index: int) -> Optional[tuple[str, float]]:
    """Tesseract OCR of one page; None when pytesseract/pypdfium2/tesseract are not installed."""
    try:
        import pypdfium2 as pdfium
        import pytesseract
        img = pdfium.PdfDocument(data)[index].render(scale=300 / 72).to_pil()
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    except Exception:
        return None
    words = [(w, float(c)) for w, c in zip(d["text"], d["conf"]) if w.strip() and float(c) >= 0]
    if not words:
        return None
    return " ".join(w for w, _ in words), sum(c for _, c in words) / len(words)


# ------------------------------------------------------------------------------------------ DOCX
def parse_docx(data: bytes) -> list[Block]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(io.BytesIO(data))
    out: list[Block] = []
    for el in d.element.body.iterchildren():           # body order keeps tables where they appear
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "tbl":
            t = Table(el, d)
            md = table_to_markdown([[c.text for c in r.cells] for r in t.rows])
            if md:
                out.append(Block("table", md))
        elif tag == "p":
            p = Paragraph(el, d)
            text = normalize(p.text).strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style == "Title":
                out.append(Block("heading", text, level=1))
            elif style.startswith("Heading"):
                lvl = style.split()[-1]
                out.append(Block("heading", text, level=int(lvl) + 1 if lvl.isdigit() else 2))
            elif (m := _STEP.match(text)):
                out.append(Block("step", text, step=m.group(1)))
            else:
                out.append(Block("para", text))
    return out


# ------------------------------------------------------------------------------------------ XLSX
def parse_xlsx(data: bytes) -> list[Block]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out: list[Block] = []
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        md = table_to_markdown(rows)
        if md:
            out += [Block("heading", ws.title, level=2), Block("table", md)]
    return out


# ------------------------------------------------------------------------------------------ entry
def parse_bytes(data: bytes, filename: str) -> ParsedDoc:
    ext = Path(filename).suffix.lower()
    ocr, conf, review = False, None, []
    if ext in (".md", ".markdown", ".txt"):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ParseError("bad_encoding") from e
        blocks = parse_markdown(text)
    elif ext == ".pdf":
        blocks, ocr, conf, review = parse_pdf(data)
    elif ext == ".docx":
        blocks = parse_docx(data)
    elif ext == ".xlsx":
        blocks = parse_xlsx(data)
    else:
        raise ParseError(f"unsupported_format:{ext or 'none'}")
    blocks = [b for b in blocks if b.text.strip()]
    if not any(b.kind != "heading" for b in blocks):
        raise ParseError("empty_text")
    title = next((b.text for b in blocks if b.kind == "heading"), Path(filename).stem)
    return ParsedDoc(title, blocks, ocr, conf, review)
