"""نافذة معالجة الموضوع: اليوميات الداخلية، ومتابعة الجهات بإفادات متعددة."""
from datetime import date, datetime

import app_service as app
import register as reg
import sync_prototype as sp

KINDS = {'CALL': 'اتصال', 'MESSAGE': 'رسالة', 'VERBAL': 'إبلاغ شفهي', 'REMINDER': 'تذكير', 'ALERT': 'تنبيه',
         'CLARIFY': 'توضيح', 'ASSIGN': 'توزيع متابعة', 'HANDOVER': 'تسليم ملف', 'RECEIPT': 'استلام ملف', 'OTHER': 'أخرى'}
MEDIA = ['هاتف', 'رسالة', 'شفهي', 'مذكرة', 'بريد', 'ملف مزامنة', 'رمز']
DIRECTIONS = {'OUT': 'صادر', 'IN': 'وارد', 'NONE': ''}


def sees_all(con, uid):
    """الحساب المرجعي يرى يوميات المتابعين الواصلة إليه؛ والمتابع يرى يومياته فقط."""
    return sp.has_permission(con, uid, 'TOPIC_EDIT')


def add(con, actor, values):
    uid = app.require(con, actor, 'REPORT_CREATE')
    kind = values.get('kind')
    if kind not in KINDS:
        raise app.AppError('اختر نوع الإجراء')
    direction = values.get('direction') or 'NONE'
    if direction not in DIRECTIONS:
        raise app.AppError('اتجاه غير معروف')
    on = app.valid_date(values.get('date') or date.today().isoformat())
    # إجراء بتاريخ سابق دون وقت يبقى دون وقت، ولا ينسب إليه وقت الإدخال
    at = app.valid_time(values.get('time')) if values.get('time') or on == date.today().isoformat() else None
    content = str(values.get('content') or '').strip()
    persons = ' '.join(str(values.get('persons') or '').split())
    with app.tx(con):
        topic = app.row_of(con, 'topics', values.get('topic_id'))
        app.not_before_topic(con, topic['topic_id'], on)
        task = entity = None
        if values.get('task_id'):
            task = app.row_of(con, 'followup_tasks', values['task_id'])
            if task['topic_id'] != topic['topic_id']:
                raise app.AppError('المتابعة لا تتبع هذا الموضوع')
        if task and task['assigned_user_id'] != uid and not sees_all(con, uid):
            raise app.AppError('هذه المتابعة ليست مسندة إليك')
        if not sees_all(con, uid) and not app.one(con, 'SELECT 1 FROM followup_tasks WHERE topic_id=? AND assigned_user_id=?',
                                                  topic['topic_id'], uid):
            raise app.AppError('هذا الموضوع ليس ضمن ما تتابعه')
        if values.get('entity_id'):
            entity = app.row_of(con, 'entities', values['entity_id'])
        elif task:
            entity = con.execute('''SELECT e.* FROM followup_task_entities x JOIN entities e USING(entity_id)
                WHERE x.task_id=? LIMIT 1''', (task['task_id'],)).fetchone()
        if not (content or persons or entity):
            raise app.AppError('اكتب المضمون، أو حدد الشخص أو الجهة')
        _, record = app.insert(con, 'topic_actions', topic_id=topic['topic_id'], task_id=task['task_id'] if task else None,
                               entity_id=entity['entity_id'] if entity else None, kind=kind,
                               medium=str(values.get('medium') or '').strip() or None, direction=direction,
                               persons=persons or None, content=content or None, action_date=on, action_time=at, created_by=uid)
    return record


def cancel(con, actor, record_uuid, reason):
    """الإدخال الخاطئ يشطب بسببه ولا يحذف. الإفادة تصحح بالتعديل لا بالإلغاء."""
    uid = app.require(con, actor, 'REPORT_CREATE')
    reason = ' '.join(str(reason or '').split())
    if not reason:
        raise app.AppError('اكتب سبب الإلغاء')
    with app.tx(con):
        row = app.row_of(con, 'topic_actions', record_uuid)
        if row['created_by'] != uid:
            raise app.AppError('يلغي الإجراء من سجله')
        if row['kind'] == 'REPORT':
            raise app.AppError('الإفادة تصحح بالتعديل ولا تلغى')
        if row['kind'] == 'FEEDBACK':
            raise app.AppError('التغذية الراجعة تصحح بالتعديل ولا تلغى')
        if row['cancelled_at']:
            raise app.AppError('الإجراء ملغى')
        con.execute('UPDATE topic_actions SET cancelled_at=?, cancel_reason=?, version_number=version_number+1 WHERE record_uuid=?',
                    (sp.now(), reason, record_uuid))


