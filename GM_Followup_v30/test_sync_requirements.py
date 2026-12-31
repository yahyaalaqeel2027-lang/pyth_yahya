"""متطلبات المزامنة (v28): النطاق، الجداول المرجعية، اسم الحزمة، الحسم، رمز التعقيب ورمز الموضوع،
وسيلة الإيصال، سجل العمليات، التواريخ، ومسمى المدير."""
import json, re, shutil, tempfile, zipfile
from contextlib import closing
from pathlib import Path
import openpyxl
import desktop
from test_work import check, ok, device, as_, send, topic, tasks

sp = desktop.sp
A, _ = device('مرجعي'); B, _ = device('متابع')


def pack(src, who, dst, user, **kw):
    as_(src, who)
    to = [p for p in ok(src.board())['people'] if p['name'] == user][0]['id']
    return to, ok(src.export(to, None, kw.get('topics')))


def take(dst, who, path, approve=True):
    as_(dst, who); dst._dialog = lambda multiple: [path]
    seen = ok(dst.open_package())
    if approve:
        ok(dst.approve_package())
    return seen


def conflicts(api, who):
    as_(api, who); return ok(api.conflicts())


def topics(api, who):
    as_(api, who); return {t['name']: t for t in ok(api.register())['topics']}


as_(A, 'spec')
unit = ok(A.ref_save('entity', 'وحدة التنفيذ')); asker = ok(A.ref_save('entity', 'الجهة الطالبة'))
for name in ('الأول', 'الثاني'):
    ok(A.add_topic(name, 'مضمون ' + name, '2026-10-01', [asker], False, 'خطاب رسمي'))
    who = [s for s in ok(A.register())['staff'] if s['name'] == 'm1'][0]['id']
    ok(A.quick_task({'topic_id': topics(A, 'spec')[name]['id'], 'assignees': [who], 'units': [unit], 'text': 'تنفيذ', 'visible': True, 'issued_date': '2026-10-02'}))
check('وسيلة الإيصال تحفظ', topics(A, 'spec')['الأول']['medium'] == 'خطاب رسمي')
lonely = ok(A.ref_save('entity', 'جهة غير مستخدمة')); ok(A.ref_save('classification', 'تصنيف جديد'))

_, p1 = pack(A, 'spec', B, 'm1')
check('اسم الحزمة: مرسل وجهاز وتسلسل وتاريخ', re.fullmatch(r'GMF_spec-[0-9a-f]{4}_0001_\d{8}-\d{4}\.zip', Path(p1).name), Path(p1).name)
take(B, 'm1', p1)
with closing(sp.connect(B.db_path)) as con:
    names = {r[0] for r in con.execute('SELECT entity_name FROM entities')}
    classes = {r[0] for r in con.execute('SELECT classification_name FROM classifications')}
check('الجداول المرجعية تنتقل ولو لم تستعمل', 'جهة غير مستخدمة' in names and 'تصنيف جديد' in classes, (names, classes))
check('وسيلة الإيصال تصل', topics(B, 'm1')['الثاني']['medium'] == 'خطاب رسمي')
log = ok(B.sync_history())
check('سطر واحد للاستقبال بالجهات', len(log) == 1 and log[0]['direction'] == 'IN' and 'وحدة التنفيذ' in log[0]['entities'] and log[0]['name'] == Path(p1).name, log)

# إعادة استيراد الحزمة نفسها
as_(B, 'm1'); B._dialog = lambda multiple: [p1]
again = B.open_package()
check('إعادة استيرادها ترفض دون أثر', not again['ok'] and 'سبق' in again['error'] and len(topics(B, 'm1')) == 2, again)

# لا فروق بسبب المسافات والتطويل
with closing(sp.connect(B.db_path)) as con:
    con.execute("UPDATE topics SET topic_content='  مضمـون   الأول ', version_number=version_number+1 WHERE topic_name='الأول'")
_, p2 = pack(A, 'spec', B, 'm1'); check('التسلسل يزيد', '_0002_' in Path(p2).name, p2)
seen = take(B, 'm1', p2)
check('الفرق الشكلي ليس اختلافاً ولا يعدل المحلي', seen['conflicts'] == 0 and topics(B, 'm1')['الأول']['content'] == '  مضمـون   الأول ', seen)

# النطاق: الجديد دائماً، والسابق حسب الاختيار
t = topics(A, 'spec')
for name in ('الأول', 'الثاني'):
    ok(A.edit('topic', t[name]['id'], {'name': name, 'text': 'مضمون معدل ' + name}))
