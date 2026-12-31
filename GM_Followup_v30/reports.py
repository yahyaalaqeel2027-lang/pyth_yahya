"""منظومة التقارير: مصدر واحد للشاشة وExcel والطباعة.

المدخل هو ناتج register.load، فالصلاحيات ونطاق الرؤية وحالات الإنجاز هي نفسها التي في السجل العام.
كل عدّ يتم على معرفات فريدة: الموضوع المرتبط بعدة جهات يعد مرة في الإجماليات، ومرة في كل جهة عند التجميع.
"""
import math
from datetime import date, timedelta
from xml.sax.saxutils import escape

from app_service import AppError

STATE = {'done': 'منجز', 'waiting': 'قيد المتابعة', 'stuck': 'متعطل'}
COLOR = {'done': '#21865b', 'waiting': '#c99b43', 'stuck': '#c34c58', 'new': '#3e6f9f'}
NO_REPORT = 'لم يتم الإفادة بعد'
NONE = 'غير محدد'
FILTERS = ('from', 'to', 'number', 'q', 'beneficiary', 'unit', 'classification', 'state', 'follower', 'medium', 'kind', 'urgent', 'late')
LABELS = {'from': 'من تاريخ', 'to': 'إلى تاريخ', 'number': 'رقم الموضوع', 'q': 'بحث', 'beneficiary': 'الجهة المستفيدة',
          'unit': 'جهة التنفيذ', 'classification': 'التصنيف', 'state': 'حالة الموضوع', 'follower': 'المتابع',
          'medium': 'وسيلة الإيصال', 'kind': 'نوع التوجيه', 'urgent': 'العاجل فقط', 'late': 'المتأخر فقط'}
GROUPS = {'unit': 'جهة التنفيذ', 'beneficiary': 'الجهة المستفيدة', 'classification': 'التصنيف', 'follower': 'المتابع',
          'state': 'الحالة', 'month': 'الشهر', 'year': 'السنة', 'medium': 'وسيلة الإيصال'}
PERIOD_BASIS = 'الفترة بحسب تاريخ الموضوع'


def clean(filters):
    f = {k: str((filters or {}).get(k) or '').strip() for k in FILTERS}
    for k in ('from', 'to'):
        if f[k]:
            try:
                date.fromisoformat(f[k])
            except ValueError:
                raise AppError('تاريخ الفترة غير صالح') from None
    if f['from'] and f['to'] and f['from'] > f['to']:
        raise AppError('تاريخ البداية بعد تاريخ النهاية')
    return f


def _norm(s):
    return str(s or '').translate(str.maketrans('أإآةى', 'اااهي')).lower()


