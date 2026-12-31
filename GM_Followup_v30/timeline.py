"""السجل الزمني النصي: يولد من اليوميات والإفادات والعوائق بقوالب صياغة قابلة للتعديل."""
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import actions
import app_service as app

# [..] جزء اختياري: يسقط كاملاً إذا كان أحد حقوله فارغاً
TEMPLATES = {
    'CALL.OUT': ('اتصال صادر', 'الاتصال[ مع {الأشخاص}][ ({الجهة})][: {المضمون}]'),
    'CALL.IN': ('اتصال وارد', 'اتصال وارد[ من {الأشخاص}][ ({الجهة})][: {المضمون}]'),
    'MESSAGE.OUT': ('رسالة صادرة', 'إرسال رسالة[ إلى {الجهة}][ ({الأشخاص})][: {المضمون}]'),
    'MESSAGE.IN': ('رسالة واردة', 'رسالة واردة[ من {الجهة}][ ({الأشخاص})][: {المضمون}]'),
    'VERBAL.OUT': ('إبلاغ شفهي صادر', 'إبلاغ شفهي[ إلى {الأشخاص}][ ({الجهة})][: {المضمون}]'),
    'VERBAL.IN': ('إبلاغ شفهي وارد', 'تلقي إبلاغ شفهي[ من {الأشخاص}][ ({الجهة})][: {المضمون}]'),
    'REMINDER': ('تذكير', 'تذكير[ {الجهة}][ ({الأشخاص})][: {المضمون}]'),
    'ALERT': ('تنبيه', 'تنبيه[ {الجهة}][ ({الأشخاص})][: {المضمون}]'),
    'CLARIFY': ('توضيح', 'توضيح[ بشأن {الجهة}][ ({الأشخاص})][: {المضمون}]'),
    'ASSIGN': ('توزيع متابعة', 'توزيع متابعة[ {الجهة}][ على {الأشخاص}][: {المضمون}]'),
    'HANDOVER': ('تسليم ملف', 'تسليم ملف[ ({الجهة})][ إلى {الأشخاص}][ عبر {الوسيلة}][: {المضمون}]'),
    'RECEIPT': ('استلام ملف', 'استلام ملف[ ({الجهة})][ من {الأشخاص}][ عبر {الوسيلة}][: {المضمون}]'),
    'OTHER': ('أخرى', 'إجراء[ ({الجهة})][ مع {الأشخاص}][: {المضمون}]'),
    'REPORT': ('إفادة جهة', 'إفادة واردة[ من {الجهة}][ عبر {الوسيلة}][ (المصدر: {الأشخاص})][: {المضمون}]'),
    'OBSTACLE': ('عائق', 'ظهور عائق[ لدى {الجهة}][: {المضمون}]'),
    'FEEDBACK': ('تغذية راجعة', 'تغذية راجعة على تعقيب المدير[ ({الجهة})][: {المضمون}]'),
    'REPLY': ('تعقيب المدير على عائق', 'تعقيب المدير العام على عائق[ {الجهة}][: {المضمون}]'),
}
FIELDS = ('الجهة', 'الأشخاص', 'الوسيلة', 'المضمون')
SETTING = 'app_pref:templates'


def templates(con):
    raw = app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', SETTING)
    own = json.loads(raw) if raw else {}
    return [{'key': k, 'label': label, 'text': own.get(k, text), 'default': text} for k, (label, text) in TEMPLATES.items()]


def save_templates(con, values):
    """يحفظ المعدل فقط؛ الفارغ يعيد القالب الأصلي."""
    own = {}
    for key, text in (values or {}).items():
        if key not in TEMPLATES:
            continue
        text = ' '.join(str(text or '').split())
        if not text or text == TEMPLATES[key][1]:
            continue
        label = TEMPLATES[key][0]
        unknown = [n for n in re.findall(r'\{([^{}]*)\}', text) if n not in FIELDS]
        if unknown:
            raise app.AppError(f'قالب «{label}»: حقل غير معروف {{{unknown[0]}}}')
        rest = re.sub(r'\[[^\[\]]*\]', '', text)
        if '[' in rest or ']' in rest or re.sub(r'\{[^{}]*\}', '', text).count('{') or re.sub(r'\{[^{}]*\}', '', text).count('}'):
            raise app.AppError(f'قالب «{label}»: أقواس غير مكتملة')
        own[key] = text
    con.execute("""INSERT INTO settings(setting_key,setting_value,value_type,is_editable) VALUES(?,?,'text',1)
        ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""",
                (SETTING, json.dumps(own, ensure_ascii=False)))


