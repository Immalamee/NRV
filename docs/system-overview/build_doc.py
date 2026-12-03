from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import re

root = Path(__file__).parent
text = (root / 'content.md').read_text(encoding='utf-8')
text = re.sub(r'(?m)^(#{1,3} .+)\n(?!\n)', r'\1\n\n', text)
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.7)
sec.left_margin, sec.right_margin = Cm(2.1), Cm(1.9)
sec.footer_distance = Cm(.8)
for name in ['Normal', 'Title', 'Subtitle', 'Heading 1', 'Heading 2', 'Heading 3']:
    st = doc.styles[name]
    st.font.name = 'Times New Roman'
    st.font.color.rgb = RGBColor(0,0,0)
    st.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), 'Times New Roman')
normal = doc.styles['Normal']
normal.font.size = Pt(11)
normal.paragraph_format.line_spacing = 1.04
normal.paragraph_format.space_after = Pt(5)
normal.paragraph_format.widow_control = True
for name, size in [('Title',21),('Heading 1',17),('Heading 2',13),('Heading 3',12)]:
    st=doc.styles[name]
    st.font.size=Pt(size)
    st.font.bold = name != 'Title'
    st.paragraph_format.space_after=Pt(9)
    st.paragraph_format.space_before=Pt(6 if name=='Heading 3' else 0)
    st.paragraph_format.keep_with_next=True

def add_runs(p, value):
    for i, part in enumerate(re.split(r'\*\*(.*?)\*\*', value)):
        r=p.add_run(part)
        r.bold = bool(i%2)

pages=text.split('---PAGE---')
for pi, page in enumerate(pages):
    first_block = True
    for block in page.strip().split('\n\n'):
        if block.startswith('# '):
            p=doc.add_paragraph(block[2:], 'Title' if block.startswith('# Система') else 'Heading 1')
            if pi and first_block: p.paragraph_format.page_break_before = True
            first_block = False
        elif block.startswith('## '):
            p=doc.add_paragraph(block[3:], 'Subtitle')
            p.runs[0].font.size=Pt(13)
        elif block.startswith('### '):
            p=doc.add_paragraph(block[4:], 'Heading 3')
        elif re.match(r'^\d+\.',block):
            for line in block.splitlines():
                p=doc.add_paragraph()
                p.paragraph_format.left_indent=Cm(.4)
                p.paragraph_format.first_line_indent=Cm(-.4)
                add_runs(p,line)
        else:
            p=doc.add_paragraph()
            add_runs(p,block.replace('\n',' '))
            if pi==14:
                p.paragraph_format.space_after=Pt(5)
                p.paragraph_format.line_spacing=1.0
                for r in p.runs: r.font.size=Pt(10)

footer=sec.footer.paragraphs[0]
footer.alignment=2
r=footer.add_run('NRV 2.6.10  ·  ')
r.font.name='Times New Roman'; r.font.size=Pt(9)
field=OxmlElement('w:fldSimple'); field.set(qn('w:instr'),'PAGE')
footer._p.append(field)
doc.core_properties.title='Система NRV 2 6 10 Устройство алгоритмы и технический вклад'
doc.core_properties.subject='Материал для подготовки конференционного доклада'
doc.core_properties.author=''
doc.core_properties.keywords='NRV, оптическая модель, ядерные реакции, архитектура'
path=root/'NRV_Устройство_и_алгоритмы.docx'
for el in list(doc.styles.element.iter(qn('w:pBdr'))): el.getparent().remove(el)
for el in list(doc.element.iter(qn('w:pBdr'))): el.getparent().remove(el)
doc.save(path)
print(path)
print('Planned pages:',len(pages))
print('Words:',len(text.split()),'Characters:',len(text))



