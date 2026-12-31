"""اختبار من طرف إلى طرف بين ثلاثة أجهزة. التشغيل: python test_sync_prototype.py schema_v1_6.sql"""
import hashlib, json, shutil, sqlite3, sys, tempfile, zipfile
from pathlib import Path
import sync_prototype as sp

SCHEMA = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('general_manager_followup_schema_v1_6.sql'))
ROOT = Path(tempfile.mkdtemp())
KEY = b'test-shared-key'
passed, failed = [], []


def check(name, condition):
    (passed if condition else failed).append(name)
    print('PASS' if condition else 'FAIL', name)


def refused(name, fn, text=''):
    try:
        fn()
        check(name, False)
    except sp.SyncError as e:
        check(name, text in str(e))


class Device:
    def __init__(self, name):
        self.dir = ROOT / name
        (self.dir / 'files').mkdir(parents=True)
        (self.dir / 'out').mkdir()
        raw = sqlite3.connect(self.dir / 'db.sqlite')
        raw.executescript(SCHEMA.read_text(encoding='utf-8'))
        raw.close()
        self.db = sp.connect(self.dir / 'db.sqlite')
        self.id = sp.init_device(self.db, name)
        self.files = self.dir / 'files'

    def one(self, sql, *args):
        row = self.db.execute(sql, args).fetchone()
        return row[0] if row else None

    def add(self, table, **values):
        cols = sp.columns(self.db, table)
        if 'record_uuid' in cols:
            values.setdefault('record_uuid', sp.new_uuid())
        if 'origin_device_uuid' in cols:
            values.setdefault('origin_device_uuid', self.id)
        rowid = self.db.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' * len(values))})",
                                list(values.values())).lastrowid
        return rowid, values.get('record_uuid')

    def rid(self, table, uid):
        return self.one(f'SELECT rowid FROM {table} WHERE record_uuid=?', uid)

    def send(self, to, kind, roots, user, actor, **kw):
        return sp.export_package(self.db, kind, roots, to.id, user, actor, self.dir / 'out', self.files, KEY, **kw)

    def take(self, path, actor):
        return sp.import_package(self.db, path, actor, self.files, KEY)


spec, lead, member = Device('specialist'), Device('lead'), Device('member')

# المستخدمون: يعرف كل جهاز حسابه المحلي ومن يتبادل معه
people = {'spec': (sp.new_uuid(), 'SPECIALIST'), 'lead': (sp.new_uuid(), 'FOLLOWUP_LEAD'),
          'member': (sp.new_uuid(), 'FOLLOWUP_MEMBER')}
for device in (spec, lead, member):
    for name, (uid, role) in people.items():
        device.add('users', record_uuid=uid, username=name, display_name=name,
                   role_id=device.one('SELECT role_id FROM roles WHERE role_code=?', role))
S, L, M = (people[k][0] for k in ('spec', 'lead', 'member'))


def status(device, table, code):
    return device.one(f'SELECT status_id FROM {table} WHERE status_code=?', code)


# 1-3: المختص ينشئ موضوعاً وتوجيهين أحدهما محجوب ويرسلهما
sid = spec.rid('users', S)
_, entity = spec.add('entities', entity_name='الشؤون المالية')
topic_id, topic = spec.add('topics', topic_date='2026-12-22', topic_name='موضوع', topic_content='المضمون',
                           topic_status_id=status(spec, 'topic_statuses', 'IN_FOLLOWUP'), created_by=sid)
resp_id, resp = spec.add('director_responses', topic_id=topic_id, response_date='2026-12-22', response_type_id=1,
                         response_content='توجيه ظاهر', recorded_by=sid)
_, secret = spec.add('director_responses', topic_id=topic_id, response_date='2026-12-22', response_type_id=1,
                     response_content='سر المدير', recorded_by=sid, is_visible=0)
