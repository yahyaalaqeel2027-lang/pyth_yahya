"""اختبارات تعديلات الإعدادات والمرفقات والدخول: الترقيم، بيانات المرفق ومزامنتها، أعمدة التصدير، الألوان، والترقية."""
import json, sqlite3, tempfile
from contextlib import closing
from pathlib import Path
import openpyxl
import desktop, export_xlsx
from test_work import check, ok, device, as_, send, topic, tasks
import test_work

A, root_a = device('جهاز المختص')

# ---- الترقيم
as_(A, 'spec')
ok(A.response({'topic': 'موضوع سابق', 'content': 'يرفع', 'kind': 'DIRECTIVE', 'date': '2026-03-01'}))
con = desktop.sp.connect(A.db_path)
import app_service as s
ok(A.save_settings({'topic_number_start': '700'}))
st = ok(A.get_settings())
check('الإعداد محفوظ', st['topic_number_start'] == '700', st['topic_number_start'])
check('الرقم التالي من البداية المحددة', s.next_topic_number(con, '2026-05-05') == '700', s.next_topic_number(con, '2026-05-05'))
check('السنة الجديدة تبدأ من الرقم نفسه', s.next_topic_number(con, '2027-01-01') == '700')
ok(A.save_settings({'topic_number_start': '1'}))
check('بداية أقل من المستعمل لا تكرر رقماً', s.next_topic_number(con, '2026-05-05') == '2')
check('رقم غير صالح يرفض', not A.save_settings({'topic_number_start': '0'})['ok'])
as_(A, 'm1'); A.save_settings({'topic_number_start': '900'}); as_(A, 'spec')
check('المتابع لا يغير الترقيم', ok(A.get_settings())['topic_number_start'] == '1')

# ---- ألوان وأعمدة
check('ألوان صالحة', A.save_settings({'colors': json.dumps({'sidebar': '#112233'})})['ok'])
check('لون غير صالح يرفض', not A.save_settings({'colors': json.dumps({'sidebar': 'red;}'})})['ok'])
check('شفافية خارج المدى ترفض', not A.save_settings({'login_opacity': '200'})['ok'])
n = len(export_xlsx.HEADERS)
cols = [{'c': c, 'on': True, 'title': ''} for c in range(n)]
check('إخفاء كل الأعمدة يرفض', not A.save_settings({'xlsx_columns': json.dumps([dict(x, on=False) for x in cols])})['ok'])
check('أعمدة ناقصة ترفض', not A.save_settings({'xlsx_columns': json.dumps(cols[:3])})['ok'])
custom = [cols[2], cols[0], cols[1]] + cols[3:]
custom[0] = dict(custom[0], title='=عنوان'); custom[1] = dict(custom[1], on=False)
ok(A.save_settings({'xlsx_columns': json.dumps(custom), 'xlsx_title': 'تقريرنا'}))
out = Path(tempfile.mkdtemp()) / 'x.xlsx'
A._save_dialog = lambda *a, **k: str(out)
ok(A.save_settings({'xlsx_export_dir': str(out.parent)}))
path = ok(A.export_board_xlsx([topic(A)['id']]))
path = path if isinstance(path, str) else path.get('path')
ws = openpyxl.load_workbook(path).active
heads = [c.value for c in ws[5]]
check('الترتيب والحذف وإعادة التسمية', len([h for h in heads if h]) == n - 1 and heads[0] == '=عنوان' and export_xlsx.HEADERS[0] not in heads, heads[:4])
check('العنوان المخصص، ولا معادلات', ws['A1'].value == 'تقريرنا' or any(c.value == 'تقريرنا' for r in ws.iter_rows(max_row=4) for c in r))
check('اسم العمود نص لا معادلة', ws['A5'].data_type != 'f', ws['A5'].data_type)

# ---- المرفقات
B, root_b = device('جهاز المتابع')
as_(A, 'spec')
tid = topic(A)['id']
src = Path(tempfile.mkdtemp()) / 'محضر.pdf'; src.write_bytes(b'%PDF test')
A._dialog = lambda multiple: [str(src)]
ok(A.add_files('topics', tid))
e1 = ok(A.ref_save('entity', 'الجهة الأولى')); t = topic(A)
who = [x for x in ok(A.register())['staff'] if x['name'] == 'm1'][0]['id']
ok(A.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who], 'units': [e1], 'text': 'إعداد', 'visible': True}))
send(A, 'spec', B, 'm1'); as_(A, 'spec')
f = topic(A)['files'][0]
ok(A.edit_attachment(f['id'], 'محضر الاجتماع', '45/م', 'نسخة موقعة'))
g = topic(A)['files'][0]
check('الاسم والرقم والتفاصيل', (g['name'], g['number'], g['description']) == ('محضر الاجتماع.pdf', '45/م', 'نسخة موقعة'), g)
check('الاسم الفارغ يرفض', not A.edit_attachment(f['id'], '  ', '', '')['ok'])
send(A, 'spec', B, 'm1')
h = topic(B)['files'][0]
check('التعديل يصل في الحزمة', (h['name'], h['number'], h['description']) == ('محضر الاجتماع.pdf', '45/م', 'نسخة موقعة'), h)
r = B.edit_attachment(h['id'], 'عبث', '', '')
check('غير الرافع لا يعدل', not r['ok'], r)
counts = send(A, 'spec', B, 'm1')
check('إعادة الإرسال دون تعارض', not counts.get('conflicts'), counts)

# ---- الدخول
A.logout()
state = ok(A.state())
names = [u['username'] for u in state['users']]
check('قائمة الدخول فيها المستخدمون والمدير آخراً', set(names) == {'spec', 'm1', 'm2', 'admin'} and names[-1] == 'admin', names)
check('لا تخرج كلمات المرور', 'password' not in json.dumps(state))
ok(A.login('spec', 'Password-1'))
check('لا قائمة بعد الدخول', 'users' not in ok(A.state()))

# ---- الترقية من قاعدة بلا عمود التفاصيل
con.close()
with closing(sqlite3.connect(A.db_path)) as c:
    c.execute('ALTER TABLE attachments DROP COLUMN description'); c.commit()
    before = c.execute('SELECT * FROM attachments ORDER BY 1').fetchall()
C = desktop.Api(root_a, root_a / 'cfg')
with closing(sqlite3.connect(C.db_path)) as c:
    after = c.execute('SELECT * FROM attachments ORDER BY 1').fetchall()
    check('الترقية تضيف العمود وتبقي السجلات', [r[:-1] for r in after] == before and all(r[-1] is None for r in after))
    check('سلامة القاعدة', c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and not c.execute('PRAGMA foreign_key_check').fetchall())

print(f'\n{test_work.passed} passed, {test_work.failed} failed')
raise SystemExit(bool(test_work.failed))
