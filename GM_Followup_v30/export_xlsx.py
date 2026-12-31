"""تصدير «سجل المتابعة العام» على نمط النموذج: صف واحد لكل موضوع، ولكل جهة سطر داخل الخلية."""
import json
import math
import re
from datetime import date, datetime

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, Side, PatternFill

from app_service import AppError, MANAGER, relabel

TITLE = 'سجل المتابعة العام'
HEADERS = ['م', 'رقم الموضوع', 'التاريخ', 'مضمون الموضوع', 'التصنيف', 'توجيهات وردود المدير العام',
           'تاريخ التوجيه او الرد', 'مرفقات التوجيهات', 'الجهة الجهات المعنية بالتنفيذ', 'إفادات المعنيين',
           'تاريخ الإفادة', 'مصدر الإفادة', 'مرفقات الافادات', 'عوائق التنفيذ', 'متوقف عند',
           'تعقيب ورد المدير العام على العائق', 'تاريخ التعقيب', 'مرفقات أخرى', 'حالة الإنجاز', 'ملاحظات عامة',
           'الجهة المستفيدة', 'التغذية الراجعة بما تم إنجازه', 'وسيلة الإيصال']
# الأعمدة المضافة لاحقاً تأخذ موضعها في العرض وتبقى أرقامها السابقة (إعدادات محفوظة تشير إليها)
ORDER = [0, 1, 2, 3, 20, 22, *range(4, 17), 21, 17, 18, 19]
PLACE_AFTER = {20: 3, 21: 16, 22: 20}
WIDTHS = [4, 7, 11, 18, 9, 39, 11, 14, 13, 73, 15, 16, 29, 24, 15, 24, 11, 25, 12, 18, 18, 30, 16]
NO_REPORT = 'لم يتم الإفادة بعد'
GENERAL = 'عام'
DATED = re.compile(r'\(\d{1,2}/\d{1,2}/\d{4}\)\W*$')
CENTERED = {0, 1, 2, 3, 4, 6, 8, 10, 14, 16, 18, 20}


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _show(value):
    day = _day(value)
    return day.strftime('%d/%m/%Y') if day else ''


def _join(lines):
    return '\n'.join(x for x in lines if x)


def _dates(values):
    """تاريخ واحد يبقى تاريخاً في Excel، وأكثر من تاريخ أسطر متتابعة."""
    values = [v for v in values if _day(v)]
    if len(values) == 1:
        return _day(values[0])
    return _join(_show(v) for v in values)


def topic_row(serial, topic):
    directives = [d for d in topic['directives'] if d['id'] and not d.get('cancelled')]
    tasks = sorted((t for d in topic['directives'] if not d.get('cancelled') for t in d['tasks']),
                   key=lambda t: (t['date'] or '', t.get('order', 0)))
    units = {}                                    # الجهة -> متابعاتها، بترتيب أول تحديد
    for task in tasks:
        for name in [u['name'] for u in task['units']] or [GENERAL]:
            units.setdefault(name, []).append(task)
    only_general = list(units) == [GENERAL]

    reports, sources, report_files, report_days = [], [], [], []
    for name, items in units.items():
        answered = [t for t in items if t['report']]
        entries = sorted(((t, e) for t in answered for e in t.get('reports') or [t['report']]),
                         key=lambda x: (x[1]['date'], x[1].get('time') or ''))
        # الجهة الواحدة «عام» بإفادة واحدة تكتب كما هي
        prefix = '' if only_general and len(entries) < 2 else f'{name}: '
        if not entries:
            reports.append(prefix + NO_REPORT)
        for t, e in entries:
            body = e['text'].strip()
            empty = body == NO_REPORT
            dated = empty or DATED.search(body)          # لا يكرر تاريخاً كتبه المتابع في آخر الإفادة
            reports.append(prefix + body + ('' if dated else f' ({_show(e["date"])})'))
            if not empty:
                report_days.append(e['date'])
        for t in answered:
            report_files += [f'وارد: {name} ({f["name"]})' for f in t['report']['files']]
        for who in dict.fromkeys(e.get('persons') for _, e in entries if e.get('persons')):
            sources.append(who if only_general else f'{who} ({name})')

    obstacles = []                                # (الجهة، العائق)
    for name, items in units.items():
        for t in items:
            obstacles += [(name, o) for o in t['obstacles'] if all(o is not x for _, x in obstacles)]
    many = len(obstacles) > 1
    label = lambda name: f'{name}: ' if many and name != GENERAL else ''
    replies = [(name, r) for name, o in obstacles for r in o['replies'] if not r.get('cancelled')]

    done = topic['stages'][-1]
    pending = []
    if not done:
        stuck = [name for name, o in obstacles if o['open']]
        silent = [n for n, items in units.items() if not any(t['report'] for t in items)]
        unfinished = [n for n, items in units.items()
                      if any(not t['report'] or t['report']['pct'] < 100 for t in items)]
        pending = list(dict.fromkeys(stuck or silent or unfinished))
        pending = ['متابعة عامة' if n == GENERAL else n for n in pending]

    given = [f"{name_}{r['feedback']['text'].strip()} ({_show(r['feedback']['date'])})"
             for n, r in replies if r.get('feedback') for name_ in [label(n)]]
    beneficiary = _join([u['name'] for u in topic.get('beneficiaries', [])]
                        + [f'مرفق: {f["name"]}' + (f' (رقم {f["number"]})' if f.get('number') else '') for f in topic.get('beneficiary_files', [])])

    other = [f['name'] for _, r in replies for f in r['files']]
    other += [f['name'] for f in topic['files']]
    other += [f['name'] for t in tasks for f in t['files']]
    other += [f['name'] for _, o in obstacles for f in o['files']]

    content = (topic['content'] or '').strip() or topic['name']
    number = str(topic['number'] or '')
    return [serial, int(number) if number.isdigit() else number, _day(topic['date']), content,
            '، '.join(c['name'] for c in topic['classifications']),
            _join(f'{d["kind"]}: {d["text"].strip()}' for d in directives),
            _dates(d['date'] for d in directives),
            _join(f['name'] for d in directives for f in d['files']),
            _join(units), _join(reports),
            _day(max(report_days)) if report_days else None,
            _join(dict.fromkeys(sources)), _join(dict.fromkeys(report_files)),
            _join(label(n) + o['text'].strip() for n, o in obstacles),
            _join(pending),
            _join(label(n) + r['text'].strip() for n, r in replies),
            _dates(r['date'] for _, r in replies),
            _join(dict.fromkeys(other)),
            'منجز' if done else 'قيد المتابعة',
            (topic.get('notes') or '').strip(),
            beneficiary, _join(given), (topic.get('medium') or '').strip()]


