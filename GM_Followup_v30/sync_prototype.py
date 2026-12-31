"""نموذج أولي لمزامنة نظام متابعة التوجيهات (مخطط v1.6). Python 3.10+ دون مكتبات خارجية.

الدوال: connect, init_device, export_package, inspect_package, import_package, resolve_conflict
"""
import hashlib, hmac, json, re, shutil, sqlite3, unicodedata, uuid, zipfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 16
APP_VERSION = '30'
# أعمدة أضيفت لاحقاً: لا تدخل الحزمة ما دامت فارغة، فتبقى بصمات السجلات السابقة كما هي
LATE = {'obstacle_directives': {'ref_code', 'is_placeholder'}, 'topics': {'delivery_medium'}}
# حقول يكتبها من أدخل الرمز؛ إن خالفت الأصل عند وصوله عرضت للحسم
TYPED = {'topics': ('topic_name', 'topic_content', 'delivery_medium'),
         'obstacle_directives': ('directive_content',)}
# الحقول النصية التي يجوز تحرير قيمة جديدة لها عند الحسم
EDITABLE = {'topic_name', 'topic_content', 'general_notes', 'response_content', 'task_content', 'report_content',
            'obstacle_content', 'directive_content', 'content', 'persons', 'medium', 'entity_name',
            'classification_name', 'delivery_medium', 'display_name', 'description'}
REQUIRED = {'topic_name', 'topic_content', 'response_content', 'task_content', 'report_content', 'obstacle_content',
            'directive_content', 'entity_name', 'classification_name', 'display_name'}
INVISIBLE = re.compile('[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]')
MAX_FILES = 2000                      # مرفقات الحزمة الواحدة
MAX_FILE = 100 * 1024 * 1024
MAX_TOTAL = 500 * 1024 * 1024         # تقرأ المرفقات في الذاكرة
MASK = '[محجوب]'
MAX_DATA = 50 * 1024 * 1024

# الجدول -> نوع السجل في sync_records
KINDS = {
    'users': 'user', 'entities': 'entity', 'classifications': 'classification', 'topics': 'topic',
    'topic_classifications': 'topic_classification', 'topic_entities': 'topic_entity',
    'followup_task_entities': 'task_entity',
    'director_responses': 'director_response', 'followup_tasks': 'task', 'obstacles': 'obstacle',
    'obstacle_directives': 'obstacle_directive', 'followup_reports': 'report',
    'followup_report_history': 'report_history', 'attachments': 'attachment',
    'manual_task_entries': 'manual_entry', 'topic_status_history': 'topic_status_history',
    'task_status_history': 'task_status_history', 'obstacle_status_history': 'obstacle_status_history',
    'directive_status_history': 'directive_status_history', 'topic_reopen_history': 'topic_reopen_history',
    'audit_logs': 'audit_log', 'topic_actions': 'topic_action',
}
APPEND_ONLY = {t for t in KINDS if t.endswith('history') or t == 'audit_logs'}
CONTENT = {'director_responses': 'response_content', 'followup_tasks': 'task_content',
           'obstacles': 'obstacle_content', 'obstacle_directives': 'directive_content',
           'followup_reports': 'report_content'}
# أعمدة محلية لا تنتقل، وأعمدة تنتقل ولا تدخل في بصمة المحتوى
LOCAL = {'users': {'password_hash', 'last_login_at'}, 'attachments': {'relative_path'},
         'audit_logs': {'entity_id', 'device_id'}, 'manual_task_entries': set()}
NOHASH = {'version_number', 'updated_at', 'updated_by', 'exported_at', 'created_at'}
EXPORT_PERMISSION = {'TOPIC_EXPORT': 'TOPIC_EXPORT', 'TASK_EXPORT': 'TASK_EXPORT',
                     'REPORT_EXPORT': 'REPORT_EXPORT', 'SPECIALIST_EXPORT': 'REPORT_EXPORT'}
# الجداول التي يحق لكل نوع حزمة أن يحدث سجلاتها الموجودة؛ غير ذلك يحفظ كاختلاف
_REFERENCE = {'entities', 'classifications', 'topic_classifications', 'topic_entities'}
UPDATABLE = {
    'TOPIC_EXPORT': _REFERENCE | {'topics', 'director_responses', 'obstacle_directives', 'attachments'},
    'TASK_EXPORT': _REFERENCE | {'topics', 'director_responses', 'obstacle_directives', 'attachments',
                                 'followup_tasks', 'followup_task_entities', 'followup_reports', 'obstacles',
                                 'manual_task_entries', 'topic_actions'},
    'REPORT_EXPORT': {'followup_reports', 'obstacles', 'attachments', 'topic_actions'},
    'SPECIALIST_EXPORT': {'entities', 'followup_tasks', 'followup_task_entities', 'followup_reports', 'obstacles', 'attachments'},
}
PROGRESS = {'task_status_id', 'execution_percentage', 'completed_at'}
CORE = {'topics', 'director_responses', 'followup_tasks', 'obstacle_directives'}
AUTHORITY = {'topic': 'SPECIALIST', 'task': 'SPECIALIST', 'report': 'FOLLOWUP_MEMBER'}


class SyncError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def new_uuid():
    return str(uuid.uuid4())