def render(template, values):
    def optional(match):
        names = re.findall(r'\{([^{}]*)\}', match[1])
        return '' if names and not all(values.get(n) for n in names) else match[1]
    text = re.sub(r'\[([^\[\]]*)\]', optional, template)
    text = re.sub(r'\{([^{}]*)\}', lambda m: values.get(m[1]) or '', text)     # مرة واحدة: المضمون لا يفسَّر
    text = text.strip()
    return text if not text or text[-1] in '.!؟?…' else text + '.'


def _local(stamp):
    """وقت التسجيل محفوظ عالمياً؛ يعرض بتوقيت الجهاز."""
    moment = datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).astimezone()
    return moment.strftime('%Y-%m-%d'), moment.strftime('%H:%M')


def _events(con, uid, everything):
    base = """t.record_uuid topic_id, t.topic_number number, t.topic_date topic_date, t.topic_name topic_name,
        u.record_uuid user_id, u.display_name user"""
    entity_of_task = """(SELECT group_concat(e.entity_name, '، ') FROM followup_task_entities x
        JOIN entities e USING(entity_id) WHERE x.task_id={} AND e.record_uuid<>'""" + app.UNSPECIFIED + """')"""
    for r in con.execute(f"""SELECT {base}, a.kind, a.direction, a.medium, a.persons, a.content, a.action_date date,
            a.action_time time, COALESCE(e.entity_name, {entity_of_task.format('a.task_id')}) entity
            FROM topic_actions a JOIN topics t USING(topic_id) JOIN users u ON u.user_id=a.created_by
            LEFT JOIN entities e ON e.entity_id=a.entity_id AND e.record_uuid<>'{app.UNSPECIFIED}'
            WHERE a.cancelled_at IS NULL AND t.merged_into_topic_id IS NULL AND (a.created_by=? OR ?)
            ORDER BY a.action_id""", (uid, everything)):
        yield dict(r)
    for r in con.execute(f"""SELECT {base}, 'OBSTACLE' kind, o.obstacle_content content, o.obstacle_date date,
            {entity_of_task.format('o.task_id')} entity
            FROM obstacles o JOIN topics t ON t.topic_id=o.topic_id JOIN users u ON u.user_id=o.reported_by
            WHERE t.merged_into_topic_id IS NULL AND (o.reported_by=? OR ?) ORDER BY o.obstacle_id""", (uid, everything)):
        yield dict(r)
    for r in con.execute(f"""SELECT {base}, 'REPLY' kind, d.directive_content content, d.recorded_at stamp,
            {entity_of_task.format('o.task_id')} entity
            FROM obstacle_directives d JOIN obstacles o ON o.obstacle_id=d.obstacle_id
            JOIN topics t ON t.topic_id=o.topic_id JOIN users u ON u.user_id=d.recorded_by
            WHERE d.cancelled_at IS NULL AND t.merged_into_topic_id IS NULL AND (o.reported_by=? OR ?)
              AND (d.is_visible OR ?) ORDER BY d.obstacle_directive_id""", (uid, everything, everything)):
        row = dict(r)
        stamp = row.pop('stamp')
        if stamp[11:19] == '00:00:00':          # تعقيب أدخل بتاريخه فقط
            row['date'], row['time'] = stamp[:10], None
        else:
            row['date'], row['time'] = _local(stamp)
        yield row