def _day(v):
    return f'{v[8:10]}/{v[5:7]}/{v[:4]}' if v else ''


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def facts(data, f, today=None):
    """الموضوعات المطابقة، ومع كل منها توجيهاته وتكليفاته المطابقة."""
    today = today or date.today().isoformat()
    by_directive = bool(f['kind'] or f['urgent'])
    by_task = bool(f['unit'] or f['follower'] or f['late'])
    out = []
    for t in data['topics']:
        when = t['date'] or ''
        beneficiaries = [x['name'] for x in t.get('beneficiaries', [])]
        classes = [x['name'] for x in t['classifications']]
        medium = t.get('medium') or ''
        if (f['from'] and when < f['from']) or (f['to'] and when > f['to']):
            continue
        if f['number'] and str(t['number'] or '') != f['number']:
            continue
        if f['state'] and t['state'] != f['state']:
            continue
        if (f['beneficiary'] and f['beneficiary'] not in beneficiaries) or (f['classification'] and f['classification'] not in classes) \
                or (f['medium'] and f['medium'] != medium):
            continue
        if f['q'] and _norm(f['q']) not in _norm(' '.join([t['name'], t['content'] or '', str(t['number'] or ''), t.get('pretty', ''), *beneficiaries])):
            continue
        directives, tasks = [], []
        for d in t['directives']:
            if d.get('cancelled'):
                continue
            real = bool(d.get('id'))
            if by_directive and (not real or (f['kind'] and d['kind'] != f['kind']) or (f['urgent'] and not d['urgent'])):
                continue
            mine = []
            for k in d['tasks']:
                units = [u['name'] for u in k['units']]
                done = k['station']['state'] == 'done'
                late = bool(not done and k['due'] and k['due'] < today)
                if (f['unit'] and f['unit'] not in units) or (f['follower'] and f['follower'] != k['who']) or (f['late'] and not late):
                    continue
                mine.append(dict(k, unit_names=units, done=done, late=late, state=k['station']['state']))
            tasks += mine
            if real and (not by_task or mine):
                directives.append(dict(d, count=len(mine)))
        if (by_task and not tasks) or (by_directive and not directives):
            continue
        obstacles = {o['id']: (o, k) for k in tasks for o in k['obstacles']}
        reports = [(r, k) for k in tasks for r in k['reports'] if r['text'].strip() != NO_REPORT]
        finished = [r['date'] for r, k in reports if k['done']]
        out.append({'id': t['id'], 'number': t['number'] or '', 'date': when, 'name': t['name'], 'state': t['state'],
                    'content': t['content'] or '', 'beneficiaries': beneficiaries, 'classes': classes, 'medium': medium,
                    'units': list(dict.fromkeys(u for k in tasks for u in k['unit_names'])),
                    'followers': list(dict.fromkeys(k['who'] for k in tasks)),
                    'directives': directives, 'tasks': tasks, 'obstacles': list(obstacles.values()), 'reports': reports,
                    'done_on': (max(finished) if finished else when) if t['state'] == 'done' else ''})
    return out


def indicators(found):
    tasks = [k for t in found for k in t['tasks']]
    obstacles = [o for t in found for o, _ in t['obstacles']]
    replies = [r for o in obstacles for r in o['replies'] if not r.get('cancelled')]
    states = {s: sum(t['state'] == s for t in found) for s in STATE}
    done_tasks = sum(k['done'] for k in tasks)
    return [
        {'key': 'topics', 'label': 'الموضوعات', 'value': len(found), 'view': 'topics'},
        {'key': 'done', 'label': 'المنجزة', 'value': states['done'], 'view': 'topics', 'set': {'state': 'done'}},
        {'key': 'waiting', 'label': 'قيد المتابعة (المعلقة)', 'value': states['waiting'], 'view': 'topics', 'set': {'state': 'waiting'}},
        {'key': 'stuck', 'label': 'المتعطلة', 'value': states['stuck'], 'view': 'topics', 'set': {'state': 'stuck'}},
        {'key': 'rate', 'label': 'معدل إنجاز الموضوعات %', 'value': _pct(states['done'], len(found)), 'view': 'topics'},
        {'key': 'directives', 'label': 'التوجيهات والردود', 'value': sum(len(t['directives']) for t in found), 'view': 'directives'},
        {'key': 'tasks', 'label': 'التكليفات', 'value': len(tasks), 'view': 'tasks'},
        {'key': 'task_rate', 'label': 'معدل إنجاز التكليفات %', 'value': _pct(done_tasks, len(tasks)), 'view': 'tasks'},
        {'key': 'late', 'label': 'تكليفات متأخرة', 'value': sum(k['late'] for k in tasks), 'view': 'tasks', 'set': {'late': '1'}},
        {'key': 'reports', 'label': 'الإفادات', 'value': sum(len(t['reports']) for t in found), 'view': 'reports'},
        {'key': 'obstacles', 'label': 'العوائق', 'value': len(obstacles), 'view': 'obstacles'},
        {'key': 'open_obstacles', 'label': 'عوائق مفتوحة', 'value': sum(o['open'] for o in obstacles), 'view': 'obstacles'},
        {'key': 'replies', 'label': 'تعقيبات المدير العام', 'value': len(replies), 'view': 'obstacles'},
        {'key': 'feedback', 'label': 'التغذية الراجعة', 'value': sum(bool(r.get('feedback')) for r in replies), 'view': 'obstacles'},
    ]


