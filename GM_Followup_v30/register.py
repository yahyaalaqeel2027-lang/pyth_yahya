"""سجل المتابعة: الموضوع ← التوجيه/الرد ← التكليف (الجهة) ← الإفادة ← العائق ← تعقيب المدير العام.

قراءة واحدة تبني صفوف السجل بترتيبها المترابط، مع «المحطة الحالية» المشتقة من حالة السجلات
(لا حقول جديدة ولا مسارات إضافية)، وعمليات الإدخال من مكان العمل.
"""
import base64
import hashlib
import json
from datetime import date
from pathlib import Path

import app_service as app
import sync_prototype as sp

IMAGE_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
               '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}
# أنواع تُفتح ببرنامج الجهاز؛ ما عداها (ومنها الملفات التنفيذية) لا يُفتح من البرنامج
OPENABLE = set(IMAGE_TYPES) | {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.txt', '.csv',
                               '.rtf', '.odt', '.ods', '.tif', '.tiff', '.mp3', '.mp4', '.wav', '.zip'}
PREVIEW_LIMIT = 8 * 1024 * 1024
REF_ROLES = {'SPECIALIST'}
REFS = {'entity': ('entities', 'entity_name', 'الجهة'),
        'classification': ('classifications', 'classification_name', 'التصنيف')}
STAGES = ['الموضوع', 'التوجيه', 'المتابعة', 'الإفادة', 'الإنجاز']


def _rows(con, sql, *args):
    cur = con.execute(sql, args)
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _me(con, actor):
    row = _rows(con, """SELECT u.user_id id, u.display_name name, r.role_code role FROM users u
        JOIN roles r USING(role_id) WHERE u.record_uuid=? AND u.is_active=1""", actor)
    if not row:
        raise app.AppError('انتهت الجلسة')
    me = row[0]
    me['hidden'] = sp.has_permission(con, me['id'], 'HIDDEN_VIEW')
    me['member'] = me['role'] == 'FOLLOWUP_MEMBER'
    return me


def abilities(con, actor):
    me = _me(con, actor)
    can = lambda p: sp.has_permission(con, me['id'], p)
    return {'topic': can('TOPIC_CREATE'), 'topic_edit': can('TOPIC_EDIT'),
            'directive': can('DIRECTOR_RESPONSE_RECORD'), 'task': can('TASK_CREATE'),
            'close': can('TOPIC_EDIT'), 'reopen': can('TOPIC_REOPEN'), 'report': can('REPORT_CREATE'), 'attach': can('ATTACHMENT_ADD'),
            'obstacle_reply': can('DIRECTOR_RESPONSE_RECORD'),
            'refs': me['role'] in REF_ROLES or can('REFERENCE_MANAGE'), 'name': me['name'], 'role': me['role']}


# ------------------------------------------------------------------ القراءة
def _files(con, me, column, key):
    return _rows(con, f"""SELECT record_uuid id, display_name name, file_size size FROM attachments
        WHERE {column}=? AND is_active=1 AND (is_visible OR ?) ORDER BY attachment_id""", key, int(me['hidden']))


def _station(state, at, action):
    return {'state': state, 'at': at, 'next': action}


def task_station(task, today=None):
    """أين توقف التكليف وما الإجراء التالي."""
    today = today or date.today().isoformat()
    report, who = task['report'], task['who']
    if report and report['pct'] >= 100 and report['status'] != 'RETURNED':
        return _station('done', '', 'منجز')
    for o in task['obstacles']:
        if o['open'] and not any(not x.get('cancelled') for x in o['replies']):
            return _station('stuck', 'المدير العام', 'التعقيب على العائق')
    if report and report['status'] == 'RETURNED':
        return _station('stuck', who, 'تصحيح الإفادة المعادة')
    action = 'استكمال التنفيذ' if report else 'تقديم الإفادة'
    if task['due'] and task['due'] < today:
        return _station('stuck', who, action + ' (تجاوز الاستحقاق)')
    return _station('waiting', who, action)


def _stages(topic):
    tasks = [t for d in topic['directives'] for t in d['tasks']]
    return [True,
            any(d['id'] and not d.get('cancelled') for d in topic['directives']),
            bool(tasks),
            bool(tasks) and all(t['report'] for t in tasks),
            topic['status_code'] == 'COMPLETED']


