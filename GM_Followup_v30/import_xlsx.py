"""استيراد ملف Excel بمراجعة: نطاق، مطابقة أعمدة، فروقات خلية بخلية، ثم تثبيت ما اختير فقط."""
import difflib
import re
from datetime import date, datetime
from pathlib import Path

import openpyxl

import app_service as app
import export_xlsx as ex
import register as reg
import sync_prototype as sp

# مفتاح الحقل بترتيب أعمدة النموذج
FIELDS = ['serial', 'number', 'date', 'content', 'classification', 'directives', 'dir_dates', 'dir_files',
          'entities', 'reports', 'report_date', 'sources', 'report_files', 'obstacles', 'stuck_at',
          'replies', 'reply_dates', 'other_files', 'status', 'notes']
LABELS = dict(zip(FIELDS, ex.HEADERS))
OLD_SOURCES = 'مصدر الإفادة(المتابع)'
REQUIRED = ('number', 'content')
MAX_BYTES, MAX_ROWS = 10 * 1024 * 1024, 2000
KINDS = {'توجيه': 'DIRECTIVE', 'رد': 'REPLY', 'ايضاح': 'CLARIFICATION'}
NONE = {'', '_', '-', '—'}
TAIL = re.compile(r'(?:^|\s+)\((\d{1,2}/\d{1,2}/\d{4})\)\s*$')
SEGMENT_DATE = re.compile(r'\s*\((\d{1,2}/\d{1,2}/\d{4})\)\s*\.?\s*$')   # بعد تقسيم الجهات: المسافة اختيارية
ANYDATE = re.compile(r'\((\d{1,2}/\d{1,2}/\d{4})\)')


# ---------------------------------------------------------------- قراءة الملف
def _book(path):
    path = Path(path)
    if path.suffix.lower() not in ('.xlsx', '.xlsm'):
        raise app.AppError('اختر ملف Excel بصيغة xlsx')
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise app.AppError('الملف غير موجود أو أكبر من 10 ميغابايت')
    try:
        return openpyxl.load_workbook(path, data_only=True)
    except Exception:
        raise app.AppError('تعذرت قراءة الملف؛ تأكد أنه ملف Excel سليم') from None


def text_of(value):
    if value is None:
        return ''
    if isinstance(value, (datetime, date)):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    value = str(value).replace('\r\n', '\n').replace('\r', '\n').strip()
    return '' if value in NONE else value


