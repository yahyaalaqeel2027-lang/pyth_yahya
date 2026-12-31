"""متابعات خارج المصفوفة: خاصة بصاحبها على جهازه؛ لا تظهر في السجل العام ولا تنتقل بالمزامنة."""
from datetime import date

import app_service as app

DIRECTIONS = {'OUT': 'صادر', 'IN': 'وارد', 'NONE': 'داخلي'}
DDL = """
CREATE TABLE IF NOT EXISTS ext_topics (
    ext_id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    content TEXT, percent INTEGER NOT NULL DEFAULT 0 CHECK (percent BETWEEN 0 AND 100),
    created_on TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ext_entries (
    entry_id INTEGER PRIMARY KEY, ext_id INTEGER NOT NULL REFERENCES ext_topics(ext_id) ON DELETE RESTRICT,
    entry_date TEXT NOT NULL, entry_time TEXT, direction TEXT NOT NULL DEFAULT 'OUT', medium TEXT, entity TEXT, persons TEXT,
    content TEXT NOT NULL, cancel_reason TEXT);
"""


def ensure(con):
    con.executescript(DDL)


def _user(con, actor):
    if app.one(con, """SELECT r.role_code FROM users u JOIN roles r USING(role_id)
            WHERE u.record_uuid=? AND u.is_active=1""", actor) not in ('SPECIALIST', 'FOLLOWUP_MEMBER'):
        raise app.AppError('غير متاح لهذا الحساب')
    return actor


def _own(con, actor, ext_id):
    row = con.execute('SELECT * FROM ext_topics WHERE ext_id=? AND owner=?', (ext_id, _user(con, actor))).fetchone()
    if not row:
        raise app.AppError('الموضوع غير موجود')
    return row


def _line(value, limit=200):
    return ' '.join(str(value or '').split())[:limit]


def topics(con, actor):
    owner = _user(con, actor)
    out = [{'id': r['ext_id'], 'title': r['title'], 'content': r['content'] or '', 'percent': r['percent'],
            'date': r['created_on'], 'entries': []} for r in
           con.execute('SELECT * FROM ext_topics WHERE owner=? ORDER BY ext_id DESC', (owner,))]
    by_id = {t['id']: t for t in out}
    for r in con.execute("""SELECT e.* FROM ext_entries e JOIN ext_topics t USING(ext_id) WHERE t.owner=?
            ORDER BY e.entry_date DESC, e.entry_time DESC, e.entry_id DESC""", (owner,)):
        by_id[r['ext_id']]['entries'].append({'id': r['entry_id'], 'date': r['entry_date'], 'time': r['entry_time'] or '',
                                              'direction': r['direction'], 'medium': r['medium'] or '', 'entity': r['entity'] or '',
                                              'persons': r['persons'] or '', 'content': r['content'], 'cancelled': r['cancel_reason']})
    return out


def save_topic(con, actor, ext_id, title, content='', percent=0):
    owner, title = _user(con, actor), _line(title)
    content = str(content or '').strip()[:5000]
    if not title:
        raise app.AppError('اكتب اسم الموضوع')
    if not str(percent).isdigit() or int(percent) > 100:
        raise app.AppError('نسبة الإنجاز من 0 إلى 100')
    with app.tx(con):
        if ext_id:
            _own(con, actor, ext_id)
            con.execute('UPDATE ext_topics SET title=?, content=?, percent=? WHERE ext_id=?', (title, content, int(percent), ext_id))
            return ext_id
        return con.execute('INSERT INTO ext_topics(owner,title,content,percent,created_on) VALUES(?,?,?,?,?)',
                           (owner, title, content, int(percent), date.today().isoformat())).lastrowid


def add_entry(con, actor, ext_id, values):
    v = values if isinstance(values, dict) else {}
    content = str(v.get('content') or '').strip()[:5000]
    if not content:
        raise app.AppError('اكتب ما تم')
    direction = v.get('direction') or 'OUT'
    if direction not in DIRECTIONS:
        raise app.AppError('اتجاه غير معروف')
    on = app.valid_date(v['date']) if v.get('date') else date.today().isoformat()
    at = app.valid_time(v['time']) if v.get('time') else None
    with app.tx(con):
        _own(con, actor, ext_id)
        return con.execute("""INSERT INTO ext_entries(ext_id,entry_date,entry_time,direction,medium,entity,persons,content)
            VALUES(?,?,?,?,?,?,?,?)""", (ext_id, on, at, direction, _line(v.get('medium'), 50), _line(v.get('entity')),
                                       _line(v.get('persons')), content)).lastrowid


def cancel_entry(con, actor, entry_id, reason):
    reason = _line(reason)
    if not reason:
        raise app.AppError('اكتب سبب الإلغاء')
    with app.tx(con):
        row = con.execute('SELECT ext_id FROM ext_entries WHERE entry_id=? AND cancel_reason IS NULL', (entry_id,)).fetchone()
        if not row:
            raise app.AppError('القيد غير موجود')
        _own(con, actor, row['ext_id'])
        con.execute('UPDATE ext_entries SET cancel_reason=? WHERE entry_id=?', (reason, entry_id))


def timeline(con, actor, options):
    """أيام متتابعة بالصيغة التي تطبعها صفحة السجل الزمني."""
    o = options if isinstance(options, dict) else {}
    start = app.valid_date(o['from']) if o.get('from') else ''
    end = app.valid_date(o['to']) if o.get('to') else ''
    if start and end and start > end:
        raise app.AppError('تاريخ البداية بعد تاريخ النهاية')
    days, total = {}, 0
    chosen = [t for t in topics(con, actor) if not o.get('topic') or str(t['id']) == str(o['topic'])]
    for t in chosen:
        for e in t['entries']:
            if e['cancelled'] or (start and e['date'] < start) or (end and e['date'] > end):
                continue
            head = ' · '.join(x for x in (DIRECTIONS[e['direction']], e['medium'] if o.get('medium', True) else '',
                                          e['entity'] if o.get('entity', True) else '',
                                          e['persons'] if o.get('persons', True) else '') if x)
            days.setdefault(e['date'], []).append({'time': e['time'], 'text': f"{head}: {e['content']}",
                                                   'topic': f"{t['title']} ({t['percent']}%)"})
            total += 1
    order = sorted(days, reverse=bool(o.get('newest')))
    return chosen, total, [{'date': d, 'users': [{'name': '', 'lines': sorted(days[d], key=lambda x: x['time'], reverse=bool(o.get('newest')))}]} for d in order]
