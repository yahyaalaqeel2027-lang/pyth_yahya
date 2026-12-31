"""طبقة الإدخال: كل عملية معاملة واحدة مع فحص الصلاحية وكتابة السجل التاريخي."""
import hashlib, hmac, json, os, re, secrets, shutil, sqlite3, time, zipfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
import sync_prototype as sp

ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
UNSPECIFIED = '00000000-0000-4000-8000-000000000001'
PLACEHOLDER_TEXT = 'بانتظار وصول الأصل'
MAX_ATTACHMENT = 100 * 1024 * 1024
LOCK_AFTER, LOCK_SECONDS = 5, 300
MAX_BACKUP_FILES, MAX_BACKUP_TOTAL = 100_000, 10 * 1024 ** 3


class AppError(Exception):
    pass


# ---------------------------------------------------------------- الرمز المختصر
def _check(payload):
    """خانة تكتشف أي خطأ في خانة واحدة."""
    return ALPHABET[sum((2 * i + 1) * ALPHABET.index(c) for i, c in enumerate(payload)) % 32]


def _seal(context, body):
    """9 خانات عشوائية، ثم خانتان تربطان الرمز بسياقه، ثم خانة التحقق."""
    h = hashlib.sha256(f'{context}|{body}'.encode()).digest()
    payload = body + ALPHABET[h[0] % 32] + ALPHABET[h[1] % 32]
    return payload + _check(payload)


def new_code(context=''):
    """context يربط رمز التكليف برمز موضوعه."""
    return _seal(context, ''.join(secrets.choice(ALPHABET) for _ in range(5)))


def read_code(text, context=''):
    """يقبل الشرطات والمسافات والأحرف الصغيرة والأرقام العربية، ويرفض الخطأ."""
    value = str(text).translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')).upper()
    value = re.sub(r'[\s\-_/]', '', value).replace('O', '0').replace('I', '1').replace('L', '1')
    if len(value) not in (8, 12) or any(c not in ALPHABET for c in value) or value != _seal(context, value[:5] if len(value)==8 else value[:9]):
        raise AppError('الرمز غير صحيح، تأكد من الخانات')
    return value


def uuid_of(kind, code):
    """المعرف الكامل مشتق من الرمز، فيتطابق على كل جهاز."""
    h = hashlib.sha256(f'gmf:{kind}:{code}'.encode()).hexdigest()
    return f'{h[:8]}-{h[8:12]}-4{h[13:16]}-{"89ab"[int(h[16], 16) % 4]}{h[17:20]}-{h[20:32]}'


def pretty(code):
    size = 4 if len(code) == 12 else 4
    return '-'.join(code[i:i + size] for i in range(0, len(code), size))


# ---------------------------------------------------------------- أدوات
MANAGER = 'المدير العام'


def manager_title(con):
    row = con.execute("SELECT setting_value FROM settings WHERE setting_key='app_pref:manager_title'").fetchone()
    return (row[0] if row else '') or MANAGER


def relabel(text, title):
    """يبدل المسمى في نصوص البرنامج الثابتة فقط، لا في ما أدخله المستخدم."""
    if not text or title == MANAGER:
        return text
    lam = 'لل' + title[2:] if title.startswith('ال') else 'ل' + title
    return (text.replace('للمدير العام', lam).replace('المدير العام', title)
            .replace('تعقيب المدير', 'تعقيب ' + title))


def not_before_topic(con, topic_id, *dates):
    """لا يقبل تاريخ متابعة أو معالجة يسبق تاريخ موضوعه. الموضوع المؤقت تاريخه غير معتمد فلا يقاس عليه."""
    row = con.execute('SELECT substr(topic_date,1,10), is_placeholder FROM topics WHERE topic_id=?', (topic_id,)).fetchone()
    if row and not row[1]:
        for value in dates:
            if value and str(value)[:10] < row[0]:
                y, m, d = row[0].split('-')
                raise AppError(f'التاريخ يسبق تاريخ الموضوع ({int(d)}/{int(m)}/{y})')
@contextmanager
def tx(con):
    if con.in_transaction:  # عملية ضمن معاملة أوسع: الحفظ أو التراجع للمعاملة الخارجية
        yield
        return
    con.execute('BEGIN IMMEDIATE')
    try:
        yield
        con.execute('COMMIT')
    except BaseException:
        con.execute('ROLLBACK')
        raise


def one(con, sql, *args):
    row = con.execute(sql, args).fetchone()
    return row[0] if row else None


def insert(con, table, **values):
    cols = sp.columns(con, table)
    if 'record_uuid' in cols:
        values.setdefault('record_uuid', sp.new_uuid())
    if 'origin_device_uuid' in cols:
        values.setdefault('origin_device_uuid', sp.device_uuid(con))
    rowid = con.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' * len(values))})",
                        list(values.values())).lastrowid
    return rowid, values.get('record_uuid')


def status(con, table, code):
    return one(con, f'SELECT status_id FROM {table} WHERE status_code=?', code)


def row_of(con, table, record_uuid):
    row = sp.find(con, table, record_uuid)
    if not row:
        raise AppError('السجل غير موجود على هذا الجهاز')
    return row


def require(con, actor, *permissions):
    uid = one(con, 'SELECT user_id FROM users WHERE record_uuid=? AND is_active=1', actor)
    if uid is None or not all(sp.has_permission(con, uid, p) for p in permissions):
        raise AppError('لا توجد صلاحية')
    return uid


# ---------------------------------------------------------------- الحسابات
def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()


# تبقى صفوفها في القاعدة حتى لا تنكسر السجلات القديمة، ولا تنشأ بها حسابات
RETIRED_ROLES = {'FOLLOWUP_LEAD', 'GENERAL_MANAGER'}


def add_user(con, actor, username, display_name, role_code):
    """المعرف مشتق من اسم المستخدم، فيتطابق الحساب نفسه على كل الأجهزة.
    أول حساب على الجهاز يضاف دون فاعل (التهيئة)، وبعده يلزم USER_MANAGE."""
    if one(con, 'SELECT count(*) FROM users WHERE password_hash IS NOT NULL'):
        require(con, actor, 'USER_MANAGE')
    username = username.strip().lower()
    if role_code in RETIRED_ROLES:
        raise AppError('هذا الدور لم يعد مستخدماً')
    role = one(con, 'SELECT role_id FROM roles WHERE role_code=?', role_code)
    if not username or not display_name.strip() or role is None:
        raise AppError('أكمل اسم المستخدم والاسم والدور')
    if one(con, 'SELECT 1 FROM users WHERE username=?', username):
        raise AppError('اسم المستخدم موجود')
    with tx(con):
        _, record = insert(con, 'users', record_uuid=uuid_of('user', username), username=username,
                           display_name=display_name.strip(), role_id=role)
    return record