ok(A.add_topic('الثالث', 'جديد', '2026-10-05'))
who = [s for s in ok(A.register())['staff'] if s['name'] == 'm1'][0]['id']
ok(A.quick_task({'topic_id': topics(A, 'spec')['الثالث']['id'], 'assignees': [who], 'units': [unit], 'text': 'تنفيذ الثالث', 'visible': True}))
to = [p for p in ok(A.board())['people'] if p['name'] == 'm1'][0]['id']
pre = ok(A.preview_export(to, [t['الثاني']['id']]))
check('المعاينة تعلن المؤجل', pre['delayed'] >= 1, pre['delayed'])
p3 = ok(A.export(to, pre['token'], [t['الثاني']['id']])); take(B, 'm1', p3)
b = topics(B, 'm1')
check('الجديد يصل كاملاً رغم التصفية', 'الثالث' in b and b['الثالث']['directives'][0]['tasks'], list(b))
check('المختار من السابق يتحدث', b['الثاني']['content'] == 'مضمون معدل الثاني')
check('غير المختار لا يرسل', b['الأول']['content'] == '  مضمـون   الأول ')
_, p4 = pack(A, 'spec', B, 'm1'); seen = take(B, 'm1', p4)
check('المؤجل يصل لاحقاً أو يعرض للحسم', seen['updated'] + seen['conflicts'] >= 1, seen)
for c in conflicts(B, 'm1'):
    ok(B.resolve(c['id'], 'TAKE_INCOMING'))
check('بعد الحسم يطابق المرجعي', topics(B, 'm1')['الأول']['content'] == 'مضمون معدل الأول')

# اختلاف معنوي: المتابع المستورد يحرر قيمة جديدة
task = topics(B, 'm1')['الأول']['directives'][0]['tasks'][0]
with closing(sp.connect(B.db_path)) as con:
    con.execute("UPDATE followup_tasks SET task_content='تنفيذ خلال شهر', version_number=version_number+1 WHERE record_uuid=?", (task['id'],))
with closing(sp.connect(A.db_path)) as con:
    con.execute("UPDATE followup_tasks SET task_content='تنفيذ خلال أسبوع', version_number=version_number+1 WHERE record_uuid=?", (task['id'],))
_, p5 = pack(A, 'spec', B, 'm1'); seen = take(B, 'm1', p5)
c = [x for x in conflicts(B, 'm1') if x['kind'] == 'task'][0]
check('الاختلاف يعرض بالخيارات الثلاثة', seen['conflicts'] == 1 and c['keep'] and c['take'] and c['edit'], c)
check('قيمة محررة فارغة ترفض', not B.resolve(c['id'], 'MANUAL', {'task_content': '  '})['ok'])
check('حقل غير مسموح يرفض', not B.resolve(c['id'], 'MANUAL', {'assigned_user_id': '1'})['ok'])
ok(B.resolve(c['id'], 'MANUAL', {'task_content': 'تنفيذ خلال أسبوعين'}))
text = lambda api, who: [k['text'] for k in topics(api, who)['الأول']['directives'][0]['tasks']]
check('القيمة المحررة تثبت', text(B, 'm1') == ['تنفيذ خلال أسبوعين'], text(B, 'm1'))
_, r1 = pack(B, 'm1', A, 'spec'); seen = take(A, 'spec', r1)
ca = [x for x in conflicts(A, 'spec') if x['kind'] == 'task']
check('لا يستبدل المرجعي تلقائياً بقرار المتابع', text(A, 'spec') == ['تنفيذ خلال أسبوع'] and len(ca) == 1, (text(A, 'spec'), ca))
ok(A.resolve(ca[0]['id'], 'TAKE_INCOMING'))
_, p6 = pack(A, 'spec', B, 'm1'); seen = take(B, 'm1', p6)
check('يتفق الطرفان دون تعارض جديد', seen['conflicts'] == 0 and text(A, 'spec') == text(B, 'm1') == ['تنفيذ خلال أسبوعين'], seen)

