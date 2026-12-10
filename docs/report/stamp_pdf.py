"""Adds the footer to every page, and the logo to the first page, of the rendered report.

Chrome renders report.html to report_body.pdf; this copies the page furniture of the
FlytBase assignment PDF (grey rule, small italic footer) onto each page, and the logo onto the first page.
Usage: python docs/report/stamp_pdf.py
"""
from pathlib import Path

import pymupdf

HERE = Path(__file__).parent
BODY = HERE / "report_body.pdf"
OUT = HERE / "RAKSHAK_report.pdf"
LOGO = HERE / "assets" / "flytbase-logo.png"
ITALIC = "C:/Windows/Fonts/ariali.ttf"
BROWN = (0x69 / 255, 0x5D / 255, 0x46 / 255)

doc = pymupdf.open(BODY)
total = len(doc)
for n, page in enumerate(doc, start=1):
    if n == 1:
        page.insert_image(pymupdf.Rect(453.3, 23.25, 576.3, 45.0), filename=str(LOGO))
    page.draw_line((48, 710.5), (573, 710.5), color=(0.533, 0.533, 0.533), width=0.75)
    page.insert_font(fontname="ArialI", fontfile=ITALIC)
    page.insert_text((45, 727), "RAKSHAK, a drone security analyst agent. Prabhav Khare, December 2026.",
                     fontname="ArialI", fontsize=9, color=BROWN)
    page.insert_text((45, 742), "Prototype built for the FlytBase Agentic AI Engineer assignment. Not an official FlytBase product.",
                     fontname="ArialI", fontsize=9, color=BROWN)
    label = f"Page {n} of {total}"
    width = pymupdf.get_text_length(label, fontname="helv", fontsize=9)
    page.insert_text((567 - width, 727), label, fontname="ArialI", fontsize=9, color=BROWN)
doc.save(OUT, garbage=3, deflate=True)
print(f"{OUT.name}: {total} pages")