def set_password(con, actor, username, password):
    """صاحب الحساب أو مدير النظام فقط؛ ودون فاعل أثناء التهيئة."""
    if one(con, 'SELECT count(*) FROM users WHERE password_hash IS NOT NULL'):
        if actor is None or actor != one(con, 'SELECT record_uuid FROM users WHERE username=?', username):
            require(con, actor, 'USER_MANAGE')
    if len(password) < 8:
        raise AppError('كلمة المرور 8 أحرف على الأقل')
    salt = os.urandom(16)
    if not con.execute('UPDATE users SET password_hash=? WHERE username=?',
                       (f'scrypt${salt.hex()}${_hash(password, salt)}', username)).rowcount:
        raise AppError('المستخدم غير موجود')


def login(con, username, password):
    """عداد المحاولات الفاشلة محفوظ في القاعدة، فلا يصفره إغلاق البرنامج."""
    row = con.execute('SELECT record_uuid, password_hash FROM users WHERE username=? AND is_active=1',
                      (username,)).fetchone()
    name = f'login_failures:{username}'
    state = json.loads(one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', name) or '[0, 0]')
    count, last = state
    if time.time() - last >= LOCK_SECONDS:
        count = 0
    if count >= LOCK_AFTER:
        raise AppError('محاولات كثيرة؛ انتظر خمس دقائق')
    try:
        _, salt, digest = row['password_hash'].split('$')
        if hmac.compare_digest(digest, _hash(password, bytes.fromhex(salt))):
            con.execute('DELETE FROM settings WHERE setting_key=?', (name,))
            return row['record_uuid']
    except (TypeError, AttributeError, ValueError):
        pass
    if row:     # لا نسجل أسماء غير موجودة
        con.execute("""INSERT INTO settings(setting_key, setting_value, value_type, is_editable)
            VALUES(?,?,'json',0) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""",
                    (name, json.dumps([count + 1, time.time()])))
    raise AppError('اسم المستخدم أو كلمة المرور غير صحيحة')


# ---------------------------------------------------------------- الإدخال

def valid_date(value):
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except (ValueError, TypeError):
        raise AppError('التاريخ غير صحيح؛ استخدم YYYY-MM-DD بعد تحويل التقويم') from None

def next_topic_number(con, on_date=None):
    year = (on_date or date.today().isoformat())[:4]
    vals = [int(r[0]) for r in con.execute('SELECT topic_number FROM topics WHERE substr(topic_date,1,4)=? AND topic_number GLOB \'[0-9]*\' ', (year,)) if str(r[0]).isdigit()]
    start = one(con, "SELECT setting_value FROM settings WHERE setting_key='app_pref:topic_number_start'")
    return str(max(max(vals, default=0) + 1, int(start or 1)))

def clean_medium(value):
    value = ' '.join(str(value or '').split())
    if len(value) > 100:
        raise AppError('وسيلة الإيصال أطول من المسموح')
    return value or None


def create_topic(con, actor, name, content=None, on_date=None, medium=None):
    """موضوع جديد برمز. يكون أولياً إذا أنشأه غير المختص."""
    uid = require(con, actor, 'TOPIC_CREATE')
    if not name.strip():
        raise AppError('اسم الموضوع مطلوب')
    wanted = normalize(name).strip()
    if any(normalize(r[0]).strip() == wanted for r in con.execute('SELECT topic_name FROM topics WHERE merged_into_topic_id IS NULL')):
        raise AppError('يوجد موضوع بهذا الاسم؛ اختره من القائمة')
    code = new_code()
    with tx(con):
        approved = sp.has_permission(con, uid, 'TOPIC_EDIT')
        _, record = insert(con, 'topics', record_uuid=uuid_of('topic', code), ref_code=code,
                           definition_status='APPROVED' if approved else 'PROVISIONAL',
                           topic_date=valid_date(on_date) if on_date else date.today().isoformat(), topic_number=next_topic_number(con, valid_date(on_date) if on_date else None), topic_name=name.strip(),
                           topic_content=(content or name).strip(), delivery_medium=clean_medium(medium),
                           topic_status_id=status(con, 'topic_statuses', 'IN_FOLLOWUP'), created_by=uid)
    return record, code


def enter_topic_code(con, actor, code, name=''):
    """إدخال رمز موضوع أبلغ به المستخدم قبل وصول الحزمة."""
    uid = require(con, actor, 'TOPIC_CREATE')
    code = read_code(code)
    record = uuid_of('topic', code)
    if not sp.find(con, 'topics', record):
        with tx(con):
            insert(con, 'topics', record_uuid=record, ref_code=code, is_placeholder=1,
                   definition_status='PROVISIONAL', topic_date=date.today().isoformat(),
                   topic_name=name.strip() or f'موضوع {pretty(code)}', topic_content=PLACEHOLDER_TEXT,
                   topic_status_id=status(con, 'topic_statuses', 'IN_FOLLOWUP'), created_by=uid)
    return record


def create_tasks(con, actor, topic_uuid, assignees, text, entities=(), urgent=False, due=None,
                 visible=True, response_uuid=None, issued_date=None):
    """تكليف مستقل لكل مكلف. يعيد قائمة (المعرف, رمز الموضوع, رمز التكليف)."""
    uid = require(con, actor, 'TASK_CREATE', 'TASK_ASSIGN')
    if not text.strip() or not assignees:
        raise AppError('اختر من يتابع')
    due = str(due).strip() if due else None
    if due:
        try:
            due = date.fromisoformat(due).isoformat()
        except ValueError:
            raise AppError('تاريخ الاستحقاق غير صحيح') from None
    out = []
    with tx(con):
        topic = row_of(con, 'topics', topic_uuid)
        not_before_topic(con, topic['topic_id'], valid_date(issued_date) if issued_date else date.today().isoformat(), due)
        entity_ids = [row_of(con, 'entities', e)['entity_id'] for e in (entities or [UNSPECIFIED])]
        response = None
        if response_uuid:
            source = row_of(con, 'director_responses', response_uuid)
            if source['cancelled_at']:
                raise AppError('التوجيه ملغى؛ اختر غيره')
            response = source['response_id']
        for assignee in dict.fromkeys(assignees):
            person = row_of(con, 'users', assignee)['user_id']
            if not sp.has_permission(con, person, 'REPORT_CREATE'):
                raise AppError('المتابع لا يملك صلاحية تقديم الإفادة')
            if person == uid and not sp.has_permission(con, uid, 'TASK_SELF_ASSIGN'):
                raise AppError('لا توجد صلاحية لمتابعة الجهة بنفسك')
            code = new_code(topic['ref_code'] or '')
            task_id, record = insert(con, 'followup_tasks', record_uuid=uuid_of('task', (topic['ref_code'] or '') + code), ref_code=code,
                                     topic_id=topic['topic_id'], response_id=response,
                                     issued_on_provisional=0 if response else 1, assigned_user_id=person,
                                     assigned_entity_id=entity_ids[0], task_content=text.strip(), issued_date=valid_date(issued_date) if issued_date else date.today().isoformat(),
                                     task_status_id=status(con, 'task_statuses', 'NEW'), is_urgent=int(urgent),
                                     due_date=due, is_visible=int(visible), created_by=uid)
            for entity_id in dict.fromkeys(entity_ids):
                insert(con, 'followup_task_entities', task_id=task_id, entity_id=entity_id)
            insert(con, 'task_status_history', task_id=task_id,
                   new_status_id=status(con, 'task_statuses', 'NEW'), changed_by=uid)
            out.append((record, topic['ref_code'], code))
    return out


def task_message(topic_code, task_code, text=''):
    """نص جاهز للنسخ أو الإملاء."""
    return f'متابعة\nرمز الموضوع: {pretty(topic_code)}\nرمز المتابعة: {pretty(task_code)}\n{text}'.strip()


def enter_task_code(con, actor, topic_code, task_code, text='', topic_name='', content='', beneficiary=None, medium=''):
    """المكلف البعيد يدخل الرمزين ويبدأ إفادته فوراً."""
    uid = require(con, actor, 'REPORT_CREATE')
    topic_code = read_code(topic_code)
    task_code = read_code(task_code, topic_code)     # يرفض رمز تكليف لموضوع آخر
    topic_uuid, task_uuid = uuid_of('topic', topic_code), uuid_of('task', topic_code + task_code)
    if sp.find(con, 'followup_tasks', task_uuid):
        existing = sp.find(con, 'followup_tasks', task_uuid)
        if existing['assigned_user_id'] != one(con, 'SELECT user_id FROM users WHERE record_uuid=?', actor):
            raise AppError('هذه المتابعة مسندة إلى متابع آخر؛ لا يمكنك استلامه أو الإفادة عليه')
        return task_uuid
    with tx(con):
        topic = sp.find(con, 'topics', topic_uuid)
        if not topic:
            insert(con, 'topics', record_uuid=topic_uuid, ref_code=topic_code, is_placeholder=1,
                   definition_status='PROVISIONAL', topic_date=date.today().isoformat(),
                   topic_name=topic_name.strip() or f'موضوع {pretty(topic_code)}',
                   topic_content=str(content or '').strip() or PLACEHOLDER_TEXT,
                   delivery_medium=' '.join(str(medium or '').split()) or None,
                   topic_status_id=status(con, 'topic_statuses', 'IN_FOLLOWUP'), created_by=uid)
            topic = sp.find(con, 'topics', topic_uuid)
            if beneficiary:
                insert(con, 'topic_entities', topic_id=topic['topic_id'], added_by=uid,
                       entity_id=row_of(con, 'entities', beneficiary)['entity_id'],
                       record_uuid=uuid_of('topic_entity', topic_uuid + beneficiary))
        insert(con, 'followup_tasks', record_uuid=task_uuid, ref_code=task_code, is_placeholder=1,
               topic_id=topic['topic_id'], issued_on_provisional=1, assigned_user_id=uid,
               assigned_entity_id=row_of(con, 'entities', UNSPECIFIED)['entity_id'],
               task_content=text.strip() or PLACEHOLDER_TEXT,
               task_status_id=status(con, 'task_statuses', 'NEW'), created_by=uid)
    return task_uuid


def _set_task_status(con, task, code, uid, percentage=None):
    new = status(con, 'task_statuses', code)
    if new != task['task_status_id']:
        con.execute('UPDATE followup_tasks SET task_status_id=?, updated_by=?, updated_at=? WHERE task_id=?',
                    (new, uid, sp.now(), task['task_id']))
        insert(con, 'task_status_history', task_id=task['task_id'], old_status_id=task['task_status_id'],
               new_status_id=new, changed_by=uid)
    if percentage is not None:
        con.execute('UPDATE followup_tasks SET execution_percentage=? WHERE task_id=?',
                    (percentage, task['task_id']))


def _revision(con, report, content, percentage, new_status, uid, reason=None):
    number = one(con, """SELECT coalesce(max(revision_number),0)+1 FROM followup_report_history
        WHERE report_id=? AND origin_device_uuid=?""", report['report_id'], sp.device_uuid(con))
    insert(con, 'followup_report_history', report_id=report['report_id'], revision_number=number,
           old_content=report['report_content'], new_content=content,
           old_percentage=report['execution_percentage'], new_percentage=percentage,
           old_status_id=report['report_status_id'], new_status_id=new_status, change_reason=reason, changed_by=uid)


def save_report(con, actor, task_uuid, content, percentage, obstacle='', visible=True, report_date=None, obstacle_date=None, new_entry=False, at=None, persons=None, medium=None):
    """إضافة أو تعديل الإفادة، مع عائق اختياري."""
    uid = require(con, actor, 'REPORT_CREATE')
    if not content.strip() or not 0 <= percentage <= 100:
        raise AppError('اكتب الإفادة وحدد حالة التنفيذ')
    with tx(con):
        task = row_of(con, 'followup_tasks', task_uuid)
        if task['assigned_user_id'] != uid:
            raise AppError('هذه المتابعة ليست مسندة إليك')
        if task['task_status_id'] == status(con, 'task_statuses', 'CANCELLED'):
            raise AppError('المتابعة ملغاة')
        approved = status(con, 'report_statuses', 'ACCEPTED')      # تعتمد الإفادة بحفظها دون مراجعة
        report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
        on = valid_date(report_date) if report_date else None
        not_before_topic(con, task['topic_id'], on or (date.today().isoformat() if new_entry or not report else None),
                         valid_date(obstacle_date) if obstacle_date and obstacle.strip() else None)
        older = False                       # إفادة أقدم من الحالية: تحفظ في التاريخ ولا تحل محلها
        if report:
            keep_first_report(con, task, report)
            record = report['record_uuid']
            older = bool(new_entry and on and on < report['report_date'] and not cancelled_report(con, report))
            if not older:
                _revision(con, report, content.strip(), percentage, approved, uid)
                con.execute("""UPDATE followup_reports SET report_content=?, execution_percentage=?, report_status_id=?,
                    report_date=?, is_visible=?, updated_by=?, updated_at=? WHERE report_id=?""",
                            (content.strip(), percentage, approved, on or (date.today().isoformat() if new_entry else report['report_date']),
                             int(visible), uid, sp.now(), report['report_id']))
        else:
            _, record = insert(con, 'followup_reports', task_id=task['task_id'], report_content=content.strip(),
                               execution_percentage=percentage, report_status_id=approved, submitted_by=uid,
                               report_date=on or date.today().isoformat(), is_visible=int(visible))
        entries = report_entries(con, task['task_id'])
        if new_entry or not entries:
            add_report_entry(con, task, content.strip(), on or date.today().isoformat(),
                             valid_time(at) if at or not on or on == date.today().isoformat() else None, uid, persons, medium)
        else:                               # تصحيح آخر إفادة
            last = entries[-1]
            con.execute("""UPDATE topic_actions SET content=?, action_date=?, version_number=version_number+1
                WHERE action_id=?""", (content.strip(), on or last['action_date'], last['action_id']))
        if not older:
            _set_task_status(con, task, 'COMPLETED' if percentage >= 100 else 'IN_PROGRESS', uid, percentage)
        if obstacle.strip() and not one(con, 'SELECT 1 FROM obstacles WHERE task_id=? AND obstacle_content=?',
                                        task['task_id'], obstacle.strip()):
            insert(con, 'obstacles', topic_id=task['topic_id'], task_id=task['task_id'],
                   obstacle_content=obstacle.strip(), reported_by=uid, obstacle_date=valid_date(obstacle_date) if obstacle_date else date.today().isoformat(),
                   obstacle_status_id=status(con, 'obstacle_statuses', 'NEW'))
    return record


def cancelled_report(con, report):
    """كل قيود الإفادة ألغيت: يبقى صفها بحالة «مسودة» ولا يحسب إفادة."""
    return report['report_status_id'] == status(con, 'report_statuses', 'DRAFT')


def _own_report_entry(con, actor, record_uuid):
    uid = require(con, actor, 'REPORT_CREATE')
    entry = row_of(con, 'topic_actions', record_uuid)
    if entry['kind'] != 'REPORT':
        raise AppError('ليس إفادة')
    task = con.execute('SELECT * FROM followup_tasks WHERE task_id=?', (entry['task_id'],)).fetchone()
    if task['assigned_user_id'] != uid:
        raise AppError('يعدل الإفادة أو يلغيها متابع الجهة')
    if task['task_status_id'] == status(con, 'task_statuses', 'CANCELLED'):
        raise AppError('المتابعة ملغاة')
    if entry['cancelled_at']:
        raise AppError('الإفادة ملغاة')
    topic = con.execute('SELECT topic_status_id FROM topics WHERE topic_id=?', (task['topic_id'],)).fetchone()
    if topic[0] == status(con, 'topic_statuses', 'COMPLETED'):
        raise AppError('الموضوع مغلق؛ يعاد فتحه قبل تعديل إفاداته')
    return uid, entry, task


def _set_current(con, task, content, percentage, on, uid, code, reason):
    report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
    new = status(con, 'report_statuses', code)
    _revision(con, report, content, percentage, new, uid, reason)
    con.execute("""UPDATE followup_reports SET report_content=?, execution_percentage=?, report_status_id=?,
        report_date=?, updated_by=?, updated_at=? WHERE report_id=?""",
                (content, percentage, new, on, uid, sp.now(), report['report_id']))


def edit_report(con, actor, record_uuid, content, percentage=None, visible=None):
    """تعديل إفادة من التسلسل. حالة التنفيذ للإفادة الحالية وحدها."""
    content = str(content or '').strip()
    if not content:
        raise AppError('اكتب الإفادة')
    with tx(con):
        uid, entry, task = _own_report_entry(con, actor, record_uuid)
        current = report_entries(con, task['task_id'])[-1]['record_uuid'] == record_uuid
        report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
        con.execute('UPDATE topic_actions SET content=?, version_number=version_number+1 WHERE record_uuid=?',
                    (content, record_uuid))
        if current:
            pct = report['execution_percentage'] if percentage is None else percentage
            if not 0 <= pct <= 100:
                raise AppError('حدد حالة التنفيذ')
            _set_current(con, task, content, pct, entry['action_date'], uid, 'ACCEPTED', 'تعديل')
            if visible is not None:
                con.execute('UPDATE followup_reports SET is_visible=? WHERE report_id=?', (int(visible), report['report_id']))
            _set_task_status(con, task, 'COMPLETED' if pct >= 100 else 'IN_PROGRESS', uid, pct)
        else:
            _revision(con, report, report['report_content'], report['execution_percentage'], report['report_status_id'],
                      uid, 'تعديل إفادة سابقة: ' + entry['content'])


def cancel_report(con, actor, record_uuid, reason):
    """تلغى الإفادة بسببها وتبقى مشطوبة، وتعود الإفادة السابقة هي الحالية."""
    reason = ' '.join(str(reason or '').split())
    if not reason:
        raise AppError('اكتب سبب الإلغاء')
    with tx(con):
        uid, entry, task = _own_report_entry(con, actor, record_uuid)
        keep_first_report(con, task, con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone())
        was_current = report_entries(con, task['task_id'])[-1]['record_uuid'] == record_uuid
        con.execute('UPDATE topic_actions SET cancelled_at=?, cancel_reason=?, version_number=version_number+1 WHERE record_uuid=?',
                    (sp.now(), reason, record_uuid))
        report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
        left = report_entries(con, task['task_id'])
        if not left:
            _set_current(con, task, report['report_content'], 0, report['report_date'], uid, 'DRAFT', 'إلغاء: ' + reason)
            _set_task_status(con, task, 'NEW', uid, 0)
        elif was_current:
            # النسبة التي سجلت مع الإفادة السابقة؛ وإن لم تعرف فلا تعد الجهة منجزة
            found = con.execute("""SELECT new_percentage FROM followup_report_history WHERE report_id=? AND new_content=?
                ORDER BY report_history_id DESC LIMIT 1""", (report['report_id'], left[-1]['content'])).fetchone() \
                or con.execute("""SELECT old_percentage FROM followup_report_history WHERE report_id=? AND old_content=?
                ORDER BY report_history_id LIMIT 1""", (report['report_id'], left[-1]['content'])).fetchone()
            pct = found[0] if found and found[0] is not None else min(report['execution_percentage'], 50)
            _set_current(con, task, left[-1]['content'], pct, left[-1]['action_date'], uid, 'ACCEPTED', 'إلغاء: ' + reason)
            _set_task_status(con, task, 'COMPLETED' if pct >= 100 else 'IN_PROGRESS', uid, pct)
        else:
            _revision(con, report, report['report_content'], report['execution_percentage'], report['report_status_id'],
                      uid, f'إلغاء إفادة سابقة ({entry["content"]}): {reason}')


def cancel_task(con, actor, task_uuid):
    """«تراجع»: يلغى التكليف ولا يحذف، ما لم توجد عليه إفادة."""
    uid = require(con, actor, 'TASK_CREATE')
    with tx(con):
        task = row_of(con, 'followup_tasks', task_uuid)
        report = con.execute('SELECT * FROM followup_reports WHERE task_id=?', (task['task_id'],)).fetchone()
        if report and not cancelled_report(con, report):
            raise AppError('على المتابعة إفادة ولا تلغى بالتراجع')
        _set_task_status(con, task, 'CANCELLED', uid)


def ensure_attachment_details(con):
    """قاعدة من إصدار سابق: يضاف حقل تفاصيل المرفق دون مساس بالسجلات."""
    if 'description' not in {r[1] for r in con.execute('PRAGMA table_info(attachments)')}:
        con.execute('ALTER TABLE attachments ADD COLUMN description TEXT')


def ensure_extras(con):
    """قاعدة من إصدار سابق: أعمدة الجهة المستفيدة ومرفقاتها والتغذية الراجعة، دون مساس بالسجلات."""
    for table, column, kind in (('topic_entities', 'removed', 'INTEGER'), ('attachments', 'purpose', 'TEXT'),
                                ('topic_actions', 'ref_uuid', 'TEXT')):
        if column not in {r[1] for r in con.execute(f'PRAGMA table_info({table})')}:
            con.execute(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')


def set_beneficiaries(con, actor, topic_uuid, ids):
    """الجهة المستفيدة من التوجيه، وهي غير الجهات المعنية بالتنفيذ.
    الإزالة لا تحذف الصف: removed عداد، فرديّه مزال وزوجيّه قائم، فتنتقل كل حالة بالمزامنة."""
    uid = require(con, actor, 'TOPIC_CREATE', 'TOPIC_EDIT')
    wanted = set(ids or ())
    with tx(con):
        topic = row_of(con, 'topics', topic_uuid)
        have = {r[0]: (r[1], r[2] or 0) for r in con.execute("""SELECT e.record_uuid, x.record_uuid, x.removed
            FROM topic_entities x JOIN entities e USING(entity_id) WHERE x.topic_id=?""", (topic['topic_id'],))}
        for entity in wanted - set(have):
            row = row_of(con, 'entities', entity)
            insert(con, 'topic_entities', topic_id=topic['topic_id'], entity_id=row['entity_id'], added_by=uid,
                   record_uuid=uuid_of('topic_entity', topic_uuid + entity))
        for entity, (record, count) in have.items():
            if (entity in wanted) == bool(count % 2):
                con.execute('UPDATE topic_entities SET removed=? WHERE record_uuid=?', (count + 1, record))


def enter_reply_code(con, actor, obstacle_uuid, code, text):
    """المتابع الذي لم تصله الحزمة: يدخل رمز التعقيب ونصه كما بلغه، فيتخذ السجل معرف الأصل نفسه.
    النص المعتمد ما في الحساب المرجعي؛ وعند وصوله يعرض أي اختلاف للحسم."""
    uid = require(con, actor, 'REPORT_CREATE')
    text = str(text or '').strip()
    if not text:
        raise AppError('اكتب نص التعقيب كما بلغك')
    if len(text) > 5000:
        raise AppError('النص أطول من المسموح')
    with tx(con):
        obstacle = row_of(con, 'obstacles', obstacle_uuid)
        task = con.execute('SELECT assigned_user_id FROM followup_tasks WHERE task_id=?', (obstacle['task_id'],)).fetchone()
        if not task or task['assigned_user_id'] != uid:
            raise AppError('يدخل رمز التعقيب متابع الجهة')
        code = read_code(code, obstacle_uuid)                 # يرفض رمز تعقيب عائق آخر
        record = uuid_of('reply', obstacle_uuid + code)
        if not sp.find(con, 'obstacle_directives', record):
            insert(con, 'obstacle_directives', record_uuid=record, ref_code=code, is_placeholder=1,
                   obstacle_id=obstacle['obstacle_id'], topic_id=obstacle['topic_id'], directive_content=text,
                   directive_status_id=status(con, 'directive_statuses', 'RECORDED'), recorded_by=uid)
    return record


def save_feedback(con, actor, reply_uuid, text):
    """التغذية الراجعة بما أنجز على تعقيب المدير: حقل واحد لكل تعقيب، يكتبه متابع الجهة، بلا توزيع ولا جهات."""
    uid = require(con, actor, 'REPORT_CREATE')
    text = str(text or '').strip()
    if not text:
        raise AppError('اكتب ما تم إنجازه')
    if len(text) > 5000:
        raise AppError('النص أطول من المسموح')
    with tx(con):
        reply = row_of(con, 'obstacle_directives', reply_uuid)
        if reply['cancelled_at']:
            raise AppError('التعقيب ملغى')
        obstacle = con.execute('SELECT * FROM obstacles WHERE obstacle_id=?', (reply['obstacle_id'],)).fetchone()
        task = con.execute('SELECT * FROM followup_tasks WHERE task_id=?', (obstacle['task_id'],)).fetchone()
        if not task or task['assigned_user_id'] != uid:
            raise AppError('يكتب التغذية الراجعة متابع الجهة')
        if task['task_status_id'] == status(con, 'task_statuses', 'CANCELLED'):
            raise AppError('المتابعة ملغاة')
        if one(con, 'SELECT topic_status_id FROM topics WHERE topic_id=?', task['topic_id']) == status(con, 'topic_statuses', 'COMPLETED'):
            raise AppError('الموضوع مغلق؛ يعاد فتحه أولاً')
        record = uuid_of('feedback', reply_uuid)
        old = sp.find(con, 'topic_actions', record)
        if old:
            if old['content'] != text:
                con.execute('UPDATE topic_actions SET content=?, version_number=version_number+1 WHERE record_uuid=?', (text, record))
                insert(con, 'audit_logs', origin_device_uuid=sp.device_uuid(con), user_id=uid, action_code='EDIT',
                       entity_type=sp.KINDS['topic_actions'], entity_uuid=record,
                       old_data_json=json.dumps({'content': old['content']}, ensure_ascii=False))
        else:
            insert(con, 'topic_actions', record_uuid=record, topic_id=task['topic_id'], task_id=task['task_id'],
                   entity_id=one(con, 'SELECT entity_id FROM followup_task_entities WHERE task_id=? LIMIT 1', task['task_id']),
                   kind='FEEDBACK', direction='NONE', content=text, ref_uuid=reply_uuid,
                   action_date=date.today().isoformat(), action_time=datetime.now().strftime('%H:%M'), created_by=uid)
    return record


def edit_attachment(con, actor, record_uuid, name, number=None, description=None):
    """اسم المرفق الظاهر ورقمه وتفاصيله. الملف المخزن نفسه لا يتغير. يعدله رافعه أو الحساب المرجعي."""
    uid = require(con, actor, 'ATTACHMENT_ADD')
    clean = lambda v: ' '.join(str(v or '').split())
    name, number = clean(name), clean(number)
    description = str(description or '').strip()
    if not name:
        raise AppError('اسم المرفق مطلوب')
    if len(name) > 200 or len(number) > 50 or len(description) > 2000:
        raise AppError('النص أطول من المسموح')
    with tx(con):
        old = row_of(con, 'attachments', record_uuid)
        if old['uploaded_by'] != uid and not sp.has_permission(con, uid, 'HIDDEN_VIEW'):
            raise AppError('يعدل بيانات المرفق من رفعه أو الحساب المرجعي')
        suffix = Path(old['stored_file_name']).suffix
        if suffix and not name.lower().endswith(suffix.lower()):
            name += suffix                          # يبقى نوع الملف ظاهراً في الاسم
        new = {'display_name': name, 'attachment_number': number or None, 'description': description or None}
        before = {k: old[k] for k in new}
        if {k: (None if v is None else str(v)) for k, v in before.items()} == new:
            return
        con.execute("""UPDATE attachments SET display_name=?, attachment_number=?, description=?,
            version_number=version_number+1 WHERE attachment_id=?""", (*new.values(), old['attachment_id']))
        insert(con, 'audit_logs', origin_device_uuid=sp.device_uuid(con), user_id=uid, action_code='EDIT',
               entity_type=sp.KINDS['attachments'], entity_uuid=record_uuid,
               old_data_json=json.dumps(before, ensure_ascii=False))


def delete_attachment(con, actor, record_uuid):
    """يزيل المرفق من العرض والتصدير. يبقى قيده وملفه محفوظين. يحذفه رافعه أو الحساب المرجعي."""
    uid = require(con, actor, 'ATTACHMENT_ADD')
    with tx(con):
        old = row_of(con, 'attachments', record_uuid)
        if old['uploaded_by'] != uid and not sp.has_permission(con, uid, 'HIDDEN_VIEW'):
            raise AppError('يحذف المرفق من رفعه أو الحساب المرجعي')
        con.execute('UPDATE attachments SET is_active=0, version_number=version_number+1 WHERE attachment_id=?',
                    (old['attachment_id'],))
        insert(con, 'audit_logs', origin_device_uuid=sp.device_uuid(con), user_id=uid, action_code='EDIT',
               entity_type=sp.KINDS['attachments'], entity_uuid=record_uuid,
               old_data_json=json.dumps({'is_active': 1, 'display_name': old['display_name']}, ensure_ascii=False))


def add_attachment(con, actor, table, record_uuid, source, files_root, visible=True, purpose=None):
    links = {'topics': 'topic_id', 'director_responses': 'response_id', 'followup_tasks': 'task_id',
             'followup_reports': 'report_id', 'obstacles': 'obstacle_id',
             'obstacle_directives': 'obstacle_directive_id'}
    uid = require(con, actor, 'ATTACHMENT_ADD')
    source = Path(source)
    if table not in links:
        raise AppError('لا يرفق ملف بهذا السجل')
    if source.stat().st_size > MAX_ATTACHMENT:
        raise AppError('حجم المرفق يتجاوز 100 ميغابايت')
    if not sp.has_permission(con, uid, 'HIDDEN_VIEW'):    # المتابع: سجلات تكليفاته فقط
        record = row_of(con, table, record_uuid)
        task_id = record['task_id'] if 'task_id' in record.keys() else None
        if one(con, 'SELECT assigned_user_id FROM followup_tasks WHERE task_id=?', task_id) != uid:
            raise AppError('لا توجد صلاحية على هذا السجل')
    attachment = sp.new_uuid()
    relative = f'attachments/{attachment}/{source.name}'
    target = Path(files_root) / relative
    target.parent.mkdir(parents=True)
    try:
        shutil.copyfile(source, target)
        with tx(con):
            owner = row_of(con, table, record_uuid)
            if table == 'obstacle_directives' and owner['is_placeholder']:
                raise AppError('تعقيب مدخل بالرمز: يرفق به بعد وصول أصله')
            insert(con, 'attachments', record_uuid=attachment, display_name=source.name,
                   stored_file_name=source.name, relative_path=relative, file_size=target.stat().st_size,
                   sha256_hash=hashlib.sha256(target.read_bytes()).hexdigest(), is_visible=int(visible),
                   attachment_status_id=status(con, 'attachment_statuses', 'LOCAL'), uploaded_by=uid, **({'purpose': purpose} if purpose else {}),
                   **{links[table]: owner[links[table]]})
    except BaseException:
        shutil.rmtree(target.parent)
        raise
    return attachment


# ---------------------------------------------------------------- البحث والنسخ الاحتياطي
def normalize(text):
    """توحيد الهمزات والتاء المربوطة والألف المقصورة وإزالة التشكيل."""
    text = re.sub('[\u064B-\u0652\u0640]', '', str(text or '')).lower()
    return text.translate(str.maketrans('أإآىة٠١٢٣٤٥٦٧٨٩', 'ااايه0123456789'))


def search(con, actor, query, limit=50):
    """بحث في الموضوعات والتكليفات والإفادات، ويحترم الحجب."""
    uid = one(con, 'SELECT user_id FROM users WHERE record_uuid=? AND is_active=1', actor)
    if uid is None:
        raise AppError('لا توجد صلاحية')
    hidden_ok = int(sp.has_permission(con, uid, 'HIDDEN_VIEW'))
    # من لا يرى المحجوب ولا ينشئ التكليفات (المتابع) يبحث في تكليفاته فقط
    everything = int(hidden_ok or sp.has_permission(con, uid, 'TASK_CREATE'))
    con.create_function('norm', 1, normalize, deterministic=True)
    needle = normalize(query).strip()
    if not needle:
        return []
    rows = con.execute("""
      SELECT 'topic' kind, record_uuid, topic_name title, 0 urgent FROM topics
        WHERE instr(norm(topic_name || ' ' || topic_content || ' ' || coalesce(ref_code,'')), :q)
      UNION ALL
      SELECT 'task', t.record_uuid, t.task_content, t.is_urgent FROM followup_tasks t
        JOIN users u ON u.user_id=t.assigned_user_id JOIN entities e ON e.entity_id=t.assigned_entity_id
        WHERE (t.is_visible OR :h) AND (:all OR t.assigned_user_id=:me) AND instr(norm(t.task_content || ' ' || u.display_name || ' ' || e.entity_name
              || ' ' || coalesce(t.ref_code,'')), :q)
      UNION ALL
      SELECT 'report', r.record_uuid, r.report_content, 0 FROM (SELECT x.* FROM followup_reports x JOIN report_statuses s ON s.status_id=x.report_status_id WHERE s.status_code<>'DRAFT') r
        JOIN followup_tasks t USING(task_id)
        WHERE ((r.is_visible AND t.is_visible) OR :h) AND (:all OR t.assigned_user_id=:me) AND instr(norm(r.report_content), :q)
      UNION ALL
      SELECT 'directive', d.record_uuid, d.response_content, d.is_urgent FROM director_responses d
        WHERE (d.is_visible OR :h) AND d.cancelled_at IS NULL AND :all AND instr(norm(d.response_content || ' ' || coalesce(d.response_number,'')), :q)
      ORDER BY urgent DESC LIMIT :n""", {'q': needle, 'h': hidden_ok, 'all': everything, 'me': uid, 'n': limit})
    return [dict(r) for r in rows]


def _file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def damaged_attachments(con, files_root):
    """أسماء المرفقات المفقودة أو المختلفة عن حجمها أو بصمتها المسجلة."""
    bad = []
    for name, relative, size, digest in con.execute(
            'SELECT display_name, relative_path, file_size, sha256_hash FROM attachments'):
        if not relative:
            continue
        path = Path(files_root) / relative
        if (not path.is_file() or (size is not None and path.stat().st_size != size)
                or (digest and _file_hash(path) != digest.lower())):
            bad.append(name)
    return bad


def backup(con, files_root, destination):
    """نسخة متسقة من القاعدة مع المرفقات وملفات الاختلافات المعلقة."""
    bad = damaged_attachments(con, files_root)
    if bad:
        raise AppError('مرفقات مفقودة أو متغيرة: ' + '، '.join(bad[:5]))
    destination = Path(destination)
    temp = destination.with_suffix('.db.tmp')
    copy = sqlite3.connect(temp)
    try:
        con.backup(copy)
    finally:
        copy.close()
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(temp, 'database.db')
        for folder in ('attachments', 'conflicts'):
            for f in (Path(files_root) / folder).rglob('*'):
                if f.is_file():
                    z.write(f, f.relative_to(files_root).as_posix())
    temp.unlink()
    return destination


def _verify_restored(target):
    check = sqlite3.connect(target / 'database.db')
    try:
        if (check.execute('PRAGMA integrity_check').fetchone()[0] != 'ok'
                or check.execute('PRAGMA user_version').fetchone()[0] != sp.SCHEMA_VERSION):
            raise AppError('قاعدة النسخة تالفة أو من إصدار آخر')
        if check.execute('PRAGMA foreign_key_check').fetchone():
            raise AppError('في قاعدة النسخة ارتباطات مكسورة')
        bad = damaged_attachments(check, target)
        if bad:
            raise AppError('مرفقات مفقودة أو متغيرة: ' + '، '.join(bad[:5]))
    except sqlite3.DatabaseError:
        raise AppError('قاعدة النسخة تالفة') from None
    finally:
        check.close()


def restore(archive, target_dir):
    """استعادة في مجلد فارغ: حدود للحجم، ورفض المسارات الخارجة، ثم فحص كامل."""
    target = Path(target_dir)
    if target.exists() and any(target.iterdir()):
        raise AppError('اختر مجلداً فارغاً للاستعادة')
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        total = sum(i.file_size for i in infos)
        if len(infos) > MAX_BACKUP_FILES or total > MAX_BACKUP_TOTAL:
            raise AppError('حجم النسخة أو عدد ملفاتها يتجاوز الحد')
        safe = all(n == 'database.db' or (n.startswith(('attachments/', 'conflicts/'))
                   and '..' not in n.split('/') and '\\' not in n and ':' not in n) for n in names)
        if 'database.db' not in names or len(names) != len(set(names)) or not safe:
            raise AppError('ملف النسخة غير صالح')
        target.mkdir(parents=True, exist_ok=True)
        if total > shutil.disk_usage(target).free:
            raise AppError('المساحة المتاحة لا تكفي')
        try:
            z.extractall(target)
            _verify_restored(target)
        except BaseException:       # لا تترك استعادة ناقصة
            shutil.rmtree(target, ignore_errors=True)
            raise
    return target / 'database.db'


def add_entity(con, actor, name):
    """معرف الجهة مشتق من اسمها، فلا تتكرر بين الأجهزة."""
    uid = require(con, actor, 'REFERENCE_MANAGE')
    name = ' '.join(name.split())
    if not name:
        raise AppError('اكتب اسم الجهة')
    record = uuid_of('entity', normalize(name))
    if sp.find(con, 'entities', record):
        raise AppError('الجهة موجودة')
    with tx(con):
        insert(con, 'entities', record_uuid=record, entity_name=name, created_by=uid)
    return record


CANCEL_COLUMNS = (('cancelled_at', 'TEXT'), ('cancelled_by', 'INTEGER REFERENCES users(user_id)'), ('cancel_reason', 'TEXT'))


def ensure_cancel_columns(con):
    """قاعدة من إصدار سابق: تضاف أعمدة الإلغاء دون مساس بالسجلات."""
    for table in ('director_responses', 'obstacle_directives'):
        have = {r[1] for r in con.execute(f'PRAGMA table_info({table})')}
        for name, definition in CANCEL_COLUMNS:
            if name not in have:
                con.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')


def cancel_record(con, actor, table, record_uuid, reason):
    """إلغاء توجيه أو رد أو إيضاح أو تعقيب: يبقى السجل بسببه ولا يحذف، وينتقل بالمزامنة."""
    uid = require(con, actor, 'DIRECTOR_RESPONSE_RECORD')
    if table not in ('director_responses', 'obstacle_directives'):
        raise AppError('لا يلغى هذا السجل')
    reason = ' '.join(str(reason or '').split())
    if not reason:
        raise AppError('اكتب سبب الإلغاء')
    with tx(con):
        old = row_of(con, table, record_uuid)
        if old['cancelled_at']:
            raise AppError('السجل ملغى من قبل')
        stamp = one(con, "SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now')")
        con.execute(f'UPDATE {table} SET cancelled_at=?, cancelled_by=?, cancel_reason=?, version_number=version_number+1 WHERE record_uuid=?',
                    (stamp, uid, reason, record_uuid))
        key = 'response_content' if table == 'director_responses' else 'directive_content'
        insert(con, 'audit_logs', origin_device_uuid=sp.device_uuid(con), user_id=uid, action_code='CANCELLED',
               entity_type=sp.KINDS[table], entity_uuid=record_uuid,
               old_data_json=json.dumps({key: old[key]}, ensure_ascii=False), reason=reason)


A_PERMISSIONS = ('TASK_CREATE', 'TASK_ASSIGN', 'TASK_SELF_ASSIGN', 'TASK_EXPORT', 'REPORT_CREATE', 'OBSTACLE_RAISE')


def grant_reference_account(con):
    """الحساب المرجعي يحدد نطاق المتابعة، ويتابع بنفسه، ويرسل إلى المتابعين."""
    for code in A_PERMISSIONS:
        con.execute("""INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
            SELECT r.role_id, p.permission_id FROM roles r, permissions p
            WHERE r.role_code='SPECIALIST' AND p.permission_code=?""", (code,))


def _topic_status(con, actor, topic, code, reason, uid):
    new = status(con, 'topic_statuses', code)
    con.execute('UPDATE topics SET topic_status_id=?, version_number=version_number+1, updated_by=?, updated_at=? WHERE topic_id=?',
                (new, uid, sp.now(), topic['topic_id']))
    insert(con, 'topic_status_history', topic_id=topic['topic_id'], old_status_id=topic['topic_status_id'],
           new_status_id=new, change_reason=reason, changed_by=uid)
    return new


def close_topic(con, actor, topic_uuid):
    """يغلق الحساب المرجعي الموضوع بعد إنجاز كل الجهات."""
    uid = require(con, actor, 'TOPIC_EDIT')
    with tx(con):
        topic = row_of(con, 'topics', topic_uuid)
        if topic['topic_status_id'] == status(con, 'topic_statuses', 'COMPLETED'):
            raise AppError('الموضوع مغلق')
        rows = con.execute("""SELECT r.execution_percentage FROM followup_tasks t JOIN task_statuses s ON s.status_id=t.task_status_id
            LEFT JOIN followup_reports r ON r.task_id=t.task_id WHERE t.topic_id=? AND s.status_code<>'CANCELLED'""",
                           (topic['topic_id'],)).fetchall()
        if not rows or any(r[0] is None or r[0] < 100 for r in rows):
            raise AppError('لا يغلق الموضوع قبل إنجاز كل الجهات')
        _topic_status(con, actor, topic, 'COMPLETED', None, uid)


def reopen_topic(con, actor, topic_uuid, reason):
    uid = require(con, actor, 'TOPIC_REOPEN')
    reason = str(reason or '').strip()
    if not reason:
        raise AppError('اكتب سبب إعادة الفتح')
    with tx(con):
        topic = row_of(con, 'topics', topic_uuid)
        if topic['topic_status_id'] != status(con, 'topic_statuses', 'COMPLETED'):
            raise AppError('الموضوع غير مغلق')
        new = _topic_status(con, actor, topic, 'IN_FOLLOWUP', reason, uid)
        insert(con, 'topic_reopen_history', topic_id=topic['topic_id'], previous_status_id=topic['topic_status_id'],
               new_status_id=new, reopen_reason=reason, reopened_by=uid)


def save_response(con, actor, topic_uuid, content, kind='DIRECTIVE', on=None, number='', urgent=False, visible=True):
    """تسجيل توجيه أو رد أو إيضاح للمدير العام على موضوع."""
    uid = require(con, actor, 'DIRECTOR_RESPONSE_RECORD')
    if not content.strip():
        raise AppError('اكتب نص التوجيه')
    try:
        on = date.fromisoformat(on).isoformat() if on else date.today().isoformat()
    except ValueError:
        raise AppError('تاريخ التوجيه غير صحيح') from None
    type_id = one(con, 'SELECT response_type_id FROM response_types WHERE type_code=?', kind)
    if type_id is None:
        raise AppError('نوع غير معروف')
    number = str(number or '').strip() or None
    with tx(con):
        topic = row_of(con, 'topics', topic_uuid)
        not_before_topic(con, topic['topic_id'], on)
        if number and one(con, 'SELECT 1 FROM director_responses WHERE topic_id=? AND response_number=?',
                          topic['topic_id'], number):
            raise AppError('رقم التوجيه مستخدم في هذا الموضوع (ولو كان سجله ملغى)')
        _, record = insert(con, 'director_responses', topic_id=topic['topic_id'], response_number=number,
                           response_date=on, response_type_id=type_id, response_content=content.strip(),
                           recorded_by=uid, is_urgent=int(urgent), is_visible=int(visible))
    return record


def set_active(con, actor, username, active):
    """تعطيل حساب أو إعادته على هذا الجهاز؛ لا يحذف شيئاً."""
    require(con, actor, 'USER_MANAGE')
    row = con.execute('SELECT record_uuid FROM users WHERE username=?', (username,)).fetchone()
    if not row:
        raise AppError('المستخدم غير موجود')
    if row['record_uuid'] == actor and not active:
        raise AppError('لا تعطل حسابك')
    con.execute('UPDATE users SET is_active=? WHERE username=?', (int(bool(active)), username))


# ---------------------------------------------------------------- نافذة المعالجة
ACTIONS_DDL = """CREATE TABLE IF NOT EXISTS topic_actions (
    action_id INTEGER PRIMARY KEY,
    record_uuid TEXT NOT NULL UNIQUE,
    origin_device_uuid TEXT NOT NULL,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    topic_id INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_id INTEGER REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entity_id INTEGER REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    kind TEXT NOT NULL,
    medium TEXT,
    direction TEXT NOT NULL DEFAULT 'NONE' CHECK (direction IN ('IN','OUT','NONE')),
    persons TEXT,
    content TEXT,
    action_date TEXT NOT NULL CHECK (date(julianday(action_date)) IS action_date),
    action_time TEXT,
    created_by INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    cancelled_at TEXT,
    cancel_reason TEXT
);
CREATE INDEX IF NOT EXISTS ix_topic_actions_topic ON topic_actions(topic_id, action_date);
CREATE INDEX IF NOT EXISTS ix_topic_actions_task ON topic_actions(task_id);
"""


def ensure_actions(con):
    """قاعدة من إصدار سابق: جدول اليوميات، وقبول نوعه في سجلات المزامنة."""
    sql = one(con, "SELECT sql FROM sqlite_master WHERE type='table' AND name='sync_records'")
    con.executescript(ACTIONS_DDL)
    if "'topic_action'" not in sql:
        new = sql.replace("'audit_log'", "'audit_log','topic_action'", 1).replace('sync_records', 'sync_records_new', 1)
        indexes = [r[0] for r in con.execute("SELECT sql FROM sqlite_master WHERE tbl_name='sync_records' AND type IN ('index','trigger') AND sql IS NOT NULL")]
        con.execute('PRAGMA foreign_keys = OFF')
        con.executescript('BEGIN;' + new + ';INSERT INTO sync_records_new SELECT * FROM sync_records;'
                          'DROP TABLE sync_records;ALTER TABLE sync_records_new RENAME TO sync_records;'
                          + ''.join(x + ';' for x in indexes) + 'COMMIT;')
        con.execute('PRAGMA foreign_keys = ON')


def valid_time(value):
    value = str(value or '').strip()
    if not value:
        return datetime.now().strftime('%H:%M')
    try:
        return datetime.strptime(value, '%H:%M').strftime('%H:%M')
    except ValueError:
        raise AppError('الوقت بصيغة ساعة:دقيقة') from None


def report_entries(con, task_id):
    return con.execute("""SELECT rowid AS _rid, * FROM topic_actions WHERE task_id=? AND kind='REPORT' AND cancelled_at IS NULL
        ORDER BY action_date, created_at, action_id""", (task_id,)).fetchall()      # في اليوم نفسه: ترتيب التسجيل


def add_report_entry(con, task, content, on, at, uid, persons=None, medium=None):
    insert(con, 'topic_actions', topic_id=task['topic_id'], task_id=task['task_id'],
           entity_id=one(con, 'SELECT entity_id FROM followup_task_entities WHERE task_id=? LIMIT 1', task['task_id']),
           kind='REPORT', direction='IN', content=content, action_date=on, action_time=at, created_by=uid,
           persons=persons or None, medium=medium or None)


def keep_first_report(con, task, report):
    """إفادة من قبل وجود السجل تحفظ قيداً قبل أي تغيير عليها."""
    if report and not cancelled_report(con, report) and not report_entries(con, task['task_id']):
        add_report_entry(con, task, report['report_content'], report['report_date'], None, report['submitted_by'])
