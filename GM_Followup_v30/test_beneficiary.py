"""الجهة المستفيدة ومرفقاتها، التغذية الراجعة، ومزامنتهما، والتصدير مع المرفقات، والترقية."""
import sqlite3, tempfile, shutil
from contextlib import closing
from pathlib import Path
import openpyxl
import desktop, export_xlsx
from test_work import check, ok, device, as_, send, topic, tasks
import test_work

A, root_a = device('المرجعي'); B, root_b = device('المتابع')
as_(A, 'spec')
e1 = ok(A.ref_save('entity', 'الجهة المنفذة')); ben = ok(A.ref_save('entity', 'الجهة الطالبة')); ben2 = ok(A.ref_save('entity', 'جهة ثانية'))
tmp = Path(tempfile.mkdtemp())
(tmp / 'مذكرة.pdf').write_bytes(b'%PDF memo'); (tmp / 'سري.txt').write_text('x', encoding='utf-8')
A._dialog = lambda multiple: [str(tmp / 'مذكرة.pdf')]
ok(A.pick_files('beneficiary'))
r = ok(A.add_topic('طلب الجهة', 'مذكرة مرفوعة', '2026-10-01', [ben], True))
t = topic(A)
check('الجهة المستفيدة تحفظ مع الموضوع', [x['name'] for x in t['beneficiaries']] == ['الجهة الطالبة'], t['beneficiaries'])
check('مرفقها منفصل عن مرفقات الموضوع', [f['name'] for f in t['beneficiary_files']] == ['مذكرة.pdf'] and not t['files'], t['beneficiary_files'])
f = t['beneficiary_files'][0]
ok(A.edit_attachment(f['id'], 'مذكرة الجهة', '12', ''))
check('تسمية المرفق وترقيمه', (topic(A)['beneficiary_files'][0]['name'], str(topic(A)['beneficiary_files'][0]['number'])) == ('مذكرة الجهة.pdf', '12'))
ok(A.response({'topic_id': t['id'], 'content': 'يلبى الطلب', 'kind': 'DIRECTIVE', 'date': '2026-10-02'}))
t = topic(A); who = [s for s in ok(A.register())['staff'] if s['name'] == 'm1'][0]['id']
ok(A.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who], 'units': [e1], 'text': 'تنفيذ', 'visible': True}))
check('المستفيدة غير المنفذة', [u['name'] for u in tasks(A)[0]['units']] == ['الجهة المنفذة'])
send(A, 'spec', B, 'm1'); as_(B, 'm1')
b = topic(B)
check('تصل المتابع مع مرفقها', [x['name'] for x in b['beneficiaries']] == ['الجهة الطالبة'] and str(b['beneficiary_files'][0]['number']) == '12', b['beneficiaries'])
check('المتابع لا يعدل الجهة', not B.set_beneficiaries(b['id'], [ben2])['ok'])
k = tasks(B)[0]
ok(B.entity_report({'task_id': k['id'], 'text': 'تعذر', 'pct': 25, 'date': '2026-10-03', 'obstacle': 'لا يوجد اعتماد', 'visible': True}))
send(B, 'm1', A, 'spec'); as_(A, 'spec')
ob = tasks(A)[0]['obstacles'][0]
reply = ok(A.obstacle_reply(ob['id'], 'يعتمد المبلغ', '2026-10-04'))
send(A, 'spec', B, 'm1'); as_(B, 'm1')
check('المرجعي ليس متابع الجهة فلا يكتبها', not A.save_feedback(reply, 'x')['ok'])
check('الفارغة ترفض', not B.save_feedback(reply, '  ')['ok'])
ok(B.save_feedback(reply, 'صرف المبلغ'))
x = tasks(B)[0]['obstacles'][0]['replies'][0]
check('التغذية الراجعة على التعقيب', x['feedback']['text'] == 'صرف المبلغ', x)
check('لا تنشئ متابعة ولا إفادة', len(tasks(B)) == 1 and len(tasks(B)[0]['reports']) == 1)
check('لا تظهر في اليوميات', not [a for a in ok(B.topic_work(b['id']))['diary'] if a['kind'] == 'FEEDBACK'])
c = send(B, 'm1', A, 'spec'); as_(A, 'spec')
check('تصل المرجعي', tasks(A)[0]['obstacles'][0]['replies'][0]['feedback']['text'] == 'صرف المبلغ' and not c['conflicts'], c)
as_(B, 'm1'); ok(B.save_feedback(reply, 'صرف المبلغ وسلم'))
c = send(B, 'm1', A, 'spec'); as_(A, 'spec')
check('تعديلها يحدث دون تكرار أو تعارض', tasks(A)[0]['obstacles'][0]['replies'][0]['feedback']['text'] == 'صرف المبلغ وسلم' and not c['conflicts'], c)
c = send(A, 'spec', B, 'm1'); as_(A, 'spec')
check('إرجاعها إلى المتابع دون تعارض', not c['conflicts'], c)