# دورة تعقيب المدير على العائق برمز
k = topics(B, 'm1')['الأول']['directives'][0]['tasks'][0]
ok(B.entity_report({'task_id': k['id'], 'text': 'تعذر', 'pct': 25, 'date': '2026-10-03', 'obstacle': 'لا اعتماد', 'visible': True}))
_, r2 = pack(B, 'm1', A, 'spec'); take(A, 'spec', r2)
ob = topics(A, 'spec')['الأول']['directives'][0]['tasks'][0]['obstacles'][0]
check('تعقيب قبل تاريخ الموضوع يرفض', not A.obstacle_reply(ob['id'], 'x', '2026-09-01')['ok'])
ok(A.obstacle_reply(ob['id'], 'يعتمد المبلغ من الباب الثاني', '2026-10-04'))
code = topics(A, 'spec')['الأول']['directives'][0]['tasks'][0]['obstacles'][0]['replies'][0]['code']
check('للتعقيب رمز قصير من 8', re.fullmatch(r'\w{4}-\w{4}', code), code)
as_(B, 'm1')
bad = code[:-1] + ('0' if code[-1] != '0' else '1')
check('رمز خاطئ يرفض', not B.reply_code(ob['id'], bad, 'نص')['ok'])
check('الرمز دون نص يرفض', not B.reply_code(ob['id'], code, ' ')['ok'])
rid = ok(B.reply_code(ob['id'], code.lower(), 'يعتمد المبلغ'))
ok(B.reply_code(ob['id'], code, 'يعتمد المبلغ'))
reply = lambda api, who: topics(api, who)['الأول']['directives'][0]['tasks'][0]['obstacles'][0]['replies']
check('يضاف مرة واحدة ومعلم بأنه مدخل بالرمز', len(reply(B, 'm1')) == 1 and reply(B, 'm1')[0]['placeholder'], reply(B, 'm1'))
as_(B, 'm1'); ok(B.save_feedback(rid, 'صرف المبلغ'))
_, r3 = pack(B, 'm1', A, 'spec'); seen = take(A, 'spec', r3)
a = reply(A, 'spec')
check('التغذية تصل مرتبطة بالأصل ولا يتغير نصه', len(a) == 1 and a[0]['text'] == 'يعتمد المبلغ من الباب الثاني' and a[0]['feedback']['text'] == 'صرف المبلغ' and not seen['conflicts'], (a, seen))
_, p7 = pack(A, 'spec', B, 'm1'); seen = take(B, 'm1', p7)
c = [x for x in conflicts(B, 'm1') if x['kind'] == 'obstacle_directive']
x = reply(B, 'm1')
check('وصول الأصل: سجل واحد والاختلاف يعرض', len(x) == 1 and not x[0]['placeholder'] and len(c) == 1 and x[0]['feedback'], (x, c, seen))
ok(B.resolve(c[0]['id'], 'TAKE_INCOMING'))
check('اعتماد نص المرجعي', reply(B, 'm1')[0]['text'] == 'يعتمد المبلغ من الباب الثاني')
_, r4 = pack(B, 'm1', A, 'spec'); s1 = take(A, 'spec', r4)
_, p8 = pack(A, 'spec', B, 'm1'); s2 = take(B, 'm1', p8)
check('إعادة المزامنة نظيفة', s1['conflicts'] == 0 and s2['conflicts'] == 0 and len(reply(A, 'spec')) == len(reply(B, 'm1')) == 1, (s1, s2))

# رمز الموضوع والمتابعة مع اسم الموضوع ومضمونه والجهة والوسيلة
as_(A, 'spec')
made = ok(A.add_topic('موضوع الرمز', 'المضمون المعتمد', '2026-10-06', [asker], False, 'بريد'))
who = [s for s in ok(A.register())['staff'] if s['name'] == 'm1'][0]['id']
tid = ok(A.quick_task({'topic_id': made['id'], 'assignees': [who], 'units': [unit], 'text': 'تنفيذ', 'visible': True}))['ids'][0]
with closing(sp.connect(A.db_path)) as con:
    codes = con.execute('SELECT t.ref_code, f.ref_code FROM followup_tasks f JOIN topics t USING(topic_id) WHERE f.record_uuid=?', (tid,)).fetchone()
