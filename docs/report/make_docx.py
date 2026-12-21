"""Builds RAKSHAK_report.docx from report.html, so the report can be edited in Word.

Same look as the FlytBase assignment PDF: US Letter, Arial, black headings, light tables,
the logo on the first page only and a small italic footer with a rule on every page.
Usage: python docs/report/make_docx.py [v2]  (needs assets/architecture.png, cropped from the PDF)
"""
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = Path(__file__).parent
BLACK, GREY, BROWN = RGBColor(0, 0, 0), RGBColor(0x44, 0x44, 0x44), RGBColor(0x69, 0x5D, 0x46)
BORDER, HEAD_FILL, HL_FILL, LOG_FILL = "EAE9EA", "F3F0ED", "FAF8F6", "F6F6F4"
TEXT_WIDTH = 7.25  # inches between the 0.625 in side margins (7.2 at 0.65 in)


# ---- a tiny DOM, enough for the tags report.html uses ----
class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    @property
    def cls(self):
        return self.attrs.get("class", "").split()


class Tree(HTMLParser):
    VOID = {"br", "meta", "path", "rect", "img"}

    def __init__(self):
        super().__init__()
        self.root = self.cur = Node("root", [])

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in self.VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n.parent and n.tag != tag:
            n = n.parent
        if n.parent:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def find(node, tag):
    for c in node.children:
        if isinstance(c, Node):
            if c.tag == tag:
                return c
            hit = find(c, tag)
            if hit:
                return hit


# ---- docx helpers ----
def shade(cell, fill):
    pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), fill)
    pr.append(shd)


def borders(table, color=BORDER):
    pr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "6"); e.set(qn("w:color"), color)
        b.append(e)
    before_look(pr, b)


def cell_margins(table, pts=6):
    pr = table._tbl.tblPr
    m = OxmlElement("w:tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{side}")
        w = pts if side in ("left", "right") else max(2, pts // 2)
        e.set(qn("w:w"), str(w * 20)); e.set(qn("w:type"), "dxa")
        m.append(e)
    before_look(pr, m)


def before_look(pr, el):
    look = pr.find(qn("w:tblLook"))
    if look is not None:
        look.addprevious(el)
    else:
        pr.append(el)


def spacer(doc, pts=6):
    """A tiny empty paragraph after a table or box, so the next one does not touch it."""
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = Pt(pts)
    return p


def top_rule(paragraph):
    pr = paragraph._p.get_or_add_pPr()
    b = OxmlElement("w:pBdr")
    top = OxmlElement("w:top")
    top.set(qn("w:val"), "single"); top.set(qn("w:sz"), "6"); top.set(qn("w:color"), "888888"); top.set(qn("w:space"), "6")
    b.append(top)
    pr.append(b)


def field(paragraph, code, font_size=9):
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, code), ("separate", None), (None, "1"), ("end", None)):
        if kind:
            e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), kind)
        elif text == code:
            e = OxmlElement("w:instrText"); e.set(qn("xml:space"), "preserve"); e.text = f" {code} "
        else:
            e = OxmlElement("w:t"); e.text = text
        run._r.append(e)
    run.font.size, run.font.italic, run.font.color.rgb = Pt(font_size), True, BROWN


def runs(paragraph, node, bold=False, italic=False, mono=False, size=None, color=None):
    """Writes the inline content of node (text, b, i, a, span.mono, br) into paragraph."""
    for c in node.children:
        if isinstance(c, str):
            text = " ".join(c.split())
            if c[:1].isspace() and text:
                text = " " + text
            if c[-1:].isspace() and text and not text.endswith(" "):
                text += " "
            if not text.strip() and not text:
                continue
            r = paragraph.add_run(text)
            r.bold, r.italic = bold or None, italic or None
            if mono:
                r.font.name = "Consolas"; r.font.size = Pt(9.5)
            if size:
                r.font.size = Pt(size)
            if color:
                r.font.color.rgb = color
        elif c.tag == "br":
            paragraph.add_run().add_break()
        else:
            runs(paragraph, c, bold or c.tag in ("b", "th"), italic or c.tag == "i",
                 mono or "mono" in c.cls, size, color)
    # trim the leading space a newline in the HTML leaves behind
    if paragraph.runs and paragraph.runs[0].text.startswith(" "):
        paragraph.runs[0].text = paragraph.runs[0].text.lstrip()