p1 = spec.send(lead, 'TOPIC_EXPORT', [('topics', topic)], L, S)
preview = sp.inspect_package(lead.db, p1, L, lead.files, KEY)
check('المعاينة لا تغير القاعدة', preview['new'] > 0 and lead.one('SELECT count(*) FROM topics') == 0)
lead.take(p1, L)
check('وصل الموضوع والتوجيهان لرئيس الفريق', lead.one('SELECT count(*) FROM director_responses') == 2)
refused('رفض إعادة تطبيق الحزمة نفسها', lambda: lead.take(p1, L), 'سبق')
refused('رفض حزمة موجهة لجهاز آخر', lambda: member.take(p1, M), 'جهاز آخر')

# 4-6: رئيس الفريق يوزع تكليفاً مع مرفق ظاهر وآخر محجوب
lid = lead.rid('users', L)
task_id, task = lead.add('followup_tasks', topic_id=lead.rid('topics', topic), response_id=lead.rid('director_responses', secret),
                         assigned_user_id=lead.rid('users', M), assigned_entity_id=lead.rid('entities', entity) or
                         lead.add('entities', entity_name='الأرشيف')[0], task_content='نفذ المطلوب',
                         task_status_id=status(lead, 'task_statuses', 'NEW'), created_by=lid)


def attach(device, name, text, **link):
    uid = sp.new_uuid()
    rel = f'attachments/{uid}/{name}'
    (device.files / rel).parent.mkdir(parents=True)
    (device.files / rel).write_bytes(text)
    device.add('attachments', record_uuid=uid, display_name=name, stored_file_name=name, relative_path=rel,
               sha256_hash=hashlib.sha256(text).hexdigest(),
               attachment_status_id=status(device, 'attachment_statuses', 'LOCAL'), **link)
    return uid


attach(lead, 'open.txt', b'open', task_id=task_id, uploaded_by=lid)
attach(lead, 'hidden.txt', b'TOP-SECRET-FILE', task_id=task_id, uploaded_by=lid, is_visible=0)
p2 = lead.send(member, 'TASK_EXPORT', [('followup_tasks', task)], M, L)
with zipfile.ZipFile(p2) as z:
    blob = b''.join(z.read(n) for n in z.namelist())
check('المحجوب لا يدخل حزمة المتابع', 'سر المدير'.encode() not in blob and b'TOP-SECRET-FILE' not in blob
      and b'hidden.txt' not in blob)
member.take(p2, M)
check('استلم المتابع التكليف والمرفق الظاهر', member.one('SELECT count(*) FROM followup_tasks') == 1
      and member.one('SELECT count(*) FROM attachments') == 1)


# 7-9: المتابع يسجل إفادة وعائقاً ويعيدها
def report(device, task_uuid, actor, text):
    who = device.rid('users', actor)
    return device.add('followup_reports', task_id=device.rid('followup_tasks', task_uuid), report_content=text,
                      report_status_id=status(device, 'report_statuses', 'SUBMITTED'), submitted_by=who)


mid = member.rid('users', M)
_, rep = report(member, task, M, 'أنجزت النصف')
member.add('obstacles', topic_id=member.rid('topics', topic), task_id=member.rid('followup_tasks', task),
           obstacle_content='عائق', obstacle_status_id=status(member, 'obstacle_statuses', 'NEW'), reported_by=mid)
attach(member, 'proof.txt', b'proof', report_id=member.rid('followup_reports', rep), uploaded_by=mid)
p3 = member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M)
r = lead.take(p3, L)
check('وصلت الإفادة والعائق والمرفق دون اختلاف', r['conflicts'] == 0 and lead.one('SELECT count(*) FROM followup_reports') == 1
      and lead.one('SELECT count(*) FROM obstacles') == 1 and lead.one('SELECT count(*) FROM attachments') == 3)
check('لم يستبدل النص المخفي بالقناع', lead.one('SELECT response_content FROM director_responses WHERE record_uuid=?', secret) == 'سر المدير')

# 10-12: قبول الإفادة ورفعها للمختص
lead.db.execute('UPDATE followup_reports SET report_status_id=? WHERE record_uuid=?',
                (status(lead, 'report_statuses', 'ACCEPTED'), rep))
p4 = lead.send(spec, 'SPECIALIST_EXPORT', [('followup_tasks', task)], S, L)
r = spec.take(p4, S)
check('وصلت الإفادة المقبولة للمختص', r['conflicts'] == 0 and spec.one('SELECT count(*) FROM followup_reports') == 1)