# إزالة الجهة وإعادتها وإزالتها تنتقل
for wanted, label in (([ben2], 'تبديل'), ([ben, ben2], 'إعادة'), ([ben2], 'إزالة ثانية'), ([ben], 'إعادة ثانية')):
    as_(A, 'spec'); ok(A.set_beneficiaries(t['id'], wanted))
    names = sorted(x['name'] for x in topic(A)['beneficiaries'])
    c = send(A, 'spec', B, 'm1'); as_(B, 'm1')
    got = sorted(x['name'] for x in topic(B)['beneficiaries'])
    check(f'الجهة المستفيدة: {label}', got == names and len(names) == len(wanted) and not c['conflicts'], (names, got, c))

# التصدير مع المرفقات والحجب
as_(A, 'spec')
A._dialog = lambda multiple: [str(tmp / 'سري.txt')]
ok(A.add_files('followup_tasks', tasks(A)[0]['id']))
with closing(sqlite3.connect(A.db_path)) as con:
    con.execute("UPDATE attachments SET is_visible=0 WHERE display_name='سري.txt'"); con.commit()
ok(A.save_settings({'xlsx_export_dir': str(tmp / 'out')}))
path = Path(ok(A.export_board_xlsx([t['id']])))
info = ok(A.export_info())
names = sorted(p.name for p in (path.parent / 'المرفقات').rglob('*') if p.is_file())
check('مجلد فيه الملف والمرفقات', path.parent.parent == tmp / 'out' and info['copied'] == 2 and names == ['12 - مذكرة الجهة.pdf', 'سري.txt'] and not info['failed'], (names, info))
ws = openpyxl.load_workbook(path).active
heads = [c.value for c in ws[5]]; row = dict(zip(heads, [c.value for c in ws[6]]))
check('العمودان في الملف', heads[4] == 'الجهة المستفيدة' and 'رقم 12' in row['الجهة المستفيدة'] and 'صرف المبلغ وسلم' in row['التغذية الراجعة بما تم إنجازه'], row)
as_(A, 'm1'); ok(A.save_settings({'xlsx_export_dir': str(tmp / 'out2')}))
path = Path(ok(A.export_board_xlsx([t['id']])))
names = [p.name for p in path.parent.rglob('*') if p.is_file()]
check('المحجوب لا يخرج لمن لا يراه', 'سري.txt' not in names, names)
as_(A, 'spec'); ok(A.save_settings({'xlsx_attach': '0', 'xlsx_export_dir': str(tmp / 'out3')}))
path = Path(ok(A.export_board_xlsx([t['id']])))
check('يمكن تصدير الملف وحده', path.parent == tmp / 'out3' and ok(A.export_info())['copied'] == 0)
# إعداد أعمدة محفوظ من الإصدار السابق (20 عموداً)
old = export_xlsx.plan('[' + ','.join('{"c":%d,"on":true,"title":""}' % i for i in range(20)) + ']')
check('الإعداد القديم يأخذ العمودين في موضعهما', [c for c, _ in old] == export_xlsx.ORDER, old)

# الترقية من الإصدار السابق
with closing(sqlite3.connect(A.db_path)) as con:
    for table, column in (('topic_entities', 'removed'), ('attachments', 'purpose'), ('topic_actions', 'ref_uuid')):
        con.execute(f'ALTER TABLE {table} DROP COLUMN {column}')
    con.commit(); n = [con.execute(f'SELECT count(*) FROM {x}').fetchone()[0] for x in ('topics', 'attachments', 'topic_actions', 'topic_entities')]
C = desktop.Api(root_a, root_a / 'cfg')
with closing(sqlite3.connect(C.db_path)) as con:
    check('الترقية تبقي السجلات وسلامة القاعدة', n == [con.execute(f'SELECT count(*) FROM {x}').fetchone()[0] for x in ('topics', 'attachments', 'topic_actions', 'topic_entities')]
          and con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and not con.execute('PRAGMA foreign_key_check').fetchall())

print(f'\n{test_work.passed} passed, {test_work.failed} failed')
raise SystemExit(bool(test_work.failed))
