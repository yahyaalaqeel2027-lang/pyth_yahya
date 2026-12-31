"""متابعات خارج المصفوفة، وحذف المرفق ومزامنته، وألوان Excel واتجاه عناوينه."""
import tempfile, zipfile
from pathlib import Path
import openpyxl
from test_work import check, ok, device, as_, send, topic, tasks
import test_work

A, root_a = device('المرجعي'); B, root_b = device('المتابع')
tmp = Path(tempfile.mkdtemp())
(tmp / 'أ.txt').write_text('a', encoding='utf-8'); (tmp / 'ب.txt').write_text('b', encoding='utf-8')
as_(A, 'spec')
unit = ok(A.ref_save('entity', 'الجهة المنفذة'))
ok(A.add_topic('موضوع رسمي', 'مضمون', '2026-10-01'))
t = topic(A)
who = [s for s in ok(A.register())['staff'] if s['name'] == 'm1'][0]['id']
ok(A.quick_task({'topic_id': t['id'], 'assignees': [who], 'units': [unit], 'text': 'تنفيذ', 'visible': True}))
A._dialog = lambda multiple: [str(tmp / 'أ.txt')]
ok(A.add_files('topics', t['id']))

# خارج المصفوفة
ext = ok(A.outside_save(None, 'اتصال خاص بالمورد', 'متابعة هاتفية', 0))
ok(A.outside_entry(ext, {'content': 'اتصلت ولم يرد', 'direction': 'OUT', 'medium': 'هاتف', 'persons': 'المدير', 'date': '2026-10-02'}))
ok(A.outside_entry(ext, {'content': 'رد ووعد بالإرسال', 'direction': 'IN', 'date': '2026-10-03', 'time': '09:30'}))
x = ok(A.outside_list())[0]
check('موضوع ومتابعتان', x['title'] == 'اتصال خاص بالمورد' and [e['date'] for e in x['entries']] == ['2026-10-03', '2026-10-02'])
check('لا يظهر في السجل العام', [i['name'] for i in ok(A.register())['topics']] == ['موضوع رسمي'])
check('لا يظهر في السجل الزمني الأول', 'المورد' not in str(ok(A.timeline())) and 'ووعد' not in str(ok(A.timeline())))
send(A, 'spec', B, 'm1'); as_(B, 'm1')
check('لا ينتقل بالمزامنة', ok(B.outside_list()) == [] and 'ووعد' not in str(ok(B.register())))
pkg = max((root_a / 'd').rglob('*.zip') if (root_a / 'd').exists() else root_a.rglob('*.zip'), key=lambda p: p.stat().st_mtime)
with zipfile.ZipFile(pkg) as z:
    check('ليس في ملف الحزمة', all('ووعد'.encode() not in z.read(n) for n in z.namelist()))
as_(A, 'm1')
check('خاص بصاحبه على الجهاز نفسه', ok(A.outside_list()) == [] and not A.outside_entry(ext, {'content': 'x'})['ok']
      and not A.outside_save(ext, 'تغيير')['ok'] and not A.outside_cancel(x['entries'][0]['id'], 'x')['ok'])
as_(A, 'admin')
check('مدير النظام لا يستعملها', not A.outside_list()['ok'])
as_(A, 'spec')
check('القيد يحتاج مضموناً', not A.outside_entry(ext, {'content': ' '})['ok'])
check('الإلغاء يحتاج سبباً', not A.outside_cancel(x['entries'][0]['id'], '')['ok'])
opened = []; A._open = opened.append
path = Path(ok(A.outside_print({'topic': ext, 'title': 'سجلي', 'content': True, 'persons': True})))
html = path.read_text(encoding='utf-8')
check('طباعة السجل', 'سجلي' in html and 'ووعد' in html and 'متابعة هاتفية' in html and opened)
html = Path(ok(A.outside_print({'from': '2026-10-03', 'persons': False}))).read_text(encoding='utf-8')
check('الطباعة بالتاريخ', 'ووعد' in html and 'لم يرد' not in html)
ok(A.outside_cancel(x['entries'][0]['id'], 'خطأ'))
check('الملغى يبقى مشطوباً ولا يطبع', ok(A.outside_list())[0]['entries'][0]['cancelled'] == 'خطأ'
      and 'ووعد' not in Path(ok(A.outside_print({'topic': ext}))).read_text(encoding='utf-8'))
ok(A.outside_save(ext, 'اتصال خاص بالمورد', '', 100))
check('مكتمل', ok(A.outside_list())[0]['percent'] == 100 and not A.outside_save(ext, 'x', '', 150)['ok'])

# حذف المرفق
as_(B, 'm1')
fa = topic(B)['files'][0]
check('المتابع لا يحذف مرفق المرجعي', not B.delete_attachment(fa['id'])['ok'] and topic(B)['files'])
B._dialog = lambda multiple: [str(tmp / 'ب.txt')]
k = tasks(B)[0]
ok(B.add_files('followup_tasks', k['id']))
send(B, 'm1', A, 'spec') if False else None
ok(B.entity_report({'task_id': k['id'], 'text': 'بدأ التنفيذ', 'pct': 25, 'date': '2026-10-03', 'visible': True}))
send(B, 'm1', A, 'spec'); as_(A, 'spec')
check('مرفق المتابع وصل', [f['name'] for f in tasks(A)[0]['files']] == ['ب.txt'])
as_(B, 'm1'); ok(B.delete_attachment(tasks(B)[0]['files'][0]['id']))
check('يختفي عند صاحبه', not tasks(B)[0]['files'])
c = send(B, 'm1', A, 'spec'); as_(A, 'spec')
check('حذف المتابع ينتقل إلى المرجعي', not tasks(A)[0]['files'] and not c['conflicts'], c)
ok(A.delete_attachment(topic(A)['files'][0]['id']))
c = send(A, 'spec', B, 'm1'); as_(B, 'm1')
check('حذف المرجعي ينتقل إلى المتابع', not topic(B)['files'] and not c['conflicts'], c)
as_(A, 'spec')
check('المحذوف لا يفتح', not A.preview(fa['id'])['ok'])

# ألوان واتجاه Excel
ok(A.save_settings({'xlsx_export_dir': str(tmp / 'out'), 'xlsx_head_color': '#172b4d', 'xlsx_first_color': '#fff2cc', 'xlsx_head_dir': 'up'}))
ws = openpyxl.load_workbook(ok(A.export_board_xlsx([t['id']]))).active
check('صف العناوين ملون ونصه فاتح ورأسي', ws['B5'].fill.fgColor.rgb.endswith('172B4D') and ws['B5'].font.color.rgb.endswith('FFFFFF')
      and ws['B5'].alignment.textRotation == 90)
check('العمود الأول ملون وحده', ws['A6'].fill.fgColor.rgb.endswith('FFF2CC') and ws['B6'].fill.fill_type is None)
check('لون أو اتجاه غير صالح يرفض', not A.save_settings({'xlsx_head_color': 'red'})['ok'] and not A.save_settings({'xlsx_head_dir': 'x'})['ok'])
ok(A.save_settings({'xlsx_head_color': '', 'xlsx_first_color': '', 'xlsx_head_dir': ''}))
ws = openpyxl.load_workbook(ok(A.export_board_xlsx([t['id']]))).active
check('دون ألوان كما كان', ws['B5'].fill.fill_type is None and ws['A6'].fill.fill_type is None and not ws['B5'].alignment.textRotation)
print(f'\n{test_work.passed} passed, {test_work.failed} failed')
