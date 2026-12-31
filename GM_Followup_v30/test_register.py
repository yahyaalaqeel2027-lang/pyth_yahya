"""اختبارات سجل المتابعة: الترابط، المحطات، الصلاحيات، الجهات، المرفقات، والمزامنة."""
import sys, tempfile, shutil
from contextlib import closing
from pathlib import Path
import desktop, register as reg

passed = failed = 0
def check(name, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += not cond
    print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else f'  -> {extra}'))

def device(name):
    root = Path(tempfile.mkdtemp())
    api = desktop.Api(root, root / 'cfg')
    ok(api.first_run(name, 'admin', 'مدير', 'Password-1'))
    ok(api.login('admin', 'Password-1'))
    for u, r in (('spec', 'SPECIALIST'), ('m1', 'FOLLOWUP_MEMBER'),
                 ('m2', 'FOLLOWUP_MEMBER')):
        ok(api.add_user(u, u, r, 'Password-1'))
    ok(api.set_key('عبارة مزامنة طويلة 123'))
    api.logout()
    return api, root

def ok(r):
    assert r['ok'], r.get('error')
    return r['data']

def as_(api, user):
    api.logout(); ok(api.login(user, 'Password-1'))

api, root = device('A')
as_(api, 'spec')
ok(api.response({'topic': 'احتياج الفروع', 'content': 'توجيه1', 'kind': 'DIRECTIVE', 'date': '2026-12-12'}))
topic = ok(api.register())['topics'][0]
ok(api.response({'topic_id': topic['id'], 'topic': topic['name'], 'content': 'رد1', 'kind': 'REPLY', 'date': '2026-12-13'}))
as_(api, 'spec')
e1 = ok(api.ref_save('entity', 'الجهة الأولى'))
e2 = ok(api.ref_save('entity', 'الجهه الثانيه'))
check('الحساب المرجعي يضيف جهة من مكان العمل', e1 and e2)
check('لا تتكرر الجهة باختلاف الهمزة أو التاء', not api.ref_save('entity', 'الجهة الثانية')['ok'])
ok(api.ref_save('entity', 'الجهة الثانية', e2))
names = [e['name'] for e in ok(api.register())['entities']]
check('تصحيح اسم الجهة يبقي المعرف', 'الجهة الثانية' in names and 'الجهه الثانيه' not in names, names)
data = ok(api.register())
t = data['topics'][0]
d1, d2 = t['directives']
staff = {s['name']: s['id'] for s in data['staff']}
check('التوجيه بلا تكليف ينتظر الحساب المرجعي', d1['station']['at'] == 'الحساب المرجعي', d1['station'])
for d, who, unit in ((d1, 'm1', e1), (d1, 'm2', e2), (d2, 'm1', e1)):
    ok(api.quick_task({'topic_id': t['id'], 'response_id': d['id'], 'assignees': [staff[who]],
                       'units': [unit], 'text': f'تكليف {who} {d["text"]}', 'visible': True}))
