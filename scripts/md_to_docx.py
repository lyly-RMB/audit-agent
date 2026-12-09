# -*- coding: utf-8 -*-
"""Minimal Markdown -> DOCX converter for the submission templates.

Handles: #/##/### headings, pipe tables (with header separator row),
blockquotes (>), **bold** inline, paragraphs, --- rules (skipped).
Chinese rendered with SimSun (宋体). Runs in .pdf_venv (python-docx).
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

NAVY = RGBColor(0x1A, 0x3C, 0x6E)
GREY = RGBColor(0x5A, 0x5A, 0x5A)


def set_font(run, size=10.5, bold=False, color=None, font="宋体"):
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), font)
    rfonts.set(qn("w:ascii"), font)
    rfonts.set(qn("w:hAnsi"), font)


def add_runs(paragraph, text, size=10.5, color=None, base_bold=False):
    # split on **bold**
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = paragraph.add_run(part[2:-2])
            set_font(r, size=size, bold=True, color=color)
        else:
            r = paragraph.add_run(part)
            set_font(r, size=size, bold=base_bold, color=color)


def shade_cell(cell, hexcolor):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hexcolor)
    tcpr.append(shd)


def parse_table(lines, i):
    rows = []
    while i < len(lines) and lines[i].strip().startswith("|"):
        raw = lines[i].strip().strip("|")
        cells = [c.strip() for c in raw.split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            rows.append(cells)
        i += 1
    return rows, i


def convert(md_path, docx_path):
    lines = Path(md_path).read_text(encoding="utf-8").splitlines()
    doc = Document()
    # base style
    normal = doc.styles["Normal"]
    normal.font.name = "宋体"
    normal.font.size = Pt(10.5)
    normal._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
    for section in doc.sections:
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped == "---":
            i += 1
            continue
        if stripped.startswith("|"):
            rows, i = parse_table(lines, i)
            if not rows:
                continue
            ncols = max(len(r) for r in rows)
            table = doc.add_table(rows=0, cols=ncols)
            table.style = "Table Grid"
            for ri, row in enumerate(rows):
                cells = table.add_row().cells
                for ci in range(ncols):
                    text = row[ci] if ci < len(row) else ""
                    cell = cells[ci]
                    cell.text = ""
                    p = cell.paragraphs[0]
                    if ri == 0:
                        shade_cell(cell, "1A3C6E")
                        add_runs(p, text, size=9.5, color=RGBColor(0xFF, 0xFF, 0xFF), base_bold=True)
                    else:
                        if ri % 2 == 0:
                            shade_cell(cell, "EEF2F8")
                        add_runs(p, text, size=9.5)
            doc.add_paragraph()
            continue
        if stripped.startswith("### "):
            p = doc.add_paragraph()
            add_runs(p, stripped[4:], size=11, color=NAVY, base_bold=True)
            i += 1
            continue
        if stripped.startswith("## "):
            p = doc.add_paragraph()
            p.space_before = Pt(8)
            add_runs(p, stripped[3:], size=13, color=NAVY, base_bold=True)
            i += 1
            continue
        if stripped.startswith("# "):
            p = doc.add_paragraph()
            add_runs(p, stripped[2:], size=18, color=NAVY, base_bold=True)
            i += 1
            continue
        if stripped.startswith(">"):
            p = doc.add_paragraph()
            add_runs(p, stripped.lstrip("> ").strip(), size=9, color=GREY)
            i += 1
            continue
        if stripped.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            add_runs(p, stripped[2:], size=10.5)
            i += 1
            continue
        p = doc.add_paragraph()
        add_runs(p, stripped, size=10.5)
        i += 1

    doc.save(docx_path)
    print("DOCX written:", docx_path)


if __name__ == "__main__":
    convert(sys.argv[1], sys.argv[2])