def para(container, node, style=None, **kw):
    p = container.add_paragraph(style=style)
    note = "note" in node.cls
    runs(p, node, size=10 if note else None, color=GREY if note else None, **kw)
    return p


def table(doc, node):
    rows = [r for r in node.children if isinstance(r, Node) and r.tag == "tr"]
    cells = [[c for c in r.children if isinstance(c, Node) and c.tag in ("td", "th")] for r in rows]
    ncol = max(len(r) for r in cells)
    t = doc.add_table(rows=len(rows), cols=ncol)
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    borders(t); cell_margins(t)
    full = "full" in node.cls
    first = 1.6 if ncol == 2 else (2.6 if ncol >= 4 else 1.7)
    widths = [first] + [((TEXT_WIDTH if full else 6.4) - first) / (ncol - 1)] * (ncol - 1)
    if ncol == 3:
        widths = [1.7, 2.3, 3.25]
    if node.attrs.get("data-w"):
        widths = [float(w) for w in node.attrs["data-w"].split(",")]
    keep = True  # no table splits across pages
    for i, (row, src) in enumerate(zip(t.rows, rows)):
        no_split(row)
        if all(c.tag == "th" for c in cells[i]):
            header_row(row)
        for j, (cell, c) in enumerate(zip(row.cells, cells[i])):
            cell.width = Inches(widths[j])
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            # keep the whole table on one page: every row holds on to the next
            p.paragraph_format.keep_with_next = keep and (i < len(rows) - 1 or "keepnote" in node.cls)
            if "n" in c.cls:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            runs(p, c, bold=c.tag == "th" or "k" in c.cls or "hl" in src.cls, mono="mono" in c.cls)
            if c.tag == "th":
                shade(cell, HEAD_FILL)
            elif "hl" in src.cls:
                shade(cell, HL_FILL)
    sp = spacer(doc)
    sp.paragraph_format.keep_with_next = "keepnote" in node.cls


def header_row(row):
    """Marks a row as a table header, repeated if Word ever has to break the table."""
    e = OxmlElement("w:tblHeader")
    row._tr.get_or_add_trPr().append(e)


def no_split(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit")
    trPr.append(e)


def shots(doc, node):
    """div.shots: two images side by side, each with a one-line caption under it."""
    imgs = [c for c in node.children if isinstance(c, Node) and c.tag == "img"]
    caps = [c for c in node.children if isinstance(c, Node) and c.tag == "span"]
    t = doc.add_table(rows=2, cols=len(imgs))
    half = TEXT_WIDTH / len(imgs)
    for j, (img, cap) in enumerate(zip(imgs, caps)):
        top, bottom = t.rows[0].cells[j], t.rows[1].cells[j]
        top.width = bottom.width = Inches(half)
        p = top.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(HERE / img.attrs["src"]), width=Inches(half - 0.15))
        q = bottom.paragraphs[0]
        q.paragraph_format.space_after = Pt(0)
        runs(q, cap, size=9, color=GREY)
    for row in t.rows:
        no_split(row)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def boxed(doc, node):
    """A div.box or div.quote: a one-cell table with a light border."""
    t = doc.add_table(rows=1, cols=1)
    borders(t); cell_margins(t, 7)
    cell = t.rows[0].cells[0]
    cell.width = Inches(TEXT_WIDTH)
    no_split(t.rows[0])
    if any(isinstance(c, Node) and "mono" in c.cls for c in node.children):
        shade(cell, LOG_FILL)  # log and example blocks get a light tint
    if "quote" in node.cls:
        shade(cell, HL_FILL)
        runs(cell.paragraphs[0], node)
        cell.paragraphs[0].paragraph_format.space_after = Pt(0)
        spacer(doc)
        return
    else:
        cell.paragraphs[0].text = ""
        first = True
        for c in node.children:
            if not isinstance(c, Node):
                continue
            p = cell.paragraphs[0] if first else cell.add_paragraph()
            first = False
            if c.tag == "h3":
                runs(p, c, bold=True, size=12)
            elif "mono" in c.cls:
                p.paragraph_format.space_after = Pt(0)
                raw = "".join(x for x in c.children if isinstance(x, str))
                text = " ".join(line.strip() for line in raw.splitlines() if line.strip())  # keeps column spaces
                r = p.add_run(text.replace(" ", " ")); r.font.name = "Consolas"; r.font.size = Pt(9.5)
            else:
                note = "note" in c.cls
                runs(p, c, size=10 if note else None, color=GREY if note else None)
    paras = cell.paragraphs
    for q in paras:
        q.paragraph_format.keep_with_next = q is not paras[-1]
    paras[-1].paragraph_format.space_after = Pt(0)
    spacer(doc)


