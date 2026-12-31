"""عرض محتوى الحزمة قبل تصديرها، وعرض التعارضات بصورة مقروءة."""
import difflib
import hashlib
import json
import re

import sync_prototype as sp

PARENTS = ('topic_id', 'task_id', 'report_id', 'response_id', 'obstacle_id', 'obstacle_directive_id')
KIND_NAMES = {'topic': 'موضوع', 'director_response': 'توجيه/رد', 'task': 'متابعة', 'report': 'إفادة', 'obstacle': 'عائق',
              'obstacle_directive': 'تعقيب', 'entity': 'جهة', 'classification': 'تصنيف', 'attachment': 'مرفق', 'topic_action': 'يومية', 'topic_entity': 'جهة الموضوع'}
ACTION_NAMES = {'CALL': 'اتصال', 'MESSAGE': 'رسالة', 'VERBAL': 'إبلاغ شفهي', 'REMINDER': 'تذكير', 'ALERT': 'تنبيه',
                'CLARIFY': 'توضيح', 'ASSIGN': 'توزيع متابعة', 'HANDOVER': 'تسليم ملف', 'RECEIPT': 'استلام ملف', 'OTHER': 'أخرى'}
FIELDS = {'topic_name': 'اسم الموضوع', 'topic_content': 'مضمون الموضوع', 'topic_number': 'رقم الموضوع', 'topic_date': 'تاريخ الموضوع',
          'general_notes': 'ملاحظات عامة', 'topic_status_id': 'حالة الموضوع', 'response_content': 'نص التوجيه',
          'response_date': 'تاريخ التوجيه', 'response_number': 'رقم التوجيه', 'response_type_id': 'نوع التوجيه',
          'task_content': 'نص المتابعة', 'task_status_id': 'حالة المتابعة', 'assigned_user_id': 'المكلف', 'due_date': 'الاستحقاق',
          'report_content': 'نص الإفادة', 'report_date': 'تاريخ الإفادة', 'report_status_id': 'حالة الإفادة',
          'execution_percentage': 'نسبة التنفيذ', 'rejection_reason': 'سبب الإعادة', 'obstacle_content': 'نص العائق',
          'obstacle_date': 'تاريخ العائق', 'obstacle_status_id': 'حالة العائق', 'directive_content': 'نص التعقيب',
          'directive_status_id': 'حالة التعقيب', 'entity_name': 'اسم الجهة', 'classification_name': 'اسم التصنيف',
          'delivery_medium': 'وسيلة الإيصال', 'display_name': 'اسم المرفق', 'description': 'تفاصيل المرفق',
          'content': 'المضمون', 'persons': 'الأشخاص', 'medium': 'الوسيلة', 'action_date': 'تاريخ الإجراء', 'action_time': 'وقت الإجراء',
          'is_urgent': 'عاجل', 'is_visible': 'ظاهر', 'is_active': 'مفعّل', 'cancelled_at': 'وقت الإلغاء', 'cancel_reason': 'سبب الإلغاء'}
YES_NO = {'is_urgent', 'is_visible', 'is_active'}


def _one(con, sql, *args):
    row = con.execute(sql, args).fetchone()
    return row[0] if row else None


def topic_of(con, table, row, depth=0):
    """صف الموضوع الذي ينتمي إليه السجل، صعوداً عبر أصوله."""
    if row is None or depth > 5:
        return None
    if table == 'topics':
        return row
    refs = sp.references(con, table)
    for col in PARENTS:
        if col in row.keys() and row[col] is not None and col in refs:
            target, key, _ = refs[col]
            parent = con.execute(f'SELECT rowid AS _rid, * FROM {target} WHERE {key}=?', (row[col],)).fetchone()
            return topic_of(con, target, parent, depth + 1)
    return None