def _grouped(con, sql, *args):
    """استعلام واحد لكل جدول ثم توزيع الصفوف على أصحابها (العمود g) بدل استعلام لكل سجل."""
    out = {}
    for row in _rows(con, sql, *args):
        out.setdefault(row.pop('g'), []).append(row)
    return out


def load(con, actor, only=None):
    """السجل كما يراه المستخدم. only: موضوع واحد (لنافذة المعالجة وتحديثها)."""
    me = _me(con, actor)
    hidden, everyone = int(me['hidden']), int(not me['member'])
    topics = _rows(con, """SELECT t.topic_id key, t.record_uuid id, t.ref_code code, t.topic_number number,
            t.topic_date date, t.topic_name name, t.topic_content content, t.general_notes notes, t.delivery_medium medium,
            t.definition_status definition, s.status_code status_code, s.status_name status
        FROM topics t JOIN topic_statuses s ON s.status_id=t.topic_status_id
        WHERE t.merged_into_topic_id IS NULL AND (? IS NULL OR t.record_uuid=?) AND (? OR EXISTS(SELECT 1 FROM followup_tasks f
              WHERE f.topic_id=t.topic_id AND f.assigned_user_id=? AND (f.is_visible OR ?)))
        ORDER BY t.topic_id DESC LIMIT 5000""", only, only, everyone, me['id'], hidden)
    ids = json.dumps([t['key'] for t in topics])
    inside = 'IN (SELECT value FROM json_each(?))'

    def files(column, scope, keys):
        return _grouped(con, f"""SELECT {column} g, record_uuid id, display_name name, file_size size,
                attachment_number number, description, purpose, uploaded_by={int(me['id'])} own FROM attachments
            WHERE {column} {inside} AND is_active=1 AND (is_visible OR ?) ORDER BY attachment_id""", keys, hidden)

    classes = _grouped(con, f"""SELECT x.topic_id g, c.record_uuid id, c.classification_name name
        FROM topic_classifications x JOIN classifications c USING(classification_id)
        WHERE x.topic_id {inside} ORDER BY c.classification_name""", ids)
    topic_files = files('topic_id', None, ids)
    beneficiaries = _grouped(con, f"""SELECT x.topic_id g, e.record_uuid id, e.entity_name name FROM topic_entities x
        JOIN entities e USING(entity_id) WHERE x.topic_id {inside} AND COALESCE(x.removed,0)%2=0 ORDER BY x.added_at, e.entity_name""", ids)
    all_tasks = _grouped(con, f"""SELECT f.topic_id g, f.task_id key, f.response_id rkey, f.record_uuid id, f.task_content text,
            f.is_urgent urgent, f.due_date due, f.issued_date date, f.is_visible visible, f.ref_code code,
            f.is_placeholder pending, f.assigned_user_id uid, f.task_id "order", u.display_name who, s.status_name status
        FROM followup_tasks f JOIN users u ON u.user_id=f.assigned_user_id
        JOIN task_statuses s ON s.status_id=f.task_status_id
        WHERE f.topic_id {inside} AND s.status_code<>'CANCELLED' AND (f.is_visible OR ?) AND (? OR f.assigned_user_id=?)
        ORDER BY f.task_id""", ids, hidden, everyone, me['id'])
    tids = json.dumps([t['key'] for group in all_tasks.values() for t in group])
    units = _grouped(con, f"""SELECT x.task_id g, e.record_uuid id, e.entity_name name FROM followup_task_entities x
        JOIN entities e USING(entity_id) WHERE x.task_id {inside} ORDER BY e.entity_name""", tids)
    task_files = files('task_id', None, tids)
    reports = _grouped(con, f"""SELECT r.task_id g, r.report_id key, r.record_uuid id, r.report_content text,
            r.report_date date, r.execution_percentage pct, s.status_code status, s.status_name status_name,
            u.display_name by, r.rejection_reason reason, r.is_visible visible
        FROM followup_reports r JOIN report_statuses s ON s.status_id=r.report_status_id
        JOIN users u ON u.user_id=r.submitted_by WHERE r.task_id {inside} AND s.status_code<>'DRAFT'
          AND (r.is_visible OR ? OR r.submitted_by=?)""", tids, hidden, me['id'])
    report_files = files('report_id', None, json.dumps([g[0]['key'] for g in reports.values()]))
    entries = _grouped(con, f"""SELECT task_id g, record_uuid id, content text, action_date date, action_time time, persons, medium
        FROM topic_actions WHERE task_id {inside} AND kind='REPORT' AND cancelled_at IS NULL
        ORDER BY action_date, created_at, action_id""", tids)      # الترتيب نفسه في app.report_entries
    gone = _grouped(con, f"""SELECT task_id g, content text, action_date date, cancel_reason reason
        FROM topic_actions WHERE task_id {inside} AND kind='REPORT' AND cancelled_at IS NOT NULL
          AND (EXISTS(SELECT 1 FROM followup_reports r WHERE r.task_id=topic_actions.task_id AND (r.is_visible OR r.submitted_by=?)) OR ?)
        ORDER BY action_date, action_id""", tids, me['id'], hidden)
    obstacles = _grouped(con, f"""SELECT o.task_id g, o.obstacle_id key, o.record_uuid id, o.obstacle_content text,
            o.obstacle_date date, u.display_name by, s.status_name status, (s.is_terminal=0) open
        FROM obstacles o JOIN obstacle_statuses s ON s.status_id=o.obstacle_status_id
        JOIN users u ON u.user_id=o.reported_by WHERE o.task_id {inside} AND (o.is_visible OR ?)
        ORDER BY o.obstacle_id""", tids, hidden)
    oids = json.dumps([o['key'] for group in obstacles.values() for o in group])
    obstacle_files = files('obstacle_id', None, oids)
    replies = _grouped(con, f"""SELECT d.obstacle_id g, d.obstacle_directive_id key, d.record_uuid id,
            d.directive_content text, substr(d.recorded_at,1,10) date, u.display_name by,
            d.ref_code code, d.is_placeholder placeholder,
            d.cancelled_at IS NOT NULL cancelled, d.cancel_reason reason, c.display_name cancelled_name
        FROM obstacle_directives d JOIN users u ON u.user_id=d.recorded_by
        LEFT JOIN users c ON c.user_id=d.cancelled_by
        WHERE d.obstacle_id {inside} AND (d.is_visible OR ?) ORDER BY d.obstacle_directive_id""", oids, hidden)
    reply_files = files('obstacle_directive_id', None, json.dumps([r['key'] for group in replies.values() for r in group]))
    all_directives = _grouped(con, f"""SELECT d.topic_id g, d.response_id key, d.record_uuid id, d.response_content text,
            d.response_date date, d.response_number number, d.is_urgent urgent, d.is_visible visible,
            y.type_name kind, d.cancelled_at IS NOT NULL cancelled, d.cancel_reason reason,
            (SELECT display_name FROM users WHERE user_id=d.cancelled_by) cancelled_name
        FROM director_responses d JOIN response_types y USING(response_type_id)
        WHERE d.topic_id {inside} AND (d.is_visible OR ?)
        ORDER BY d.response_date, d.response_id""", ids, hidden)
    directive_files = files('response_id', None, json.dumps([d['key'] for group in all_directives.values() for d in group]))
    feedback = {r['ref']: r for r in _rows(con, f"""SELECT a.ref_uuid ref, a.content text, a.action_date date, u.display_name by
        FROM topic_actions a JOIN users u ON u.user_id=a.created_by
        WHERE a.kind='FEEDBACK' AND a.cancelled_at IS NULL AND a.topic_id {inside}""", ids)}
    today = date.today().isoformat()

    for group in replies.values():
        for r in group:
            r['code'] = app.pretty(r['code']) if r['code'] else ''
    title = app.manager_title(con)
    for topic in topics:
        key = topic.pop('key')
        topic['pretty'] = app.pretty(topic['code']) if topic['code'] else ''
        topic['classifications'] = classes.get(key, [])
        own_files = topic_files.get(key, [])
        topic['files'] = [f for f in own_files if f['purpose'] != 'BENEFICIARY']
        topic['beneficiary_files'] = [f for f in own_files if f['purpose'] == 'BENEFICIARY']
        topic['beneficiaries'] = beneficiaries.get(key, [])
        tasks = all_tasks.get(key, [])
        for task in tasks:
            tkey = task.pop('key')
            task['mine'] = task.pop('uid') == me['id']
            task['pretty'] = app.pretty(task['code']) if task['code'] else ''
            task['units'] = units.get(tkey, [])
            task['files'] = task_files.get(tkey, [])
            report = reports.get(tkey)
            task['report'] = None
            if report:
                rkey = report[0].pop('key')
                task['report'] = dict(report[0], files=report_files.get(rkey, []))
            task['reports'] = []
            if task['report']:          # كل الإفادات بتسلسلها؛ الأخيرة هي الحالية
                task['reports'] = entries.get(tkey) or [{'text': task['report']['text'], 'date': task['report']['date']}]
            task['cancelled_reports'] = gone.get(tkey, [])
            task['obstacles'] = obstacles.get(tkey, [])
            for o in task['obstacles']:
                okey = o.pop('key')
                o['open'] = bool(o['open'])
                o['files'] = obstacle_files.get(okey, [])
                o['replies'] = replies.get(okey, [])
                for r in o['replies']:
                    r['files'] = reply_files.get(r.pop('key'), [])
                    r['feedback'] = feedback.get(r['id'])
            task['station'] = task_station(task, today)
            task['message'] = (app.task_message(topic['code'], task['code'], task['text'])
                               if task['code'] and topic['code'] else '')
        directives = all_directives.get(key, [])
        shown = set()
        for d in directives:
            dkey = d.pop('key')
            shown.add(dkey)
            d['files'] = directive_files.get(dkey, [])
            d['tasks'] = [t for t in tasks if t['rkey'] == dkey]
            d['station'] = None if d['tasks'] or d['cancelled'] else _station('waiting', 'الحساب المرجعي', 'تحديد من يتابع')
        loose = [t for t in tasks if t['rkey'] not in shown]
        for t in tasks:
            del t['rkey']
        if loose or all(d['cancelled'] for d in directives):
            station = None
            if not loose:
                station = _station('waiting', 'الحساب المرجعي', 'تسجيل التوجيه أو تحديد المتابعين')
            directives.append({'id': None, 'tasks': loose, 'files': [], 'station': station})
        topic['directives'] = directives
        topic['stages'] = _stages(topic)
        states = [t['station']['state'] for d in directives for t in d['tasks']]
        states += [d['station']['state'] for d in directives if d['station']]
        topic['state'] = ('done' if topic['stages'][-1] else 'stuck' if 'stuck' in states else 'waiting')
        flat = [t for d in directives for t in d['tasks']]
        topic['ready'] = not topic['stages'][-1] and bool(flat) and all(t['station']['state'] == 'done' for t in flat)
    return {'topics': topics, 'stages': STAGES, 'can': abilities(con, actor),
            'staff': _rows(con, """SELECT u.record_uuid id, u.display_name name FROM users u JOIN roles r USING(role_id)
                WHERE u.is_active=1 AND r.role_code IN ('FOLLOWUP_MEMBER','SPECIALIST') ORDER BY u.display_name"""),
            'entities': ref_list(con, 'entity'), 'classifications': ref_list(con, 'classification')}


