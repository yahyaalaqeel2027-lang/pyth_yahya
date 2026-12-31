"""اختبار الإدخال والرمز المختصر والمزامنة المتأخرة. التشغيل: python test_app_service.py"""
import shutil, sqlite3, sys, tempfile, zipfile
from pathlib import Path
import sync_prototype as sp
import app_service as app

HERE = Path(__file__).parent
SCHEMA = HERE / 'general_manager_followup_schema_v1_6.sql'
ROOT, KEY = Path(tempfile.mkdtemp()), b'test-shared-key'
passed, failed = [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print('PASS' if ok else 'FAIL', name)


def refused(name, fn):
    try:
        fn()
        check(name, False)
    except (app.AppError, sp.SyncError, sqlite3.IntegrityError):
        check(name, True)


class Device:
    def __init__(self, name):
        self.dir = ROOT / name
        (self.dir / 'out').mkdir(parents=True)
        raw = sqlite3.connect(self.dir / 'db.sqlite')
        raw.executescript(SCHEMA.read_text(encoding='utf-8'))
        raw.close()
        self.db = sp.connect(self.dir / 'db.sqlite')
        self.id = sp.init_device(self.db, name)

    def one(self, sql, *a):
        return app.one(self.db, sql, *a)

    def send(self, to, kind, roots, user, actor):
        return sp.export_package(self.db, kind, roots, to.id, user, actor, self.dir / 'out', self.dir, KEY)

    def take(self, path, actor):
        return sp.import_package(self.db, path, actor, self.dir, KEY)


spec, lead, member = Device('specialist'), Device('lead'), Device('member')
people = {'spec': 'SPECIALIST', 'lead': 'FOLLOWUP_LEAD', 'member': 'FOLLOWUP_MEMBER'}
ids = {n: sp.new_uuid() for n in people}
for d in (spec, lead, member):
    for n, role in people.items():
        app.insert(d.db, 'users', record_uuid=ids[n], username=n, display_name=n,
                   role_id=d.one('SELECT role_id FROM roles WHERE role_code=?', role))
S, L, M = ids['spec'], ids['lead'], ids['member']

# الدخول
app.set_password(member.db, None, 'member', 'StrongPass-1')
check('دخول بكلمة مرور صحيحة', app.login(member.db, 'member', 'StrongPass-1') == M)
refused('كلمة مرور خاطئة مرفوضة', lambda: app.login(member.db, 'member', 'wrong-pass'))
refused('حساب دون كلمة مرور لا يدخل', lambda: app.login(member.db, 'lead', ''))

# الرمز
code = app.new_code()
check('الرمز يقبل الشرطات والأحرف الصغيرة', app.read_code(app.pretty(code).lower()) == code)
errors = 0
for i in range(len(code)):
    for c in app.ALPHABET:
        if c != code[i]:
            try:
                app.read_code(code[:i] + c + code[i + 1:])
                errors += 1
            except app.AppError:
                pass
check('أي خطأ في خانة واحدة يكتشف', errors == 0)

# المختص ينشئ موضوعاً ويبلغ رمزه؛ رئيس الفريق يدخله قبل وصول الحزمة
topic, tcode = app.create_topic(spec.db, S, 'احتياج الفروع', 'المضمون المعتمد', on_date='2026-10-15')
check('تاريخ الموضوع اليدوي يحفظ كما أدخل', app.one(spec.db, 'SELECT topic_date FROM topics WHERE topic_id=(SELECT topic_id FROM topics ORDER BY topic_id DESC LIMIT 1)') == '2026-10-15')
lead_topic = app.enter_topic_code(lead.db, L, app.pretty(tcode), 'احتياج (مبدئي)')
check('رمز الموضوع يعطي المعرف نفسه', lead_topic == topic)
(task, _, kcode), = app.create_tasks(lead.db, L, topic, [M], 'ارفع كشف الاحتياج', urgent=True, due='2026-12-30', issued_date='2026-11-02')
check('تكليف عاجل دون جهة ولا توجيه', lead.one('SELECT is_urgent FROM followup_tasks') == 1)
# حساب متابع آخر يحاول إدخال الكود ذاته؛ يجب رفضه قبل أن يفتح التكليف.
other = app.uuid_of('user','other-member')
app.insert(lead.db, 'users', record_uuid=other, username='other-unauthorized', display_name='متابع آخر', role_id=lead.one('SELECT role_id FROM roles WHERE role_code=?','FOLLOWUP_MEMBER'))
refused('رفض استقبال التكليف من متابع غير مسند إليه', lambda: app.enter_task_code(lead.db, other, tcode, kcode))
check('تاريخ إنشاء التكليف موجود', bool(lead.one('SELECT created_at FROM followup_tasks WHERE task_id=(SELECT task_id FROM followup_tasks LIMIT 1)')))
check('تاريخ التكليف اليدوي يحفظ', lead.one('SELECT issued_date FROM followup_tasks WHERE task_id=(SELECT task_id FROM followup_tasks LIMIT 1)') == '2026-11-02')
check('رقم الموضوع التسلسلي يبدأ برقم', str(spec.one('SELECT topic_number FROM topics WHERE record_uuid=?',topic)).isdigit())

# المتابع بعيد: يدخل الرمزين ويقدم إفادته
wrong = 0
for _ in range(20000):
    try:
        app.read_code(kcode, app.new_code())
        wrong += 1
    except app.AppError:
        pass
check('رمز تكليف مع موضوع آخر يرفض (أقل من 0.3% قبول)', wrong < 60)
other_topic = app.new_code()
while True:
    try:
        app.read_code(kcode, other_topic)
        other_topic = app.new_code()
    except app.AppError:
        break
refused('الإدخال بموضوع خاطئ مرفوض', lambda: app.enter_task_code(member.db, M, other_topic, kcode))
mtask = app.enter_task_code(member.db, M, app.pretty(tcode), app.pretty(kcode), 'بلغني: كشف الاحتياج')
check('المتابع يحصل على معرف التكليف نفسه', mtask == task)
check('إعادة إدخال الرمز لا تكرر السجل', app.enter_task_code(member.db, M, tcode, kcode) == task
      and member.one('SELECT count(*) FROM followup_tasks') == 1)
report = app.save_report(member.db, M, task, 'أنجزت نصف الكشف', 50, obstacle='بيانات فرع متأخرة', report_date='2026-11-03', obstacle_date='2026-11-04')
proof = ROOT / 'proof.txt'
proof.write_text('proof')
app.add_attachment(member.db, M, 'followup_reports', report, proof, member.dir)

# مزامنة متأخرة: الإفادة تصل رئيس الفريق دون تغيير أصل التكليف
r = lead.take(member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M), L)
check('الإفادة ترتبط بالتكليف الأصلي دون اختلاف', r['conflicts'] == 0
      and lead.one('SELECT count(*) FROM followup_reports') == 1)