t = ok(api.register())['topics'][0]
check('كل توجيه بتكليفاته', [len(d['tasks']) for d in t['directives']] == [2, 1], t['directives'])
check('المحطة: لدى المتابع', t['directives'][0]['tasks'][0]['station']['at'] == 'm1')
as_(api, 'm1')
mine = ok(api.register())['topics'][0]
check('المتابع يرى تكليفاته فقط', sum(len(d['tasks']) for d in mine['directives']) == 2)
first = mine['directives'][0]['tasks'][0]
ok(api.report(first['id'], 'أنجز النصف', 50, 'لا توجد مخصصات', True))
check('المتابع لا يضيف جهة', not api.ref_save('entity', 'س')['ok'])
check('المتابع لا يعقب على العائق', not api.obstacle_reply('x', 'x')['ok'])
t = ok(api.register())['topics'][0]
obstacle = t['directives'][0]['tasks'][0]['obstacles'][0]
check('العائق يوقف عند المدير العام', t['directives'][0]['tasks'][0]['station']['at'] == 'المدير العام' and t['state'] == 'stuck')
as_(api, 'spec')
ok(api.obstacle_reply(obstacle['id'], 'تعزز من البند العام'))
task = ok(api.register())['topics'][0]['directives'][0]['tasks'][0]
check('بعد التعقيب يستكمل المتابع دون انتظار مراجعة', task['station']['next'] == 'استكمال التنفيذ', task['station'])
check('التعقيب ظاهر', task['obstacles'][0]['replies'][0]['text'] == 'تعزز من البند العام')
as_(api, 'spec')
# ---- الإفادة تعتمد بحفظها، ويعدلها متابعها أو يلغيها
current = lambda: ok(api.register())['topics'][0]['directives'][0]['tasks'][0]
as_(api, 'm1')
check('الإفادة معتمدة فور حفظها', current()['report']['status'] == 'ACCEPTED')
ok(api.entity_report({'task_id': task['id'], 'text': 'إفادة ثانية', 'pct': 100}))
done = current()
check('الإنجاز يثبت دون مراجعة', done['station']['state'] == 'done' and len(done['reports']) == 2, done['station'])
ok(api.edit_report(done['reports'][0]['id'], 'أنجز النصف (مصحح)'))
k = current()
check('تعديل إفادة سابقة لا يغير الحالية', k['report']['text'] == 'إفادة ثانية' and k['reports'][0]['text'] == 'أنجز النصف (مصحح)' and k['report']['pct'] == 100)
ok(api.edit_report(k['reports'][-1]['id'], 'إفادة ثانية مصححة', 100))
check('تعديل الحالية', current()['report']['text'] == 'إفادة ثانية مصححة')
check('الإلغاء يتطلب سبباً', not api.cancel_report(current()['reports'][-1]['id'], '  ')['ok'])
ok(api.cancel_report(current()['reports'][-1]['id'], 'أدخلت خطأ'))
k = current()
check('إلغاء الحالية يعيد السابقة ونسبتها', k['report']['text'] == 'أنجز النصف (مصحح)' and k['report']['pct'] == 50
      and k['station']['state'] != 'done' and k['cancelled_reports'][0]['reason'] == 'أدخلت خطأ', k['report'])
as_(api, 'spec')
check('غير متابع الجهة لا يعدل ولا يلغي', not api.edit_report(k['reports'][0]['id'], 'x')['ok'] and not api.cancel_report(k['reports'][0]['id'], 'x')['ok'])
as_(api, 'm1')
ok(api.cancel_report(k['reports'][0]['id'], 'لم تعد صحيحة'))
k = current()
check('إلغاء كل الإفادات يعيد الجهة بلا إفادة', k['report'] is None and not k['reports'] and len(k['cancelled_reports']) == 2
      and k['station']['next'].startswith('التعقيب') or k['station']['next'].startswith('تقديم'), (k['report'], k['station']))
check('لا تظهر الملغاة في البحث ولا الإغلاق', not ok(api.register())['topics'][0]['stages'][3])
ok(api.entity_report({'task_id': task['id'], 'text': 'إفادة جديدة بعد الإلغاء', 'pct': 50}))
k = current()
check('إفادة جديدة بعد الإلغاء', k['report']['text'] == 'إفادة جديدة بعد الإلغاء' and len(k['reports']) == 1, k['reports'])
as_(api, 'spec')
ok(api.edit('task', task['id'], {'text': 'نص معدل', 'urgent': True}))
h = ok(api.history(task['id']))
check('التاريخ يحفظ النص السابق', any('تكليف m1' in x['what'] for x in h), h)
as_(api, 'm1')
check('المتابع لا يعدل الموضوع', not api.edit('topic', t['id'], {'name': 'x'})['ok'])
# المرفقات
png = root / 'صورة.png'; png.write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 40)
api._dialog = lambda multiple: [str(png)]
check('إرفاق من الخلية', ok(api.add_files('followup_tasks', task['id']))['added'] == 1)
f = ok(api.register())['topics'][0]['directives'][0]['tasks'][0]['files'][0]
check('معاينة الصورة', ok(api.preview(f['id']))['data'].startswith('data:image/png;base64,'))
as_(api, 'm2')
check('متابع آخر لا يعاين المرفق', not api.preview(f['id'])['ok'])
as_(api, 'spec')
stored = next((root / 'attachments').rglob('صورة.png')); stored.write_bytes(b'x')
check('الملف المتغير لا يفتح', not api.preview(f['id'])['ok'])
stored.write_bytes(png.read_bytes())
as_(api, 'spec')
c = ok(api.ref_save('classification', 'مالي'))
ok(api.set_classifications(t['id'], [c])); ok(api.set_classifications(t['id'], [c]))
check('تصنيف الموضوع', [x['name'] for x in ok(api.register())['topics'][0]['classifications']] == ['مالي'])

