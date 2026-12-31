"""إخراج التقارير: Excel، وصفحة طباعة RTL، وPDF بمحرك المتصفح المثبت، وتجميع الصور."""
import base64
import io
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

import export_xlsx
import register as reg
from app_service import AppError, relabel

SECTIONS = ('summary', 'charts', 'group', 'topics', 'directives', 'tasks', 'reports', 'obstacles')
MAX_PHOTOS, MAX_EDGE = 400, 1600


def chosen(sections):
    picked = [s for s in SECTIONS if s in (sections or SECTIONS)]
    if not picked:
        raise AppError('اختر قسماً واحداً على الأقل')
    return picked


def localize(report, manager):
    """يبدل مسمى المدير في العناوين الثابتة وحدها."""
    r = lambda s: relabel(s, manager)
    for i in report['indicators']:
        i['label'] = r(i['label'])
    for table in report['details'].values():
        table['title'] = r(table['title'])
        table['columns'] = [r(c) for c in table['columns']]
    return report


# ------------------------------------------------------------------ Excel
def _clean(value):
    return ILLEGAL_CHARACTERS_RE.sub('', value)[:32767] if isinstance(value, str) else value


def _sheet(wb, title, columns, rows, head=()):
    ws = wb.create_sheet(title[:31])
    ws.sheet_view.rightToLeft = True
    thin = Side(style='thin', color='B7C3D5')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    for text in head:
        ws.append([_clean(text)])
        ws.cell(ws.max_row, 1).font = Font(name='Arial', size=12, bold=True)
        ws.cell(ws.max_row, 1).data_type = 's'
    start = ws.max_row + 1 if head else 1
    for r, row in enumerate([columns, *rows], start):
        for c, value in enumerate(row, 1):
            cell = ws.cell(r, c, _clean(value) if value != '' else None)
            if cell.data_type == 'f':
                cell.data_type = 's'                 # نص يبدأ بـ = لا ينفذ
            cell.border = box
            cell.alignment = Alignment(horizontal='right', vertical='top', wrap_text=True, readingOrder=2)
            cell.font = Font(name='Arial', size=11, bold=r == start)
            if r == start:
                cell.fill = PatternFill('solid', fgColor='E8EEF6')
    for c, name in enumerate(columns, 1):
        longest = max([len(str(name)), *(len(str(row[c - 1])) for row in rows[:200])])
        ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width = min(max(longest + 3, 11), 55)
    ws.freeze_panes = ws.cell(start + 1, 1)
    ws.auto_filter.ref = f'A{start}:{openpyxl.utils.get_column_letter(len(columns))}{start + len(rows)}'
    ws.print_title_rows = f'{start}:{start}'
    ws.page_setup.orientation, ws.page_setup.paperSize = 'landscape', 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws, start


def excel(path, report, sections, heading):
    picked = chosen(sections)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    head = [heading, 'معايير التصفية: ' + report['criteria'], report['basis'], f'أعد في {datetime.now():%d/%m/%Y %H:%M}']
    if 'summary' in picked:
        previous = report['previous']
        columns = ['المؤشر', 'القيمة'] + (['الفترة السابقة', 'الفرق'] if previous else [])
        rows = [[i['label'], i['value']] + ([previous['values'][i['key']], i['value'] - previous['values'][i['key']]] if previous else [])
                for i in report['indicators']]
        _sheet(wb, 'الملخص', columns, rows, head)
    if 'charts' in picked and report['charts']:
        ws = wb.create_sheet('المخططات')
        ws.sheet_view.rightToLeft = True
        row = 1
        for chart in report['charts']:
            ws.cell(row, 1, chart['title']).font = Font(name='Arial', size=13, bold=True)
            first = row + 1
            for r, values in enumerate([chart['columns'], *chart['rows']], first):
                for c, value in enumerate(values, 1):
                    cell = ws.cell(r, c, _clean(value))
                    if cell.data_type == 'f':
                        cell.data_type = 's'
                    cell.font = Font(name='Arial', size=11, bold=r == first)
            last = first + len(chart['rows'])
            kind = {'pie': PieChart, 'line': LineChart, 'bar': BarChart}[chart['kind']]()
            kind.title, kind.width, kind.height = chart['title'], 18, 7.5
            kind.add_data(Reference(ws, min_col=2, max_col=len(chart['columns']), min_row=first, max_row=last), titles_from_data=True)
            kind.set_categories(Reference(ws, min_col=1, min_row=first + 1, max_row=last))
            if chart['kind'] != 'pie':
                kind.x_axis.delete = kind.y_axis.delete = False
            ws.add_chart(kind, f'G{row}')
            row = max(last + 3, row + 17)
        ws.column_dimensions['A'].width = 30
        for letter in 'BCD':
            ws.column_dimensions[letter].width = 14
    if 'group' in picked:
        g = report['group']
        _sheet(wb, g['title'], g['columns'], g['rows'], head[:3])
    for key, table in report['details'].items():
        if key in picked:
            _sheet(wb, table['title'], table['columns'], table['rows'], head[:2])
    if not wb.worksheets:
        raise AppError('لا يوجد ما يصدر في الأقسام المختارة')
    wb.save(path)