def history(con, actor, record_uuid):
    """تاريخ السجل: التعديلات، مراجعات الإفادة، وتغيّر حالة التكليف."""
    me = _me(con, actor)
    if not sp.has_permission(con, me['id'], 'AUDIT_VIEW'):
        return []
    out = []
    for r in _rows(con, """SELECT a.occurred_at at, u.display_name by, a.old_data_json old FROM audit_logs a
            LEFT JOIN users u USING(user_id) WHERE a.entity_uuid=?""", record_uuid):
        old = json.loads(r['old'] or '{}')
        text = next((old[k] for k in ('task_content', 'response_content', 'topic_content', 'topic_name',
                                      'entity_name', 'classification_name', 'display_name') if old.get(k)), '')
        out.append({'at': r['at'], 'by': r['by'] or '', 'what': 'تعديل' + (f' — كان: {text}' if text else '')})
    for r in _rows(con, """SELECT h.changed_at at, u.display_name by, s.status_name status, h.new_percentage pct,
            h.change_reason reason, h.old_content old FROM followup_report_history h
            JOIN followup_reports p USING(report_id) JOIN report_statuses s ON s.status_id=h.new_status_id
            LEFT JOIN users u ON u.user_id=h.changed_by WHERE p.record_uuid=?""", record_uuid):
        out.append({'at': r['at'], 'by': r['by'] or '', 'what': f"إفادة · {r['pct']:g}%"
                    + (f" · {r['reason']}" if r['reason'] else '') + (f" — السابق: {r['old']}" if r['old'] else '')})
    for r in _rows(con, """SELECT h.changed_at at, u.display_name by, s.status_name status, h.change_reason reason
            FROM task_status_history h JOIN followup_tasks t USING(task_id)
            JOIN task_statuses s ON s.status_id=h.new_status_id LEFT JOIN users u ON u.user_id=h.changed_by
            WHERE t.record_uuid=?""", record_uuid):
        out.append({'at': r['at'], 'by': r['by'] or '',
                    'what': 'الحالة: ' + r['status'] + (f" · {r['reason']}" if r['reason'] else '')})
    return sorted(out, key=lambda x: x['at'], reverse=True)