def _keys(t, by):
    if by in ('unit', 'beneficiary', 'classification', 'follower'):
        return t[{'unit': 'units', 'beneficiary': 'beneficiaries', 'classification': 'classes', 'follower': 'followers'}[by]] or [NONE]
    if by == 'state':
        return [STATE[t['state']]]
    if by == 'medium':
        return [t['medium'] or NONE]
    return [t['date'][:7 if by == 'month' else 4] or NONE]


def grouped(found, by):
    """صف لكل مجموعة. للجهة والمتابع تحسب تكليفات المجموعة وحدها لا كل تكليفات الموضوع."""
    groups = {}
    for t in found:
        for key in _keys(t, by):
            groups.setdefault(key, []).append(t)
    rows = []
    for key, items in groups.items():
        tasks = [k for t in items for k in t['tasks']]
        if by == 'unit' and key != NONE:
            tasks = [k for k in tasks if key in k['unit_names']]
        if by == 'follower' and key != NONE:
            tasks = [k for k in tasks if k['who'] == key]
        done = sum(k['done'] for k in tasks)
        rows.append([key, len(items), *(sum(t['state'] == s for t in items) for s in ('done', 'waiting', 'stuck')),
                     len(tasks), done, sum(k['late'] for k in tasks), sum(k['state'] == 'stuck' for k in tasks),
                     len({o['id'] for k in tasks for o in k['obstacles']}), _pct(done, len(tasks))])
    if by in ('month', 'year'):
        return sorted(rows, key=lambda r: r[0])
    return sorted(rows, key=lambda r: (-r[1], r[0]))


GROUP_COLUMNS = ['الموضوعات', 'منجزة', 'قيد المتابعة', 'متعطلة', 'التكليفات', 'تكليفات منجزة', 'متأخرة', 'تكليفات متعطلة', 'العوائق', 'إنجاز التكليفات %']


def datasets(found):
    """التقارير التفصيلية: {المفتاح: {title, columns, rows, ids}}؛ ids معرف موضوع كل صف."""
    out = {}

    def table(key, title, columns, rows):
        out[key] = {'title': title, 'columns': columns, 'rows': [r for _, r in rows], 'ids': [i for i, _ in rows]}

    join = '، '.join
    table('topics', 'تقرير الموضوعات', ['رقم الموضوع', 'التاريخ', 'الموضوع', 'المضمون', 'الجهة المستفيدة', 'التصنيف', 'وسيلة الإيصال',
                                        'جهات التنفيذ', 'المتابعون', 'التوجيهات', 'التكليفات', 'العوائق', 'الإفادات', 'الحالة'],
          [(t['id'], [t['number'], _day(t['date']), t['name'], t['content'], join(t['beneficiaries']), join(t['classes']), t['medium'],
                      join(t['units']), join(t['followers']), len(t['directives']), len(t['tasks']), len(t['obstacles']),
                      len(t['reports']), STATE[t['state']]]) for t in found])
    table('directives', 'تقرير التوجيهات والردود', ['رقم الموضوع', 'الموضوع', 'النوع', 'التاريخ', 'النص', 'عاجل', 'التكليفات'],
          [(t['id'], [t['number'], t['name'], d['kind'], _day(d['date']), d['text'], 'نعم' if d['urgent'] else '', d['count']])
           for t in found for d in t['directives']])
    table('tasks', 'تقرير التكليفات', ['رقم الموضوع', 'الموضوع', 'المطلوب', 'جهات التنفيذ', 'المتابع', 'تاريخ التكليف', 'الاستحقاق', 'الإنجاز %', 'الحالة', 'متأخر'],
          [(t['id'], [t['number'], t['name'], k['text'] or '', join(k['unit_names']), k['who'], _day(k['date']), _day(k['due']),
                      k['report']['pct'] if k['report'] else 0, STATE[k['state']], 'نعم' if k['late'] else '']) for t in found for k in t['tasks']])
    table('reports', 'تقرير الإفادات والإنجازات', ['رقم الموضوع', 'الموضوع', 'جهات التنفيذ', 'المتابع', 'تاريخ الإفادة', 'نص الإفادة'],
          [(t['id'], [t['number'], t['name'], join(k['unit_names']), k['who'], _day(r['date']), r['text']]) for t in found for r, k in t['reports']])
    rows = []
    for t in found:
        for o, k in t['obstacles']:
            replies = [r for r in o['replies'] if not r.get('cancelled')]
            rows.append((t['id'], [t['number'], t['name'], join(k['unit_names']), o['text'], _day(o['date']), o['status'],
                                   '\n'.join(r['text'] for r in replies), '\n'.join(_day(r['date']) for r in replies),
                                   '\n'.join(r['feedback']['text'] for r in replies if r.get('feedback'))]))
    table('obstacles', 'تقرير العوائق والتعقيبات', ['رقم الموضوع', 'الموضوع', 'جهات التنفيذ', 'العائق', 'تاريخه', 'حالته', 'تعقيب المدير العام', 'تاريخ التعقيب', 'التغذية الراجعة'], rows)
    return out