# تحديث عادي: القبول يعود للمتابع، مع حزمة سابقة ضائعة لم تستورد
lead.send(member, 'TASK_EXPORT', [('followup_tasks', task)], M, L)          # ضائعة
p5 = lead.send(member, 'TASK_EXPORT', [('followup_tasks', task)], M, L)
r = member.take(p5, M)
check('التحديث يطبق رغم ضياع حزمة سابقة', r['conflicts'] == 0 and member.one(
    'SELECT report_status_id FROM followup_reports') == status(member, 'report_statuses', 'ACCEPTED'))


# اختلاف: تعديل نص التكليف على الجهازين
def set_task(device, text):
    device.db.execute('UPDATE followup_tasks SET task_content=? WHERE record_uuid=?', (text, task))


def task_text(device):
    return device.one('SELECT task_content FROM followup_tasks WHERE record_uuid=?', task)


set_task(lead, 'نص رئيس الفريق')
set_task(member, 'نص المتابع')
r = lead.take(member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M), L)
check('الاختلاف يحفظ ولا يستبدل المحلي', r['conflicts'] == 1 and task_text(lead) == 'نص رئيس الفريق')
cid = lead.one("SELECT record_uuid FROM sync_conflicts WHERE resolution='PENDING'")
refused('قرار غير معروف يرفض', lambda: sp.resolve_conflict(lead.db, cid, 'AUTO', S), 'غير مدعوم')
sp.resolve_conflict(lead.db, cid, 'KEEP_LOCAL', S)
r = member.take(lead.send(member, 'TASK_EXPORT', [('followup_tasks', task)], M, L), M)
check('النسخة المحسومة تصل دون اختلاف جديد', r['conflicts'] == 0 and task_text(member) == 'نص رئيس الفريق')

# حزمة قديمة تصل متأخرة
old = member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M)
set_task(lead, 'نص أحدث')
r = lead.take(old, L)
check('الحزمة القديمة لا تعيد النص السابق', r['conflicts'] == 0 and task_text(lead) == 'نص أحدث')

# إفادتان لتكليف واحد بمعرفين مختلفين
_, task2 = lead.add('followup_tasks', topic_id=lead.rid('topics', topic), response_id=lead.rid('director_responses', resp),
                    assigned_user_id=lead.rid('users', M), assigned_entity_id=1, task_content='ثان',
                    task_status_id=status(lead, 'task_statuses', 'NEW'), created_by=lid)
member.take(lead.send(member, 'TASK_EXPORT', [('followup_tasks', task2)], M, L), M)
report(lead, task2, L, 'إفادة رئيس الفريق')
_, mine = report(member, task2, M, 'إفادة المتابع')
attach(member, 'two.txt', b'two', report_id=member.rid('followup_reports', mine), uploaded_by=mid)
r = lead.take(member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task2)], L, M), L)
saved = lead.one("SELECT incoming_data_json FROM sync_conflicts WHERE resolution='PENDING' AND entity_type='report'")
check('الإفادة الثانية وتوابعها تحفظ كاختلاف', r['conflicts'] == 1 and 'إفادة المتابع' in saved and 'two.txt' in saved)

# موضوع أولي لدى رئيس الفريق ثم توحيده لدى المختص
ptopic_id, ptopic = lead.add('topics', definition_status='PROVISIONAL', topic_date='2026-12-22', topic_name='أولي',
                             topic_content='تعريف أولي', topic_status_id=status(lead, 'topic_statuses', 'IN_FOLLOWUP'),
                             created_by=lid)
_, ptask = lead.add('followup_tasks', topic_id=ptopic_id, issued_on_provisional=1, assigned_user_id=lead.rid('users', M),
                    assigned_entity_id=1, task_content='تكليف أولي', task_status_id=status(lead, 'task_statuses', 'NEW'),
                    created_by=lid)