# ------------------------------------------------------------------ الطباعة
CSS = """@page{size:A4 landscape;margin:11mm 10mm 13mm;@bottom-center{content:"صفحة " counter(page) " من " counter(pages);font:9pt Cairo,Arial}}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-family:Cairo,'Segoe UI',Tahoma,Arial,sans-serif;color:#243247;margin:0 auto;padding:14px;max-width:1100px;font-size:10.5pt;line-height:1.55}
h1{font-size:17pt;color:#172b4d;margin:0;text-align:center}h2{font-size:12.5pt;color:#172b4d;border-inline-start:5px solid #168b86;padding-inline-start:8px;margin:18px 0 8px;break-after:avoid}
.meta{text-align:center;color:#5d6b80;font-size:9.5pt;border-bottom:2px solid #172b4d;padding-bottom:8px;margin-bottom:10px}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:7px}.kpi{border:1px solid #cfd9e8;border-radius:8px;padding:6px 8px;break-inside:avoid}
.kpi b{display:block;font-size:17pt;color:#172b4d}.kpi span{font-size:9pt;color:#5d6b80}.kpi i{display:block;font-style:normal;font-size:8.5pt;color:#168b86}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:10px}figure{margin:0;border:1px solid #dbe3ee;border-radius:8px;padding:8px;break-inside:avoid;page-break-inside:avoid}
figcaption{font-weight:700;font-size:10pt;margin-bottom:4px}
table{width:100%;border-collapse:collapse;font-size:8.8pt}th,td{border:1px solid #b7c3d5;padding:3px 5px;text-align:right;vertical-align:top;overflow-wrap:anywhere;white-space:pre-wrap}
th{background:#e8eef6}thead{display:table-header-group}tr{break-inside:avoid;page-break-inside:avoid}
.bar{position:sticky;top:0;background:#fff;padding:8px;text-align:center;border-bottom:1px solid #dbe3ee}.bar button{font:inherit;padding:6px 22px;cursor:pointer}
.topic{break-inside:auto}.topic+.topic{break-before:page;page-break-before:always}
.photos{display:grid;grid-template-columns:repeat(var(--cols),1fr);gap:10px;align-items:start}
.photos figure{text-align:center}.photos img{max-width:100%;max-height:var(--h);object-fit:contain;display:block;margin:0 auto}
.photos figcaption{margin:6px 0 0;font-weight:600}.photos small{display:block;color:#5d6b80;font-weight:400}
.first{break-inside:avoid;page-break-inside:avoid}
@media print{.bar{display:none}body{padding:0;max-width:none}}"""


def _page(title, meta, body):
    fonts = Path(__file__).resolve().parent / 'web' / 'fonts.css'
    face = fonts.read_text(encoding='utf-8') if fonts.is_file() else ''
    return ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; font-src data:; script-src \'unsafe-inline\'">'
            f'<title>{escape(title)}</title><style>{face}\n{CSS}</style></head><body>'
            '<div class="bar"><button onclick="window.print()">طباعة أو حفظ PDF</button></div>'
            f'<h1>{escape(title)}</h1><div class="meta">{"<br>".join(escape(x) for x in meta if x)}</div>{body}</body></html>')