# ------------------------------------------------------------------ المخططات (SVG واحد للشاشة والطباعة)
def _text(x, y, text, anchor='start', size=12, color='#243247', extra=''):
    return f'<text x="{x}" y="{y}" direction="rtl" text-anchor="{anchor}" font-size="{size}" fill="{color}" {extra}>{escape(str(text))}</text>'


def _hit(key, value, body, tip):
    """عنصر قابل للنقر في الشاشة: يضيف تصفية ويعرض السجلات."""
    attr = f' class="hit" data-k="{key}" data-v="{escape(str(value), {chr(34): "&quot;"})}" tabindex="0"' if key else ''
    return f'<g{attr}><title>{escape(tip)}</title>{body}</g>'


def _svg(width, height, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" '
            f'aria-label="{escape(label)}" font-family="Cairo, Segoe UI, Tahoma, Arial">{body}</svg>')


def _legend(items, y=14, right=510):
    out, x = '', right
    for name, color in items:
        out += f'<rect x="{x - 10}" y="{y - 9}" width="10" height="10" rx="2" fill="{color}"/>' + _text(x - 15, y, name, size=11)
        x -= 30 + len(name) * 7
    return out


def donut(states):
    total = sum(states.values())
    out, start = '', 0.0
    for key, n in states.items():
        if not n:
            continue
        a, b = start / total * math.tau, (start + n) / total * math.tau
        start += n
        if n == total:
            arc = f'<circle cx="140" cy="100" r="65" fill="none" stroke="{COLOR[key]}" stroke-width="30"/>'
        else:
            p = lambda ang: f'{140 + 65 * math.sin(ang):.2f} {100 - 65 * math.cos(ang):.2f}'
            arc = f'<path d="M {p(a)} A 65 65 0 {int(b - a > math.pi)} 1 {p(b)}" fill="none" stroke="{COLOR[key]}" stroke-width="30"/>'
        out += _hit('state', key, arc, f'{STATE[key]}: {n} ({_pct(n, total)}%)')
    out += _text(140, 106, total, 'middle', 24)
    for i, (key, n) in enumerate(states.items()):
        y = 70 + i * 32
        out += _hit('state', key, f'<rect x="440" y="{y - 11}" width="14" height="14" rx="3" fill="{COLOR[key]}"/>'
                    + _text(430, y, f'{STATE[key]}: {n} ({_pct(n, total)}%)', size=13), STATE[key])
    return _svg(520, 200, out, 'توزيع الموضوعات حسب الحالة')


def months(rows):
    """[(الشهر، الجديدة، المنجزة)] أعمدة متجاورة، من اليمين إلى اليسار."""
    top = max([1, *(max(r[1], r[2]) for r in rows)])
    step = 470 / max(len(rows), 1)
    w = min(step * 0.36, 22)
    out = _legend([('موضوعات جديدة', COLOR['new']), ('منجزة', COLOR['done'])])
    out += f'<line x1="20" y1="170" x2="500" y2="170" stroke="#c9d4e3"/>'
    for i, (month, new, done) in enumerate(rows):
        x = 495 - (i + 1) * step + step / 2
        body = ''
        for dx, n, color in ((0, new, COLOR['new']), (-w, done, COLOR['done'])):
            h = 130 * n / top
            body += f'<rect x="{x + dx:.1f}" y="{170 - h:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" fill="{color}"/>'
            if n and len(rows) <= 12:
                body += _text(round(x + dx + w / 2, 1), round(165 - h, 1), n, 'middle', 10)
        out += _hit('month', month, body, f'{month}: جديدة {new}، منجزة {done}')
        if len(rows) <= 12 or i % 2 == 0:
            out += _text(round(x, 1), 188, f'{month[5:]}/{month[2:4]}', 'middle', 10, '#718096')
    return _svg(520, 196, out, 'الموضوعات الجديدة والمنجزة شهرياً')


