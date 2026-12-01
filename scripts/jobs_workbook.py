"""Write a formatted XLSX with openpyxl, semantic status highlights and native source hyperlinks."""
import datetime as dt
from math import ceil
from unicodedata import east_asian_width

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

import job_status

BADGE_STYLES = {
    'good': (PatternFill('solid', fgColor='E6F4EA'), Font(bold=True, color='137333')),
    'warn': (PatternFill('solid', fgColor='FEF7E0'), Font(bold=True, color='B06000')),
    'warn_soft': (PatternFill('solid', fgColor='FEF7E0'), Font(color='B06000')),
    'bad': (PatternFill('solid', fgColor='FCE8E6'), Font(bold=True, color='A50E0E')),
    'bad_soft': (PatternFill('solid', fgColor='FCE8E6'), Font(color='A50E0E')),
    'info': (PatternFill('solid', fgColor='E8F0FE'), Font(bold=True, color='1967D2')),
}


def badge_for(header, value, today):
    if header == '岗位状态':
        return {'官网已核实': 'good', '待核实': 'warn_soft', '已关闭': 'bad'}.get(value)
    if header in ('排序分', '匹配度') and isinstance(value, (int, float)) and not isinstance(value, bool):
        if value >= 80:
            return 'good'
        if value < 50:
            return 'bad_soft'
    if header == '投递状态':
        if value in ('邮件服务器已接受', '已投递（手动）'):
            return 'info'
        if value in ('待核对', '发送结果待核对'):
            return 'warn'
    if header == '类别':
        if value in ('新增', '恢复在招', '确认在招'):
            return 'good'
        if value in ('即将截止', '待重试', '状态待复核', '在招待复核', '疑似重复', '截止日期变化'):
            return 'warn'
        if value == '确认下线':
            return 'bad'
    if header == '截止日期' and isinstance(value, str) and value.strip():
        due = job_status.parse_time(value.strip())
        if due:
            due_day = due.date() if len(value.strip()) == 10 else due.astimezone().date()
            delta = (due_day - today).days
            if delta < 0:
                return 'bad'
            if delta <= 7:
                return 'warn'
    return None


def write_workbook(path,payload):
    book=Workbook()
    book.remove(book.active)
    today=dt.datetime.now(dt.timezone.utc).astimezone().date()
    header_fill=PatternFill('solid',fgColor='183848')
    row_fill=PatternFill('solid',fgColor='EEF5F4')
    header_font=Font(bold=True,color='FFFFFF')
    link_font=Font(color='0563C1',underline='single')
    alignment=Alignment(wrap_text=True,vertical='top')
    for index,(name,spec) in enumerate(payload['sheets'].items(),1):
        headers,widths,rows=spec['headers'],spec['widths'],spec['rows']
        links={i+1 for i in spec['link_columns']}
        sheet=book.create_sheet(name)
        sheet.freeze_panes='A2'
        sheet.row_dimensions[1].height=28
        for col,(header,width) in enumerate(zip(headers,widths),1):
            sheet.column_dimensions[get_column_letter(col)].width=width
            cell=sheet.cell(1,col,header)
            cell.fill,cell.font,cell.alignment=header_fill,header_font,alignment
        for row,values in enumerate(rows,2):
            wrapped_lines=1
            for col,(header,value,width) in enumerate(zip(headers,values,widths),1):
                cell=sheet.cell(row,col)
                if isinstance(value,str):
                    cell.value=ILLEGAL_CHARACTERS_RE.sub('',value)
                    cell.data_type='s'
                else:
                    cell.value=value
                cell.alignment=alignment
                if row%2==0:
                    cell.fill=row_fill
                if col in links and value:
                    cell.hyperlink=value
                    cell.font=link_font
                else:
                    badge=badge_for(header,value,today)
                    if badge:
                        cell.fill,cell.font=BADGE_STYLES[badge]
                lines=str(cell.value).split('\n')
                height=sum(max(1,ceil(sum(2 if east_asian_width(ch) in 'FW' else 1
                                          for ch in line)/max(1,width-3))) for line in lines)
                wrapped_lines=max(wrapped_lines,height)
            sheet.row_dimensions[row].height=min(409,max(48,wrapped_lines*17+12))
        if rows:
            table=Table(displayName=f'JobDevelop{index}',
                        ref=f'A1:{get_column_letter(len(headers))}{len(rows)+1}')
            table.tableStyleInfo=TableStyleInfo(name='TableStyleLight1',showRowStripes=False)
            sheet.add_table(table)
    book.save(path)
