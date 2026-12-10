"""Local text import and clean, single-column exports."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from xml.sax.saxutils import escape
import re

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from pypdf import PdfReader
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate
from .layout import LOOKUP, RESP, BULLET, heading

LIMIT = 5 * 1024 * 1024


def word_lines(container):
    for item in container.iter_inner_content():
        if isinstance(item, Table):
            for row in item.rows:
                prev = None
                for cell in row.cells:
                    if cell._tc is not prev:
                        yield from word_lines(cell)
                    prev = cell._tc
            continue
        parts = []
        for run in item.iter_inner_content():
            parts.append(run.text)
            if isinstance(run, Hyperlink) and run.url and run.url != run.text:
                parts.append(f" ({run.url})")
        line = "".join(parts)
        if (item._p.xpath("./w:pPr/w:numPr") or (item.style and item.style.name.startswith("List Bullet"))) and line and not BULLET.match(line):
            line = "• " + line
        yield line


def word_text(data):
    with ZipFile(BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 30_000_000 or len(z.infolist()) > 1000:
            raise ValueError("Oversized Word document.")
    doc = Document(BytesIO(data))
    if doc.element.xpath(".//w:txbxContent|.//w:ins|.//w:del"):
        raise ValueError("Resolve tracked edits and convert text boxes to paragraphs, or paste the text.")
    headers, footers = [], []
    for section in doc.sections:
        for side, target in (("header", headers), ("footer", footers)):
            for prefix in ("first_page_", "", "even_page_"):
                part = getattr(section, prefix + side)
                if not part.is_linked_to_previous:
                    target.extend(word_lines(part))
    return "\n".join([*headers, *word_lines(doc), *footers])


def extract(name, data):
    if len(data) > LIMIT:
        raise ValueError("Choose a file under 5 MB.")
    try:
        match Path(name).suffix.lower():
            case ".txt" | ".md":
                text = data.decode("utf-8-sig")
            case ".docx":
                text = word_text(data)
            case ".pdf":
                doc = PdfReader(BytesIO(data))
                if doc.is_encrypted or len(doc.pages) > 30:
                    raise ValueError("Use an unlocked PDF of at most 30 pages.")
                pages = [page.extract_text() or "" for page in doc.pages]
                if not all(p.strip() for p in pages):
                    raise ValueError("A PDF page has no readable text. Paste the complete text.")
                text = "\n".join(pages)
            case _:
                raise ValueError("Choose a DOCX, text PDF, UTF-8 TXT or Markdown file.")
    except ValueError as exc:
        if type(exc) is ValueError:
            raise
        raise ValueError("Could not read this file. Paste its text instead.") from None
    except Exception:
        raise ValueError("Could not read this file. Paste its text instead.") from None
    if not text.strip() or re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", text):
        raise ValueError("No usable plain text found. Paste the complete text.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def styled(text):
    first = True
    for line in text.splitlines():
        if not line.strip():
            continue
        key = heading(line)
        if key in LOOKUP:
            style = "section"
        elif first:
            style = "name"
        elif RESP.fullmatch(key) or re.match(r"(?i)^(client|role|employer|company|title)\s*:", line):
            style = "role"
        elif BULLET.match(line):
            style = "bullet"
        else:
            style = "body"
        first = False
        yield line, style


# size, leading, space before, bold, text colour
STYLES = dict(name=(21, 25, 0, True, "172C46"), section=(12, 16, 10, True, "14675F"),
              role=(11, 14, 5, True, "172C46"), body=(10.5, 14, 0, False, "202D3C"),
              bullet=(10.5, 14, 0, False, "202D3C"))


def word(text):
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Inches(.82)
    sec.top_margin = sec.bottom_margin = Inches(.72)
    for line, kind in styled(text):
        size, leading, before, bold, color = STYLES[kind]
        p = doc.add_paragraph()
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(4)
        fmt.line_spacing = Pt(leading)
        fmt.keep_with_next = bold
        fmt.widow_control = True
        if kind == "bullet":
            fmt.left_indent, fmt.first_line_indent = Pt(14), Pt(-14)
        font = p.add_run(line).font
        font.name, font.size, font.bold = "Calibri", Pt(size), bold
        font.color.rgb = RGBColor.from_string(color)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def pdf(text):
    for name, file in (("Body", "Vera.ttf"), ("Strong", "VeraBd.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, file))
    out = BytesIO()
    story = []
    for line, kind in styled(text):
        size, leading, before, bold, color = STYLES[kind]
        font = "Strong" if bold else "Body"
        chars = pdfmetrics.getFont(font).face.charWidths
        if any(ord(c) not in chars for c in line if not c.isspace()):
            raise ValueError("The PDF font lacks a character in this resume. Download Word or TXT to preserve it.")
        indent = 14 if kind == "bullet" else 0
        style = ParagraphStyle(kind, fontName=font, fontSize=size, leading=leading,
                               textColor="#" + color, spaceBefore=before, spaceAfter=4,
                               keepWithNext=bold, leftIndent=indent, firstLineIndent=-indent)
        story.append(Paragraph(escape(line), style))
    SimpleDocTemplate(out, pagesize=letter, leftMargin=59, rightMargin=59,
                      topMargin=52, bottomMargin=52, title="Resume").build(story)
    return out.getvalue()