def connect(path):
    con = sqlite3.connect(path, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('PRAGMA recursive_triggers = ON')
    return con


def init_device(con, name):
    """يعطي القاعدة هوية جهاز ثابتة ويعيدها."""
    found = device_uuid(con, required=False)
    if found:
        return found
    value = new_uuid()
    con.execute('INSERT INTO devices(device_uuid, device_name) VALUES(?,?)', (value, name))
    con.execute("INSERT INTO settings(setting_key, setting_value, is_editable) VALUES('device_uuid',?,0)", (value,))
    return value


def device_uuid(con, required=True):
    row = con.execute("SELECT setting_value FROM settings WHERE setting_key='device_uuid'").fetchone()
    if not row and required:
        raise SyncError('الجهاز غير مهيأ: استدع init_device')
    return row[0] if row else None


# ---------------------------------------------------------------- تحويل الصفوف
def columns(con, table):
    return [r['name'] for r in con.execute(f'PRAGMA table_info({table})')]


def pk_of(con, table):
    keys = [r['name'] for r in con.execute(f'PRAGMA table_info({table})') if r['pk']]
    return keys[0] if len(keys) == 1 else None


def references(con, table):
    """العمود -> (الجدول المشار إليه, مفتاحه, العمود البديل المنقول)."""
    out = {}
    for fk in con.execute(f'PRAGMA foreign_key_list({table})'):
        target = fk['table']
        cols = columns(con, target)
        natural = ('record_uuid' if 'record_uuid' in cols else 'device_uuid' if 'device_uuid' in cols
                   else next(c for c in cols if c.endswith('_code')))
        out[fk['from']] = (target, fk['to'], natural)
    return out


def portable(con, table, row):
    """الصف بصيغة مستقلة عن الأرقام المحلية."""
    refs, out, pk = references(con, table), {}, pk_of(con, table)
    for col in row.keys():
        if col == pk or col in LOCAL.get(table, ()):
            continue
        # أعمدة الإلغاء والإضافات اللاحقة لا تظهر ما لم تملأ، فتبقى بصمات السجلات السابقة كما هي
        if (col in ('cancelled_at', 'cancelled_by', 'cancel_reason', 'description', 'removed', 'purpose', 'ref_uuid')
                or col in LATE.get(table, ())) and row[col] is None:
            continue
        value = row[col]
        if col in refs and value is not None:
            target, key, natural = refs[col]
            value = con.execute(f'SELECT {natural} FROM {target} WHERE {key}=?', (value,)).fetchone()[0]
        out[col] = value
    return out


def digest(data):
    stable = {k: v for k, v in data.items() if k not in NOHASH}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def plain(value):
    """للمقارنة فقط، ولا يعدل النص المخزن: يتجاهل المسافات الزائدة والتطويل ومحارف الاتجاه الخفية
    وأشكال العرض. لا يوحد الهمزات ولا التشكيل لأنها قد تغير المعنى."""
    if not isinstance(value, str):
        return value
    text = INVISIBLE.sub('', unicodedata.normalize('NFKC', value))
    return '\n'.join(' '.join(line.split()) for line in text.splitlines() if line.strip())


def same(a, b):
    return digest({k: plain(v) for k, v in a.items()}) == digest({k: plain(v) for k, v in b.items()})


def ensure(con):
    """جداول وأعمدة المزامنة المضافة؛ لا تمس سجلاً قائماً."""
    for table, column in (('obstacle_directives', 'ref_code TEXT'), ('obstacle_directives', 'is_placeholder INTEGER'),
                          ('topics', 'delivery_medium TEXT')):
        if column.split()[0] not in columns(con, table):
            con.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
    # بصمات واردة تساوي المحلية بعد المقارنة المعيارية (محلي لا ينتقل)
    con.execute('''CREATE TABLE IF NOT EXISTS sync_equiv(record_uuid TEXT NOT NULL, incoming_hash TEXT NOT NULL,
        local_hash TEXT NOT NULL, PRIMARY KEY(record_uuid, incoming_hash, local_hash))''')
    # سجل المستخدم: سطر واحد لكل حزمة. التفاصيل الفنية تبقى في sync_records.
    con.execute('''CREATE TABLE IF NOT EXISTS sync_log(log_id INTEGER PRIMARY KEY, at TEXT NOT NULL, direction TEXT NOT NULL,
        package_name TEXT NOT NULL, package_uuid TEXT NOT NULL, peer TEXT, entities TEXT, topics INTEGER, note TEXT)''')


def matches(con, uid, data, incoming_lineage):
    """هل الحالة المحلية من سلالة المرسل؟"""
    mine = digest(data)
    if mine in incoming_lineage:
        return True
    return any(r[0] in incoming_lineage for r in con.execute(
        'SELECT incoming_hash FROM sync_equiv WHERE record_uuid=? AND local_hash=?', (uid, mine)))


def note_equivalent(con, table, uid, data):
    row = find(con, table, uid)
    if row:
        mine = local_portable(con, table, row)
        if digest(mine) != digest(data) and same(mine, data):
            con.execute('INSERT OR IGNORE INTO sync_equiv VALUES(?,?,?)', (uid, digest(data), digest(mine)))


def find(con, table, record_uuid):
    return con.execute(f'SELECT rowid AS _rid, * FROM {table} WHERE record_uuid=?', (record_uuid,)).fetchone()


def local_portable(con, table, row):
    data = portable(con, table, row)
    data.pop('_rid', None)
    return data


def superseded(con, package_id, record_uuid, data):
    return con.execute("""SELECT 1 FROM sync_records s JOIN sync_packages p USING(package_id)
        JOIN sync_record_statuses t ON t.status_id=s.record_status_id
        WHERE s.source_record_uuid=? AND t.status_code='IMPORTED' AND s.record_version>? AND p.package_id<>?
          AND p.source_device_uuid=(SELECT source_device_uuid FROM sync_packages WHERE package_id=?)""",
        (record_uuid, data.get('version_number') or 1, package_id, package_id)).fetchone() is not None


def lineage(con, record_uuid):
    """بصمات كل الحالات التي مر بها هذا السجل على هذا الجهاز (صدرت أو استوردت).

    إذا كانت حالة المستقبل ضمن سلالة المرسل فالوارد أحدث، وإذا كان الوارد ضمن سلالة
    المستقبل فهو قديم، وغير ذلك اختلاف. لا يعتمد على وصول كل حزمة سبق تصديرها.
    """
    return {r[0] for r in con.execute("""SELECT s.record_hash FROM sync_records s JOIN sync_record_statuses t
        ON t.status_id=s.record_status_id WHERE s.source_record_uuid=? AND t.status_code IN ('PENDING','IMPORTED')""",
        (record_uuid,))}


def code_id(con, table, code, column='status_code', key='status_id'):
    return con.execute(f'SELECT {key} FROM {table} WHERE {column}=?', (code,)).fetchone()[0]


def has_permission(con, user_id, permission):
    return con.execute("""SELECT 1 FROM users u JOIN user_roles ur USING(user_id)
        JOIN role_permissions rp ON rp.role_id=ur.role_id JOIN permissions p USING(permission_id)
        WHERE u.user_id=? AND u.is_active=1 AND p.permission_code=?""", (user_id, permission)).fetchone() is not None


def user_id(con, record_uuid):
    row = find(con, 'users', record_uuid)
    if not row:
        raise SyncError('المستخدم غير معروف على هذا الجهاز')
    return row['user_id']


def log_record(con, package_id, table, record_uuid, data, status):
    con.execute("""INSERT INTO sync_records(package_id, entity_type, source_record_uuid, record_hash,
        record_status_id, record_version, base_version) VALUES(?,?,?,?,?,?,NULL)""",
                (package_id, KINDS[table], record_uuid, digest(data),
                 code_id(con, 'sync_record_statuses', status), data.get('version_number', 1)))


# ---------------------------------------------------------------- التصدير
def select_records(con, roots, see_hidden):
    """يجمع السجلات الجذرية وتوابعها وما تعتمد عليه، ويطبق الحجب."""
    chosen = {}       # (table, rowid) -> row
    roots_set = set()

    def get(table, rid):
        return con.execute(f'SELECT rowid AS _rid, * FROM {table} WHERE rowid=?', (rid,)).fetchone()

    def hidden(table, row):
        """محجوب بنفسه أو بحجب أصله."""
        if 'is_visible' in row.keys() and not row['is_visible']:
            return True
        parents = {'followup_reports': ['task_id'], 'topic_actions': ['task_id'], 'obstacles': ['task_id'], 'obstacle_directives': ['obstacle_id'],
                   'followup_report_history': ['report_id'], 'task_status_history': ['task_id'],
                   'obstacle_status_history': ['obstacle_id'], 'directive_status_history': ['obstacle_directive_id'],
                   'attachments': ['response_id', 'task_id', 'report_id', 'obstacle_id', 'obstacle_directive_id']}
        refs = references(con, table)
        for col in parents.get(table, []):
            if row[col] is not None:
                target, key, _ = refs[col]
                parent = con.execute(f'SELECT rowid AS _rid, * FROM {target} WHERE {key}=?', (row[col],)).fetchone()
                if hidden(target, parent):
                    return True
        return False

    def children(table, row):
        """السجلات التابعة التي ترافق الجذر."""
        key = pk_of(con, table)
        links = {
            'topics': [('director_responses', 'topic_id'), ('topic_classifications', 'topic_id'), ('topic_entities', 'topic_id'),
                       ('attachments', 'topic_id'), ('topic_status_history', 'topic_id'),
                       ('topic_reopen_history', 'topic_id'), ('obstacle_directives', 'topic_id')],
            'director_responses': [('attachments', 'response_id')],
            'followup_tasks': [('followup_task_entities', 'task_id'), ('followup_reports', 'task_id'), ('obstacles', 'task_id'),
                               ('attachments', 'task_id'), ('task_status_history', 'task_id')],
            'followup_reports': [('followup_report_history', 'report_id'), ('attachments', 'report_id')],
            'obstacles': [('obstacle_directives', 'obstacle_id'), ('attachments', 'obstacle_id'),
                          ('obstacle_status_history', 'obstacle_id')],
            'obstacle_directives': [('attachments', 'obstacle_directive_id'),
                                    ('directive_status_history', 'obstacle_directive_id')],
        }
        for child, col in links.get(table, []):
            for r in con.execute(f'SELECT rowid AS _rid, * FROM {child} WHERE {col}=?', (row[key],)):
                yield child, r

    def add(table, row, expand):
        ident = (table, row['_rid'])
        first = ident not in chosen
        chosen[ident] = row
        if first:
            for col, (target, key, _) in references(con, table).items():
                if target in KINDS and row[col] is not None:
                    dep = con.execute(f'SELECT rowid AS _rid, * FROM {target} WHERE {key}=?', (row[col],)).fetchone()
                    if (table in ('entities', 'classifications') and target == 'users' and con.execute(
                            "SELECT 1 FROM roles WHERE role_id=? AND role_code='SYSTEM_ADMIN'", (dep['role_id'],)).fetchone()):
                        continue
                    add(target, dep, False)
        if expand and ident not in roots_set:
            roots_set.add(ident)
            for child, r in children(table, row):
                if see_hidden or not hidden(child, r):
                    add(child, r, True)

    for table, record_uuid in roots:
        row = find(con, table, record_uuid)
        if not row:
            raise SyncError(f'سجل غير موجود: {table} {record_uuid}')
        if see_hidden or not hidden(table, row):
            add(table, row, True)
    if see_hidden:
        for row in con.execute('SELECT rowid AS _rid, * FROM audit_logs').fetchall():
            wanted = {r['record_uuid'] for r in chosen.values()}
            if row['entity_uuid'] in wanted:
                add('audit_logs', row, False)

    out = []
    for (table, _), row in chosen.items():
        data = local_portable(con, table, row)
        stub = table in CONTENT and row[CONTENT[table]] == MASK and not row['is_visible']
        # السجل المؤقت المدخل بالرمز لا يغير أصلاً موجوداً لدى المستقبل
        stub = stub or ('is_placeholder' in row.keys() and bool(row['is_placeholder']))
        if not see_hidden and hidden(table, row):
            if table not in CONTENT:
                continue  # لا يصدر أصلاً
            stub = True
            data[CONTENT[table]] = MASK
            data['is_visible'] = 0
            for col in ('response_number', 'rejection_reason', 'cancel_reason'):
                if col in data:
                    data[col] = None
            if data.get('exception_reason'):
                data['exception_reason'] = MASK
        out.append({'table': table, 'data': data, 'stub': stub})
    return out


def export_package(con, package_type, roots, target_device, target_user_uuid, actor_uuid,
                   out_dir, files_root, key, previous_package_uuid=None, keep=None):
    """roots: قائمة (جدول, record_uuid). يعيد مسار ملف الحزمة."""
    actor = user_id(con, actor_uuid)
    target = user_id(con, target_user_uuid)
    if not has_permission(con, actor, EXPORT_PERMISSION[package_type]):
        raise SyncError('لا توجد صلاحية لتصدير هذا النوع')
    me = device_uuid(con)
    package_uuid = new_uuid()
    path = partial = None
    con.execute('BEGIN IMMEDIATE')
    try:
        sender = con.execute('SELECT username, display_name FROM users WHERE user_id=?', (actor,)).fetchone()
        row = con.execute("SELECT setting_value FROM settings WHERE setting_key='package_seq'").fetchone()
        seq = int(row[0]) + 1 if row else 1
        con.execute('''INSERT INTO settings(setting_key, setting_value, is_editable) VALUES('package_seq',?,0)
            ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value''', (str(seq),))
        # الرقم محلي لكل جهاز، فيرافقه اسم المرسل ورمز جهازه
        who = re.sub(r'[^A-Za-z0-9]', '', sender['username'])[:16] or 'user'
        stem = f"GMF_{who}-{me[:4]}_{seq:04d}_{datetime.now():%Y%m%d-%H%M}"
        path = Path(out_dir) / f'{stem}.zip'
        if path.exists():
            path = Path(out_dir) / f'{stem}_{package_uuid[:6]}.zip'
        partial = path.with_suffix('.part')
        see_hidden = has_permission(con, target, 'HIDDEN_VIEW')
        records = select_records(con, [*roots, ('users', actor_uuid)], see_hidden)
        if keep:
            records = keep(records)
        attachments = []
        for item in records:
            item['lineage'] = sorted(lineage(con, item['data']['record_uuid']) - {digest(item['data'])})
            if item['table'] == 'attachments':
                uid = item['data']['record_uuid']
                row = find(con, 'attachments', uid)
                source = Path(files_root) / row['relative_path']
                if not source.is_file():
                    raise SyncError(f'مرفق مفقود: {row["display_name"]}')
                size = source.stat().st_size
                if (size > MAX_FILE or len(attachments) >= MAX_FILES
                        or size + sum(x['size'] for x in attachments) > MAX_TOTAL):
                    raise SyncError('مرفقات الحزمة تتجاوز الحد؛ قسمها على أكثر من حزمة')
                content = source.read_bytes()
                sha = hashlib.sha256(content).hexdigest()
                if row['sha256_hash'] and row['sha256_hash'].lower() != sha:
                    raise SyncError(f'بصمة المرفق لا تطابق الملف: {row["display_name"]}')
                attachments.append({'uuid': uid, 'name': row['stored_file_name'], 'size': len(content),
                                    'sha256': sha, 'source': source})
        data = json.dumps(records, ensure_ascii=False, sort_keys=True).encode()
        if len(data) > MAX_DATA:
            raise SyncError('بيانات الحزمة تتجاوز الحد')
        manifest = {'app_version': APP_VERSION, 'package_seq': seq, 'sender_name': sender['display_name'],
                    'package_uuid': package_uuid, 'package_type': package_type, 'schema_version': SCHEMA_VERSION,
                    'source_device': me, 'target_device': target_device, 'target_user': target_user_uuid,
                    'created_by': actor_uuid, 'created_at': now(), 'previous_package_uuid': previous_package_uuid,
                    'data_sha256': hashlib.sha256(data).hexdigest(),
                    'records': [[r['table'], r['data']['record_uuid']] for r in records],
                    'attachments': [{k: a[k] for k in ('uuid', 'name', 'size', 'sha256')} for a in attachments]}
        head = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
        with zipfile.ZipFile(partial, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('manifest.json', head)
            z.writestr('data.json', data)
            if not key:
                raise SyncError('مفتاح التوقيع مطلوب')
            else:
                z.writestr('signature', hmac.new(key, head, 'sha256').hexdigest())
            for a in attachments:
                z.write(a['source'], f'attachments/{a["uuid"]}')
        pid = con.execute("""INSERT INTO sync_packages(package_uuid, package_type_id, source_device_uuid,
            target_device_uuid, target_user_id, sync_status_id, file_name, file_hash, created_by,
            schema_version, previous_package_uuid) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (package_uuid, code_id(con, 'sync_package_types', package_type, 'type_code', 'package_type_id'), me,
             target_device, target, code_id(con, 'sync_statuses', 'EXPORTED'), path.name,
             hashlib.sha256(partial.read_bytes()).hexdigest(), actor, SCHEMA_VERSION,
             previous_package_uuid)).lastrowid
        for a in attachments:
            con.execute('INSERT INTO sync_package_attachments VALUES(?,?,?,?,?)',
                        (pid, a['uuid'], a['name'], a['size'], a['sha256']))
        for r in records:
            if not r['stub']:
                log_record(con, pid, r['table'], r['data']['record_uuid'], r['data'], 'PENDING')
        partial.replace(path)
        con.execute('COMMIT')
    except BaseException:
        con.execute('ROLLBACK')
        for p in (partial, path):
            if p:
                p.unlink(missing_ok=True)
        raise
    return path


# ---------------------------------------------------------------- القراءة والتحقق
def read_package(path, key):
    """يتحقق من سلامة الحزمة كاملة قبل لمس القاعدة. لا يفك الضغط إلى مسارات من الحزمة."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            sizes = [i.file_size for i in z.infolist()]
            if (len(sizes) > MAX_FILES + 3 or sum(sizes) > MAX_TOTAL + 2 * MAX_DATA
                    or max(sizes, default=0) > max(MAX_FILE, MAX_DATA)
                    or ('signature' in names and z.getinfo('signature').file_size > 128)):
                raise SyncError('حجم الحزمة أو عدد ملفاتها يتجاوز الحد')
            if len(names) != len(set(names)) or z.getinfo('data.json').file_size > MAX_DATA \
                    or z.getinfo('manifest.json').file_size > MAX_DATA:
                raise SyncError('بنية الحزمة غير مقبولة')
            head = z.read('manifest.json')
            if not key:
                raise SyncError('مفتاح التوقيع مطلوب')
            if ('signature' not in names or not hmac.compare_digest(
                    z.read('signature'), hmac.new(key, head, 'sha256').hexdigest().encode())):
                raise SyncError('توقيع الحزمة غير صحيح')
            manifest = json.loads(head)
            data = z.read('data.json')
            if manifest['schema_version'] != SCHEMA_VERSION:
                raise SyncError('إصدار المخطط غير متوافق')
            if hashlib.sha256(data).hexdigest() != manifest['data_sha256']:
                raise SyncError('بصمة البيانات غير مطابقة')
            records = json.loads(data)
            if [[r['table'], r['data']['record_uuid']] for r in records] != manifest['records']:
                raise SyncError('قائمة السجلات لا تطابق البيانات')
            files = {}
            for a in manifest['attachments']:
                uid = str(uuid.UUID(a['uuid']))
                info = z.getinfo(f'attachments/{uid}')
                if info.file_size != a['size']:
                    raise SyncError('حجم مرفق غير مطابق')
                content = z.read(info)
                if hashlib.sha256(content).hexdigest() != a['sha256']:
                    raise SyncError('بصمة مرفق غير مطابقة')
                files[uid] = content
            wanted = {r['data']['record_uuid'] for r in records if r['table'] == 'attachments'}
            if wanted != set(files):
                raise SyncError('مرفقات الحزمة ناقصة أو زائدة')
    except SyncError:
        raise
    except Exception as e:
        raise SyncError(f'حزمة تالفة: {e}') from e
    return manifest, records, files


# ---------------------------------------------------------------- الاستيراد
class Missing(Exception):
    pass


def to_local(con, table, data):
    """يحول المعرفات والرموز إلى أرقام محلية. أسماء الأعمدة تقبل من المخطط فقط."""
    refs, cols = references(con, table), set(columns(con, table))
    unknown = set(data) - cols
    if unknown:
        raise SyncError(f'أعمدة غير معروفة في الحزمة: {sorted(unknown)}')
    if table in ('entities', 'classifications') and data.get('created_by') and not find(con, 'users', data['created_by']):
        data = dict(data, created_by=None)
    out = {}
    for col, value in data.items():
        if col in refs and value is not None:
            target, key, natural = refs[col]
            row = con.execute(f'SELECT {key} FROM {target} WHERE {natural}=?', (value,)).fetchone()
            if not row:
                raise Missing(value)
            value = row[0]
        out[col] = value
    return out


def insert(con, table, values):
    con.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' * len(values))})",
                list(values.values()))


def update(con, table, rid, values):
    row = con.execute(f'SELECT * FROM {table} WHERE rowid=?', (rid,)).fetchone()
    changed = {k: v for k, v in values.items() if k != 'record_uuid' and row[k] != v}
    if not changed:
        return
    if 'version_number' in row.keys():
        changed['version_number'] = max(values.get('version_number', 1), row['version_number'] + 1)
    con.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in changed)} WHERE rowid=?",
                [*changed.values(), rid])


