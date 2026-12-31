"""اختبارات المرحلة الخامسة: معاينة الحزمة قبل التصدير، وعرض التعارضات وحسمها."""
from contextlib import closing
from pathlib import Path
import sqlite3
import desktop
exec(Path(__file__).with_name('test_work.py').read_text(encoding='utf-8').split("a, _ = device('A')")[0])

def uid_of(api, name):
    with closing(sqlite3.connect(api.db_path)) as con:
        return con.execute('SELECT record_uuid FROM users WHERE username=?', (name,)).fetchone()[0]

def count(api, table):
    with closing(sqlite3.connect(api.db_path)) as con:
        return con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

a, _ = device('A'); b, _ = device('B')
as_(a, 'spec')
ok(a.response({'topic': 'التقارير السنوية', 'content': 'يرفع التقرير السنوي', 'kind': 'DIRECTIVE', 'date': '2026-12-12'}))
e1 = ok(a.ref_save('entity', 'الجهة الأولى'))
t = topic(a); who = [s for s in ok(a.register())['staff'] if s['name'] == 'm1'][0]['id']
ok(a.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who], 'units': [e1], 'text': 'إعداد التقرير', 'visible': True}))
ok(a.add_action({'topic_id': t['id'], 'kind': 'ALERT', 'content': 'خاص بالمرجعي'}))
to = uid_of(a, 'm1')
before = (count(a, 'topic_actions'), count(a, 'sync_packages'))
v = ok(a.preview_export(to))
items = [i for g in v['topics'] for i in g['items']]
check('المعاينة تعرض الموضوع والتوجيه والمتابعة', {'بيانات الموضوع', 'توجيه/رد', 'متابعة جهة'} <= {i['type'] for i in items}, items)
check('يوميات المرسل لا تظهر في المعاينة', 'خاص بالمرجعي' not in str(v))
check('كلها جديدة أول مرة', all(i['state'] == 'new' for i in items) and v['totals']['new'] == len(items), v['totals'])
check('المعاينة لا تغير شيئاً', before == (count(a, 'topic_actions'), count(a, 'sync_packages')))
ok(a.edit('task', tasks(a)[0]['id'], {'text': 'إعداد التقرير ورفعه', 'urgent': False}))
check('تغير البيانات بعد المعاينة يرفض التصدير', not a.export(to, v['token'])['ok'] and count(a, 'sync_packages') == 0)
v = ok(a.preview_export(to))
path = ok(a.export(to, v['token']))
check('التصدير بعد المعاينة', Path(path).is_file())
again = ok(a.preview_export(to))
states = {i['type']: i['state'] for g in again['topics'] for i in g['items']}
check('ما أرسل يعلم «أرسل سابقاً»', states['متابعة جهة'] == 'sent' and states['توجيه/رد'] == 'sent', states)
check('قيد التسليم جديد لم يكن في المعاينة الأولى فقط', states.get('يومية', 'sent') == 'sent', states)
as_(b, 'm1'); b._dialog = lambda multiple: [path]
snapshot = (count(b, 'topics'), count(b, 'sync_packages'))
seen = ok(b.open_package())
got = [i for g in seen['topics'] for i in g['items']]
check('معاينة الوارد تعرض المحتوى قبل الاعتماد', {'بيانات الموضوع', 'توجيه/رد', 'متابعة جهة'} <= {i['type'] for i in got} and all(i['state'] == 'new' for i in got) and seen['sender'], seen)
check('معاينة الوارد لا تغير القاعدة', snapshot == (count(b, 'topics'), count(b, 'sync_packages')) and '\u062e\u0627\u0635 \u0628\u0627\u0644\u0645\u0631\u062c\u0639\u064a' not in str(seen))
ok(b.approve_package())
# تعارض: الطرفان يعدلان الإفادة نفسها
k = tasks(b)[0]
ok(b.report(k['id'], 'بدأ العمل في المحافظة', 25, '', True))
send(b, 'm1', a, 'spec')
as_(a, 'spec')
ok(a.edit('task', tasks(a)[0]['id'], {'text': 'إعداد التقرير خلال أسبوع', 'urgent': True}))
ok(a.preview_export(to))
with closing(sqlite3.connect(b.db_path)) as con:
    con.execute("UPDATE followup_tasks SET task_content='إعداد التقرير خلال شهر', version_number=version_number+1"); con.commit()
as_(b, 'm1')
p2 = ok(a.export(to)); b._dialog = lambda multiple: [p2]
counts = ok(b.open_package())
check('الاختلاف يظهر في معاينة الوارد', any(i['state'] == 'conflict' for g in counts['topics'] for i in g['items']), counts)
ok(b.approve_package())
check('التعديل من الطرفين يصير اختلافاً', counts['conflicts'] >= 1, counts)
with closing(desktop.sp.connect(b.db_path)) as con:
    mine = desktop.package_view.conflicts(con, uid_of(b, 'm1'))
    boss = desktop.package_view.conflicts(con, uid_of(b, 'spec'))
c = [x for x in mine if x['kind'] == 'task'][0]
field = [d for d in c['diff'] if d['field'] == 'نص المتابعة'][0]
check('السياق: الموضوع والجهة والمرسل', 'التقارير السنوية' in c['where'] and 'الجهة الأولى' in c['where'] and c['sender'] == 'spec', c)
check('النصان كاملان', field['local'] == 'إعداد التقرير خلال شهر' and field['incoming'] == 'إعداد التقرير خلال أسبوع', field)
check('موضع الاختلاف مميز', [x[0] for x in field['local_parts'] if x[1]] == ['شهر'] and [x[0] for x in field['incoming_parts'] if x[1]] == ['أسبوع'], field)
check('من يستورد يملك كل خيارات الحسم', c['keep'] is True and c['take'] is True and c['edit'] is True, c)
as_(b, 'm1')
check('المتابع يرى الاختلاف في نافذته', c['id'] in [x['id'] for x in ok(b.conflicts())])
for x in boss:
    with closing(desktop.sp.connect(b.db_path)) as con:
        for choice in ('KEEP_LOCAL', 'TAKE_INCOMING'):
            allowed = x['keep'] if choice == 'KEEP_LOCAL' else x['take']
            row = con.execute('SELECT * FROM sync_conflicts WHERE record_uuid=?', (x['id'],)).fetchone()
            check(f'المتاح يطابق قواعد الحسم ({x["kind"]} {choice})', allowed == (choice in desktop.sp.allowed_choices(con, row, desktop.sp.user_id(con, uid_of(b, 'spec')))))
as_(a, 'spec')
with closing(desktop.sp.connect(b.db_path)) as con:
    desktop.sp.resolve_conflict(con, c['id'], 'TAKE_INCOMING', uid_of(b, 'm1'))
    left = desktop.package_view.conflicts(con, uid_of(b, 'm1'))
check('الحسم يزيل الاختلاف', c['id'] not in [x['id'] for x in left], left)
check('القيمة المعتمدة طبقت', tasks(b)[0]['text'] == 'إعداد التقرير خلال أسبوع' if (as_(b, 'm1') or True) else False, tasks(b))
check('اتساق القاعدتين', all(not sqlite3.connect(p.db_path).execute('PRAGMA foreign_key_check').fetchall() for p in (a, b)))
print(f'\n{passed} passed, {failed} failed')