def simple_footer(sec, text):
    """One small grey line on every page: text, then Page X of Y."""
    sec.different_first_page_header_footer = False
    p = sec.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(0)
    def add(t):
        r = p.add_run(t)
        r.font.size, r.font.color.rgb = Pt(8.5), RGBColor(0x88, 0x88, 0x88)
    add(text + " · Page ")
    field(p, "PAGE", 8.5)
    add(" of ")
    field(p, "NUMPAGES", 8.5)
    for r in p.runs:
        r.font.italic, r.font.color.rgb = False, RGBColor(0x88, 0x88, 0x88)


def setup(doc, logo=True, body_pt=11, footer=True):
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = Inches(0.625)
    sec.top_margin, sec.bottom_margin = Inches(0.95), Inches(1.15 if footer else 0.7)
    sec.header_distance, sec.footer_distance = Inches(0.32), Inches(0.45)
    sec.different_first_page_header_footer = True

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name, normal.font.size, normal.font.color.rgb = "Arial", Pt(body_pt), BLACK
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    for name, size, before, after in (("Title", 20, 0, 6), ("Heading 1", 17, 14, 6), ("Heading 2", 13, 10, 4),
                                      ("Heading 3", 11, 8, 3)):
        s = styles[name]
        s.font.name, s.font.size, s.font.bold, s.font.color.rgb = "Arial", Pt(size), True, BLACK
        rf = s.element.rPr.rFonts
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(attr)) is not None:
                del rf.attrib[qn(attr)]
        rf.set(qn("w:ascii"), "Arial"); rf.set(qn("w:hAnsi"), "Arial")
        pf = s.paragraph_format
        pf.space_before, pf.space_after, pf.keep_with_next = Pt(before), Pt(after), True
        if name == "Title":  # drop the template's bottom border and big spacing
            pPr = s.element.get_or_add_pPr()
            for b in pPr.findall(qn("w:pBdr")):
                pPr.remove(b)
            s.font.italic = False
    for name in ("List Bullet", "List Number"):
        styles[name].paragraph_format.space_after = Pt(3)

    if logo:  # logo on the first page only
        hp = sec.first_page_header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hp.add_run().add_picture(str(HERE / "assets" / "flytbase-logo.png"), width=Inches(1.71))
    else:
        sec.top_margin = Inches(0.7)
    sec.header.paragraphs[0].text = ""

    if not footer:
        return
    for foot in (sec.first_page_footer, sec.footer):
        p = foot.paragraphs[0]
        top_rule(p)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run("RAKSHAK, a drone security analyst agent. Prabhav Khare, December 2026.\t")
        r.font.size, r.font.italic, r.font.color.rgb = Pt(9), True, BROWN
        r = p.add_run("Page ")
        r.font.size, r.font.italic, r.font.color.rgb = Pt(9), True, BROWN
        field(p, "PAGE")
        r = p.add_run(" of ")
        r.font.size, r.font.italic, r.font.color.rgb = Pt(9), True, BROWN
        field(p, "NUMPAGES")
        tabs = p.paragraph_format.tab_stops
        for pos in (3.25, 6.5):  # the Footer style's own centre and right stops
            tabs.add_tab_stop(Inches(pos), WD_TAB_ALIGNMENT.CLEAR)
        tabs.add_tab_stop(Inches(TEXT_WIDTH), WD_TAB_ALIGNMENT.RIGHT)
        p2 = foot.add_paragraph()
        r = p2.add_run("Prototype built for the FlytBase Agentic AI Engineer assignment. Not an official FlytBase product.")
        r.font.size, r.font.italic, r.font.color.rgb = Pt(9), True, BROWN