# ------------------------------------------------------------------ القوائم المرجعية
def ref_list(con, kind):
    table, column, _ = REFS[kind]
    return _rows(con, f"""SELECT record_uuid id, {column} name FROM {table}
        WHERE is_active=1 AND record_uuid<>? ORDER BY sort_order, {column}""", app.UNSPECIFIED)


def ref_save(con, actor, kind, name, record_uuid=None):
    """إضافة جهة/تصنيف من نافذة العمل، أو تصحيح اسمها. المعرف لا يتغير عند التصحيح."""
    me = _me(con, actor)
    if not (me['role'] in REF_ROLES or sp.has_permission(con, me['id'], 'REFERENCE_MANAGE')):
        raise app.AppError('لا توجد صلاحية لإدارة هذه القائمة')
    if kind not in REFS:
        raise app.AppError('قائمة غير معروفة')
    table, column, title = REFS[kind]
    name = ' '.join(str(name).split())
    if not name:
        raise app.AppError(f'اكتب اسم {title}')
    wanted = app.normalize(name)
    for row in ref_list(con, kind):
        if app.normalize(row['name']) == wanted and row['id'] != record_uuid:
            raise app.AppError(f'{title} موجودة بهذا الاسم: {row["name"]}')
    with app.tx(con):
        if record_uuid:
            old = app.row_of(con, table, record_uuid)
            if old[column] == name:
                return record_uuid
            con.execute(f'UPDATE {table} SET {column}=? WHERE record_uuid=?', (name, record_uuid))
            app.insert(con, 'audit_logs', user_id=me['id'], action_code='EDIT', entity_type=sp.KINDS.get(table, kind),
                       entity_uuid=record_uuid, old_data_json=json.dumps({column: old[column]}, ensure_ascii=False),
                       new_data_json=json.dumps({column: name}, ensure_ascii=False))
            return record_uuid
        # معرف مشتق من الاسم فلا تتكرر الجهة نفسها بين الأجهزة
        record = app.uuid_of(kind, wanted)
        if sp.find(con, table, record):          # الاسم القديم لسجل صُحّح اسمه
            record = sp.new_uuid()
        app.insert(con, table, record_uuid=record, **{column: name}, created_by=me['id'])
    return record