def cumulative(rows):
    totals, a, b = [], 0, 0
    for month, new, done in rows:
        a, b = a + new, b + done
        totals.append((month, a, b))
    top = max(a, b, 1)
    step = 460 / max(len(totals) - 1, 1)
    at = lambda i, n: (490 - i * step if len(totals) > 1 else 260, 170 - 130 * n / top)
    out = _legend([('تراكم الموضوعات', COLOR['new']), ('تراكم المنجز', COLOR['done'])])
    out += f'<line x1="20" y1="170" x2="500" y2="170" stroke="#c9d4e3"/>'
    for column, color in ((1, COLOR['new']), (2, COLOR['done'])):
        points = [at(i, r[column]) for i, r in enumerate(totals)]
        out += f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="' + ' '.join(f'{x:.1f},{y:.1f}' for x, y in points) + '"/>'
        for (x, y), r in zip(points, totals):
            out += _hit('month', r[0], f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}"/>', f'{r[0]}: {r[column]}')
        out += _text(round(points[-1][0], 1), round(points[-1][1] - 8, 1), totals[-1][column], 'middle', 11, color)
    for i, r in enumerate(totals):
        if len(totals) <= 12 or i % 3 == 0:
            out += _text(round(at(i, 0)[0], 1), 188, f'{r[0][5:]}/{r[0][2:4]}', 'middle', 10, '#718096')
    return _svg(520, 196, out, 'المنحنى التراكمي')


def bars(rows, key, series, label):
    """أعمدة أفقية مكدسة. rows: [(الاسم، [قيمة لكل سلسلة])]. series: [(الاسم، اللون)]."""
    top = max([1, *(sum(v) for _, v in rows)])
    out = _legend(series) if len(series) > 1 else ''
    for i, (name, values) in enumerate(rows):
        y = 28 + i * 24
        short = name if len(name) <= 24 else name[:23] + '…'
        body = _text(510, y + 12, short, size=11)
        x = 360
        for n, (_, color) in zip(values, series):
            w = 310 * n / top
            x -= w
            body += f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="15" fill="{color}"/>'
        body += _text(round(x - 6, 1), y + 12, sum(values), 'start', 11)
        tip = name + '، ' + '، '.join(f'{s}: {n}' for (s, _), n in zip(series, values))
        out += _hit(key if name != NONE else '', name, body, tip)
    return _svg(520, 36 + max(len(rows), 1) * 24, out, label)