def token(records):
    """بصمة ما عاينه المستخدم: أي تغيير بعد المعاينة يوجب مراجعة جديدة."""
    lines = sorted(f"{r['table']}:{sp.digest(r['data'])}" for r in records if r['table'] not in ('users', 'audit_logs'))
    return hashlib.sha256('\n'.join(lines).encode()).hexdigest()


def known_to(con, target):
    """ما سبق تبادله مع هذا المستخدم إرسالاً أو استقبالاً."""
    return {r[0] for r in con.execute("""SELECT r.source_record_uuid FROM sync_records r JOIN sync_packages p USING(package_id)
        WHERE p.target_user_id=? OR p.created_by=?""", (target, target))}


def scope(con, records, target_uuid, topics):
    """الجديد يرسل كله دائماً. ما سبق تبادله يرسل فقط إن كان من الموضوعات المختارة،
    أو احتاج إليه سجل مرسل لاستكمال ارتباطه. يعيد (السجلات، عدد المعدل المؤجل)."""
    known = known_to(con, sp.user_id(con, target_uuid))
    wanted, by_uuid = set(topics), {r['data']['record_uuid']: r for r in records}
    chosen = set()
    for item in records:
        table, uid = item['table'], item['data']['record_uuid']
        if table in ('users', 'entities', 'classifications') or uid not in known:
            chosen.add(uid)
            continue
        row = sp.find(con, table, uid)
        topic = topic_of(con, table, row)
        if topic and topic['record_uuid'] in wanted:
            chosen.add(uid)
    pending = list(chosen)
    while pending:
        item = by_uuid[pending.pop()]
        for col in sp.references(con, item['table']):
            ref = item['data'].get(col)
            if ref in by_uuid and ref not in chosen:
                chosen.add(ref)
                pending.append(ref)
    sent = {r[0] for r in con.execute('SELECT record_hash FROM sync_records')}
    delayed = sum(1 for u, r in by_uuid.items() if u not in chosen and not r['stub'] and sp.digest(r['data']) not in sent)
    return [r for r in records if r['data']['record_uuid'] in chosen], delayed


def entity_names(con, records):
    names = set()
    for r in records:
        if r['table'] in ('followup_task_entities', 'topic_entities'):
            row = sp.find(con, 'entities', r['data']['entity_id'])
            if row and row['record_uuid'] != '00000000-0000-4000-8000-000000000001':
                names.add(row['entity_name'])
    return '، '.join(sorted(names))


def _entities(con, task_id):
    return _one(con, """SELECT group_concat(e.entity_name, '، ') FROM followup_task_entities x
        JOIN entities e USING(entity_id) WHERE x.task_id=?""", task_id) or ''


def _line(con, table, data, row):
    """(النوع، النص) لسجل يعرض للمستخدم."""
    join = lambda *parts: ' — '.join(str(p) for p in parts if p)
    if table == 'topics':
        return 'بيانات الموضوع', data.get('topic_content') or data.get('topic_name')
    if table == 'director_responses':
        return 'توجيه/رد', join(data.get('response_date'), data.get('response_content'))
    if table == 'followup_tasks':
        who = _one(con, 'SELECT display_name FROM users WHERE user_id=?', row['assigned_user_id'])
        return 'متابعة جهة', join(_entities(con, row['task_id']), who, data.get('task_content'))
    if table == 'followup_reports' and not _one(con, "SELECT 1 FROM report_statuses WHERE status_id=? AND status_code='DRAFT'", row['report_status_id']):
        return 'إفادة', join(_entities(con, row['task_id']), data.get('report_content'))
    if table == 'obstacles':
        return 'عائق', join(_entities(con, row['task_id']), data.get('obstacle_content'))
    if table == 'obstacle_directives':
        return 'تعقيب المدير', data.get('directive_content')
    if table == 'attachments':
        return 'مرفق', data.get('display_name') or data.get('stored_file_name')
    if table == 'topic_actions':
        cancelled = 'ملغى' if data.get('cancelled_at') else ''
        if data['kind'] == 'REPORT':
            return 'إفادة', join(data['action_date'], _entities(con, row['task_id']), data.get('content'), cancelled)
        if data['kind'] == 'FEEDBACK':
            return 'تغذية راجعة', join(data['action_date'], _entities(con, row['task_id']), data.get('content'))
        return 'يومية', join(data['action_date'], ACTION_NAMES.get(data['kind'], data['kind']), data.get('persons'), data.get('content'), cancelled)
    return None