def conflict(con, package_id, table, local_uuid, item, local_data, dependents=()):
    incoming = {'record': item['data'], 'dependents': list(dependents)}
    kind = KINDS[table]
    old = con.execute("""SELECT 1 FROM sync_conflicts WHERE local_entity_uuid=? AND resolution='PENDING'
        AND incoming_data_json=?""", (local_uuid, json.dumps(incoming, ensure_ascii=False, sort_keys=True))).fetchone()
    if not old:
        con.execute("""INSERT INTO sync_conflicts(record_uuid, package_id, entity_type, local_entity_uuid,
            incoming_entity_uuid, local_data_json, incoming_data_json, notes) VALUES(?,?,?,?,?,?,?,?)""",
            (new_uuid(), package_id, kind, local_uuid, item['data']['record_uuid'],
             json.dumps(local_data, ensure_ascii=False, sort_keys=True),
             json.dumps(incoming, ensure_ascii=False, sort_keys=True),
             f'المرجعية: {AUTHORITY[kind]}' if kind in AUTHORITY else None))


def apply(con, package_id, records, files, store, written, package_type, actor, sender):
    counts = {'new': 0, 'updated': 0, 'same': 0, 'kept_local': 0, 'conflicts': 0}
    pending, parked = list(records), {}   # parked: uuid وارد متعارض -> (item, local_uuid, local_data, dependents)
    while pending:
        waiting, progress = [], False
        for item in pending:
            table, data = item['table'], item['data']
            if table not in KINDS:
                raise SyncError(f'جدول غير مسموح: {table}')
            uid = data['record_uuid']
            blocker = next((p for p in parked if p in data.values()), None)
            if blocker:
                parked[blocker][3].append(item)
                progress = True
                continue
            try:
                values = to_local(con, table, data)
            except Missing:
                waiting.append(item)
                continue
            progress = True
            row = find(con, table, uid)
            status = 'IMPORTED'
            # حزمة الإفادات: المرسل لا يفيد ولا يغير إلا تكليفاته
            if package_type == 'REPORT_EXPORT' and not item['stub']:
                owner = None
                if table == 'followup_reports':
                    owner = con.execute('''SELECT u.record_uuid FROM followup_tasks t JOIN users u
                        ON u.user_id=t.assigned_user_id WHERE t.task_id=?''', (values['task_id'],)).fetchone()[0]
                elif table == 'topic_actions':
                    owner = data['created_by']
                elif table == 'followup_tasks' and row:
                    owner = con.execute('SELECT record_uuid FROM users WHERE user_id=?',
                                        (row['assigned_user_id'],)).fetchone()[0]
                if owner and owner != sender:
                    raise SyncError('الإفادة واردة من غير المكلف بالتكليف؛ راجع رمز التكليف المدخل')
            if table == 'followup_reports' and not row:
                other = con.execute('SELECT rowid AS _rid, * FROM followup_reports WHERE task_id=?',
                                    (values['task_id'],)).fetchone()
                if other:
                    parked[uid] = (item, other['record_uuid'], local_portable(con, table, other), [])
                    continue
            pairs = {'topic_classifications': ('topic_id', 'classification_id'),
                     'topic_entities': ('topic_id', 'entity_id'), 'followup_task_entities': ('task_id', 'entity_id')}
            if not row and table in pairs:
                a, b = pairs[table]
                if con.execute(f'SELECT 1 FROM {table} WHERE {a}=? AND {b}=?', (values[a], values[b])).fetchone():
                    counts['same'] += 1
                    continue
            if not row:
                if package_type == 'REPORT_EXPORT' and table == 'followup_tasks':
                    raise SyncError('التكليف الوارد غير معروف على هذا الجهاز؛ راجع الرمزين المدخلين')
                if package_type == 'REPORT_EXPORT' and table in CORE and not item['stub']:
                    raise SyncError('حزمة الإفادات لا تنشئ موضوعات أو تكليفات')
                if table == 'users' and con.execute("SELECT role_code FROM roles WHERE role_id=?",
                                                     (values['role_id'],)).fetchone()[0] == 'SYSTEM_ADMIN':
                    raise SyncError('لا تنشئ الحزم حساب مدير نظام')
                if table == 'attachments':
                    name = data['stored_file_name']
                    if Path(name).name != name or '\\' in name or name in ('', '.', '..'):
                        raise SyncError('اسم مرفق غير آمن')
                    values['relative_path'] = f'attachments/{str(uuid.UUID(uid))}/{name}'
                    target = Path(store) / values['relative_path']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(files[uid])
                    written.append(target.parent)
                insert(con, table, values)
                counts['new'] += 1
            else:
                mine = local_portable(con, table, row)
                local_stub = table in CONTENT and mine[CONTENT[table]] == MASK and not mine['is_visible']
                if mine.get('is_placeholder') and not item['stub']:
                    # وصل الأصل: يحل محل السجل المؤقت، ويحفظ ما كتب فيه في سجل التدقيق
                    if table == 'followup_tasks' and values['topic_id'] != row['topic_id']:
                        conflict(con, package_id, table, uid, item, mine)
                        counts['conflicts'] += 1
                        log_record(con, package_id, table, uid, data, 'REJECTED')
                        continue
                    con.execute('''INSERT INTO audit_logs(record_uuid, origin_device_uuid, user_id, action_code,
                        entity_type, entity_uuid, old_data_json, reason) VALUES(?,?,?,?,?,?,?,?)''',
                        (new_uuid(), device_uuid(con), actor, 'PLACEHOLDER_REPLACED', KINDS[table], uid,
                         json.dumps(mine, ensure_ascii=False), 'وصول السجل الأصلي'))
                    # ما كتبه المستخدم بيده وخالف الأصل لا يستبدل؛ يعرض للحسم
                    typed = [c for c in TYPED.get(table, ()) if mine.get(c) and plain(mine[c]) != plain(data.get(c))
                             and mine[c] != 'بانتظار وصول الأصل'
                             and not (c == 'topic_name' and mine[c].startswith('موضوع ') and row['ref_code']
                                      and row['ref_code'][:4] in mine[c])]
                    if table == 'obstacle_directives':
                        values['is_placeholder'] = None
                    if table == 'topics':       # جهة مستفيدة أدخلت مع الرمز: يحل محلها ما في الأصل
                        if any(r['table'] == 'topic_entities' and r['data'].get('topic_id') == uid for r in records):
                            con.execute('DELETE FROM topic_entities WHERE topic_id=?', (row['topic_id'],))
                    if table == 'obstacle_directives':
                        # جهاز المنشأ ثابت في القاعدة، فيستبدل السجل المؤقت بالأصل (لا تعلق به توابع)
                        record = dict(values, **{c: row[c] for c in typed})
                        con.execute('DELETE FROM obstacle_directives WHERE rowid=?', (row['_rid'],))
                        insert(con, table, record)
                    else:
                        update(con, table, row['_rid'], {k: v for k, v in values.items() if k not in typed})
                    counts['updated'] += 1
                    if typed:
                        conflict(con, package_id, table, uid, item, local_portable(con, table, find(con, table, uid)))
                        counts['conflicts'] += 1
                        log_record(con, package_id, table, uid, data, 'REJECTED')
                    else:
                        log_record(con, package_id, table, uid, data, 'IMPORTED')
                    continue
                if table == 'users':     # حسابات هذا الجهاز لا تغيرها الحزم
                    counts['same'] += 1
                    continue
                if item['stub'] or same(mine, data) or table in APPEND_ONLY:
                    counts['same'] += 1
                    if not item['stub'] and table not in APPEND_ONLY:
                        note_equivalent(con, table, uid, data)
                else:
                    known = lineage(con, uid)
                    newer = matches(con, uid, mine, item['lineage'])
                    older = digest(data) in known
                    # عودة إلى حالة سابقة (كإلغاء إفادة): الإصدار الأعلى هو الأحدث
                    if newer and older and (data.get('version_number') or 0) > (mine.get('version_number') or 0):
                        older = False
                    # حزمة متأخرة: سبق أن وصل من الجهاز نفسه إصدار أعلى لهذا السجل
                    if superseded(con, package_id, uid, data):
                        newer, older = False, True
                if item['stub'] or same(mine, data) or table in APPEND_ONLY:
                    pass
                elif local_stub or (newer and not older and (table in UPDATABLE[package_type] or (
                        table == 'followup_tasks' and package_type == 'REPORT_EXPORT'
                        and {k for k in data if k not in NOHASH and data[k] != mine.get(k)} <= PROGRESS))):
                    update(con, table, row['_rid'], values)
                    counts['updated'] += 1
                elif older and not newer:
                    counts['kept_local'] += 1
                    continue
                else:
                    conflict(con, package_id, table, uid, item, mine)
                    counts['conflicts'] += 1
                    status = 'REJECTED'
            if not item['stub']:
                log_record(con, package_id, table, uid, data, status)
                if status == 'IMPORTED' and table not in APPEND_ONLY:
                    note_equivalent(con, table, uid, data)
        if waiting and not progress:
            raise SyncError(f'ارتباطات غير مكتملة في الحزمة ({len(waiting)} سجل)')
        pending = waiting
    for item, local_uuid, local_data, dependents in parked.values():
        conflict(con, package_id, 'followup_reports', local_uuid, item, local_data, dependents)
        for d in dependents:   # تحفظ ملفات التوابع حتى الحسم
            uid = d['data']['record_uuid']
            if d['table'] == 'attachments':
                target = Path(store) / 'conflicts' / str(uuid.UUID(uid))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(files[uid])
                written.append(target)
        counts['conflicts'] += 1
    return counts


