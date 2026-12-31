"""اختبارات التقارير: دقة الأرقام دون تضخيم، التصفية، الصلاحيات، تطابق Excel والطباعة، وتقرير الصور وPDF."""
import re
import shutil
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import openpyxl
from PIL import Image

import app_service as app
import desktop
import report_output

passed = failed = 0


def check(name, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += not cond
    print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else f'  -> {extra}'))


def ok(r):
    assert r['ok'], r.get('error')
    return r['data']


def as_(user):
    A.logout()
    ok(A.login(user, 'Password-1'))


root = Path(tempfile.mkdtemp())
A = desktop.Api(root, root / 'cfg')
A._open = lambda p: None
ok(A.first_run('مرجعي', 'admin', 'مدير', 'Password-1'))
ok(A.login('admin', 'Password-1'))
for u, r in (('spec', 'SPECIALIST'), ('m1', 'FOLLOWUP_MEMBER'), ('m2', 'FOLLOWUP_MEMBER')):
    ok(A.add_user(u, u, r, 'Password-1'))
as_('spec')
u1, u2, ben = (ok(A.ref_save('entity', n)) for n in ('المالية', 'الشؤون', '=جهة <طالبة>'))
ok(A.add_topic('أول', 'مضمون أول', '2026-10-01', [ben], False, 'خطاب'))
ok(A.add_topic('ثان', 'مضمون ثان', '2026-11-05', None, False, 'اتصال'))
ok(A.add_topic('ثالث', 'بلا تكليف', '2026-11-20'))
topic = lambda name: next(t for t in ok(A.register())['topics'] if t['name'] == name)
staff = {s['name']: s['id'] for s in ok(A.register())['staff']}
ok(A.response({'topic_id': topic('أول')['id'], 'content': 'وجه <b>بكذا</b>', 'kind': 'DIRECTIVE', 'date': '2026-10-02'}))
# إسناد لجهتين ينشئ متابعة لكل جهة، والموضوع يعد مرة واحدة
ok(A.quick_task({'topic_id': topic('أول')['id'], 'assignees': [staff['m1']], 'units': [u1, u2], 'text': 'تنفيذ أ', 'visible': True, 'issued_date': '2026-10-03', 'due': '2026-10-10'}))
ok(A.quick_task({'topic_id': topic('ثان')['id'], 'assignees': [staff['m2']], 'units': [u2], 'text': 'تنفيذ ب', 'visible': True, 'issued_date': '2026-11-06'}))
tasks = lambda name: [k for d in topic(name)['directives'] for k in d['tasks']]
as_('m1')
ok(A.entity_report({'task_id': tasks('أول')[0]['id'], 'text': '=بدأ', 'pct': 25, 'date': '2026-10-04', 'obstacle': 'عائق', 'visible': True}))
as_('m2')
ok(A.entity_report({'task_id': tasks('ثان')[0]['id'], 'text': 'أنجز', 'pct': 100, 'date': '2026-11-08', 'visible': True}))
as_('spec')
ok(A.obstacle_reply(tasks('أول')[0]['obstacles'][0]['id'], 'تعقيب', '2026-10-05'))

kpi = lambda r: {i['key']: i['value'] for i in r['indicators']}
r = ok(A.report_view({}, 'unit', 'topics'))
k = kpi(r)
with closing(desktop.sp.connect(A.db_path)) as con:
    count = lambda q: con.execute(q).fetchone()[0]
    check('الموضوعات تطابق القاعدة', k['topics'] == count('SELECT count(*) FROM topics') == 3, k)
    check('التكليفات تطابق القاعدة', k['tasks'] == count('SELECT count(*) FROM followup_tasks') == 3, k)
    check('العوائق تطابق القاعدة', k['obstacles'] == count('SELECT count(*) FROM obstacles') == 1, k)
    check('التعقيبات تطابق القاعدة', k['replies'] == count('SELECT count(*) FROM obstacle_directives') == 1, k)
    check('التوجيهات تطابق القاعدة', k['directives'] == count('SELECT count(*) FROM director_responses') == 1, k)
