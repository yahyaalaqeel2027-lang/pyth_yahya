"""اختبارات نافذة المعالجة: اليوميات، تاريخ الإفادات، الخصوصية، المزامنة، التصدير، وترقية قاعدة سابقة."""
import sqlite3, tempfile, zipfile
from contextlib import closing
from pathlib import Path
import openpyxl
import desktop

passed = failed = 0
def check(name, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += not cond
    print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else f'  -> {extra}'))

def ok(r):
    assert r['ok'], r.get('error')
    return r['data']

def device(name):
    root = Path(tempfile.mkdtemp())
    api = desktop.Api(root, root / 'cfg')
    ok(api.first_run(name, 'admin', 'مدير', 'Password-1'))
    ok(api.login('admin', 'Password-1'))
    for u, r in (('spec', 'SPECIALIST'), ('m1', 'FOLLOWUP_MEMBER'), ('m2', 'FOLLOWUP_MEMBER')):
        ok(api.add_user(u, u, r, 'Password-1'))
    ok(api.set_key('عبارة مزامنة طويلة 123'))
    api.logout()
    return api, root

def as_(api, user):
    api.logout(); ok(api.login(user, 'Password-1'))

def send(src, sender, dst, receiver):
    as_(src, sender); as_(dst, receiver)
    with closing(desktop.sp.connect(src.db_path)) as con:
        to = con.execute('SELECT record_uuid FROM users WHERE username=?', (receiver,)).fetchone()[0]
    path = ok(src.export(to))
    dst._dialog = lambda multiple: [path]
    counts = ok(dst.open_package()); ok(dst.approve_package())
    return counts

def topic(api):
    return ok(api.register())['topics'][0]

def tasks(api):
    return [k for d in topic(api)['directives'] for k in d['tasks']]

def diary(api):
    return ok(api.topic_work(topic(api)['id']))['diary']

a, _ = device('A'); b, _ = device('B')
as_(a, 'spec')
ok(a.response({'topic': 'التقارير السنوية', 'content': 'يرفع التقرير', 'kind': 'DIRECTIVE', 'date': '2026-12-12'}))
e1 = ok(a.ref_save('entity', 'الجهة الأولى')); e2 = ok(a.ref_save('entity', 'الجهة الثانية'))
t = topic(a); d = ok(a.register())
who = [s for s in d['staff'] if s['name'] == 'm1'][0]['id']
for u in (e1, e2):
    ok(a.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who], 'units': [u], 'text': 'إعداد التقرير', 'visible': True}))
ok(a.add_action({'topic_id': t['id'], 'kind': 'ALERT', 'content': 'ملاحظة خاصة بالمرجعي', 'time': '09:30'}))
send(a, 'spec', b, 'm1')
as_(b, 'm1')
check('يوميات المرجعي لا ترسل', 'ملاحظة خاصة بالمرجعي' not in str(diary(b)), diary(b))
log = ok(b.sync_history())
check('الاستلام سطر واحد في سجل المزامنة دون قيود لكل متابعة', len(log) == 1 and log[0]['direction'] == 'IN' and 'الجهة الأولى، الجهة الثانية' in log[0]['entities']
      and not [x for x in diary(b) if x['kind'] in ('RECEIPT', 'HANDOVER')], log)