def set_classifications(con, actor, topic_uuid, ids):
    me = _me(con, actor)
    if not (sp.has_permission(con, me['id'], 'TOPIC_EDIT') or sp.has_permission(con, me['id'], 'TOPIC_CREATE')):
        raise app.AppError('لا توجد صلاحية لتصنيف الموضوع')
    with app.tx(con):
        topic = app.row_of(con, 'topics', topic_uuid)
        have = {r['id'] for r in _rows(con, """SELECT c.record_uuid id FROM topic_classifications x
            JOIN classifications c USING(classification_id) WHERE x.topic_id=?""", topic['topic_id'])}
        # إضافة فقط: الحذف لا ينتقل في حزم المزامنة فلا يُعرض حتى لا تختلف الأجهزة
        for cid in set(ids) - have:
            c = app.row_of(con, 'classifications', cid)
            app.insert(con, 'topic_classifications', topic_id=topic['topic_id'],
                       classification_id=c['classification_id'], added_by=me['id'],
                       record_uuid=app.uuid_of('topic_classification', topic_uuid + cid))


def ref_all(con, actor):
    """القوائم المرجعية كاملة (المعطل أيضاً) مع عدد مرات الاستعمال."""
    can = abilities(con, actor)['refs']
    usage = {'entity': ('followup_task_entities', 'topic_entities'), 'classification': ('topic_classifications',)}
    out = {'can': can}
    for kind, (table, column, _) in REFS.items():
        key = kind + '_id'
        used = ' + '.join(f'(SELECT count(*) FROM {t} u WHERE u.{key}=x.{key})' for t in usage[kind])
        out[kind] = _rows(con, f'''SELECT x.record_uuid id, x.{column} name, x.is_active active, {used} used
            FROM {table} x WHERE x.record_uuid<>? ORDER BY x.is_active DESC, x.{column}''', app.UNSPECIFIED) if can else []
    return out