def build(source="report.html", out_name="RAKSHAK_report.docx", logo=True, body_pt=11, footer=True,
          footer_text=None, margin=None):
    tree = Tree()
    tree.feed((HERE / source).read_text(encoding="utf-8"))
    body = find(tree.root, "body")
    doc = Document()
    setup(doc, logo, body_pt, footer and not footer_text)
    if margin:
        global TEXT_WIDTH
        TEXT_WIDTH = 8.5 - 2 * margin
        sec = doc.sections[0]
        sec.left_margin = sec.right_margin = sec.top_margin = Inches(margin)
        sec.bottom_margin = Inches(margin + 0.15)
        sec.footer_distance = Inches(0.35)
    if footer_text:
        simple_footer(doc.sections[0], footer_text)
    for node in body.children:
        if not isinstance(node, Node):
            continue
        if node.tag == "h1":
            para(doc, node, style="Title")
        elif node.tag == "h2":
            para(doc, node, style="Heading 1")
        elif node.tag == "h3":
            para(doc, node, style="Heading 2")
        elif node.tag == "h4":
            para(doc, node, style="Heading 3")
        elif node.tag == "p":
            para(doc, node)
        elif node.tag in ("ul", "ol"):
            style = "List Bullet" if node.tag == "ul" else "List Number"
            for li in node.children:
                if isinstance(li, Node) and li.tag == "li":
                    para(doc, li, style=style)
            doc.paragraphs[-1].paragraph_format.space_after = Pt(8)
        elif node.tag == "table":
            table(doc, node)
        elif "fig" in node.cls:
            doc.add_picture(str(HERE / "assets" / "architecture.png"), width=Inches(6.9))
            pf = doc.paragraphs[-1].paragraph_format
            pf.line_spacing, pf.space_after = 1.0, Pt(4)  # 1.15 spacing would stretch the picture line
            pf.keep_with_next = True
        elif "img" in node.cls:
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.line_spacing, p.paragraph_format.space_after = 1.0, Pt(2)
            p.add_run().add_picture(str(HERE / node.attrs["data-src"]), width=Inches(float(node.attrs.get("data-w", TEXT_WIDTH))))
            cap = doc.add_paragraph()
            runs(cap, node, size=9, color=GREY)
        elif "box" in node.cls or "quote" in node.cls:
            boxed(doc, node)
        elif "shots" in node.cls:
            shots(doc, node)
    out = HERE / out_name
    doc.save(out)
    print(out.name)


if __name__ == "__main__":
    import sys
    if "campus" in sys.argv[1:]:  # python make_docx.py campus
        build("report_campus.html", "RAKSHAK_report.docx", logo=False, body_pt=10.5,
              footer_text="RAKSHAK · Prabhav Khare", margin=0.65)
    elif "final" in sys.argv[1:]:  # python make_docx.py final
        build("report_final.html", "RAKSHAK_report_final.docx", logo=False, body_pt=10.5,
              footer_text="RAKSHAK · Prabhav Khare", margin=0.65)
    elif "v3" in sys.argv[1:]:  # python make_docx.py v3
        build("report_v3.html", "RAKSHAK_report_v3.docx", logo=False, body_pt=10.5, footer=False)
    elif "v2" in sys.argv[1:]:  # python make_docx.py v2
        build("report_v2.html", "RAKSHAK_report_v2.docx", logo=False, body_pt=10.5, footer=False)
    else:
        build()
