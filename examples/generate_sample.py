"""Create a synthetic input DOCX with the application's normal dependency."""
from pathlib import Path
from docx import Document
root = Path(__file__).resolve().parent
doc = Document()
from docx.shared import RGBColor
from docx.oxml.ns import qn
for name in ['Title', 'Heading 1']:
    style = doc.styles[name]
    style.font.color.rgb = RGBColor(0, 0, 0)
    style.font.name = '宋体'
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '宋体')
    for border in list(style.element.xpath('.//w:pBdr')):
        border.getparent().remove(border)
for line in (root / 'tender.md').read_text(encoding='utf-8').splitlines():
    if line.startswith('# '): doc.add_heading(line[2:], 0)
    elif line.startswith('## '): doc.add_heading(line[3:], 1)
    elif line: doc.add_paragraph(line)
doc.core_properties.author = 'ClawBID'
doc.core_properties.title = '某园区设备维护项目招标要求'
doc.save(root / 'synthetic-tender.docx')
print('Created examples/synthetic-tender.docx')