def _height(row, widths):
    lines = 1
    for value, width in zip(row, widths):
        if isinstance(value, str) and value:
            per = max(int(width * 1.05), 1)
            lines = max(lines, sum(max(math.ceil(len(x) / per), 1) for x in value.split('\n')))
    return min(max(40, lines * 15 + 8), 409)


def clean_columns(value):
    """قائمة [{c: رقم العمود الأصلي, on, title}] كما حفظها المستخدم. الفارغ = النموذج الأصلي."""
    if not str(value or '').strip():
        return ''
    try:
        items = json.loads(value)
        out = [{'c': int(x['c']), 'on': bool(x['on']), 'title': ' '.join(str(x.get('title') or '').split())[:80]} for x in items]
    except (ValueError, TypeError, KeyError):
        raise AppError('إعداد أعمدة التصدير غير صالح') from None
    have = [x['c'] for x in out]
    for c, after in PLACE_AFTER.items():             # إعداد محفوظ من إصدار سابق: تضاف الأعمدة الجديدة ظاهرة
        if c not in have:
            at = have.index(after) + 1 if after in have else len(have)
            out.insert(at, {'c': c, 'on': True, 'title': ''})
            have.insert(at, c)
    if sorted(have) != list(range(len(HEADERS))):
        raise AppError('إعداد أعمدة التصدير غير مكتمل')
    if not any(x['on'] for x in out):
        raise AppError('اختر عموداً واحداً على الأقل للتصدير')
    return json.dumps(out, ensure_ascii=False)


def plan(columns):
    """[(رقم العمود الأصلي, عنوانه)] بالترتيب المطلوب."""
    saved = clean_columns(columns)
    if not saved:
        return [(c, HEADERS[c]) for c in ORDER]
    return [(x['c'], x['title'] or HEADERS[x['c']]) for x in json.loads(saved) if x['on']]


