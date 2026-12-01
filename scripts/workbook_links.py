"""Attach native Excel hyperlinks to the source URL cells of the exported workbook."""
import zipfile

MAIN='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
RELS='http://schemas.openxmlformats.org/package/2006/relationships'
OFFICE='http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def excel_column(index):
    name=''
    while index>=0:
        index,remainder=divmod(index,26)
        name=chr(65+remainder)+name
        index-=1
    return name


def add_links(path, sheets):
    # Preserve the workbook serializer's namespaces and unrelated worksheet elements.
    from lxml import etree
    changed={}
    with zipfile.ZipFile(path) as src:
        for i,spec in enumerate(sheets.values(),1):
            columns=[(excel_column(index),index) for index in spec['link_columns']]
            rows=spec['rows']
            if not columns or not rows:
                continue
            sheet=f'xl/worksheets/sheet{i}.xml'
            rel=f'xl/worksheets/_rels/sheet{i}.xml.rels'
            doc=etree.fromstring(src.read(sheet))
            relations=(etree.fromstring(src.read(rel)) if rel in src.namelist()
                       else etree.Element('{'+RELS+'}Relationships',nsmap={None:RELS}))
            links=etree.Element('{'+MAIN+'}hyperlinks')
            for n,row in enumerate(rows,2):
                for col,idx in columns:
                    if not row[idx]:continue
                    rid=f'jobflow{col}{n}'
                    etree.SubElement(relations,'{'+RELS+'}Relationship',Id=rid,
                                     Type=OFFICE+'/hyperlink',Target=row[idx],TargetMode='External')
                    link=etree.SubElement(links,'{'+MAIN+'}hyperlink',ref=col+str(n))
                    link.set('{'+OFFICE+'}id',rid)
            if not len(links):
                continue
            after={'printOptions','pageMargins','pageSetup','headerFooter','drawing','tableParts','extLst'}
            position=next((k for k,c in enumerate(doc) if etree.QName(c).localname in after),len(doc))
            doc.insert(position,links)
            changed[sheet]=etree.tostring(doc,encoding='utf-8',xml_declaration=True)
            changed[rel]=etree.tostring(relations,encoding='utf-8',xml_declaration=True)
        updated=path.with_suffix('.linked.xlsx')
        with zipfile.ZipFile(updated,'w',compression=zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                data=changed.pop(info.filename,None)
                dst.writestr(info,src.read(info) if data is None else data)
            for name,data in changed.items():dst.writestr(name,data)
    updated.replace(path)