check('الحالات تجمع إلى الإجمالي', k['done'] + k['waiting'] + k['stuck'] == k['topics'], k)
check('المتأخر والمعدلات', k['late'] == 2 and k['rate'] == 0 and k['task_rate'] == 33, k)
rows = {row[0]: row for row in r['group']['rows']}
check('التجميع حسب جهة التنفيذ', rows['المالية'][1] == 1 and rows['الشؤون'][1] == 2 and rows['الشؤون'][5] == 2 and sum(x[5] for x in rows.values()) == 3, r['group']['rows'])
check('ثلاثة أشهر أو أكثر في المخطط المتصل', any(c['rows'][0][0] == '2026-10' and c['rows'][-1][0] == '2026-11' for c in r['charts'] if c['kind'] == 'line'), [c['title'] for c in r['charts']])
svg = ''.join(c['svg'] for c in r['charts'])
check('أسماء المستخدم مهربة في الرسم', '<طالبة>' not in svg and '&lt;طالبة&gt;' in svg)

for name, flt, want in (('الفترة', {'from': '2026-11-01', 'to': '2026-11-30'}, 2), ('الحالة', {'state': 'waiting'}, 2),
                        ('جهة التنفيذ', {'unit': 'المالية'}, 1), ('المتابع', {'follower': 'm2'}, 1), ('المستفيدة', {'beneficiary': '=جهة <طالبة>'}, 1),
                        ('الوسيلة', {'medium': 'خطاب'}, 1), ('المتأخر', {'late': '1'}, 1), ('النوع', {'kind': ok(A.report_view())['options']['kind'][0]}, 1),
                        ('بحث', {'q': 'ثالث'}, 1), ('لا نتيجة', {'number': '999'}, 0)):
    got = kpi(ok(A.report_view(flt)))['topics']
    check('تصفية ' + name, got == want, got)
p = ok(A.report_view({'from': '2026-11-01', 'to': '2026-12-01'}))['previous']
check('المقارنة بالفترة السابقة', p and p['values']['topics'] == 1 and p['to'] == '2026-10-31', p)
check('فترة مقلوبة ترفض', not A.report_view({'from': '2026-11-30', 'to': '2026-11-01'})['ok'])
for by in ('beneficiary', 'classification', 'follower', 'state', 'month', 'year', 'medium'):
    check('تجميع ' + by, ok(A.report_view({}, by))['group']['rows'])

# الصلاحيات
as_('m1')
m = ok(A.report_view({}, 'follower', 'tasks'))
check('المتابع لا يرى إلا موضوعه', kpi(m)['topics'] == 1 and kpi(m)['tasks'] == 2 and m['table']['rows'][0][4] == 'm1' and m['options']['follower'] == ['m1'], m['table'])
as_('admin')
check('مدير النظام لا يفتح التقارير', not A.report_view()['ok'] and not A.report_photos([])['ok'])
as_('spec')

# Excel
path = ok(A.report_excel({'state': 'stuck'}, 'unit', None))
wb = openpyxl.load_workbook(path)
screen = ok(A.report_view({'state': 'stuck'}, 'unit', 'tasks'))
sheet = wb['تقرير التكليفات']
values = [[('' if c is None else c) for c in row] for row in sheet.iter_rows(min_row=3, values_only=True)]
check('Excel يطابق الشاشة (الأعمدة)', values[0] == screen['table']['columns'], values[0])
check('Excel يطابق الشاشة (الصفوف)', values[1:] == screen['table']['rows'], (values[1:], screen['table']['rows']))
summary = {row[0]: row[1] for row in wb['الملخص'].iter_rows(min_row=6, values_only=True)}
check('Excel يطابق المؤشرات', all(summary[i['label']] == i['value'] for i in screen['indicators']), summary)
check('معايير التصفية مكتوبة', any('متعطل' in str(c.value) for c in wb['الملخص']['A']))
check('لا معادلات من نص المستخدم', not any(c.data_type == 'f' for ws in wb for row in ws for c in row))
import zipfile
check('ملف Excel يحوي مخططات', any(n.startswith('xl/charts/') for n in zipfile.ZipFile(path).namelist()))
only = openpyxl.load_workbook(ok(A.report_excel({}, 'unit', ['tasks'])))
check('اختيار الأقسام', only.sheetnames == ['تقرير التكليفات'], only.sheetnames)