def _table(columns, rows):
    cells = lambda tag, row: ''.join(f'<{tag}>{escape(str(v))}</{tag}>' for v in row)
    return f'<table><thead><tr>{cells("th", columns)}</tr></thead><tbody>' + ''.join(f'<tr>{cells("td", r)}</tr>' for r in rows) + '</tbody></table>'


def html(report, sections, title, author):
    picked = chosen(sections)
    body = ''
    if 'summary' in picked:
        previous = report['previous']
        cards = ''
        for i in report['indicators']:
            delta = f'<i>السابقة: {previous["values"][i["key"]]}</i>' if previous else ''
            cards += f'<div class="kpi"><b>{i["value"]}</b><span>{escape(i["label"])}</span>{delta}</div>'
        body += f'<h2>الملخص</h2><div class="kpis">{cards}</div>'
    if 'charts' in picked and report['charts']:
        body += '<h2>المخططات</h2><div class="charts">' + ''.join(
            f'<figure><figcaption>{escape(c["title"])}</figcaption>{c["svg"]}</figure>' for c in report['charts']) + '</div>'
    if 'group' in picked and report['group']['rows']:
        body += f'<h2>{escape(report["group"]["title"])}</h2>' + _table(report['group']['columns'], report['group']['rows'])
    for key, table in report['details'].items():
        if key in picked and table['rows']:
            body += f'<h2>{escape(table["title"])} ({len(table["rows"])})</h2>' + _table(table['columns'], table['rows'])
    meta = ['معايير التصفية: ' + report['criteria'], report['basis'] + (
        f' · المقارنة بالفترة {report["previous"]["from"]} إلى {report["previous"]["to"]}' if report['previous'] else ''),
        f'أعده: {author} · {datetime.now():%d/%m/%Y %H:%M}']
    return _page(title, meta, body or '<p>لا توجد بيانات.</p>')


def find_browser():
    """محرك PDF: Edge المثبت مع Windows، أو Chrome/Chromium."""
    env = os.environ.get('GM_PDF_BROWSER')
    if env and Path(env).is_file():
        return env
    for name in ('msedge', 'chrome', 'chromium', 'chromium-browser', 'microsoft-edge', 'google-chrome'):
        found = shutil.which(name)
        if found:
            return found
    for base in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        for tail in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
            if os.environ.get(base) and Path(os.environ[base], tail).is_file():
                return str(Path(os.environ[base], tail))
    return None


def to_pdf(source, target):
    browser = find_browser()
    if not browser:
        raise AppError('لم يعثر على Edge أو Chrome لإنشاء PDF. استخدم «معاينة وطباعة» ثم اختر الحفظ بصيغة PDF')
    target = Path(target)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        args = [browser, '--headless', '--disable-gpu', '--no-first-run', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--disable-extensions', f'--user-data-dir={profile}',
                '--no-pdf-header-footer', f'--print-to-pdf={target}', Path(source).as_uri()]
        if sys.platform.startswith('linux') and hasattr(os, 'geteuid') and os.geteuid() == 0:
            args.insert(1, '--no-sandbox')
        try:
            subprocess.run(args, capture_output=True, timeout=180, check=False,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired):
            raise AppError('تعذر إنشاء PDF؛ استخدم «معاينة وطباعة»') from None
    if not target.is_file() or target.read_bytes()[:5] != b'%PDF-':
        raise AppError('تعذر إنشاء PDF؛ استخدم «معاينة وطباعة»')
    return target