# ---- المزامنة: الحساب المرجعي (A) ← المتابع (B)، ثم تصحيح اسم جهة، ثم تعقيب المدير العام بالعكس
def send(src, sender, dst, receiver, outname):
    as_(src, sender); as_(dst, receiver)
    with closing(desktop.sp.connect(src.db_path)) as con:
        to = con.execute('SELECT record_uuid FROM users WHERE username=?', (receiver,)).fetchone()[0]
    path = ok(src.export(to))
    dst._dialog = lambda multiple: [path]
    counts = ok(dst.open_package()); ok(dst.approve_package())
    return counts

def clone(name):
    """جهاز ثان بالمعرفات نفسها للمستخدمين: نسخة من جهاز مهيأ قبل إدخال أي موضوع."""
    return device(name)

a, ra = device('member-device'); b, rb = device('spec-device')
as_(b, 'spec'); ok(b.response({'topic': 'موضوع مشترك', 'content': 'توجيه', 'kind': 'DIRECTIVE', 'date': '2026-01-01'}))
unit = ok(b.ref_save('entity', 'اداره الماليه'))
d = ok(b.register())
tp = d['topics'][0]; who = [s for s in d['staff'] if s['name'] == 'm1'][0]['id']
ok(b.quick_task({'topic_id': tp['id'], 'response_id': tp['directives'][0]['id'], 'assignees': [who],
                 'units': [unit], 'text': 'تكليف', 'visible': True}))
send(b, 'spec', a, 'm1', 'p1')
as_(a, 'm1')
tk = ok(a.register())['topics'][0]['directives'][0]['tasks'][0]
ok(a.report(tk['id'], 'إفادة', 40, 'عائق التمويل', True))
send(a, 'm1', b, 'spec', 'p2')
as_(b, 'spec'); ok(b.ref_save('entity', 'إدارة المالية العامة', unit))
counts = send(b, 'spec', a, 'm1', 'p3')
as_(a, 'm1')
names = [e['name'] for e in ok(a.register())['entities']]
check('تصحيح اسم الجهة ينتقل بالمزامنة', names == ['إدارة المالية العامة'], (names, counts))
as_(b, 'spec')
ob = ok(b.register())['topics'][0]['directives'][0]['tasks'][0]['obstacles'][0]
ok(b.obstacle_reply(ob['id'], 'رد المدير على التمويل'))
counts = send(b, 'spec', a, 'm1', 'p4')
as_(a, 'm1')
tk = ok(a.register())['topics'][0]['directives'][0]['tasks'][0]
check('تعقيب المدير العام ينتقل للمتابع', tk['obstacles'][0]['replies'] and counts['conflicts'] == 0, (tk['obstacles'], counts))
# ---- تعديل الإفادة وإلغاؤها ينتقلان من المتابع إلى الحساب المرجعي
cur = lambda api: ok(api.register())['topics'][0]['directives'][0]['tasks'][0]
def act(fn, msg):
    as_(a, 'm1'); fn(); counts = send(a, 'm1', b, 'spec', msg); as_(b, 'spec'); return counts, cur(b)
def second():
    ok(a.entity_report({'task_id': tk['id'], 'text': 'إفادة لاحقة', 'pct': 100}))
counts, got = act(second, 's1')
check('الإنجاز يصل', counts['conflicts'] == 0 and got['report']['text'] == 'إفادة لاحقة' and got['station']['state'] == 'done', (counts, got['report']))
counts, got = act(lambda: ok(a.edit_report(cur(a)['reports'][-1]['id'], 'إفادة لاحقة مصححة')), 's2')
check('التعديل يصل دون اختلاف', counts['conflicts'] == 0 and got['report']['text'] == 'إفادة لاحقة مصححة', (counts, got['report']))
counts, got = act(lambda: ok(a.cancel_report(cur(a)['reports'][-1]['id'], 'خطأ في الإدخال')), 's3')
check('الإلغاء يصل دون اختلاف وتعود السابقة', counts['conflicts'] == 0 and got['report']['text'] == 'إفادة' and got['report']['pct'] == 40
      and got['cancelled_reports'] and got['station']['state'] != 'done', (counts, got['report'], got['station']))
def pack(msg):
    as_(a, 'm1'); as_(b, 'spec')
    with closing(desktop.sp.connect(a.db_path)) as con:
        to = con.execute("SELECT record_uuid FROM users WHERE username='spec'").fetchone()[0]
    return ok(a.export(to))