def _group_title(topic):
    return (f"{topic['topic_number'] or '—'} / {(topic['topic_date'] or '')[:4]} — {topic['topic_name']}"
            if topic else 'غير مرتبط بموضوع')


ORDER = ['بيانات الموضوع', 'توجيه/رد', 'متابعة جهة', 'إفادة', 'عائق', 'تعقيب المدير', 'تغذية راجعة', 'يومية', 'مرفق']


def incoming(con, records):
    """محتوى الحزمة الواردة. يستدعى قبل التطبيق، وتستدعى نتيجته بعده داخل المعاملة نفسها."""
    def current(item):
        row = sp.find(con, item['table'], item['data']['record_uuid'])
        return row, sp.digest(sp.local_portable(con, item['table'], row)) if row else None

    shown_tables = [r for r in records if r['table'] in sp.KINDS and not r['stub']
                    and r['table'] not in ('users', 'entities', 'classifications')]
    before = {r['data']['record_uuid']: current(r)[1] for r in shown_tables}

    def after(package_id, sender):
        clashes = {r[0] for r in con.execute('SELECT local_entity_uuid FROM sync_conflicts WHERE package_id=?', (package_id,))}
        reported = {r['data']['task_id'] for r in shown_tables
                    if r['table'] == 'topic_actions' and r['data']['kind'] == 'REPORT'}
        topics = {}
        for item in shown_tables:
            table, data = item['table'], item['data']
            uid = data['record_uuid']
            if table == 'followup_reports' and data['task_id'] in reported:
                continue
            row, now_ = current(item)
            state = ('conflict' if uid in clashes else 'new' if before[uid] is None and row
                     else 'changed' if row and now_ != before[uid] else None)
            shown = _line(con, table, data, row) if state and row else None
            if not shown:
                continue
            topic = topic_of(con, table, row)
            group = topics.setdefault(topic['record_uuid'] if topic else '', {'title': _group_title(topic), 'items': []})
            group['items'].append({'type': shown[0], 'text': str(shown[1] or ''), 'state': state})
        for group in topics.values():
            group['items'].sort(key=lambda i: ORDER.index(i['type']))
        return {'topics': list(topics.values()), 'sender': sender['display_name']}
    return after


def describe(con, records, target_uuid):
    target = sp.user_id(con, target_uuid)
    reported = set()                        # متابعات يظهر تاريخ إفاداتها، فلا تكرر الإفادة الحالية
    for r in records:
        if r['table'] == 'topic_actions' and r['data']['kind'] == 'REPORT' and not r['stub']:
            reported.add(r['data']['task_id'])
    topics, totals = {}, {'new': 0, 'changed': 0, 'sent': 0, 'masked': 0, 'files': 0, 'size': 0, 'lists': 0}
    for item in records:
        table, data = item['table'], item['data']
        if table in ('entities', 'classifications'):
            totals['lists'] += 1
            continue
        if item['stub']:
            totals['masked'] += table in sp.CONTENT
            continue
        if table == 'followup_reports' and data['task_id'] in reported:
            continue
        row = sp.find(con, table, data['record_uuid']) if table in sp.KINDS and 'record_uuid' in data else None
        shown = _line(con, table, data, row) if row else None
        if not shown:
            continue
        before = _one(con, """SELECT r.record_hash FROM sync_records r JOIN sync_packages p USING(package_id)
            WHERE (p.target_user_id=? OR p.created_by=?) AND r.source_record_uuid=?
            ORDER BY r.sync_record_id DESC LIMIT 1""", target, target, data['record_uuid'])
        state = 'new' if before is None else 'sent' if before == sp.digest(data) else 'changed'
        totals[state] += 1
        if table == 'attachments':
            totals['files'] += 1
            totals['size'] += data.get('file_size') or 0
        topic = topic_of(con, table, row)
        key = topic['record_uuid'] if topic else ''
        group = topics.setdefault(key, {'title': _group_title(topic), 'items': []})
        group['items'].append({'type': shown[0], 'text': str(shown[1] or ''), 'state': state})
    for group in topics.values():
        group['items'].sort(key=lambda i: ORDER.index(i['type']))
    return {'topics': sorted(topics.values(), key=lambda g: (-sum(i['state'] != 'sent' for i in g['items']), g['title'])),
            'totals': totals, 'token': token(records)}