# ------------------------------------------------------------------ تقرير الصور
def photo_list(data, topic_ids):
    """الصور الظاهرة للمستخدم في الموضوعات المختارة. data من register.load فالصلاحيات مطبقة."""
    wanted = set(topic_ids or [])
    out = []
    for topic in data['topics']:
        if topic['id'] not in wanted:
            continue
        items, seen = [], set()
        for place, f in export_xlsx.topic_files(topic):
            if f['id'] in seen or Path(f['name']).suffix.lower() not in reg.IMAGE_TYPES:
                continue
            seen.add(f['id'])
            items.append({'id': f['id'], 'name': f['name'], 'number': f.get('number') or '', 'description': f.get('description') or '',
                          'place': place, 'seq': len(items) + 1})
        if items:
            out.append({'id': topic['id'], 'number': topic['number'] or '', 'name': topic['name'], 'items': items})
    return sorted(out, key=lambda g: (g['number'] == '', int(g['number']) if str(g['number']).isdigit() else 0, g['name']))


def _picture(path):
    """يصغر الصور الكبيرة ويصحح اتجاهها. يعيد رابط data."""
    from PIL import Image, ImageOps
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((MAX_EDGE, MAX_EDGE))
        out = io.BytesIO()
        if image.mode in ('RGBA', 'LA', 'P'):
            image.convert('RGBA').save(out, 'PNG')
            kind = 'png'
        else:
            image.convert('RGB').save(out, 'JPEG', quality=86)
            kind = 'jpeg'
    return f'data:image/{kind};base64,' + base64.b64encode(out.getvalue()).decode()


def photos_html(con, groups, selection, files_root, order, columns, dates, author):
    """صورة وتسميتها ورقمها تحتها في إطار لا ينقسم، وعنوان الموضوع ملازم لأول صورة."""
    wanted = set(selection or [])
    count = sum(f['id'] in wanted for g in groups for f in g['items'])
    if not count:
        raise AppError('اختر صورة واحدة على الأقل')
    if count > MAX_PHOTOS:
        raise AppError(f'أكثر من {MAX_PHOTOS} صورة؛ قسم التقرير على دفعات')
    columns = 1 if str(columns) == '1' else 3 if str(columns) == '3' else 2
    keys = {'number': lambda f: (f['number'] == '', f['number'] or 0, f['seq']), 'date': lambda f: (dates.get(f['id'], ''), f['seq']),
            'name': lambda f: (f['name'], f['seq'])}
    body, broken, n = '', [], 0
    for g in groups:
        items = sorted((f for f in g['items'] if f['id'] in wanted), key=keys.get(order, lambda f: f['seq']))
        figures = []
        for f in items:
            try:
                path, _ = reg.attachment_file(con, f['id'], files_root)     # تحقق من المسار والبصمة
                source = _picture(path)
            except (AppError, OSError, ValueError, SyntaxError):
                broken.append(f['name'])
                continue
            n += 1
            label = f'مرفق رقم {f["number"]}' if f['number'] != '' else f'صورة {n}'
            extra = ' · '.join(x for x in (f['description'], f['place'], dates.get(f['id'], '')) if x)
            figures.append(f'<figure><img src="{source}" alt="{escape(f["name"])}"><figcaption>{escape(label)}: <bdi>{escape(f["name"])}</bdi>'
                           f'<small>{escape(extra)}</small></figcaption></figure>')
        if not figures:
            continue
        head = f'<h2>الموضوع {escape(str(g["number"]) or "—")}: {escape(g["name"])}</h2>'
        grid = lambda some: f'<div class="photos">{"".join(some)}</div>'
        body += (f'<section class="topic"><div class="first">{head}{grid(figures[:columns])}</div>'
                 + (f'<div style="margin-top:10px">{grid(figures[columns:])}</div>' if figures[columns:] else '') + '</section>')
    if not n:
        raise AppError('تعذر قراءة الصور المختارة')
    height = {1: '145mm', 2: '60mm', 3: '60mm'}[columns]
    body = f'<div style="--cols:{columns};--h:{height}">{body}</div>'
    meta = [f'عدد الصور: {n}', ('تعذر تضمين: ' + '، '.join(broken)) if broken else '', f'أعده: {author} · {datetime.now():%d/%m/%Y %H:%M}']
    return _page('تقرير المرفقات المصورة', meta, body), n, broken