as_(a, 'm1'); ok(a.edit_report(cur(a)['reports'][-1]['id'], 'نص مؤقت')); stale = pack('old')
as_(a, 'm1'); ok(a.edit_report(cur(a)['reports'][-1]['id'], 'إفادة'))
counts = send(a, 'm1', b, 'spec', 's3b'); as_(b, 'spec')
check('إعادة النص السابق تصل دون اختلاف', counts['conflicts'] == 0 and cur(b)['report']['text'] == 'إفادة', (counts, cur(b)['report']))
as_(b, 'spec'); b._dialog = lambda multiple: [stale]
opened = b.open_package()
if opened['ok']: b.approve_package()
check('حزمة أقدم لا تعيد النص السابق', cur(b)['report']['text'] == 'إفادة', (opened, cur(b)['report']))
counts, got = act(lambda: ok(a.cancel_report(cur(a)['reports'][-1]['id'], 'ملغاة كلياً')), 's4')
check('إلغاء كل الإفادات يصل', counts['conflicts'] == 0 and got['report'] is None and len(got['cancelled_reports']) == 2, (counts, got['report']))

# ---- الخطوة 3: التعقيب على العائق، وعدم تكرار الموضوع
as_(b, 'spec')
ob = ok(b.register())['topics'][0]['directives'][0]['tasks'][0]['obstacles'][0]
rid = ok(b.obstacle_reply(ob['id'], 'تعقيب بتاريخه', '2026-01-05', False))
reply = [x for x in ok(b.register())['topics'][0]['directives'][0]['tasks'][0]['obstacles'][0]['replies'] if x['text'] == 'تعقيب بتاريخه']
check('تاريخ التعقيب المدخل يحفظ', reply and reply[0]['date'].startswith('2026-01-05'), reply)
check('تاريخ تعقيب غير صحيح يرفض', not b.obstacle_reply(ob['id'], 'x', '2026-13-40')['ok'])
extra = Path(b.db_path).parent / 'رد.txt'; extra.write_text('مرفق التعقيب', encoding='utf-8'); b._dialog = lambda multiple: [str(extra)]
check('مرفق على التعقيب', ok(b.add_files('obstacle_directives', reply[0]['id']))['added'] == 1)
check('لا يتكرر اسم الموضوع', not b.response({'topic': 'موضوع مشترك', 'content': 'ت', 'kind': 'DIRECTIVE'})['ok'])
as_(b, 'spec')
count = len(ok(b.register())['topics'])
check('فشل التكليف لا يترك موضوعاً', not b.quick_task({'topic': 'موضوع لن يحفظ', 'assignees': [who], 'text': 'x', 'due': 'خطأ'})['ok']
      and len(ok(b.register())['topics']) == count)
# ---- الخطوة 2: القوائم المرجعية، القيم الافتراضية، التعطيل، حسم الاختلاف، الاستعادة
refs = ok(b.ref_all())
check('عدد استعمال الجهة', refs['entity'][0]['used'] == 1, refs['entity'])
ok(b.ref_active('entity', unit, False))
check('الجهة المعطلة تختفي من الاختيار وتبقى في السجل', not ok(b.register())['entities']
      and ok(b.register())['topics'][0]['directives'][0]['tasks'][0]['units'])
ok(b.ref_active('entity', unit, True))
check('قيمة مهلة خاطئة ترفض', not b.save_settings({'due_days': '999'})['ok'])
ok(b.save_settings({'due_days': '7', 'visible_default': '0'}))
check('تحفظ القيم الافتراضية', ok(b.get_settings())['due_days'] == '7')
as_(a, 'm1')
check('المتابع لا يعطل جهة', not a.ref_active('entity', unit, False)['ok'])
check('المتابع لا يعطل حساباً', not a.set_active('m2', False)['ok'])
# تعديل متزامن للمتابعة على الجهازين ينشئ اختلافاً يعتمده المتابع من صاحب المرجعية
as_(b, 'spec')
tk = ok(b.register())['topics'][0]['directives'][0]['tasks'][0]
ok(b.edit('task', tk['id'], {'text': 'صيغة المرجع'}))
with closing(desktop.sp.connect(a.db_path)) as con:
    con.execute("UPDATE followup_tasks SET task_content='صيغة المتابع' WHERE record_uuid=?", (tk['id'],))