check('السجل المؤقت لا يغير نص رئيس الفريق', lead.one('SELECT task_content FROM followup_tasks') == 'ارفع كشف الاحتياج')

# الأصل يصل المتابع فيحل محل المؤقت
r = member.take(lead.send(member, 'TASK_EXPORT', [('followup_tasks', task)], M, L), M)
check('الأصل يحل محل السجل المؤقت', r['conflicts'] == 0
      and member.one('SELECT task_content FROM followup_tasks') == 'ارفع كشف الاحتياج'
      and member.one('SELECT is_placeholder FROM followup_tasks') == 0
      and member.one('SELECT is_urgent FROM followup_tasks') == 1)
check('تاريخ الإفادة اليدوي يحفظ', member.one('SELECT report_date FROM followup_reports WHERE report_id=(SELECT report_id FROM followup_reports LIMIT 1)') == '2026-11-03')
check('تاريخ العائق اليدوي يحفظ', member.one('SELECT obstacle_date FROM obstacles WHERE obstacle_id=(SELECT obstacle_id FROM obstacles LIMIT 1)') == '2026-11-04')
check('الإفادة والعائق باقيان', member.one('SELECT count(*) FROM followup_reports') == 1
      and member.one('SELECT count(*) FROM obstacles') == 1)
check('ما كتب في المؤقت محفوظ في التدقيق', 'بلغني' in member.one(
    "SELECT old_data_json FROM audit_logs WHERE action_code='PLACEHOLDER_REPLACED' AND entity_type='task'"))