# صفحة الطباعة
page = Path(ok(A.report_print({}, 'unit', None, False))).read_text(encoding='utf-8')
check('الطباعة RTL ومعايير', 'dir="rtl"' in page and 'معايير التصفية: كل السجلات' in page)
check('نص المستخدم مهرب', '<b>بكذا</b>' not in page and '&lt;b&gt;بكذا' in page)
check('صفوف التكليفات في الطباعة', 'تقرير التكليفات (3)' in page)

# الصور
img = Path(tempfile.mkdtemp())
for i, color in enumerate(('red', 'green', 'blue', 'white', 'black'), 1):
    Image.new('RGB', (2400, 1800), color).save(img / f'صورة {i}.jpg')
(img / 'مستند.txt').write_text('x', encoding='utf-8')
with closing(desktop.sp.connect(A.db_path)) as con:
    def attach(table, record, name, visible=True):
        with app.tx(con):
            app.add_attachment(con, A._actor, table, record, img / name, A._data, visible)
    for i in (1, 2, 3):
        attach('topics', topic('أول')['id'], f'صورة {i}.jpg')
    attach('topics', topic('أول')['id'], 'مستند.txt')
    attach('topics', topic('ثان')['id'], 'صورة 4.jpg')
    attach('topics', topic('أول')['id'], 'صورة 5.jpg', visible=False)
ids = [topic('أول')['id'], topic('ثان')['id'], topic('ثالث')['id']]
groups = ok(A.report_photos(ids))
names = [f['name'] for g in groups for f in g['items']]
check('الصور وحدها مجمعة حسب الموضوع', len(groups) == 2 and 'مستند.txt' not in names and len(names) >= 4, names)
every = [f['id'] for g in groups for f in g['items']]
out = ok(A.report_photos_print(ids, every, {'columns': '2'}))
page = Path(out['path']).read_text(encoding='utf-8')
figs = re.findall(r'<figure><img [^>]+><figcaption>(.*?)</figcaption></figure>', page)
check('كل صورة وتسميتها تحتها في إطار واحد', len(figs) == out['count'] == len(every), (len(figs), out))
check('التسمية فيها رقم واسم', all(('مرفق رقم' in c or 'صورة ' in c) and '.jpg' in c for c in figs), figs)
check('عنوان الموضوع ورقمه', page.count('<section class="topic">') == 2 and f'الموضوع {topic("أول")["number"]}: أول' in page)
check('الصور مصغرة', len(page) < 3_000_000, len(page))
one = ok(A.report_photos_print(ids, every[:1], {}))
check('اختيار صورة بعينها', one['count'] == 1)
check('لا اختيار يرفض', not A.report_photos_print(ids, [], {})['ok'])
as_('m2')
check('متابع آخر لا يطبع صور غيره ولو طلبها بمعرفها', not A.report_photos_print(ids, [f['id'] for g in groups if g['name'] == 'أول' for f in g['items']], {})['ok'])
check('ولا تظهر له', [g['name'] for g in ok(A.report_photos(ids))] == ['ثان'])
as_('spec')

# PDF
if report_output.find_browser() is None:
    for name in ('chromium', 'chrome'):
        import glob
        found = glob.glob(f'/opt/**/{name}', recursive=True) + glob.glob(str(Path.home() / f'.cache/ms-playwright/*/chrome-linux*/{name}'))
        if found:
            import os
            os.environ['GM_PDF_BROWSER'] = found[0]
            break
if report_output.find_browser():
    pdf = Path(ok(A.report_print({}, 'unit', None, True)))
    check('PDF للتقرير', pdf.read_bytes()[:5] == b'%PDF-')
    pics = Path(ok(A.report_photos_print(ids, every, {'pdf': True, 'columns': '1'}))['path'])
    check('PDF للصور', pics.read_bytes()[:5] == b'%PDF-')
    if shutil.which('pdfinfo'):
        pages = int(re.search(r'Pages:\s+(\d+)', subprocess.run(['pdfinfo', str(pics)], capture_output=True, text=True).stdout)[1])
        check('تعدد الصفحات للصور', pages >= len(every) // 1 and pages >= 2, pages)
else:
    print('SKIP لا متصفح لإنشاء PDF على هذا الجهاز')

print(f'{passed} passed, {failed} failed')