counts = send(b, 'spec', a, 'm1', 'p5')
as_(a, 'm1')
found = ok(a.conflicts())
check('يظهر الاختلاف بالحقول', counts['conflicts'] >= 1 and any(d['local'] == 'صيغة المتابع' for c in found for d in c['diff']), (counts, found))
task_conflict = [c for c in found if c['kind'] == 'task'][0]
ok(a.resolve(task_conflict['id'], 'TAKE_INCOMING'))
check('اعتماد الواردة', ok(a.register())['topics'][0]['directives'][0]['tasks'][0]['text'] == 'صيغة المرجع')
ok(a.logout()); ok(a.login('admin', 'Password-1'))
ok(a.set_active('m2', False))
check('الحساب المعطل لا يدخل', not (a.logout() and a.login('m2', 'Password-1'))['ok'])
ok(a.login('admin', 'Password-1'))
archive = ok(a.backup())
ok(a.set_active('m2', True))
a._dialog = lambda multiple: [archive]
ok(a.restore())
ok(a.login('admin', 'Password-1'))
check('الاستعادة ترجع الحالة', [u for u in ok(a.admin())['users'] if u['username'] == 'm2'][0]['active'] == 0)
# ---- إلغاء مع سبب
as_(b, 'spec')
ok(b.response({'topic': 'موضوع للإلغاء', 'content': 'توجيه خاطئ', 'kind': 'DIRECTIVE'}))
get = lambda api, name: [t for t in ok(api.register())['topics'] if t['name'] == name][0]
wrong = get(b, 'موضوع للإلغاء')['directives'][0]
ok(b.quick_task({'topic_id': get(b, 'موضوع للإلغاء')['id'], 'assignees': [who], 'text': 'متابعة', 'visible': True}))
send(b, 'spec', a, 'm1', 'c1'); as_(b, 'spec')
check('الإلغاء يتطلب سبباً', not b.cancel_record('director_responses', wrong['id'], '  ')['ok'])
ok(b.cancel_record('director_responses', wrong['id'], 'سجل على موضوع خطأ'))
t = get(b, 'موضوع للإلغاء')
check('الملغى يبقى مشطوباً بسببه', t['directives'][0]['cancelled'] and t['directives'][0]['reason'] == 'سجل على موضوع خطأ')
check('الملغى لا يحسب مرحلة', not t['stages'][1], t['stages'])
check('لا يلغى مرتين ولا يعدل', not b.cancel_record('director_responses', wrong['id'], 'x')['ok']
      and not b.edit('directive', wrong['id'], {'text': 'z'})['ok'])
counts = send(b, 'spec', a, 'm1', 'c2'); as_(a, 'm1')
with closing(desktop.sp.connect(a.db_path)) as con:     # المتابع لا يرى موضوعاً بلا متابعة له، فيفحص في القاعدة
    cancelled = con.execute('SELECT cancelled_at FROM director_responses WHERE record_uuid=?', (wrong['id'],)).fetchone()
check('الإلغاء ينتقل بالمزامنة دون اختلاف', cancelled and cancelled[0] and counts['conflicts'] == 0, (cancelled and cancelled[0], counts))
check('لا تكليف على توجيه ملغى', not a.quick_task({'topic_id': t['id'], 'response_id': wrong['id'], 'assignees': [who], 'text': 'x'})['ok'])
as_(b, 'spec')
rep = get(b, 'موضوع مشترك')['directives'][0]['tasks'][0]['obstacles'][0]
for x in rep['replies']:
    ok(b.cancel_record('obstacle_directives', x['id'], 'تعقيب لعائق آخر'))
