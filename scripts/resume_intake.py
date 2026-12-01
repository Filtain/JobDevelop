"""Local resume extraction. Keep the original attachment and traceable evidence separately."""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

PROJECT_HEADINGS = re.compile(
    r'项目(?:经历|经验|实践)|科研项目|个人项目|实习经历|工作经历|科研经历|'
    r'校园(?:经历|实践)|实践经历|竞赛(?:经历|项目)|获奖项目|学术(?:经历|论文)|论文与项目|开源(?:经历|项目|贡献)|主要经历|'
    r'(?:Project|Internship|Work|Professional|Research|Campus|Competition) Experience|'
    r'Projects?|Internships?|Open\s*Source|Publications?', re.I)
OTHER_HEADINGS = re.compile(r'教育(?:背景|经历)?|专业技能|技能|荣誉奖项|Education|Skills|Awards', re.I)
HEADING_PREFIX = re.compile(
    r'^(?:(?:第?[一二三四五六七八九十]+|[0-9]+|[IVX]+)\s*[.、:)]|'
    r'\((?:[一二三四五六七八九十]+|[0-9]+|[IVX]+)\)|'
    r'[#*※•●▪◆·▶▸\-]+|[^\w\s()]+)\s*', re.I)
BULLET = re.compile(r'^\s*(?:[•●▪◆·*\-]|\d+[.、)])\s*')
DATE = re.compile(r'(?:19|20)\d\d[./年-]\d{1,2}')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ocr_page(path, index):
    import pypdfium2 as pdfium
    with tempfile.TemporaryDirectory() as tmp:
        image=Path(tmp)/'page.png'
        with pdfium.PdfDocument(path) as doc:
            page=doc[index]
            bitmap=page.render(scale=2.5)
            try:
                bitmap.to_pil().save(image)
            finally:
                bitmap.close()
                page.close()
        if sys.platform=='darwin' and shutil.which('osascript'):
            cmd=['osascript','-l','JavaScript',str(Path(__file__).with_name('resume_ocr.js')),str(image)]
        elif shutil.which('tesseract'):
            languages=subprocess.check_output(['tesseract','--list-langs'],text=True)
            lang='+'.join(x for x in ('chi_sim','chi_tra','eng') if x in languages.split())
            if not lang:
                raise ValueError('本机 OCR 缺少简历语言包。')
            cmd=['tesseract',str(image),'stdout','-l',lang]
        else:
            raise ValueError('本机缺少 OCR，请提供带文字层的简历。')
        return subprocess.check_output(cmd,encoding='utf-8',timeout=150).strip()


def extract(path):
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        from pypdf import PdfReader
        pages = [(p.extract_text() or '').strip() or ocr_page(path,i) for i,p in enumerate(PdfReader(path).pages)]
    elif suffix == '.docx':
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        doc = Document(path)
        parts = []
        for node in doc.element.body:
            if node.tag.endswith('}p'):
                parts.append(Paragraph(node, doc).text)
            elif node.tag.endswith('}tbl'):
                parts.extend(' | '.join(c.text for c in row.cells) for row in Table(node, doc).rows)
        pages = ['\n'.join(parts)]
    elif suffix == '.doc' and shutil.which('textutil'):
        pages = [subprocess.check_output(['textutil','-convert','txt','-stdout',str(path)], text=True)]
    elif suffix in ('.txt', '.md'):
        pages = [path.read_text(encoding='utf-8-sig')]
    else:
        raise ValueError('请选择 PDF、DOCX、TXT、Markdown 或在 macOS 上选择 DOC。')
    if not any(p.strip() for p in pages):
        raise ValueError('简历含空白页或扫描页。请提供可选中文字的版本，或将逐页 OCR 核对后的文本用于解析，投递时另选原件。')
    return [p.strip() for p in pages]


def heading_kind(line):
    body=unicodedata.normalize('NFKC',line).strip().strip('|').strip().strip('*').strip()
    while prefix := HEADING_PREFIX.match(body):
        body=body[prefix.end():]
    body=body.rstrip(':* ').replace('(', '/').rstrip(') ')
    parts=re.split(r'\s*[/|&·]\s*|(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z])',body)
    for pattern,kind in ((PROJECT_HEADINGS,'experience'),(OTHER_HEADINGS,'other')):
        if all(pattern.fullmatch(part) for part in parts):
            return kind
    return None


def normalize_excerpt(text):
    # Ignore common OCR spacing, PDF soft hyphens and prose punctuation while preserving
    # technical symbols and punctuation inside numbers, versions and ASCII identifiers.
    text=unicodedata.normalize('NFKC',text).replace('\u00ad','')
    text=re.sub(r'\s+', '', text)
    return re.sub(r'[。！？、，；：]|(?<![A-Za-z0-9])[,.!?;:]|[,.!?;:](?![A-Za-z0-9])', '', text)


def propose(pages):
    """Offer editable project blocks; the user/agent can regroup exact source lines."""
    result = []
    section = None
    active = None
    for page, text in enumerate(pages, 1):
        for raw in text.splitlines():
            line = raw.strip().lstrip('#').strip()
            if not line:
                continue
            kind = heading_kind(line)
            if kind:
                section = kind
                active = None
                continue
            if section != 'experience':
                continue
            if active is None or (not BULLET.match(line) and (DATE.search(line) or
                    (len(line) <= 35 and not re.search(r'[。；，,;：:]',line)))):
                active = {'section':line, 'page':page, 'facts':[line], 'tags':[], 'limits':[]}
                result.append(active)
            elif active:
                active['facts'].append(line)
    for i,e in enumerate(result,1):
        e['id'] = 'E'+str(i)
    return result


def validate_evidence(evidence, pages):
    if not isinstance(evidence,list) or not evidence:
        raise ValueError('请先从简历中划分至少一段项目或经历。')
    ids = set()
    joined = '\n'.join(pages)
    flat = normalize_excerpt(joined)
    flat_dehyphen = normalize_excerpt(re.sub(r'(?<=[A-Za-z])-\s*\n\s*(?=[A-Za-z])', '', joined))
    for e in evidence:
        if not re.fullmatch(r'E[1-9]\d*',e['id']) or e['id'] in ids or not e['section'].strip() or not e['facts']:
            raise ValueError('项目需要唯一证据 ID、名称及原文证据。')
        for fact in e['facts']:
            excerpt = normalize_excerpt(fact) if isinstance(fact,str) else ''
            if not excerpt or (excerpt not in flat and excerpt not in flat_dehyphen):
                raise ValueError('项目证据必须能在本次简历中找到：'+e['id'])
        ids.add(e['id'])