def _letterhead(ws, widths, logos):
    """الشعاران في الصفوف الثلاثة قبل العنوان: أحدهما وسط الجدول والآخر أقصى اليمين."""
    from openpyxl.drawing.image import Image
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU
    pixels = [int(w * 7) + 5 for w in widths]
    for row in (1, 2, 3):
        ws.row_dimensions[row].height = 27                  # 36 نقطة شاشة، والمجموع 108
    for slot, source in logos.items():
        if not source:
            continue
        image = Image(str(source))
        scale = min(100 / image.height, 240 / image.width)
        w, h = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        left = 4 if slot == 'right' else max(0, (sum(pixels) - w) // 2)     # من حافة الورقة اليمنى
        col = 0
        while col < len(pixels) - 1 and left >= pixels[col]:
            left -= pixels[col]
            col += 1
        image.anchor = OneCellAnchor(_from=AnchorMarker(col=col, colOff=pixels_to_EMU(left), row=0, rowOff=pixels_to_EMU(4)),
                                     ext=XDRPositiveSize2D(pixels_to_EMU(w), pixels_to_EMU(h)))
        ws.add_image(image)


HEAD_DIRECTIONS = {'': 0, 'up': 90, 'down': 180}          # أفقي، أو رأسي صعوداً أو نزولاً


def _paint(cell, color):
    """لون خلفية الخلية، ولون نص يبقى مقروءاً فوقه."""
    rgb = color.lstrip('#').upper()
    r, g, b = (int(rgb[i:i + 2], 16) for i in (0, 2, 4))
    cell.fill = PatternFill('solid', fgColor=rgb)
    cell.font = Font(name='Arial', size=11, bold=True, color='FFFFFF' if r * 299 + g * 587 + b * 114 < 140000 else '000000')


def write(path, topics, columns=None, title=None, logos=None, head_color='', first_color='', head_dir='', manager=MANAGER):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'سجل المتابعة'
    ws.sheet_view.rightToLeft = True
    thin, medium = Side(style='thin'), Side(style='medium')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    font = Font(name='Arial', size=11, bold=True)

    chosen = [(c, relabel(t, manager) if t == HEADERS[c] else t) for c, t in plan(columns)]
    order = [c for c, _ in chosen]
    widths = [WIDTHS[c] for c in order]
    last = openpyxl.utils.get_column_letter(len(order))

    if len(order) > 1:
        ws.merge_cells(f'A4:{last}4')             # العنوان في الصف الرابع كالنموذج
    ws['A4'] = ILLEGAL_CHARACTERS_RE.sub('', (title or '').strip() or TITLE)
    if ws['A4'].data_type == 'f':
        ws['A4'].data_type = 's'
    ws['A4'].font = Font(name='Arial', size=20, bold=True)
    ws['A4'].alignment = Alignment(horizontal='center', vertical='center')
    for col in range(1, len(order) + 1):
        ws.cell(4, col).border = Border(top=medium, bottom=medium)
    ws.row_dimensions[4].height = 26

    full = (topic_row(i + 1, t) for i, t in enumerate(topics))
    rows = [[name for _, name in chosen]] + [[row[c] for c in order] for row in full]
    for r, row in enumerate(rows, 5):
        head = r == 5
        for c, value in enumerate(row, 1):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
            cell = ws.cell(r, c, value if value != '' else None)
            if cell.data_type == 'f':
                cell.data_type = 's'              # نص يبدأ بـ = لا يُنفَّذ كمعادلة
            if isinstance(value, date):
                cell.number_format = 'dd/mm/yyyy'
            cell.font = font
            cell.border = box
            center = head or order[c - 1] in CENTERED
            cell.alignment = Alignment(horizontal='center' if center else 'right',
                                       vertical='center' if head else 'top', wrap_text=True, readingOrder=2)
        turn = HEAD_DIRECTIONS.get(head_dir, 0)
        ws.row_dimensions[r].height = (max(58, min(170, max(len(str(v or '')) for v in row) * 6 + 14)) if turn else 58) if head else _height(row, widths)
        for c in range(1, len(row) + 1):
            if head:
                if turn:
                    ws.cell(r, c).alignment = Alignment(horizontal='center', vertical='center', wrap_text=True,
                                                        readingOrder=2, textRotation=turn)
                if head_color:
                    _paint(ws.cell(r, c), head_color)
            elif c == 1 and first_color:
                _paint(ws.cell(r, c), first_color)
    if logos and any(logos.values()):
        _letterhead(ws, widths, logos)
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
    ws.freeze_panes = 'C6' if len(order) > 2 else 'A6'
    ws.auto_filter.ref = f'A5:{last}{max(len(rows) + 4, 5)}'
    ws.print_title_rows = '5:5'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(path)


# ------------------------------------------------------------------ إخراج المرفقات
def safe_name(text, limit=90):
    """اسم صالح على Windows، مع بقاء الامتداد."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(text or '')).strip(' .') or 'ملف'
    if len(name) > limit:
        stem, dot, ext = name.rpartition('.')
        name = stem[:limit - len(ext) - 1].rstrip(' .') + '.' + ext if dot and len(ext) <= 8 else name[:limit]
    if name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(10)), *(f'LPT{i}' for i in range(10))}:
        name = '_' + name
    return name


def topic_files(topic):
    """(اسم المجلد الفرعي, المرفق) لكل مرفق ظاهر في السجل المصدر. الملغى لا يخرج."""
    for f in topic.get('beneficiary_files', []):
        yield 'الجهة المستفيدة', f
    for f in topic['files']:
        yield 'الموضوع', f
    for d in topic['directives']:
        if d.get('cancelled'):
            continue
        for f in d['files']:
            yield 'التوجيهات', f
        for t in d['tasks']:
            for f in t['files']:
                yield 'المتابعة', f
            if t['report']:
                for f in t['report']['files']:
                    yield 'الإفادات', f
            for o in t['obstacles']:
                for f in o['files']:
                    yield 'العوائق', f
                for r in o['replies']:
                    if not r.get('cancelled'):
                        for f in r['files']:
                            yield 'تعقيب المدير', f