def ref_active(con, actor, kind, record_uuid, active):
    if not abilities(con, actor)['refs'] or kind not in REFS:
        raise app.AppError('لا توجد صلاحية لإدارة هذه القائمة')
    table = REFS[kind][0]
    with app.tx(con):
        app.row_of(con, table, record_uuid)
        con.execute(f'UPDATE {table} SET is_active=? WHERE record_uuid=?', (int(bool(active)), record_uuid))


# ------------------------------------------------------------------ الإدخال والتعديل
def obstacle_reply(con, actor, obstacle_uuid, text, on=None, visible=True):
    """تعقيب ورد المدير العام على العائق."""
    me = _me(con, actor)
    if not sp.has_permission(con, me['id'], 'DIRECTOR_RESPONSE_RECORD'):
        raise app.AppError('توثيق تعقيب المدير العام للحساب المرجعي')
    if not str(text).strip():
        raise app.AppError('اكتب التعقيب')
    when = {'recorded_at': app.valid_date(on) + 'T00:00:00Z'} if on else {}
    with app.tx(con):
        o = app.row_of(con, 'obstacles', obstacle_uuid)
        app.not_before_topic(con, o['topic_id'], app.valid_date(on) if on else date.today().isoformat())
        code = app.new_code(obstacle_uuid)          # رمز قصير يبلغ به المتابع، مربوط بعائقه
        _, record = app.insert(con, 'obstacle_directives', record_uuid=app.uuid_of('reply', obstacle_uuid + code), ref_code=code, obstacle_id=o['obstacle_id'], topic_id=o['topic_id'],
                               directive_content=str(text).strip(), recorded_by=me['id'],
                               directive_status_id=app.status(con, 'directive_statuses', 'RECORDED'),
                               is_visible=int(bool(visible)), **when)
    return record