def build(con, actor, filters=None):
    """أيام متتابعة، وفي كل يوم موظفوه، ولكل موظف أسطره حسب الوقت."""
    f = filters or {}
    uid = app.one(con, 'SELECT user_id FROM users WHERE record_uuid=? AND is_active=1', actor)
    if not uid:
        raise app.AppError('سجل الدخول أولاً')
    everything = int(actions.sees_all(con, uid))
    start = app.valid_date(f['from']) if f.get('from') else ''
    end = app.valid_date(f['to']) if f.get('to') else ''
    if start and end and start > end:
        raise app.AppError('تاريخ البداية بعد تاريخ النهاية')
    words = app.normalize(str(f.get('q') or '')).split()
    custom = {t['key']: t['text'] for t in templates(con)}
    days, users, topics, total = {}, {}, {}, 0
    title = app.manager_title(con)
    for e in _events(con, uid, everything):
        number = f"{e['number'] or '—'} / {(e['topic_date'] or '')[:4]}"
        users[e['user_id']] = e['user']
        topics[e['topic_id']] = f"{number} — {e['topic_name']}"
        if (f.get('topic') and e['topic_id'] != f['topic']) or (f.get('user') and e['user_id'] != f['user']) \
                or (start and e['date'] < start) or (end and e['date'] > end):
            continue
        key = f"{e['kind']}.{e.get('direction')}"
        if key not in custom:
            key = e['kind'] if e['kind'] in custom else e['kind'] + '.OUT'
        text = render(app.relabel(custom.get(key, custom['OTHER']), title), {'الجهة': e.get('entity'), 'الأشخاص': e.get('persons'),
                                                        'الوسيلة': e.get('medium'), 'المضمون': (e.get('content') or '').strip()})
        if words:
            hay = app.normalize(' '.join([text, e['user'], topics[e['topic_id']]]))
            if not all(w in hay for w in words):
                continue
        days.setdefault(e['date'], {}).setdefault((e['user_id'], e['user']), []).append(
            {'time': e.get('time') or '', 'text': text, 'topic_id': e['topic_id'], 'topic': number})
        total += 1
    out = []
    for date in sorted(days):
        people = [{'name': name, 'lines': sorted(lines, key=lambda x: x['time'])} for (_, name), lines in days[date].items()]
        out.append({'date': date, 'users': sorted(people, key=lambda p: p['lines'][0]['time'])})
    return {'days': out, 'total': total,
            'users': sorted(([k, v] for k, v in users.items()), key=lambda x: x[1]),
            'topics': sorted(([k, v] for k, v in topics.items()), key=lambda x: x[1])}


def clock(value):
    if not value:
        return ''
    hour, minute = value.split(':')[:2]
    return f"{int(hour) % 12 or 12:02d}:{minute}{'ص' if int(hour) < 12 else 'م'}"


def day(value):
    return '-'.join(reversed(value.split('-')))


def write_html(path, data, title, subtitle, show_topic, fonts_css=''):
    esc = html.escape
    body = []
    for d in data['days']:
        body.append(f"<h2>— {day(d['date'])} —</h2>")
        for person in d['users']:
            body.append((f"<h3>{esc(person['name'])}:</h3>" if person['name'] else '') + '<ul>')
            for line in person['lines']:
                when = f"<b>{clock(line['time'])}:</b> " if line['time'] else ''
                topic = f" <small>[موضوع {esc(line['topic'])}]</small>" if show_topic else ''
                body.append(f"<li>{when}{esc(line['text'])}{topic}</li>")
            body.append('</ul>')
    Path(path).write_text(f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>{esc(title)}</title>
<style>{fonts_css}
body{{font-family:Cairo,Tahoma,sans-serif;max-width:190mm;margin:20px auto;padding:0 12px;color:#111;font-size:13px;line-height:1.9}}
h1{{font-size:18px;margin:0}}h2{{font-size:14px;text-align:center;border-bottom:1px solid #999;margin:18px 0 6px;break-after:avoid}}
h3{{font-size:13px;margin:8px 0 0;break-after:avoid}}ul{{list-style:none;padding:0;margin:0}}li{{break-inside:avoid;white-space:pre-wrap}}
small{{color:#666}}@media print{{body{{margin:0;max-width:none}}button{{display:none}}}}@page{{size:A4;margin:15mm}}</style></head>
<body><button onclick="print()">طباعة</button><h1>{esc(title)}</h1><div>{esc(subtitle)}</div>
{''.join(body)}
<script>addEventListener('load',function(){{setTimeout(print,400)}})</script></body></html>""", encoding='utf-8')