# المختص يرسل الموضوع المعتمد لرئيس الفريق
r = lead.take(spec.send(lead, 'TOPIC_EXPORT', [('topics', topic)], L, S), L)
check('اسم مبدئي مكتوب يخالف الأصل يعرض للحسم', r['conflicts'] == 1
      and lead.one('SELECT topic_content FROM topics') == 'المضمون المعتمد'
      and lead.one('SELECT topic_name FROM topics') == 'احتياج (مبدئي)'
      and lead.one('SELECT definition_status FROM topics') == 'APPROVED')
sp.resolve_conflict(lead.db, lead.one("SELECT record_uuid FROM sync_conflicts WHERE resolution='PENDING'"), 'TAKE_INCOMING', L)
check('اعتماد الوارد يثبت اسم الأصل', lead.one('SELECT topic_name FROM topics') != 'احتياج (مبدئي)')

# التصحيح دون مراجعة
app.save_report(member.db, M, task, 'اكتمل الكشف', 100)
r = lead.take(member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M), L)
check('التصحيح يصل دون اختلاف', r['conflicts'] == 0 and lead.one('SELECT report_content FROM followup_reports') == 'اكتمل الكشف')
check('الإفادة بنسبة 100 تكمل التكليف دون مراجعة', lead.one("""SELECT s.status_code FROM followup_tasks t
    JOIN task_statuses s ON s.status_id=t.task_status_id""") == 'COMPLETED')

# الإدخال المتعدد والبحث
e1 = app.insert(lead.db, 'entities', entity_name='الشؤون المالية')[1]
e2 = app.insert(lead.db, 'entities', entity_name='المخازن')[1]
made = app.create_tasks(lead.db, L, topic, [M, L], 'إعداد مذكرة', entities=[e1, e2])
check('مكلفان وجهتان: تكليفان وأربعة روابط', len(made) == 2 and lead.one(
    "SELECT count(*) FROM followup_task_entities te JOIN followup_tasks t USING(task_id) WHERE task_content='إعداد مذكرة'") == 4)
app.cancel_task(lead.db, L, made[1][0])
check('التراجع يلغي ولا يحذف', lead.one('SELECT count(*) FROM followup_tasks') == 3)
r = member.take(lead.send(member, 'TASK_EXPORT', [('followup_tasks', made[0][0])], M, L), M)
check('تعدد الجهات ينتقل', r['conflicts'] == 0 and member.one('SELECT count(*) FROM followup_task_entities') == 3)
check('البحث يتجاهل الهمزات', any(x['kind'] == 'task' for x in app.search(lead.db, L, 'اعداد مذكره')))
(secret, _, _), = app.create_tasks(lead.db, L, topic, [M], 'تكليف محجوب', visible=False)
check('البحث يحترم الحجب', not app.search(lead.db, M, 'محجوب') and app.search(lead.db, L, 'محجوب'))
refused('المتابع لا ينشئ تكليفاً', lambda: app.create_tasks(lead.db, M, topic, [M], 'x'))

# حماية الاستيراد
good = member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M)
refused('الاستيراد دون مفتاح مرفوض', lambda: sp.import_package(lead.db, good, L, lead.dir, None))
lead.db.execute('UPDATE users SET is_active=0 WHERE record_uuid=?', (M,))
refused('مرسل معطل مرفوض', lambda: lead.take(good, L))
lead.db.execute('UPDATE users SET is_active=1 WHERE record_uuid=?', (M,))
member.db.execute("UPDATE users SET display_name='اسم مزيف' WHERE record_uuid=?", (L,))
lead.take(member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M), L)
check('الحزمة لا تغير حسابات المستقبل', lead.one('SELECT display_name FROM users WHERE record_uuid=?', L) == 'lead')