def day_of(value):
    """تاريخ من خلية أو نص بصيغة يوم/شهر/سنة أو سنة-شهر-يوم."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = app.normalize(text_of(value)).strip()
    for pattern, order in ((r'(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})', (3, 2, 1)), (r'(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})', (1, 2, 3))):
        m = re.fullmatch(pattern, text)
        if m:
            try:
                return date(*(int(m[i]) for i in order)).isoformat()
            except ValueError:
                return ''
    return ''


def key(text):
    return app.normalize(' '.join(str(text or '').split()))


def header_key(text):
    out = re.sub(r'[^\w]', '', key(text))
    for start, full in (('توجيهاتوردود', ex.HEADERS[5]), ('تعقيبورد', ex.HEADERS[15])):
        if out.startswith(re.sub(r'[^\w]', '', key(start))):
            return re.sub(r'[^\w]', '', key(full))
    return out


def sheets(path, template=None):
    """أوراق الملف، وصف العناوين المقترح، ومطابقة الأعمدة المقترحة."""
    book = _book(path)
    known = {header_key(h) for h in [*ex.HEADERS, OLD_SOURCES]} | set((template or {}).keys())
    out = []
    for ws in book.worksheets:
        best, score = 1, 0
        for r in range(1, min(ws.max_row, 30) + 1):
            hit = sum(header_key(ws.cell(r, c).value) in known for c in range(1, min(ws.max_column, 60) + 1) if ws.cell(r, c).value)
            if hit > score:
                best, score = r, hit
        out.append({'name': ws.title, 'last': ws.max_row, 'header': best, 'score': score,
                    'merged': sum(1 for m in ws.merged_cells.ranges if m.max_row > best)})
    return out


def columns(path, sheet, header, template=None):
    ws = _sheet(_book(path), sheet)
    header = _row_number(header, ws)
    cols = [{'col': c, 'letter': openpyxl.utils.get_column_letter(c), 'title': text_of(ws.cell(header, c).value)}
            for c in range(1, min(ws.max_column, 60) + 1)]
    cols = [c for c in cols if c['title']]
    for c in cols:                                  # معاينة أول قيمة تحت العنوان
        c['sample'] = next((text_of(ws.cell(r, c['col']).value)[:80] for r in range(header + 1, min(ws.max_row, header + 20) + 1)
                            if text_of(ws.cell(r, c['col']).value)), '')
    exact = {header_key(h): f for f, h in LABELS.items()} | {header_key(OLD_SOURCES): 'sources'}
    mapping = {}
    for c in cols:
        h = header_key(c['title'])
        field = (template or {}).get(h) or exact.get(h)
        if field in FIELDS and field not in mapping:
            mapping[field] = c['col']
    return {'columns': cols, 'mapping': mapping, 'fields': [{'key': f, 'label': LABELS[f], 'required': f in REQUIRED} for f in FIELDS]}


def _sheet(book, name):
    if name not in book.sheetnames:
        raise app.AppError('الورقة غير موجودة')
    return book[name]


def _row_number(value, ws):
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise app.AppError('رقم الصف غير صحيح') from None
    if not 1 <= value <= ws.max_row:
        raise app.AppError('رقم الصف خارج الورقة')
    return value


# ---------------------------------------------------------------- تحليل الصف
def _lines(text):
    return [x.strip() for x in text.split('\n') if x.strip() and x.strip() not in NONE]


def _directives(text, dates, fallback):
    items = []
    for line in _lines(text):
        m = re.match(r'^(\S+)\s*[:：]\s*(.*)$', line)
        kind = KINDS.get(key(m[1])) if m else None
        if kind:
            items.append({'kind': kind, 'text': m[2].strip()})
        elif items:
            items[-1]['text'] = (items[-1]['text'] + '\n' + line).strip()
        else:
            items.append({'kind': 'DIRECTIVE', 'text': line})
    items = [x for x in items if x['text']]
    days = [day_of(dates)] if not isinstance(dates, str) else [day_of(x) for x in _lines(text_of(dates))]
    days = [d for d in days if d]
    for i, item in enumerate(items):
        item['date'] = days[i] if i < len(days) else (days[-1] if days else fallback)
    return items


def _split_by_entity(text, units):
    """(أجزاء الجهات، الأسطر التي لم تنسب لجهة)."""
    names = {key(u): u for u in units}
    parts, loose, current = {}, [], None
    for line in text.split('\n'):
        head, sep, rest = line.replace('：', ':').partition(':')
        if sep and key(head) in names:
            current = names[key(head)]
            parts.setdefault(current, []).append(rest.strip())      # لكل سطر معنون قيد مستقل
        elif current:
            parts[current][-1] = (parts[current][-1] + '\n' + line.strip()).strip()
        elif line.strip():
            loose.append(line.strip())
    return parts, loose


def parse_row(values, year):
    text = {f: text_of(values.get(f)) for f in FIELDS}
    warn = []
    on = day_of(values.get('date'))
    if text['date'] and not on:
        warn.append(f'تاريخ الموضوع غير مفهوم: {text["date"]}')
    number = app.normalize(text['number']).strip()
    row = {'number': number, 'date': on, 'year': (on or f'{year}-01-01')[:4], 'content': text['content'],
           'classes': [x.strip() for x in re.split(r'[،,\n]', text['classification']) if x.strip() not in NONE],
           'notes': text['notes'], 'done': key(text['status']).startswith('منجز'), 'warnings': warn}
    fallback = on or f'{row["year"]}-01-01'
    row['directives'] = _directives(text['directives'], values.get('dir_dates') if not isinstance(values.get('dir_dates'), str) else text['dir_dates'], fallback)

    units = list(dict.fromkeys(_lines(text['entities'])))
    if not units and (text['reports'] or text['obstacles'] or text['sources']):
        units = [ex.GENERAL]
    row['entities'] = units
    report_day = day_of(values.get('report_date'))

    reports, loose = {}, []
    if text['reports'] and len(units) == 1:
        body = text['reports']
        parts, _ = _split_by_entity(body, units)
        labelled = body.lstrip().startswith(units[0]) and parts
        for segment in (parts[units[0]] if labelled else [body]):
            found = ANYDATE.findall(segment)
            day = (day_of(found[-1]) if found else '') or report_day
            reports.setdefault(units[0], []).append({'text': (SEGMENT_DATE if labelled else TAIL).sub('', segment).strip(), 'date': day})
    elif text['reports']:
        parts, loose = _split_by_entity(text['reports'], units)
        for name, segments in parts.items():
            for body in segments:
                m = SEGMENT_DATE.search(body)
                reports.setdefault(name, []).append({'text': SEGMENT_DATE.sub('', body).strip(), 'date': (day_of(m[1]) if m else '') or report_day})
    reports = {k: [x for x in v if x['text'] and key(x['text']) != key(ex.NO_REPORT)] for k, v in reports.items()}
    row['reports'] = {k: v for k, v in reports.items() if v}
    row['loose'] = loose

    sources = {}
    lines = _lines(text['sources'])
    for i, line in enumerate(lines):
        m = re.match(r'^(.*?)\s*\((.*)\)$', line)
        if m and key(m[2]) in {key(u) for u in units}:
            sources.setdefault(next(u for u in units if key(u) == key(m[2])), []).append(m[1].strip())
        elif len(units) == 1:
            sources.setdefault(units[0], []).append(line)
        elif len(lines) == len(units):
            sources.setdefault(units[i], []).append(line)
        elif len(lines) == 1:
            for u in units:
                sources.setdefault(u, []).append(line)
        else:
            warn.append(f'تعذر ربط المتابع بجهة: {line}')
    row['sources'] = sources

    stuck = [u for u in units if key(u) in {key(x) for x in _lines(text['stuck_at'])}]
    silent = [u for u in units if u not in row['reports']]
    default = (stuck or silent or units or [ex.GENERAL])[0]
    obstacles = []
    if text['obstacles']:
        parts, rest = _split_by_entity(text['obstacles'], units)
        obstacles = [{'entity': k, 'text': v} for k, seg in parts.items() for v in seg if v]
        if rest:
            obstacles.insert(0, {'entity': default, 'text': '\n'.join(rest)})
    row['obstacles'] = obstacles

    replies = []
    if text['replies']:
        parts, rest = _split_by_entity(text['replies'], units)
        replies = [{'entity': k, 'text': v} for k, seg in parts.items() for v in seg if v]
        if rest:
            replies.insert(0, {'entity': obstacles[0]['entity'] if obstacles else default, 'text': '\n'.join(rest)})
    raw = values.get('reply_dates')
    days = [day_of(raw)] if not isinstance(raw, str) else [day_of(x) for x in _lines(raw)]
    days = [d for d in days if d]
    for i, r in enumerate(replies):
        r['date'] = days[i] if i < len(days) else (days[-1] if days else '')
    row['replies'] = replies
    if any(text[f] for f in ('dir_files', 'report_files', 'other_files')):
        warn.append('أسماء المرفقات في الملف لا تستورد؛ أرفق الملفات نفسها من السجل')
    return row


# ---------------------------------------------------------------- المقارنة
def _ratio(a, b):
    return difflib.SequenceMatcher(None, key(a), key(b)).ratio()


def _item(ident, label, kind, current, incoming, **extra):
    return dict({'key': ident, 'label': label, 'kind': kind, 'current': current, 'incoming': incoming,
                 'take': kind == 'add'}, **extra)


def _existing(topic):
    """ملخص الموضوع المسجل بحسب الجهة."""
    directives = [d for d in topic['directives'] if d['id'] and not d.get('cancelled')]
    units, obstacles = {}, []
    for d in topic['directives']:
        for t in d['tasks']:
            for name in [u['name'] for u in t['units']] or [ex.GENERAL]:
                units.setdefault(key(name), {'name': name, 'tasks': []})['tasks'].append(t)
            obstacles += t['obstacles']
    return directives, units, obstacles


def diff(row, topic):
    """قائمة ما يختلف. الإضافة مختارة سلفاً، والتعديل يبقي الحالي حتى يختار المستخدم."""
    items = []
    directives, units, obstacles = _existing(topic) if topic else ([], {}, [])
    if topic:
        current = (topic['content'] or topic['name']).strip()
        if row['content'] and key(row['content']) != key(current):
            items.append(_item('content', LABELS['content'], 'change', current, row['content']))
        if row['date'] and row['date'] != topic['date'][:10]:
            items.append(_item('date', 'تاريخ الموضوع', 'change', topic['date'][:10], row['date']))
    have = {key(c['name']) for c in topic['classifications']} if topic else set()
    for c in row['classes']:
        if key(c) not in have:
            items.append(_item('class:' + key(c), LABELS['classification'], 'add', '', c))
    if row['notes']:
        current = (topic.get('notes') or '').strip() if topic else ''
        if key(row['notes']) != key(current):
            items.append(_item('notes', LABELS['notes'], 'change' if current else 'add', current, row['notes']))

    free = list(directives)
    pending = []
    for i, d in enumerate(row['directives']):
        same = next((x for x in free if key(x['text']) == key(d['text'])), None)
        if same:
            free.remove(same)
        else:
            pending.append((i, d))
    for i, d in pending:
        near = max(free, key=lambda x: _ratio(x['text'], d['text']), default=None)
        if near and _ratio(near['text'], d['text']) >= 0.6:
            free.remove(near)
            items.append(_item(f'dir:{i}', 'توجيه معدل', 'change', near['text'], d['text'], target=near['id']))
        else:
            items.append(_item(f'dir:{i}', 'توجيه أو رد', 'add', '', d['text']))

    for i, name in enumerate(row['entities']):
        if key(name) not in units:
            items.append(_item(f'entity:{i}', 'جهة ومتابعها', 'add', '', name, entity=name,
                               source='، '.join(row['sources'].get(name, []))))

    strip = lambda x: key(TAIL.sub('', x.strip()))
    for name in row['entities']:
        old = [e for t in units.get(key(name), {}).get('tasks', []) if t['report'] for e in t['reports']]
        current = max(old, key=lambda o: o['date']) if old else None
        for n, report in enumerate(row['reports'].get(name, [])):
            if any(strip(o['text']) == strip(report['text']) for o in old):
                continue
            # المشابهة للحالية تصحيح لها، وغيرها إفادة جديدة تضاف إلى تاريخ الجهة
            alike = bool(current) and _ratio(current['text'], report['text']) >= 0.6
            items.append(_item(f'report:{key(name)}:{n}', f'إفادة {name}', 'change' if alike else 'add',
                               current['text'] if current else '', report['text'], entity=name, n=n))

    recorded = [o['text'] for o in obstacles]
    for i, o in enumerate(row['obstacles']):
        if any(key(x) == key(o['text']) for x in recorded):
            continue
        near = max(recorded, key=lambda x: _ratio(x, o['text']), default='')
        alike = bool(near) and _ratio(near, o['text']) >= 0.6
        item = _item(f'obstacle:{i}', f'عائق لدى {o["entity"]}', 'add', near if alike else '', o['text'], entity=o['entity'])
        item['take'] = not alike
        items.append(item)

    replies = [r['text'] for o in obstacles for r in o['replies'] if not r.get('cancelled')]
    for i, r in enumerate(row['replies']):
        if any(key(x) == key(r['text']) for x in replies):
            continue
        near = max(replies, key=lambda x: _ratio(x, r['text']), default='')
        alike = bool(near) and _ratio(near, r['text']) >= 0.6
        has = bool(obstacles) or bool(row['obstacles'])
        item = _item(f'reply:{i}', 'تعقيب المدير على العائق', 'add', near if alike else '', r['text'], entity=r['entity'])
        item['take'] = has and not alike
        if not has:
            item['problem'] = 'لا يوجد عائق يضاف إليه التعقيب'
        items.append(item)

    # أسطر لم تنسب لجهة: يربطها المستخدم يدوياً
    if row['loose']:
        body = '\n'.join(row['loose'])
        known = [e['text'] for u in units.values() for t in u['tasks'] if t['report'] for e in t['reports']]
        if not any(key(body) in key(x) for x in known):
            item = _item('loose', 'إفادة لم تنسب لجهة', 'add', '', body, entity='', choices=row['entities'])
            item['take'] = False
            items.append(item)

    if row['done'] and not (topic and topic['stages'][-1]):
        items.append(_item('close', LABELS['status'], 'change' if topic else 'add', 'قيد المتابعة' if topic else '', 'منجز'))
    return items


def analyze(con, actor, path, spec):
    """spec: sheet, header, last, year, mapping {field: col}, numbers {row: number}."""
    app.require(con, actor, 'TOPIC_EDIT')
    book = _book(path)
    ws = _sheet(book, spec.get('sheet'))
    header = _row_number(spec.get('header'), ws)
    last = min(int(spec.get('last') or ws.max_row), ws.max_row)
    if last - header > MAX_ROWS:
        raise app.AppError(f'النطاق أكبر من {MAX_ROWS} صف؛ قسم الملف')
    try:
        year = int(spec.get('year') or date.today().year)
        assert 1900 < year < 2200
    except (ValueError, AssertionError):
        raise app.AppError('سنة الملف غير صحيحة') from None
    mapping = {f: int(c) for f, c in (spec.get('mapping') or {}).items() if f in FIELDS and c}
    for f in REQUIRED:
        if f not in mapping:
            raise app.AppError(f'طابق العمود: {LABELS[f]}')
    if len(set(mapping.values())) != len(mapping):
        raise app.AppError('العمود الواحد لا يطابق حقلين')

    col = mapping.get('sources')                     # «مصدر الإفادة» لا يحدد متابعاً؛ الملفات القديمة كما كانت
    if col and header_key(ws.cell(header, col).value) == header_key(ex.HEADERS[FIELDS.index('sources')]):
        del mapping['sources']
    topics = {}
    for t in reg.load(con, actor)['topics']:
        topics.setdefault((t['date'][:4], app.normalize(str(t['number'] or ''))), t)
    fixed = {str(k): str(v) for k, v in (spec.get('numbers') or {}).items()}
    out, seen = [], set()
    for r in range(header + 1, last + 1):
        values = {f: ws.cell(r, c).value for f, c in mapping.items()}
        if not any(text_of(v) for f, v in values.items() if f != 'serial'):
            continue                                    # صف فارغ أو مرقم فقط
        if str(r) in fixed:
            values['number'] = fixed[str(r)]
        row = parse_row(values, year)
        entry = {'row': r, 'number': row['number'], 'year': row['year'], 'title': row['content'][:160],
                 'warnings': row['warnings'], 'items': [], 'data': row, 'topic': None}
        ident = (row['year'], row['number'])
        if not row['number'].isdigit():
            entry.update(status='invalid', problem='رقم الموضوع مطلوب (أرقام فقط)')
        elif ident in seen:
            entry.update(status='duplicate', problem=f'الرقم {row["number"]}/{row["year"]} مكرر في الملف')
        else:
            seen.add(ident)
            topic = topics.get(ident)
            if not topic and not row['content']:
                entry.update(status='invalid', problem='مضمون الموضوع فارغ')
            else:
                entry['items'] = diff(row, topic)
                entry['topic'] = topic
                entry['status'] = 'new' if not topic else 'changed' if entry['items'] else 'same'
        out.append(entry)
    if not out:
        raise app.AppError('لا توجد صفوف بيانات في النطاق')
    return out


# ---------------------------------------------------------------- التثبيت
def _ref(con, actor, kind, name):
    for x in reg.ref_list(con, kind):
        if key(x['name']) == key(name):
            return x['id']
    return reg.ref_save(con, actor, kind, name)


def _topic_name(con, content, number, year):
    name = ' '.join(content.split())[:120]
    taken = {key(r[0]) for r in con.execute('SELECT topic_name FROM topics')}
    return name if key(name) not in taken else f'{name} ({number}/{year})'


def commit(con, actor, entries, decisions, followers):
    """decisions: {row: {key: {take, value, entity}}}. followers: {اسم في الملف: معرف مستخدم}."""
    uid = app.require(con, actor, 'TOPIC_EDIT')
    done = {'created': 0, 'updated': 0, 'cells': 0, 'notes': []}
    with app.tx(con):
        for entry in entries:
            if entry['status'] not in ('new', 'changed'):
                continue
            chosen = decisions.get(str(entry['row'])) or {}
            if chosen.get('skip'):
                continue
            items = []
            for item in entry['items']:
                d = chosen.get(item['key']) or {}
                if d.get('take', item['take']):
                    value = str(d.get('value') or '').strip() or item['incoming']
                    items.append(dict(item, incoming=value, entity=d.get('entity') or item.get('entity')))
            if entry['status'] == 'changed' and not items:
                continue
            _apply(con, actor, uid, entry, items, followers, done)
            done['created' if entry['status'] == 'new' else 'updated'] += 1
            done['cells'] += len(items)
    return done


def _apply(con, actor, uid, entry, items, followers, done):
    row, by = entry['data'], {i['key']: i for i in items}
    note = lambda text: done['notes'].append(f'الصف {entry["row"]}: {text}')
    if entry['status'] == 'new':
        content = (by.get('content') or {}).get('incoming') or row['content']
        code = app.new_code()
        on = row['date'] or f'{row["year"]}-01-01'
        topic_id, topic = app.insert(con, 'topics', record_uuid=app.uuid_of('topic', code), ref_code=code,
                                     definition_status='APPROVED', topic_date=on, topic_number=row['number'],
                                     topic_name=_topic_name(con, content, row['number'], row['year']), topic_content=content,
                                     topic_status_id=app.status(con, 'topic_statuses', 'IN_FOLLOWUP'), created_by=uid)
    else:
        topic = entry['topic']['id']
        for ident, column in (('content', 'topic_content'), ('date', 'topic_date'), ('notes', 'general_notes')):
            if ident in by:
                _change(con, uid, 'topics', topic, column, by[ident]['incoming'])
    if entry['status'] == 'new' and 'notes' in by:
        con.execute('UPDATE topics SET general_notes=? WHERE record_uuid=?', (by['notes']['incoming'], topic))
    classes = [_ref(con, actor, 'classification', i['incoming']) for i in items if i['key'].startswith('class:')]
    if classes:
        reg.set_classifications(con, actor, topic, classes)

    response = None
    for item in items:
        if not item['key'].startswith('dir:'):
            continue
        d = row['directives'][int(item['key'][4:])]
        if item['kind'] == 'change':
            _change(con, uid, 'director_responses', item['target'], 'response_content', item['incoming'])
        else:
            made = app.save_response(con, actor, topic, item['incoming'], d['kind'], d['date'])
            response = response or made
    if not response:
        found = con.execute("""SELECT d.record_uuid FROM director_responses d JOIN topics t USING(topic_id)
            WHERE t.record_uuid=? AND d.cancelled_at IS NULL ORDER BY d.response_id LIMIT 1""", (topic,)).fetchone()
        response = found[0] if found else None

    def tasks_of(name):
        rows = con.execute("""SELECT f.*, u.record_uuid person, e.entity_name, e.record_uuid entity
            FROM followup_tasks f JOIN topics t USING(topic_id) JOIN users u ON u.user_id=f.assigned_user_id
            JOIN task_statuses s ON s.status_id=f.task_status_id JOIN followup_task_entities x ON x.task_id=f.task_id
            JOIN entities e ON e.entity_id=x.entity_id WHERE t.record_uuid=? AND s.status_code<>'CANCELLED'
            ORDER BY f.task_id""", (topic,)).fetchall()
        return [r for r in rows if key(ex.GENERAL if r['entity'] == app.UNSPECIFIED else r['entity_name']) == key(name)]

    def assign(name):
        found = tasks_of(name)
        if found:
            return found[0]
        entity = _ref(con, actor, 'entity', name)
        people = [followers.get(s) or actor for s in row['sources'].get(name, [])] or [actor]
        directive = row['directives'][0]['text'] if row['directives'] else 'متابعة تنفيذ المطلوب'
        app.create_tasks(con, actor, topic, people, directive, [entity], response_uuid=response,
                         issued_date=row['date'] or None)
        return tasks_of(name)[0]

    for item in items:
        if item['key'].startswith('entity:'):
            assign(item['incoming'])
    original = {int(i['key'][7:]): i for i in items if i['key'].startswith('entity:')}
    renamed = {row['entities'][n]: i['incoming'] for n, i in original.items()}
    place = lambda name: renamed.get(name, name)

    incoming = []
    for item in items:
        if not (item['key'].startswith('report:') or item['key'] == 'loose'):
            continue
        name = place(item['entity']) if item['entity'] else ''
        if not name:
            note('إفادة لم تحدد لها جهة فلم تستورد')
            continue
        source = row['reports'].get(item['entity'], [])
        n = item.get('n', 0)
        incoming.append(((source[n]['date'] if item['key'] != 'loose' and n < len(source) else '') or row['date'] or date.today().isoformat(),
                         name, item))
    for on, name, item in sorted(incoming, key=lambda x: x[0]):
        _report(con, uid, assign(name), item['incoming'], on, new_entry=item['kind'] == 'add')
    for item in items:
        if item['key'].startswith('obstacle:'):
            task = assign(place(item['entity']))
            app.insert(con, 'obstacles', topic_id=task['topic_id'], task_id=task['task_id'], obstacle_content=item['incoming'],
                       reported_by=task['assigned_user_id'], obstacle_date=row['date'] or date.today().isoformat(),
                       obstacle_status_id=app.status(con, 'obstacle_statuses', 'NEW'))
    for item in items:
        if item['key'].startswith('reply:'):
            wanted = [t['task_id'] for t in tasks_of(place(item['entity']))]
            found = con.execute("""SELECT o.record_uuid, o.task_id FROM obstacles o JOIN topics t USING(topic_id)
                WHERE t.record_uuid=? ORDER BY o.obstacle_id DESC""", (topic,)).fetchall()
            target = next((o for o in found if o['task_id'] in wanted), found[0] if found else None)
            if not target:
                note('تعقيب بلا عائق فلم يستورد')
                continue
            reg.obstacle_reply(con, actor, target['record_uuid'], item['incoming'],
                               row['replies'][int(item['key'][6:])]['date'] or None)
    if 'close' in by:
        open_tasks = con.execute("""SELECT f.* FROM followup_tasks f JOIN topics t USING(topic_id)
            JOIN task_statuses s ON s.status_id=f.task_status_id WHERE t.record_uuid=? AND s.status_code<>'CANCELLED'""",
                                 (topic,)).fetchall()
        reports = [con.execute('SELECT * FROM followup_reports WHERE task_id=?', (t['task_id'],)).fetchone() for t in open_tasks]
        if open_tasks and all(r and not app.cancelled_report(con, r) for r in reports):
            for task, report in zip(open_tasks, reports):
                _report(con, uid, task, report['report_content'], report['report_date'], 100)
            app.close_topic(con, actor, topic)
        else:
            note('لم يغلق الموضوع: توجد جهة بلا إفادة')


def _change(con, uid, table, record, column, value):
    old = app.row_of(con, table, record)
    if old[column] == value:
        return
    con.execute(f'UPDATE {table} SET {column}=?, updated_by=?, updated_at=? WHERE record_uuid=?', (value, uid, sp.now(), record))
    app.insert(con, 'audit_logs', user_id=uid, action_code='EDIT', entity_type=sp.KINDS[table], entity_uuid=record,
               old_data_json=app.json.dumps({column: old[column]}, ensure_ascii=False),
               new_data_json=app.json.dumps({column: value}, ensure_ascii=False))


def _report(con, uid, task, content, on, percentage=None, new_entry=False):
    """الإفادة الواردة تنسب لمتابع الجهة. الجديدة تضاف إلى التاريخ، والمعدلة تصحح الحالية."""
    report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
    approved = app.status(con, 'report_statuses', 'ACCEPTED')
    pct = percentage if percentage is not None else (report['execution_percentage'] if report else 0)
    if report:
        app.keep_first_report(con, task, report)
        if not (new_entry and on < report['report_date'] and not app.cancelled_report(con, report)):
            app._revision(con, report, content, pct, approved, uid, 'استيراد Excel')
            con.execute("""UPDATE followup_reports SET report_content=?, execution_percentage=?, report_status_id=?,
                report_date=?, updated_by=?, updated_at=? WHERE report_id=?""",
                        (content, pct, approved, on or report['report_date'], uid, sp.now(), report['report_id']))
    else:
        app.insert(con, 'followup_reports', task_id=task['task_id'], report_content=content, execution_percentage=pct,
                   report_status_id=approved, submitted_by=task['assigned_user_id'],
                   report_date=on or date.today().isoformat())
    entries = app.report_entries(con, task['task_id'])
    if new_entry or not entries:
        app.add_report_entry(con, task, content, on or date.today().isoformat(), None, task['assigned_user_id'])
    elif percentage is None:
        con.execute('UPDATE topic_actions SET content=?, version_number=version_number+1 WHERE action_id=?',
                    (content, entries[-1]['action_id']))
    fresh = con.execute('SELECT * FROM followup_tasks WHERE task_id=?', (task['task_id'],)).fetchone()
    app._set_task_status(con, fresh, 'COMPLETED' if pct >= 100 else 'IN_PROGRESS', uid, pct)