k = get(b, 'موضوع مشترك')['directives'][0]['tasks'][0]
check('بعد إلغاء التعقيب يعود العائق منتظراً', k['station']['at'] == 'المدير العام', k['station'])
# ---- المرحلة 1: الحساب المرجعي A والمتابعون B
A, _ = device('ref-a'); B, _ = device('fol-b')
as_(A, 'spec')
e1 = ok(A.ref_save('entity', 'جهة أ')); e2 = ok(A.ref_save('entity', 'جهة ب'))
ok(A.response({'topic': 'دورة كاملة', 'content': 'يتابع التنفيذ', 'kind': 'DIRECTIVE'}))
top = lambda api: [t for t in ok(api.register())['topics'] if t['name'] == 'دورة كاملة'][0]
people = {s['name']: s['id'] for s in ok(A.register())['staff']}
ok(A.quick_task({'topic_id': top(A)['id'], 'response_id': top(A)['directives'][0]['id'], 'assignees': [people['m1']], 'units': [e1, e2], 'visible': True}))
ok(A.quick_task({'topic_id': top(A)['id'], 'assignees': [people['spec']], 'units': [e1], 'text': 'أتابعها بنفسي', 'visible': True}))
scopes = [k for d in top(A)['directives'] for k in d['tasks']]
check('نطاق مستقل لكل جهة، وA يتابع بنفسه', len(scopes) == 3 and all(len(k['units']) == 1 for k in scopes), scopes)
check('لا تسند الجهة نفسها مرتين للمتابع', not A.quick_task({'topic_id': top(A)['id'], 'response_id': top(A)['directives'][0]['id'], 'assignees': [people['m1']], 'units': [e1]})['ok'])
counts = send(A, 'spec', B, 'm1', 'ab1'); as_(B, 'm1')
mine = [k for d in top(B)['directives'] for k in d['tasks']]
check('B يستلم نطاقه وتوجيه الموضوع', len(mine) == 2 and top(B)['directives'][0]['text'] == 'يتابع التنفيذ' and counts['conflicts'] == 0, (counts, mine))
ok(B.report(mine[0]['id'], 'اكتمل', 100, '', True)); ok(B.report(mine[1]['id'], 'متعذر', 20, 'ينتظر الاعتماد', True))
counts = send(B, 'm1', A, 'spec', 'ab2'); as_(A, 'spec')
t = top(A)
check('إفادات B تصل A دون اختلاف', counts['conflicts'] == 0 and sum(1 for d in t['directives'] for k in d['tasks'] if k['report']) == 2, counts)
check('لا يغلق قبل إنجاز كل الجهات', not A.close_topic(t['id'])['ok'] and not t['ready'])
ob = [o for d in t['directives'] for k in d['tasks'] for o in k['obstacles']][0]
ok(A.obstacle_reply(ob['id'], 'يعتمد'))
counts = send(A, 'spec', B, 'm1', 'ab3'); as_(B, 'm1')
k = [k for d in top(B)['directives'] for k in d['tasks'] if k['obstacles']][0]
check('التعقيب يصل B ويستكمل', k['obstacles'][0]['replies'] and k['station']['at'] == 'm1' and counts['conflicts'] == 0, (counts, k['station']))
ok(B.report(k['id'], 'تم', 100, '', True))
check('B لا يغلق الموضوع', not B.close_topic(t['id'])['ok'])
send(B, 'm1', A, 'spec', 'ab4'); as_(A, 'spec')
own = [x for d in top(A)['directives'] for x in d['tasks'] if x['mine']][0]
ok(A.report(own['id'], 'أنجزت', 100, '', True))
check('جاهز للإغلاق', top(A)['ready'])
ok(A.close_topic(t['id']))
check('A يغلق الموضوع', top(A)['state'] == 'done' and top(A)['stages'][-1])
check('لا متابعة على موضوع مغلق', not A.quick_task({'topic_id': t['id'], 'assignees': [people['m2']], 'units': [e2]})['ok'])
counts = send(A, 'spec', B, 'm1', 'ab5'); as_(B, 'm1')
check('الإغلاق يصل B', top(B)['state'] == 'done' and counts['conflicts'] == 0, counts)
as_(A, 'spec')
check('إعادة الفتح تتطلب سبباً', not A.reopen_topic(t['id'], '')['ok'])
ok(A.reopen_topic(t['id'], 'ورد توجيه جديد'))
check('أعيد فتحه', top(A)['state'] != 'done')

# ---- الدوران الملغيان
ok(a.login('admin', 'Password-1'))
check('لا ينشأ حساب بدور ملغى', not a.add_user('old', 'قديم', 'FOLLOWUP_LEAD', 'Password-1')['ok']
      and not a.add_user('old2', 'قديم', 'GENERAL_MANAGER', 'Password-1')['ok'])
ok(a.logout())
with closing(desktop.sp.connect(a.db_path)) as con:
    con.execute("UPDATE users SET role_id=(SELECT role_id FROM roles WHERE role_code='FOLLOWUP_LEAD') WHERE username='m1'")
refused_login = a.login('m1', 'Password-1')
check('الحساب القديم لا يدخل ويظهر السبب', not refused_login['ok'] and 'لم يعد' in refused_login['error'] and ok(a.state())['user'] is None, refused_login)

print(f'\nالإجمالي: {passed + failed} | PASS: {passed} | FAIL: {failed}')
sys.exit(1 if failed else 0)