def auto(con, uid, task, kind, medium, direction, content):
    """قيد تلقائي واحد لكل متابعة (إرسال أو استلام ملف المزامنة)."""
    if app.one(con, 'SELECT 1 FROM topic_actions WHERE task_id=? AND kind=? AND created_by=?', task['task_id'], kind, uid):
        return
    entity = app.one(con, 'SELECT entity_id FROM followup_task_entities WHERE task_id=? LIMIT 1', task['task_id'])
    app.insert(con, 'topic_actions', topic_id=task['topic_id'], task_id=task['task_id'], entity_id=entity, kind=kind,
               medium=medium, direction=direction, content=content, action_date=date.today().isoformat(),
               action_time=datetime.now().strftime('%H:%M'), created_by=uid)


def diary(con, actor, topic_uuid):
    uid = app.one(con, 'SELECT user_id FROM users WHERE record_uuid=? AND is_active=1', actor)
    topic = app.row_of(con, 'topics', topic_uuid)
    rows = con.execute('''SELECT a.record_uuid id, a.kind, a.medium, a.direction, a.persons, a.content, a.action_date date,
            a.action_time time, a.cancelled_at IS NOT NULL cancelled, a.cancel_reason reason, a.created_by=? mine,
            u.display_name by, e.entity_name entity
        FROM topic_actions a JOIN users u ON u.user_id=a.created_by LEFT JOIN entities e ON e.entity_id=a.entity_id
        WHERE a.topic_id=? AND a.kind NOT IN ('REPORT','FEEDBACK') AND (a.created_by=? OR ?)
        ORDER BY a.action_date DESC, a.action_time DESC, a.action_id DESC''',
                       (uid, topic['topic_id'], uid, int(sees_all(con, uid)))).fetchall()
    return [dict(r, label=KINDS.get(r['kind'], r['kind']), cancelled=bool(r['cancelled']), mine=bool(r['mine'])) for r in rows]


def suggestions(con, actor, topic):
    """ما كرر المستخدم إدخاله، الأكثر ثم الأحدث. من سجلاته وحدها فلا يكشف ما لا يحق له."""
    uid = app.require(con, actor)

    def top(sql, *args, limit=6):
        return [r[0] for r in con.execute(sql + f' GROUP BY 1 ORDER BY count(*) DESC, max(rowid) DESC LIMIT {limit}', args)]
    persons = "SELECT persons FROM topic_actions WHERE created_by=? AND cancelled_at IS NULL AND trim(coalesce(persons,''))<>''"
    by_task = {}
    for d in topic['directives']:
        for k in d['tasks']:
            units = [u['id'] for u in k['units']]
            mine = top(persons + f""" AND entity_id IN (SELECT entity_id FROM entities
                WHERE record_uuid IN ({','.join('?' * len(units))}))""", uid, *units) if units else []
            by_task[k['id']] = (mine + [p for p in top(persons, uid) if p not in mine])[:6]
    content = "SELECT content FROM topic_actions WHERE created_by=? AND cancelled_at IS NULL AND trim(coalesce(content,''))<>''"
    return {'persons': by_task, 'diary_persons': top(persons, uid),
            'reports': top(content + " AND kind='REPORT'", uid),
            'notes': top(content + " AND kind NOT IN ('REPORT','RECEIPT','FEEDBACK')", uid),
            'obstacles': top('SELECT obstacle_content FROM obstacles WHERE reported_by=?', uid),
            'reasons': top("SELECT cancel_reason FROM topic_actions WHERE created_by=? AND trim(coalesce(cancel_reason,''))<>''", uid, limit=4)}


def work(con, actor, topic_uuid):
    data = reg.load(con, actor, only=str(topic_uuid))
    topic = next(iter(data['topics']), None)
    if not topic:
        raise app.AppError('الموضوع غير متاح')
    return {'topic': topic, 'diary': diary(con, actor, topic_uuid), 'kinds': KINDS, 'media': MEDIA,
            'entities': data['entities'], 'people': [s['name'] for s in data['staff']], 'can': data['can'],
            'suggest': suggestions(con, actor, topic)}
