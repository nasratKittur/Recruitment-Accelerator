import os, sys, json, pathlib, subprocess, shlex
md_path = r'C:/Users/ksyas/OneDrive/Desktop/bulk application process/Recruitment_Accelerator/documentation/report/Bulk_Application_Processing_and_Communication_report.md'
docx_path = r'C:/Users/ksyas/OneDrive/Desktop/bulk application process/Recruitment_Accelerator/documentation/report/Bulk_Application_Processing_and_Communication_report.docx'
try:
    from docx import Document
except ImportError:
    print('python-docx not installed')
    sys.exit(1)

with open(md_path, 'r', encoding='utf-8') as f:
    md_text = f.read()

doc = Document()
for line in md_text.splitlines():
    if line.startswith('# '):
        doc.add_heading(line[2:], level=1)
    elif line.startswith('## '):
        doc.add_heading(line[3:], level=2)
    elif line.startswith('### '):
        doc.add_heading(line[4:], level=3)
    elif line.startswith('>'):
        # blockquote as normal paragraph
        doc.add_paragraph(line[1:].strip())
    elif line.strip() == '---':
        doc.add_page_break()
    else:
        doc.add_paragraph(line)

doc.save(docx_path)
print('DOCX created')