def _run_import(con, path, actor_uuid, store, key, commit, detail=None):
    ensure(con)
    manifest, records, files = read_package(path, key)
    unknown = sorted({f"{r['table']}.{c}" for r in records if r['table'] in KINDS
                      for c in set(r['data']) - set(columns(con, r['table']))})
    if unknown:      # لا يتجاهل شيء: ترفض الحزمة كاملة كي لا تفقد بيانات
        raise SyncError(f"أعمدة غير معروفة في الحزمة: {unknown}. الحزمة صادرة من إصدار أحدث "
                        f"({manifest.get('app_version') or 'غير مذكور'}) وهذا الجهاز على الإصدار {APP_VERSION}؛ "
                        'حدّث البرنامج على هذا الجهاز ثم أعد الاستيراد. لم يتغير شيء.')
    me = device_uuid(con)
    actor = user_id(con, actor_uuid)
    if not has_permission(con, actor, 'SYNC_IMPORT') or (commit and not has_permission(con, actor, 'SYNC_APPROVE')):
        raise SyncError('لا توجد صلاحية للاستيراد')
    if manifest['target_device'] not in (None, me):
        raise SyncError('الحزمة موجهة لجهاز آخر')
    # المرسل معرف على هذا الجهاز مسبقاً وله صلاحية هذا النوع
    known = find(con, 'users', manifest['created_by'])
    if not known or not has_permission(con, known['user_id'], EXPORT_PERMISSION.get(manifest['package_type'], '')):
        raise SyncError('مرسل الحزمة غير معروف أو لا يملك صلاحية هذا النوع')
    roles = {r[0] for r in con.execute("""SELECT r.role_code FROM user_roles ur JOIN roles r USING(role_id)
        WHERE ur.user_id=?""", (actor,))}
    if roles == {'FOLLOWUP_MEMBER'} and manifest['package_type'] != 'TASK_EXPORT':
        raise SyncError('المتابع يستورد حزم التكليفات فقط')
    if con.execute('SELECT 1 FROM sync_packages WHERE package_uuid=?', (manifest['package_uuid'],)).fetchone():
        raise SyncError('سبق تطبيق هذه الحزمة')
    written = []
    preview_store = Path(store) / f'.preview-{new_uuid()}'
    con.execute('BEGIN IMMEDIATE')
    try:
        pid = con.execute("""INSERT INTO sync_packages(package_uuid, package_type_id, source_device_uuid,
            target_device_uuid, sync_status_id, file_name, file_hash, created_by, approved_by, approved_at,
            imported_at, schema_version, previous_package_uuid) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (manifest['package_uuid'],
             code_id(con, 'sync_package_types', manifest['package_type'], 'type_code', 'package_type_id'),
             manifest['source_device'], manifest['target_device'], code_id(con, 'sync_statuses', 'IMPORTED'),
             Path(path).name, hashlib.sha256(Path(path).read_bytes()).hexdigest(), actor, actor, now(), now(),
             manifest['schema_version'], manifest['previous_package_uuid'])).lastrowid
        after = detail(con, records) if detail else None
        counts = apply(con, pid, records, files, store if commit else preview_store, written,
                       manifest['package_type'], actor, manifest['created_by'])
        sender = find(con, 'users', manifest['created_by'])
        if not sender:
            raise SyncError('مرسل الحزمة غير معرف فيها')
        con.execute('UPDATE sync_packages SET created_by=? WHERE package_id=?', (sender['user_id'], pid))
        if after:
            counts.update(after(pid, sender))   # يقرأ داخل المعاملة قبل التراجع
        con.execute('COMMIT' if commit else 'ROLLBACK')
    except BaseException as e:
        con.execute('ROLLBACK')
        for p in written:
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
        if isinstance(e, sqlite3.Error):
            raise SyncError(f'رفضت القاعدة الحزمة كاملة: {e}') from e
        raise
    finally:
        shutil.rmtree(preview_store, ignore_errors=True)
    return counts


def inspect_package(con, path, actor_uuid, store, key, detail=None):
    """ملخص ما سيحدث دون تغيير القاعدة."""
    return _run_import(con, path, actor_uuid, store, key, commit=False, detail=detail)


def import_package(con, path, actor_uuid, store, key):
    return _run_import(con, path, actor_uuid, store, key, commit=True)


def allowed_choices(con, c, actor):
    """الحسم لمن يستورد الحزمة على جهازه، أياً كان دوره، متى ملك اعتماد المزامنة."""
    if not has_permission(con, actor, 'SYNC_APPROVE'):
        return set()
    choices = {'KEEP_LOCAL', 'TAKE_INCOMING', 'MANUAL'}
    if json.loads(c['incoming_data_json'])['dependents']:
        choices = {'KEEP_LOCAL'}
    return choices


def resolve_conflict(con, conflict_uuid, resolution, actor_uuid, values=None):
    """KEEP_LOCAL أو TAKE_INCOMING أو MANUAL (قيم يحررها المستخدم). تثبت القيمة المختارة مباشرة."""
    if resolution not in ('KEEP_LOCAL', 'TAKE_INCOMING', 'MANUAL'):
        raise SyncError('قرار غير مدعوم')
    actor = user_id(con, actor_uuid)
    con.execute('BEGIN IMMEDIATE')
    try:
        c = con.execute("SELECT * FROM sync_conflicts WHERE record_uuid=? AND resolution='PENDING'",
                        (conflict_uuid,)).fetchone()
        if not c:
            raise SyncError('الاختلاف غير موجود أو محسوم')
        incoming = json.loads(c['incoming_data_json'])
        if incoming['dependents'] and resolution != 'KEEP_LOCAL':
            raise SyncError('للإفادة الواردة توابع: تدمج يدوياً')
        if resolution not in allowed_choices(con, c, actor):
            raise SyncError('لا توجد صلاحية لحسم الاختلاف')
        table = next(t for t, k in KINDS.items() if k == c['entity_type'])
        row = find(con, table, c['local_entity_uuid'])
        same_record = c['local_entity_uuid'] == c['incoming_entity_uuid']
        if resolution == 'TAKE_INCOMING':
            data = dict(incoming['record'])
            if not same_record:
                data = {k: v for k, v in data.items() if k in ('report_content', 'execution_percentage')}
            update(con, table, row['_rid'], to_local(con, table, data))
        elif resolution == 'MANUAL':
            edited = {}
            for k, v in (values or {}).items():
                if k not in EDITABLE or k not in row.keys():
                    raise SyncError('حقل لا يحرر عند الحسم')
                v = str(v or '').strip()
                if not v and k in REQUIRED:
                    raise SyncError('لا تترك القيمة فارغة')
                if len(v) > 5000:
                    raise SyncError('النص أطول من المسموح')
                edited[k] = v or None
            if not edited:
                raise SyncError('لا توجد قيمة محررة')
            update(con, table, row['_rid'], edited)
        # ترتفع النسخة فوق الطرفين، فلا يعد القرار متأخراً عند الطرف الآخر
        if 'version_number' in row.keys():
            current = find(con, table, c['local_entity_uuid'])['version_number']
            top = max(current, row['version_number'] + 1, (incoming['record'].get('version_number') or 1) + 1)
            if top > current:
                con.execute(f'UPDATE {table} SET version_number=? WHERE rowid=?', (top, row['_rid']))
        # تسجيل أننا اطلعنا على النسخة الواردة، ليقبل الطرف الآخر القرار دون تعارض جديد
        if same_record:
            con.execute("""UPDATE sync_records SET record_status_id=? WHERE source_record_uuid=? AND record_hash=?""",
                        (code_id(con, 'sync_record_statuses', 'IMPORTED'), c['local_entity_uuid'],
                         digest(incoming['record'])))
        current = local_portable(con, table, find(con, table, c['local_entity_uuid']))
        con.execute("""UPDATE sync_conflicts SET resolution=?, resolved_data_json=?, resolved_by=?, resolved_at=?
            WHERE conflict_id=?""", (resolution, json.dumps(current, ensure_ascii=False, sort_keys=True),
                                     actor, now(), c['conflict_id']))
        con.execute('COMMIT')
    except BaseException:
        con.execute('ROLLBACK')
        raise