r = spec.take(lead.send(spec, 'SPECIALIST_EXPORT', [('followup_tasks', ptask)], S, L), S)
check('الموضوع الأولي وتكليفه يصلان للمختص', r['conflicts'] == 0 and spec.rid('topics', ptopic) is not None)
spec.db.execute('UPDATE topics SET merged_into_topic_id=? WHERE record_uuid=?', (spec.rid('topics', topic), ptopic))
r = lead.take(spec.send(lead, 'TOPIC_EXPORT', [('topics', ptopic)], L, S), L)
check('دمج المختص يصل لرئيس الفريق دون نقل التكليف', r['conflicts'] == 0 and lead.one(
    'SELECT merged_into_topic_id FROM topics WHERE record_uuid=?', ptopic) == lead.rid('topics', topic)
    and lead.one('SELECT topic_id FROM followup_tasks WHERE record_uuid=?', ptask) == ptopic_id)

# الذرية والسلامة
_, task3 = lead.add('followup_tasks', topic_id=lead.rid('topics', topic), response_id=lead.rid('director_responses', resp),
                    assigned_user_id=lead.rid('users', M), assigned_entity_id=1, task_content='ثالث',
                    task_status_id=status(lead, 'task_statuses', 'NEW'), created_by=lid)
attach(lead, 'three.txt', b'three', task_id=lead.rid('followup_tasks', task3), uploaded_by=lid)
good = lead.send(member, 'TASK_EXPORT', [('followup_tasks', task3)], M, L)


def tamper(change, sign=True):
    """يعيد بناء الحزمة بعد العبث بها (مع توقيع صحيح لاختبار بقية الفحوص)."""
    import hmac
    with zipfile.ZipFile(good) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    change(parts)
    if sign:
        parts['signature'] = hmac.new(KEY, parts['manifest.json'], 'sha256').hexdigest().encode()
    path = ROOT / f'bad-{sp.new_uuid()}.zip'
    with zipfile.ZipFile(path, 'w') as z:
        for n, v in parts.items():
            z.writestr(n, v)
    return path


def bad_row(parts):
    records = json.loads(parts['data.json'])
    for x in records:
        if x['table'] == 'attachments':
            x['data']['file_size'] = -1      # تخالف قيداً في القاعدة بعد إدخال سجلات سليمة
    parts['data.json'] = json.dumps(records, ensure_ascii=False, sort_keys=True).encode()
    manifest = json.loads(parts['manifest.json'])
    manifest['data_sha256'] = hashlib.sha256(parts['data.json']).hexdigest()
    parts['manifest.json'] = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()


def change_file(parts):
    for n in parts:
        if n.startswith('attachments/'):
            parts[n] = b'THREE'


def change_manifest(parts):
    parts['manifest.json'] = parts['manifest.json'].replace(b'TASK_EXPORT', b'TOPIC_EXPORT')


def snapshot():
    return (member.one('SELECT count(*) FROM followup_tasks'), member.one('SELECT count(*) FROM sync_packages'),
            sorted(str(p) for p in member.files.rglob('*')))


before = snapshot()
refused('رفض مرفق معبوث به', lambda: member.take(tamper(change_file), M), 'بصمة')
refused('رفض حزمة بتوقيع غير صحيح', lambda: member.take(tamper(change_manifest, sign=False), M), 'توقيع')
refused('سجل مرفوض يلغي الحزمة كلها', lambda: member.take(tamper(bad_row), M), 'كاملة')
check('لا أثر جزئي بعد الرفض', snapshot() == before)
member.take(good, M)
check('الحزمة السليمة تطبق بعد ذلك', member.one('SELECT count(*) FROM followup_tasks') == 3)
refused('المتابع لا يصدر تكليفات', lambda: member.send(lead, 'TASK_EXPORT', [('followup_tasks', task)], L, M), 'صلاحية')
for d in (spec, lead, member):
    check(f'سلامة قاعدة {d.dir.name}', d.one('PRAGMA integrity_check') == 'ok' and d.one('PRAGMA foreign_key_check') is None)
    d.db.close()

print(f'\nالإجمالي: {len(passed) + len(failed)} | PASS: {len(passed)} | FAIL: {len(failed)}')
shutil.rmtree(ROOT)
sys.exit(1 if failed else 0)