# ------------------------------------------------------------------ التعارضات
def _words(a, b):
    """يقسم النصين إلى أجزاء [نص، مختلف] لتمييز موضع الاختلاف."""
    left, right = re.findall(r'\s+|[^\s]+', a), re.findall(r'\s+|[^\s]+', b)
    out_a, out_b = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if i2 > i1:
            out_a.append([''.join(left[i1:i2]), op != 'equal'])
        if j2 > j1:
            out_b.append([''.join(right[j1:j2]), op != 'equal'])
    return out_a, out_b


def _value(con, refs, key, value):
    if value is None or value == '':
        return '—'
    if key in YES_NO:
        return 'نعم' if value else 'لا'
    if key in refs:
        target, _, natural = refs[key]
        for name in ('status_name', 'type_name', 'display_name', 'entity_name'):
            if name in sp.columns(con, target):
                return str(_one(con, f'SELECT {name} FROM {target} WHERE {natural}=?', value) or value)
    return str(value)


def conflicts(con, actor_uuid):
    actor = sp.user_id(con, actor_uuid)
    out = []
    for c in con.execute("""SELECT c.*, p.file_name, p.imported_at, u.display_name sender FROM sync_conflicts c
            JOIN sync_packages p USING(package_id) LEFT JOIN users u ON u.user_id=p.created_by
            WHERE c.resolution='PENDING' ORDER BY c.conflict_id""").fetchall():
        table = next(t for t, k in sp.KINDS.items() if k == c['entity_type'])
        incoming = json.loads(c['incoming_data_json'])
        record = incoming['record']
        row = sp.find(con, table, c['local_entity_uuid'])
        local = sp.local_portable(con, table, row) if row else json.loads(c['local_data_json'])
        refs = sp.references(con, table)
        diff = []
        for key in FIELDS:
            if (key in record or key in local) and local.get(key) != record.get(key):
                a, b = _value(con, refs, key, local.get(key)), _value(con, refs, key, record.get(key))
                left, right = _words(a, b)
                diff.append({'key': key, 'editable': key in sp.EDITABLE and key not in refs, 'field': FIELDS[key], 'local': a, 'incoming': b, 'local_parts': left, 'incoming_parts': right})
        topic = topic_of(con, table, row) if row else None
        where = []
        if topic:
            where.append(f"الموضوع {topic['topic_number'] or '—'} / {(topic['topic_date'] or '')[:4]} — {topic['topic_name']}")
        if row and 'task_id' in row.keys() and row['task_id']:
            where.append(_entities(con, row['task_id']))
        allowed = sp.allowed_choices(con, c, actor)
        out.append({'id': c['record_uuid'], 'kind': c['entity_type'], 'label': KIND_NAMES.get(c['entity_type'], c['entity_type']),
                    'where': ' · '.join(x for x in where if x), 'sender': c['sender'] or '', 'at': (c['imported_at'] or '')[:10],
                    'file': c['file_name'], 'diff': diff, 'attached': len(incoming['dependents']),
                    'keep': 'KEEP_LOCAL' in allowed, 'take': 'TAKE_INCOMING' in allowed, 'edit': 'MANUAL' in allowed})
    return out
