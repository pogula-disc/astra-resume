"""Local text import and clean, single-column exports."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from xml.sax.saxutils import escape
import re
import subprocess
import sys

from docx import Document
from docx.oxml import OxmlElement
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
from .candidate import LINKEDIN, POSITION, candidate_name, section_key
from .layout import CLIENT, ROLE, DATE, LOOKUP, RESP, TITLE, BULLET, heading

LIMIT = 5 * 1024 * 1024
OFFICE_TYPES = {
    "doc": "application/msword",
    "odt": "application/vnd.oasis.opendocument.text",
    "rtf": "application/rtf",
}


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


def check_archive(data, kind):
    with ZipFile(BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 30_000_000 or len(z.infolist()) > 1000:
            raise ValueError("Oversized document. Paste the resume text instead.")
        if kind == "odt" and ("content.xml" not in z.namelist() or
                              z.read("mimetype").strip() != OFFICE_TYPES[kind].encode()):
            raise ValueError("Use a valid OpenDocument text file.")


def word_text(data):
    check_archive(data, "docx")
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


def office_text(data, kind):
    # Some older Word exports use RTF with a .doc extension.
    rich_text = data.lstrip().startswith(b"{\\rtf")
    if kind == "doc" and rich_text:
        kind = "rtf"
    if kind == "rtf" and not rich_text:
        raise ValueError("Use a valid RTF document or paste its text.")
    if kind == "doc" and not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError("Use a Word 97–2003 DOC file or save it as DOCX.")
    if kind == "odt":
        check_archive(data, kind)
    try:
        # Keep these parsers off the normal DOCX/PDF import and startup paths.
        from kreuzberg import ExtractionConfig, extract_bytes_sync
    except ImportError:
        # Intel Macs have a built-in converter and no compatible wheel.
        if sys.platform != "darwin":
            raise ValueError("Install the updated requirements and restart Astra to read this file type.") from None
        output = subprocess.run(
            ["/usr/bin/textutil", "-convert", "txt", "-format", kind, "-encoding", "UTF-8",
             "-noload", "-stdin", "-stdout"],
            input=data, capture_output=True, check=True, timeout=12)
        return output.stdout.decode("utf-8-sig")
    config = ExtractionConfig(use_cache=False, disable_ocr=True, enable_quality_processing=False,
                              extraction_timeout_secs=12)
    return extract_bytes_sync(data, OFFICE_TYPES[kind], config=config).content


def pdf_text(doc):
    pages = [page.extract_text() or "" for page in doc.pages]
    if not all(p.strip() for p in pages):
        raise ValueError("A PDF page has no readable text. Paste the complete text.")
    text = "\n".join(pages)
    # A visible "LinkedIn" label may hide the URL in a PDF link annotation.
    # Read only public profile URL shapes. Never follow links or execute actions.
    links = []
    for page in doc.pages:
        for ref in (page["/Annots"] if "/Annots" in page else []):
            annotation = ref.get_object()
            action = annotation.get("/A") if isinstance(annotation, dict) else None
            if not action:
                continue
            action = action.get_object()
            url = action.get("/URI") if isinstance(action, dict) else None
            if (isinstance(url, str) and LINKEDIN.fullmatch(url) and "/in/" in url
                    and url.split("linkedin.com/")[-1].rstrip("/") not in text and url not in links):
                links.append(url)
    if links:
        lines = text.split("\n")
        lines[1:1] = links
        text = "\n".join(lines)
    return text


def extract(name, data):
    if len(data) > LIMIT:
        raise ValueError("Choose a file of 5 MB or less.")
    try:
        match Path(name).suffix.lower():
            case ".txt" | ".md" | ".markdown":
                text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
            case ".docx":
                text = word_text(data)
            case (".doc" | ".odt" | ".rtf") as ext:
                text = office_text(data, ext[1:])
            case ".pdf":
                doc = PdfReader(BytesIO(data))
                if doc.is_encrypted or len(doc.pages) > 30:
                    raise ValueError("Use an unlocked PDF of at most 30 pages.")
                text = pdf_text(doc)
            case _:
                raise ValueError("Choose a DOCX, DOC, text PDF, ODT, RTF, TXT or Markdown file.")
    except ValueError as exc:
        if type(exc) is ValueError:
            raise
        raise ValueError("Could not read this file. Paste its text instead.") from None
    except Exception:
        raise ValueError("Could not read this file. Paste its text instead.") from None
    if not text.strip() or re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", text):
        raise ValueError("No usable plain text found. Paste the complete text.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# One paragraph hierarchy drives the browser, Word and PDF layouts.
# Size, leading, space before/after, bold, colour, keep with following paragraph.
STYLES = {
    "name":    (29, 34, 0, 4, True, "162F48", True),
    "contact": (10, 14, 0, 2, False, "40566B", True),
    "section": (13, 17, 13, 6, True, "096659", True),
    "client":  (12, 16, 9, 2, True, "162F48", True),
    "role":    (11, 15, 1, 3, True, "253E56", True),
    "label":   (10, 14, 3, 2, True, "466073", True),
    "body":    (10.5, 15, 0, 4, False, "203346", False),
    "bullet":  (10.5, 15, 0, 4, False, "203346", False),
}


def styled(text):
    lines = text.splitlines()
    name = candidate_name(lines)
    named = experience = previous_bullet = False
    header = True
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        key = heading(line)
        section = section_key(line)
        if section in LOOKUP:
            header = False
            experience = LOOKUP[section] == "experience"
        if key in LOOKUP:
            kind = "section"
        elif header and not named and name and name in line:
            kind, named = "name", True
        elif CLIENT.match(line):
            kind, header, experience = "client", False, True
        elif RESP.fullmatch(key):
            kind = "label"
        elif BULLET.match(line):
            kind = "bullet"
        elif header:
            kind = "role" if POSITION.search(line) and len(line.split()) <= 8 else "contact"
        elif experience and (ROLE.match(line) or TITLE.search(line) or DATE.search(line)):
            kind = "role"
        elif experience and previous_bullet and len(line.split()) <= 7 and not line.endswith((".", ":")):
            kind = "client"
        else:
            kind = "body"
        previous_bullet = kind == "bullet"
        yield line, kind


def word(text):
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    page = doc.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.left_margin = page.right_margin = Inches(.8)
    page.top_margin = page.bottom_margin = Inches(.7)
    for line, kind in styled(text):
        size, leading, before, after, bold, color, keep = STYLES[kind]
        p = doc.add_paragraph(style={"name":"Title", "section":"Heading 1"}.get(kind, "Normal"))
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.line_spacing = Pt(leading)
        fmt.keep_with_next = keep
        fmt.widow_control = True
        if kind == "bullet":
            fmt.left_indent, fmt.first_line_indent = Pt(14), Pt(-14)
        if kind in ("name", "section"):
            # Override the default Word title underline. Use a fine rule on sections only.
            borders = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            for attr, val in dict(val="single" if kind == "section" else "nil", sz="4",
                                  space="2", color="9EBEB8").items():
                bottom.set(qn("w:"+attr), val)
            borders.append(bottom)
            p._p.get_or_add_pPr().insert_element_before(borders, "w:spacing", "w:ind")
        font = p.add_run(line).font
        font.name = "Georgia" if kind == "name" else "Arial"
        font.size, font.bold = Pt(size), bold
        font.color.rgb = RGBColor.from_string(color)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


class Section(Paragraph):
    def draw(self):
        super().draw()
        self.canv.saveState()
        self.canv.setStrokeColor("#9EBEB8")
        self.canv.setLineWidth(.5)
        self.canv.line(0, -1, self.width, -1)
        self.canv.restoreState()


def pdf(text):
    for name, file in (("Body", "Vera.ttf"), ("Strong", "VeraBd.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, file))
    # Prefer an installed serif face and embed its glyphs so the viewer cannot
    # substitute a font with different letter widths. Vera Bold is always bundled.
    if "ResumeName" not in pdfmetrics.getRegisteredFontNames():
        for path in ("/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
                     "C:/Windows/Fonts/georgiab.ttf",
                     "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "VeraBd.ttf"):
            if Path(path).is_file() or path == "VeraBd.ttf":
                pdfmetrics.registerFont(TTFont("ResumeName", path))
                break
    out = BytesIO()
    story = []
    for line, kind in styled(text):
        size, leading, before, after, bold, color, keep = STYLES[kind]
        font = "Strong" if bold else "Body"
        chars = pdfmetrics.getFont(font).face.charWidths
        if any(ord(c) not in chars for c in line if not c.isspace()):
            raise ValueError("The PDF font lacks a character in this resume. Download Word or TXT to preserve it.")
        if kind == "name" and all(ord(c) in pdfmetrics.getFont("ResumeName").face.charWidths for c in line):
            font = "ResumeName"
        indent = 14 if kind == "bullet" else 0
        style = ParagraphStyle(kind, fontName=font, fontSize=size, leading=leading,
                               textColor="#" + color, spaceBefore=before, spaceAfter=after,
                               keepWithNext=keep, leftIndent=indent, firstLineIndent=-indent,
                               allowWidows=False, allowOrphans=False)
        paragraph = Section if kind == "section" else Paragraph
        story.append(paragraph(escape(line), style))
    SimpleDocTemplate(out, pagesize=letter, leftMargin=52, rightMargin=52,
                      topMargin=44, bottomMargin=44, title="Resume").build(story)
    return out.getvalue()