# تكليف لا يعرفه رئيس الفريق (رمزان خاطئان مر من التحقق) لا يدخل قاعدته
ghost_topic = app.new_code()
ghost = app.enter_task_code(member.db, M, ghost_topic, app.new_code(ghost_topic))
app.save_report(member.db, M, ghost, 'إفادة على رمز مجهول', 10)
refused('إفادة على تكليف مجهول مرفوضة', lambda: lead.take(
    member.send(lead, 'REPORT_EXPORT', [('followup_tasks', ghost)], L, M), L))

# الإصلاحات الأمنية
other = sp.new_uuid()
for d in (lead, member):
    app.insert(d.db, 'users', record_uuid=other, username='other', display_name='other',
               role_id=d.one("SELECT role_id FROM roles WHERE role_code='FOLLOWUP_MEMBER'"))
(t2, _, k2), = app.create_tasks(lead.db, L, topic, [M], 'تكليف يخص المتابع الأول')
app.enter_task_code(member.db, other, tcode, k2)
app.save_report(member.db, other, t2, 'إفادة من غير المكلف', 10)
refused('إفادة من غير المكلف مرفوضة', lambda: lead.take(
    member.send(lead, 'REPORT_EXPORT', [('followup_tasks', t2)], L, other), L))
check('ولم تدخل الإفادة قاعدة رئيس الفريق', lead.one(
    "SELECT count(*) FROM followup_reports WHERE report_content='إفادة من غير المكلف'") == 0)
check('المتابع لا يبحث في تكليفات غيره', not app.search(lead.db, other, 'تكليف يخص'))
refused('المتابع لا يرفق على تكليف غيره', lambda: app.add_attachment(lead.db, other, 'followup_tasks', t2, proof, lead.dir))
refused('تاريخ استحقاق غير صحيح', lambda: app.create_tasks(lead.db, L, topic, [M], 'x', due='2026-02-30'))
refused('تغيير كلمة مرور الغير دون صلاحية', lambda: app.set_password(member.db, other, 'member', 'Another-Pass1'))
for i in range(5):
    try:
        app.login(member.db, 'member', 'bad')
    except app.AppError:
        pass
reopened = sp.connect(member.dir / 'db.sqlite')
refused('القفل يبقى بعد إعادة فتح البرنامج', lambda: app.login(reopened, 'member', 'StrongPass-1'))
reopened.close()
member.db.execute("""UPDATE settings SET setting_value='[5, 0]' WHERE setting_key='login_failures:member'""")
check('القفل ينتهي بعد المدة', app.login(member.db, 'member', 'StrongPass-1') == M)
a, b = Device('a'), Device('b')
check('الحساب نفسه بالمعرف نفسه على جهازين',
      app.add_user(a.db, None, 'ahmad', 'أحمد', 'FOLLOWUP_MEMBER') == app.add_user(b.db, None, 'Ahmad ', 'أحمد', 'FOLLOWUP_MEMBER'))
app.set_password(a.db, None, 'ahmad', 'StrongPass-1')
refused('لا يضيف حساباً بعد التهيئة إلا مدير النظام', lambda: app.add_user(a.db, None, 'x', 'x', 'FOLLOWUP_LEAD'))
a.db.close()
b.db.close()

# توجيهات المدير العام
refused('رئيس الفريق لا يسجل توجيهاً', lambda: app.save_response(lead.db, L, topic, 'x'))
directive = app.save_response(spec.db, S, topic, 'يرفع الكشف خلال أسبوع', urgent=True, number='7')
secret_d = app.save_response(spec.db, S, topic, 'توجيه محجوب', visible=False)
refused('رقم توجيه مكرر', lambda: app.save_response(spec.db, S, topic, 'y', number='7'))
refused('تاريخ توجيه غير صحيح', lambda: app.save_response(spec.db, S, topic, 'y', on='2026-13-01'))
r = lead.take(spec.send(lead, 'TOPIC_EXPORT', [('topics', topic)], L, S), L)
check('التوجيهان يصلان رئيس الفريق', lead.one('SELECT count(*) FROM director_responses') == 2)
(linked, _, _), = app.create_tasks(lead.db, L, topic, [M], 'تنفيذ التوجيه', response_uuid=directive)
r = member.take(lead.send(member, 'TASK_EXPORT', [('followup_tasks', linked)], M, L), M)
check('المتابع يستلم التكليف مع توجيهه', member.one(
    'SELECT count(*) FROM followup_tasks t JOIN director_responses d USING(response_id) WHERE t.record_uuid=?', linked) == 1)
