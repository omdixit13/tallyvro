"""Convert TALLYVRO's two Markdown learning books to A4 PDFs (ReportLab 4.4.9)."""

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer,
)


DOCS = Path(__file__).resolve().parents[1] / "docs"
BOOKS = ("TALLYVRO_THEORY_BOOK", "TALLYVRO_BUILD_GUIDE")
INK = HexColor("#182526")
MUTED = HexColor("#405756")
ACCENT = HexColor("#12574c")
LINE = HexColor("#bdd1cd")
PAPER = HexColor("#eef5f3")
WIDTH = A4[0] - 104


def style(name, size, leading, *, font="Helvetica", color=INK, before=0, after=0, **kwargs):
    return ParagraphStyle(
        name, fontName=font, fontSize=size, leading=leading, textColor=color,
        spaceBefore=before, spaceAfter=after, **kwargs,
    )


STYLES = {
    "eyebrow": style("eyebrow", 10, 13, font="Helvetica-Bold", color=ACCENT, after=12),
    "title": style("title", 38, 42, font="Helvetica-Bold", after=18),
    "section": style("section", 25, 30, font="Helvetica-Bold", after=14, keepWithNext=True),
    "body": style("body", 11, 16, after=10),
    "theory_body": style("theory body", 10.5, 14, after=8),
    "caption": style("caption", 9, 12, font="Helvetica-Oblique", color=MUTED, after=12),
    "code": style(
        "code", 9, 13, font="Courier", backColor=PAPER, borderPadding=8,
        leftIndent=8, rightIndent=8, before=8, after=14,
    ),
    "contents": style("contents", 10, 14, color=MUTED, after=5),
}


def markup(text: str) -> str:
    tokens = re.split(r"(\`[^\`]+\`|\*\*[^*]+\*\*)", text)
    parts = []
    for token in tokens:
        if token.startswith("`") and token.endswith("`"):
            parts.append(f'<font face="Courier" size="9">{escape(token[1:-1])}</font>')
        elif token.startswith("**") and token.endswith("**"):
            parts.append(f"<b>{escape(token[2:-2])}</b>")
        else:
            parts.append(escape(token))
    return "".join(parts)


def diagram(number: int, lines: list[str]) -> KeepTogether:
    title, caption = (piece.strip() for piece in lines[0].split("|", 1))
    rows = [row.split(" > ") for row in lines[1:]]
    drawing = Drawing(WIDTH, 27 + 34 * len(rows))
    drawing.add(String(0, drawing.height - 12, title, fontName="Helvetica-Bold", fontSize=11, fillColor=INK))
    gap = 16
    for index, row in enumerate(rows):
        y = drawing.height - 26 - 34 * (index + 1)
        box_width = (WIDTH - gap * (len(row) - 1)) / len(row)
        for column, label in enumerate(row):
            x = column * (box_width + gap)
            drawing.add(Rect(x, y, box_width, 25, rx=3, ry=3, strokeColor=LINE, fillColor=PAPER))
            text_size = min(9, (box_width - 12) / stringWidth(label, "Helvetica", 1))
            drawing.add(String(
                x + box_width / 2, y + 9, label, fontName="Helvetica", fontSize=text_size,
                textAnchor="middle", fillColor=INK,
            ))
            if column < len(row) - 1:
                end = x + box_width + gap - 3
                drawing.add(Line(x + box_width + 3, y + 12.5, end - 4, y + 12.5, strokeColor=ACCENT))
                drawing.add(Polygon([end - 4, y + 15, end, y + 12.5, end - 4, y + 10], fillColor=ACCENT, strokeColor=None))
    return KeepTogether([Drawing(WIDTH, 5), drawing, Paragraph(
        markup(f"Figure {number}. {caption}"), STYLES["caption"],
    )])


def structure(source: Path) -> tuple[str, list[tuple[str, str]]]:
    lines = source.read_text(encoding="utf-8").splitlines()
    if not lines[0].startswith("# "):
        raise ValueError(f"Missing title in {source}")
    blocks = []
    code = None
    pending = []
    for line in lines[1:] + [""]:
        if line.startswith("```"):
            if code is None:
                code = line[3:]
            else:
                blocks.append((code or "code", "\n".join(pending)))
                code, pending = None, []
        elif code is not None:
            pending.append(line)
        elif line.startswith("## "):
            blocks.append(("section", line[3:]))
        elif line.strip():
            blocks.append(("paragraph", line))
    if code is not None:
        raise ValueError(f"Unclosed fenced code block in {source}")
    return lines[0][2:], blocks


def render(source: Path) -> None:
    title, blocks = structure(source)
    sections = [value for kind, value in blocks if kind == "section"]
    document = SimpleDocTemplate(
        str(source.with_suffix(".pdf")), pagesize=A4, title=title, author="TALLYVRO",
        leftMargin=52, rightMargin=52, topMargin=68, bottomMargin=55,
    )
    story = [
        Spacer(1, 50),
        Paragraph("TALLYVRO / ENGINEERING SERIES", STYLES["eyebrow"]),
        Paragraph(escape(title), STYLES["title"]),
    ]
    figure = 0
    intro = True
    is_theory = source.stem == BOOKS[0]
    body_style = STYLES["theory_body" if is_theory else "body"]
    section_number = 0
    for kind, value in blocks:
        if kind == "section":
            if intro:
                story.extend([Spacer(1, 12), Paragraph("CHAPTERS", STYLES["eyebrow"])])
                story.extend(Paragraph(markup(name), STYLES["contents"]) for name in sections)
                intro = False
            if not is_theory or section_number % 2 == 0:
                story.append(PageBreak())
            else:
                story.append(Spacer(1, 13))
            story.append(Paragraph(markup(value), STYLES["section"]))
            section_number += 1
        elif kind == "paragraph":
            story.append(Paragraph(markup(value), body_style))
        elif kind == "diagram":
            figure += 1
            story.append(diagram(figure, value.splitlines()))
        elif kind == "screenshot":
            relative, caption = value.splitlines()
            picture = Image(str(source.parent / relative), width=WIDTH - 12, height=235, kind="proportional")
            picture.hAlign = "LEFT"
            story.append(KeepTogether([Spacer(1, 6), picture, Spacer(1, 6), Paragraph(markup(caption), STYLES["caption"])]))
        else:
            story.append(Preformatted(value, STYLES["code"], maxLineLength=85))

    def page(canvas, doc):
        width, height = A4
        canvas.saveState()
        canvas.setFillColor(white)
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        canvas.setFillColor(ACCENT)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(52, height - 40, "TALLYVRO")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(width - 52, height - 40, title)
        canvas.setStrokeColor(LINE)
        canvas.line(52, height - 48, width - 52, height - 48)
        canvas.line(52, 39, width - 52, 39)
        canvas.setFillColor(MUTED)
        canvas.drawString(52, 25, "First-release learning edition")
        canvas.drawRightString(width - 52, 25, str(doc.page))
        canvas.restoreState()

    document.build(story, onFirstPage=page, onLaterPages=page)


if __name__ == "__main__":
    for book in BOOKS:
        render(DOCS / f"{book}.md")