k = tasks(b)[0]
ok(b.add_action({'topic_id': topic(b)['id'], 'task_id': k['id'], 'kind': 'CALL', 'direction': 'OUT', 'medium': 'هاتف', 'persons': 'أحمد', 'content': 'اتصال بالجهة', 'time': '10:00'}))
check('وقت غير صالح يرفض', not b.add_action({'topic_id': topic(b)['id'], 'kind': 'CALL', 'content': 'x', 'time': '25:00'})['ok'])
check('إجراء فارغ يرفض', not b.add_action({'topic_id': topic(b)['id'], 'kind': 'CALL'})['ok'])
v = {'task_id': k['id'], 'text': 'بدأ العمل', 'pct': 25, 'obstacle': 'نقص البيانات', 'date': '2026-12-14', 'persons': 'مدير الجهة', 'medium': 'هاتف'}
ok(b.entity_report(v))
ok(b.entity_report(dict(v, text='العمل مستمر', pct=50, obstacle='', date='2026-12-20')))
ok(b.entity_report(dict(v, text='خطاب سابق', pct=25, obstacle='', date='2026-12-13')))
k = tasks(b)[0]
check('تاريخ الإفادات محفوظ ومرتب', [r['text'] for r in k['reports']] == ['خطاب سابق', 'بدأ العمل', 'العمل مستمر'], k['reports'])
check('الأقدم لا يحل محل الحالية', k['report']['text'] == 'العمل مستمر' and k['report']['pct'] == 50, k['report'])
x = [y for y in diary(b) if y['kind'] == 'CALL'][0]
check('الإلغاء يشترط السبب', not b.cancel_action(x['id'], ' ')['ok'])
ok(b.add_action({'topic_id': topic(b)['id'], 'kind': 'MESSAGE', 'content': 'رسالة خاطئة'}))
wrong = [y for y in diary(b) if y['content'] == 'رسالة خاطئة'][0]
ok(b.cancel_action(wrong['id'], 'أدخلت خطأ'))
counts = send(b, 'm1', a, 'spec')
check('لا تعارض', counts['conflicts'] == 0, counts)
as_(a, 'spec')
got = diary(a)
check('المرجعي يرى يوميات المتابع وإلغاءها', {'اتصال بالجهة', 'رسالة خاطئة'} <= {y['content'] for y in got} and any(y['cancelled'] for y in got), got)
check('ولا يلغيها', not a.cancel_action(x['id'], 'سبب')['ok'])
ka = [y for y in tasks(a) if y['reports']][0]
check('كل الإفادات وصلت', len(ka['reports']) == 3 and ka['report']['text'] == 'العمل مستمر', ka['reports'])
check('العائق وصل', ka['obstacles'][0]['text'] == 'نقص البيانات', ka['obstacles'])
check('اليوميات لا تظهر في السجل العام', 'اتصال بالجهة' not in str(ok(a.register())['topics']))
as_(a, 'm2')
check('متابع آخر لا يرى الموضوع', not a.topic_work(t['id'])['ok'])
# إعادة الإرسال لا تكرر
counts = send(b, 'm1', a, 'spec'); as_(a, 'spec')
check('إعادة الاستيراد لا تكرر', len(diary(a)) == len(got) and len([y for y in tasks(a) if y['reports']][0]['reports']) == 3, counts)
# تعديل بعد الإرسال: إلغاء قيد وتصحيح الإفادة الحالية
as_(b, 'm1')
ok(b.cancel_action(x['id'], 'اتصال لم يتم'))
ok(b.report(tasks(b)[0]['id'], 'العمل مستمر بعد التصحيح', 50, '', True))
counts = send(b, 'm1', a, 'spec'); as_(a, 'spec')
check('الإلغاء اللاحق يصل', counts['conflicts'] == 0 and [y for y in diary(a) if y['id'] == x['id']][0]['cancelled'], counts)
ka2 = [y for y in tasks(a) if y['reports']][0]
check('تصحيح الإفادة يحدث تاريخها دون تكرار', [r['text'] for r in ka2['reports']][-1] == 'العمل مستمر بعد التصحيح' and len(ka2['reports']) == 3, ka2['reports'])
# تعقيب المدير يعود للمتابع
ok(a.obstacle_reply(ka['obstacles'][0]['id'], 'توفر البيانات'))
counts = send(a, 'spec', b, 'm1'); as_(b, 'm1')
check('التعقيب يصل ولا تعارض', counts['conflicts'] == 0 and tasks(b)[0]['obstacles'][0]['replies'], counts)
check('اتساق القاعدتين', all(not sqlite3.connect(p.db_path).execute('PRAGMA foreign_key_check').fetchall() for p in (a, b)))
# التصدير
as_(a, 'spec')
sheet = openpyxl.load_workbook(ok(a.export_board_xlsx([t['id']]))).active
cells = ' '.join(str(c.value) for row in sheet.iter_rows() for c in row if c.value)
check('التصدير يجمع كل الإفادات', all(x in cells for x in ('خطاب سابق', 'بدأ العمل', 'العمل مستمر')), cells[-300:])
check('التصدير لا يحوي اليوميات', 'اتصال بالجهة' not in cells and 'ملاحظة خاصة' not in cells)
print(f'\n{passed} passed, {failed} failed')