as_(B, 'm1')
ok(B.task_code(' '.join(codes), '', {'name': 'موضوع الرمز', 'content': 'المضمون كما سمعته', 'beneficiary': asker, 'medium': 'بريد'}))
_, p9 = pack(A, 'spec', B, 'm1'); take(B, 'm1', p9)
got = topics(B, 'm1')['موضوع الرمز']
c = [x for x in conflicts(B, 'm1') if x['kind'] == 'topic']
check('المضمون المختلف يعرض للحسم والمطابق لا', len(c) == 1 and [d['key'] for d in c[0]['diff']] == ['topic_content'], c)
check('لا تتكرر الجهة المستفيدة', [x['name'] for x in got['beneficiaries']] == ['الجهة الطالبة'], got['beneficiaries'])
ok(B.resolve(c[0]['id'], 'TAKE_INCOMING'))
check('المعتمد من المرجعي', topics(B, 'm1')['موضوع الرمز']['content'] == 'المضمون المعتمد')

# التواريخ
as_(A, 'spec')
check('توجيه قبل تاريخ الموضوع يرفض', not A.response({'topic_id': made['id'], 'content': 'x', 'kind': 'DIRECTIVE', 'date': '2026-10-05'})['ok'])
check('متابعة قبل تاريخ الموضوع ترفض', not A.quick_task({'topic_id': made['id'], 'assignees': [who], 'text': 'x', 'issued_date': '2026-10-01'})['ok'])
coded = made
ok(A.add_topic('موضوع التاريخ', 'مضمون', '2026-10-01'))
made = [t for t in ok(A.register())['topics'] if t['name'] == 'موضوع التاريخ'][0]
ok(A.response({'topic_id': made['id'], 'content': 'x', 'kind': 'DIRECTIVE', 'date': '2026-10-05'}))
check('تاريخ الموضوع لا يتأخر عن إجراء عليه', not A.edit('topic', made['id'], {'name': 'موضوع التاريخ', 'text': 'مضمون', 'date': '2026-10-06'})['ok'])
ok(A.edit('topic', coded['id'], {'name': 'موضوع الرمز', 'text': 'المضمون المعتمد', 'date': '2026-10-05'}))
check('تصحيح تاريخ الموضوع', topics(A, 'spec')['موضوع الرمز']['date'] == '2026-10-05')

# حزمة من إصدار أحدث: ترفض كاملة برسالة واضحة
as_(B, 'm1'); key = B._key()
_, p10 = pack(A, 'spec', B, 'm1')
with zipfile.ZipFile(p10) as z:
    items = {n: z.read(n) for n in z.namelist()}
data = json.loads(items['data.json'])
next(r for r in data if r['table'] == 'topics')['data']['completed_feedbak'] = 'x'
items['data.json'] = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
m = json.loads(items['manifest.json']); import hashlib, hmac
m['data_sha256'] = hashlib.sha256(items['data.json']).hexdigest(); m['app_version'] = '99'
items['manifest.json'] = json.dumps(m, ensure_ascii=False, sort_keys=True).encode()
items['signature'] = hmac.new(key, items['manifest.json'], 'sha256').hexdigest().encode()
newer = str(Path(tempfile.mkdtemp()) / 'newer.zip')
with zipfile.ZipFile(newer, 'w') as z:
    for n, v in items.items():
        z.writestr(n, v)
as_(B, 'm1'); B._dialog = lambda multiple: [newer]
r = B.open_package()
check('العمود المجهول يكشف ولا يتجاهل', not r['ok'] and 'topics.completed_feedbak' in r['error'] and '99' in r['error'], r)

# Excel ومسمى المدير
as_(A, 'spec')
ok(A.save_settings({'manager_title': 'رئيس الهيئة'}))
out = ok(A.export_board_xlsx([topics(A, 'spec')['الأول']['id']]))
sheet = openpyxl.load_workbook(out).active
head = [c.value for c in sheet[5]]
check('وسيلة الإيصال في Excel', 'وسيلة الإيصال' in head and sheet[6][head.index('وسيلة الإيصال')].value == 'خطاب رسمي', head)
check('المسمى الجديد في عناوين Excel', 'توجيهات وردود رئيس الهيئة' in head and not [x for x in head if x and 'المدير' in x], head)
cols = desktop.import_xlsx.columns(out, sheet.title, 5)['mapping']
check('الملف بالمسمى الجديد يستورد', 'directives' in cols and 'replies' in cols, cols)
check('مسمى برموز يرفض', not A.save_settings({'manager_title': '<b>'})['ok'])

for api in (A, B):
    with closing(sp.connect(api.db_path)) as con:
        check('سلامة القاعدة', con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and not con.execute('PRAGMA foreign_key_check').fetchall())
import test_work
print(f'\n{test_work.passed} passed, {test_work.failed} failed (منها 21 من دورة العمل)')