check('المحجوب لا يصل المتابع', member.one(
    "SELECT count(*) FROM director_responses WHERE response_content='توجيه محجوب'") == 0)

check('البحث الشامل يشمل التوجيهات', any(x['kind'] == 'directive' for x in app.search(lead.db, L, 'خلال اسبوع')))

copy = app.backup(lead.db, lead.dir, ROOT / 'backup.zip')
restored = app.restore(copy, ROOT / 'restored')
check('الاستعادة تعيد القاعدة والمرفقات', restored.exists() and (ROOT / 'restored' / 'attachments').exists())
bad = ROOT / 'bad.zip'
with zipfile.ZipFile(bad, 'w') as z:
    z.writestr('database.db', 'x')
    z.writestr('../evil.txt', 'x')
refused('نسخة بمسار خارج المجلد مرفوضة', lambda: app.restore(bad, ROOT / 'r2'))


def rebuild(name, change):
    """نسخة معدلة من الاحتياطية لاختبار الرفض."""
    out = ROOT / name
    with zipfile.ZipFile(copy) as src, zipfile.ZipFile(out, 'w') as dst:
        for n in src.namelist():
            data = change(n, src.read(n))
            if data is not None:
                dst.writestr(n, data)
    return out


bak = app.backup(member.db, member.dir, ROOT / 'member.zip')
copy = bak
refused('استعادة بمرفق متغير مرفوضة', lambda: app.restore(
    rebuild('t1.zip', lambda n, d: d + b'x' if n.startswith('attachments/') else d), ROOT / 'r3'))
refused('استعادة بمرفق مفقود مرفوضة', lambda: app.restore(
    rebuild('t2.zip', lambda n, d: None if n.startswith('attachments/') else d), ROOT / 'r4'))
check('الاستعادة المرفوضة لا تترك ملفات', not (ROOT / 'r3').exists() and not (ROOT / 'r4').exists())
broken = ROOT / 'broken.db'
with zipfile.ZipFile(bak) as z:
    broken.write_bytes(z.read('database.db'))
raw = sqlite3.connect(broken)
raw.execute('PRAGMA foreign_keys=OFF')
for (trigger,) in raw.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
    raw.execute(f'DROP TRIGGER {trigger}')
raw.execute('UPDATE followup_tasks SET topic_id=999999')
raw.commit()
raw.close()
refused('استعادة بارتباطات مكسورة مرفوضة', lambda: app.restore(
    rebuild('t3.zip', lambda n, d: broken.read_bytes() if n == 'database.db' else d), ROOT / 'r5'))
limit, app.MAX_BACKUP_TOTAL = app.MAX_BACKUP_TOTAL, 100
refused('نسخة تتجاوز حد الحجم مرفوضة', lambda: app.restore(bak, ROOT / 'r6'))
app.MAX_BACKUP_TOTAL = limit
package = member.send(lead, 'REPORT_EXPORT', [('followup_tasks', task)], L, M)
limit, sp.MAX_TOTAL, data_limit = sp.MAX_TOTAL, 0, sp.MAX_DATA
sp.MAX_DATA = 10
refused('حزمة تتجاوز حد الحجم مرفوضة', lambda: lead.take(package, L))
sp.MAX_TOTAL, sp.MAX_DATA = limit, data_limit
check('النسخة الاحتياطية تحوي القاعدة', 'database.db' in zipfile.ZipFile(copy).namelist())
for d in (spec, lead, member):
    check(f'سلامة {d.dir.name}', d.one('PRAGMA integrity_check') == 'ok' and d.one('PRAGMA foreign_key_check') is None)
    d.db.close()
print(f'\nالإجمالي: {len(passed) + len(failed)} | PASS: {len(passed)} | FAIL: {len(failed)}')
shutil.rmtree(ROOT)
sys.exit(1 if failed else 0)