def charts(found):
    if not found:
        return []
    out = []
    states = {s: sum(t['state'] == s for t in found) for s in ('done', 'waiting', 'stuck')}
    out.append({'title': 'توزيع الموضوعات حسب الحالة', 'svg': donut(states), 'columns': ['الحالة', 'العدد'],
                'rows': [[STATE[k], n] for k, n in states.items()], 'kind': 'pie'})
    new, done = {}, {}
    for t in found:
        new[t['date'][:7]] = new.get(t['date'][:7], 0) + 1
        if t['done_on']:
            done[t['done_on'][:7]] = done.get(t['done_on'][:7], 0) + 1
    keys = sorted(k for k in {*new, *done} if k)
    if keys:
        span, (y, m) = [], map(int, keys[0].split('-'))       # الأشهر متصلة حتى الخالية منها
        while f'{y:04d}-{m:02d}' <= keys[-1]:
            span.append(f'{y:04d}-{m:02d}')
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        rows = [(k, new.get(k, 0), done.get(k, 0)) for k in span][-24:]
        table = [list(r) for r in rows]
        out.append({'title': 'المقارنة الشهرية: الجديد والمنجز', 'svg': months(rows), 'columns': ['الشهر', 'جديدة', 'منجزة'], 'rows': table, 'kind': 'bar'})
        if len(rows) > 1:
            out.append({'title': 'التراكم عبر الأشهر', 'svg': cumulative(rows), 'columns': ['الشهر', 'جديدة', 'منجزة'], 'rows': table, 'kind': 'line'})
    for by, title in (('unit', 'تكليفات جهات التنفيذ حسب الحالة'), ('follower', 'تكليفات المتابعين حسب الحالة')):
        rows = []
        for r in grouped(found, by):
            total, finished, stuck = r[5], r[6], r[8]
            if total:
                rows.append((r[0], [finished, total - finished - stuck, stuck]))
        rows.sort(key=lambda x: -sum(x[1]))
        if rows:
            rows = rows[:12]
            out.append({'title': title + (' (أعلى 12)' if len(rows) == 12 else ''),
                        'svg': bars(rows, by, [(STATE[s], COLOR[s]) for s in ('done', 'waiting', 'stuck')], title),
                        'columns': [GROUPS[by], 'منجز', 'قيد المتابعة', 'متعطل'], 'rows': [[n, *v] for n, v in rows], 'kind': 'bar'})
    for by, title in (('classification', 'الموضوعات حسب التصنيف'), ('beneficiary', 'الموضوعات حسب الجهة المستفيدة')):
        rows = [(r[0], [r[1]]) for r in grouped(found, by)][:12]
        if any(n != NONE for n, _ in rows):
            out.append({'title': title, 'svg': bars(rows, by, [('الموضوعات', COLOR['new'])], title),
                        'columns': [GROUPS[by], 'الموضوعات'], 'rows': [[n, *v] for n, v in rows], 'kind': 'bar'})
    return out


def options(data):
    """قيم قوائم التصفية من البيانات المرئية للمستخدم فقط."""
    topics = data['topics']
    seen = lambda values: sorted({v for v in values if v})
    tasks = [k for t in topics for d in t['directives'] for k in d['tasks']]
    return {'beneficiary': seen(x['name'] for t in topics for x in t.get('beneficiaries', [])),
            'unit': seen(u['name'] for k in tasks for u in k['units']),
            'classification': seen(x['name'] for t in topics for x in t['classifications']),
            'follower': seen(k['who'] for k in tasks),
            'medium': seen(t.get('medium') for t in topics),
            'kind': seen(d.get('kind') for t in topics for d in t['directives'] if d.get('id'))}


def describe(f, group):
    """وصف معايير التصفية كما تطبع في رأس التقرير."""
    shown = []
    for k in FILTERS:
        if f[k]:
            value = STATE.get(f[k], f[k]) if k == 'state' else _day(f[k]) if k in ('from', 'to') else '' if k in ('urgent', 'late') else f[k]
            shown.append(f'{LABELS[k]}: {value}' if value else LABELS[k])
    return (' · '.join(shown) or 'كل السجلات') + f' · التجميع: {GROUPS[group]}'


def build(data, filters=None, group='unit'):
    f = clean(filters)
    if group not in GROUPS:
        group = 'unit'
    found = facts(data, f)
    result = {'filters': f, 'group_by': group, 'criteria': describe(f, group), 'basis': PERIOD_BASIS,
              'indicators': indicators(found), 'charts': charts(found), 'options': options(data), 'groups': GROUPS,
              'group': {'title': 'ملخص حسب ' + GROUPS[group], 'columns': [GROUPS[group], *GROUP_COLUMNS], 'rows': grouped(found, group)},
              'details': datasets(found), 'previous': None}
    if f['from'] and f['to']:                                 # مقارنة بالفترة السابقة المساوية طولاً
        start, end = date.fromisoformat(f['from']), date.fromisoformat(f['to'])
        length = end - start
        before = dict(f, to=(start - timedelta(days=1)).isoformat(), **{'from': (start - timedelta(days=1) - length).isoformat()})
        result['previous'] = {'from': before['from'], 'to': before['to'],
                              'values': {i['key']: i['value'] for i in indicators(facts(data, before))}}
    return result