def edit(con, actor, kind, record_uuid, values):
    """تعديل موضوع أو توجيه أو تكليف، مع حفظ السابق في سجل التدقيق."""
    me = _me(con, actor)
    has = lambda p: sp.has_permission(con, me['id'], p)
    table = {'topic': 'topics', 'directive': 'director_responses', 'task': 'followup_tasks'}.get(kind)
    if not table:
        raise app.AppError('لا يعدل هذا السجل')
    text = str(values.get('text') or '').strip()
    with app.tx(con):
        old = app.row_of(con, table, record_uuid)
        if 'is_placeholder' in old.keys() and old['is_placeholder']:
            raise app.AppError('سجل مؤقت: يعدل بعد وصول أصله')
        if kind == 'directive' and old['cancelled_at']:
            raise app.AppError('السجل ملغى ولا يعدل')
        if kind == 'topic':
            own = old['definition_status'] == 'PROVISIONAL' and old['created_by'] == me['id'] and has('TOPIC_CREATE')
            if not (own or has('TOPIC_EDIT')):
                raise app.AppError('تعديل الموضوع المعتمد للمختص')
            name = str(values.get('name') or '').strip()
            if not name:
                raise app.AppError('اسم الموضوع مطلوب')
            new = {'topic_name': name, 'topic_content': text or None,
                   'general_notes': str(values.get('notes') or '').strip() or None}
            if values.get('date'):                  # تصحيح تاريخ الموضوع: داخل سنته، ولا يتأخر عن أول إجراء عليه
                day = app.valid_date(values['date'])
                if day != old['topic_date'][:10]:
                    if day[:4] != old['topic_date'][:4]:
                        raise app.AppError('يصحح تاريخ الموضوع داخل السنة نفسها لارتباط رقمه بها')
                    first = con.execute('''SELECT min(substr(d,1,10)) FROM (
                        SELECT response_date d FROM director_responses WHERE topic_id=:t AND cancelled_at IS NULL
                        UNION ALL SELECT issued_date FROM followup_tasks WHERE topic_id=:t
                        UNION ALL SELECT r.report_date FROM followup_reports r JOIN followup_tasks f USING(task_id) WHERE f.topic_id=:t
                        UNION ALL SELECT action_date FROM topic_actions WHERE topic_id=:t AND cancelled_at IS NULL
                        UNION ALL SELECT obstacle_date FROM obstacles WHERE topic_id=:t) WHERE d>'1970-01-01' ''', {'t': old['topic_id']}).fetchone()[0]
                    if first and day > first:
                        raise app.AppError(f'على الموضوع إجراء بتاريخ {first} فلا يتأخر تاريخه عنه')
                    new['topic_date'] = day
            if 'medium' in values:
                new['delivery_medium'] = app.clean_medium(values['medium'])
        elif not text:
            raise app.AppError('النص مطلوب')
        elif kind == 'directive':
            if not has('DIRECTOR_RESPONSE_RECORD'):
                raise app.AppError('لا توجد صلاحية لتعديل التوجيه')
            new = {'response_content': text, 'response_number': str(values.get('number') or '').strip() or None,
                   'is_urgent': int(bool(values.get('urgent'))), 'is_visible': int(bool(values.get('visible', True)))}
        else:
            if not has('TASK_CREATE'):
                raise app.AppError('لا توجد صلاحية لتعديل المتابعة')
            due = str(values.get('due') or '').strip() or None
            if due:
                due = app.valid_date(due)
            new = {'task_content': text, 'due_date': due, 'is_urgent': int(bool(values.get('urgent'))),
                   'is_visible': int(bool(values.get('visible', True)))}
        changed = {k: v for k, v in new.items() if old[k] != v}
        if not changed:
            return
        con.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in changed)}, updated_by=?, updated_at=? "
                    'WHERE record_uuid=?', [*changed.values(), me['id'], sp.now(), record_uuid])
        app.insert(con, 'audit_logs', user_id=me['id'], action_code='EDIT', entity_type=sp.KINDS[table],
                   entity_uuid=record_uuid, old_data_json=json.dumps({k: old[k] for k in changed}, ensure_ascii=False),
                   new_data_json=json.dumps(changed, ensure_ascii=False))


# ------------------------------------------------------------------ المرفقات
def attachment_row(con, actor, record_uuid):
    """لا يعمل على مرفق لا يراه المستخدم، ولو كان ملفه غير موجود على الجهاز."""
    visible = {f['id'] for topic in load(con, actor)['topics'] for f in _all_files(topic)}
    if record_uuid not in visible:
        raise app.AppError('لا توجد صلاحية على هذا المرفق')


def attachment(con, actor, record_uuid, files_root):
    """يتحقق من الصلاحية والمسار وسلامة الملف. يعيد (المسار, الاسم)."""
    attachment_row(con, actor, record_uuid)
    return attachment_file(con, record_uuid, files_root)


def attachment_file(con, record_uuid, files_root):
    """مسار المرفق بعد التحقق من سلامته. الصلاحية يتحقق منها المستدعي."""
    row = app.row_of(con, 'attachments', record_uuid)
    root = Path(files_root).resolve()
    path = (root / row['relative_path']).resolve()
    if root not in path.parents or not path.is_file():
        raise app.AppError('ملف المرفق غير موجود على هذا الجهاز')
    if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256_hash']:
        raise app.AppError('ملف المرفق تغيّر أو تلف؛ لن يُفتح')
    return path, row['display_name']


def _all_files(topic):
    yield from topic['files']
    yield from topic.get('beneficiary_files', [])
    for d in topic['directives']:
        yield from d['files']
        for t in d['tasks']:
            yield from t['files']
            if t['report']:
                yield from t['report']['files']
            for o in t['obstacles']:
                yield from o['files']
                for r in o['replies']:
                    yield from r['files']


def preview(con, actor, record_uuid, files_root):
    path, name = attachment(con, actor, record_uuid, files_root)
    kind = IMAGE_TYPES.get(path.suffix.lower())
    if kind and path.stat().st_size <= PREVIEW_LIMIT:
        return {'name': name, 'data': f'data:{kind};base64,' + base64.b64encode(path.read_bytes()).decode()}
    if path.suffix.lower() in ('.txt', '.csv') and path.stat().st_size <= 200_000:
        return {'name': name, 'text': path.read_text(encoding='utf-8', errors='replace')}
    return {'name': name}
