"""سلامة الإدخال، واتساق البيانات خلال دورة عمل طويلة بين جهازين."""
import random, sys
from contextlib import closing
from datetime import date, timedelta
import app_service as app
exec(open('test_register.py', encoding='utf-8').read().split("a, ra = device(")[0])   # أدوات الاختبار نفسها

a, _ = device('member-device'); b, _ = device('spec-device')
as_(b, 'spec')
for i in range(3):
    ok(b.response({'topic': f'موضوع {i}', 'content': 'توجيه', 'kind': 'DIRECTIVE', 'date': '2026-01-01'}))
units = [ok(b.ref_save('entity', f'جهة {i}')) for i in range(3)]
d = ok(b.register()); who = [s for s in d['staff'] if s['name'] == 'm1'][0]['id']
for i, t in enumerate(d['topics']):
    ok(b.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who],
                     'units': [units[i]], 'text': 'تكليف', 'visible': True}))
send(b, 'spec', a, 'm1', 'start')

tasks = lambda api: [k for t in ok(api.register())['topics'] for x in t['directives'] for k in x['tasks']]
task = lambda i: sorted(tasks(a), key=lambda k: k['id'])[i]
today = date.today()

# ---- رفض الإدخال الخاطئ دون أي أثر
as_(a, 'm1')
def snapshot():
    with closing(desktop.sp.connect(a.db_path)) as con:
        return [tuple(r) for table in ('followup_reports', 'topic_actions', 'followup_report_history', 'followup_tasks', 'obstacles')
                for r in con.execute(f'SELECT * FROM {table} ORDER BY 1')]
tid = task(0)['id']; good = {'task_id': tid, 'text': 'إفادة', 'pct': 25}
before = snapshot()
for name, bad in (('نص فارغ', {'text': ''}), ('مسافات فقط', {'text': '   \n '}), ('بلا حالة', {'pct': None}),
                  ('حالة 10', {'pct': 10}), ('حالة 75 جديدة', {'pct': 75}), ('حالة نصية', {'pct': '50'}),
                  ('تاريخ خاطئ', {'date': '2026-13-40'}), ('وقت خاطئ', {'time': '99:99'}),
                  ('متابعة غير معروفة', {'task_id': 'x'}), ('تاريخ عائق مع نص فارغ', {'text': '', 'obstacle': 'عائق'})):
    r = a.entity_report(dict(good, **bad))
    check('يرفض: ' + name, not r['ok'] and r.get('error') and snapshot() == before, r)

ok(a.entity_report(dict(good, text='  أولى  ')))
check('تزال المسافات الزائدة', task(0)['report']['text'] == 'أولى', task(0)['report'])
entry = task(0)['reports'][-1]['id']; before = snapshot()
for name, call_ in (('تعديل بنص فارغ', lambda: a.edit_report(entry, ' ')), ('تعديل بحالة 150', lambda: a.edit_report(entry, 'x', 150)),
                    ('إلغاء بلا سبب', lambda: a.cancel_report(entry, '  ')), ('تعديل معرف خاطئ', lambda: a.edit_report('x', 'x'))):
    r = call_()
    check('يرفض: ' + name, not r['ok'] and snapshot() == before, r)
as_(b, 'spec')
r = b.edit_report(entry, 'ليست لي'); r2 = b.entity_report(dict(good, text='ليست لي'))
check('الحساب المرجعي لا يعدل إفادة المتابع', not r['ok'] and not r2['ok'], (r, r2))

# ---- النسبة القديمة والظهور
as_(a, 'm1'); t1 = task(1)['id']
ok(a.report(t1, 'قديمة', 75, '', True))
ok(a.entity_report({'task_id': t1, 'text': 'بعد القديمة', 'pct': 75}))
ok(a.edit_report(task(1)['reports'][-1]['id'], 'مصححة', 75, True))
k = task(1)
check('75% القديمة لا تتراجع', k['report']['pct'] == 75 and len(k['reports']) == 2, k['report'])
ok(a.edit_report(k['reports'][-1]['id'], 'مخفية', 75, False))
check('خيار الظهور يحفظ', not task(1)['report'] or not task(1)['report']['visible'], task(1)['report'])
with closing(desktop.sp.connect(a.db_path)) as con:
    check('الإفادة المخفية محفوظة', con.execute("SELECT count(*) FROM followup_reports WHERE is_visible=0").fetchone()[0] == 1)
if task(1)['report']:
    ok(a.edit_report(task(1)['reports'][-1]['id'], 'ظاهرة', 75, True))
else:
    check('المتابع يرى إفادته المخفية', False, 'اختفت عنه')

# ---- تاريخ سابق: الإفادة الحالية تبقى آخر التسلسل
past = (today - timedelta(days=5)).isoformat()
t2 = task(2)['id']
ok(a.entity_report({'task_id': t2, 'text': 'بتاريخ سابق 1', 'pct': 25, 'date': past, 'time': ''}))
ok(a.entity_report({'task_id': t2, 'text': 'اليوم', 'pct': 50, 'date': today.isoformat(), 'time': '00:00'}))
ok(a.entity_report({'task_id': t2, 'text': 'أقدم', 'pct': 25, 'date': (today - timedelta(days=9)).isoformat(), 'time': ''}))
k = task(2)
check('الأقدم لا تحل محل الحالية', k['report']['text'] == 'اليوم' and k['reports'][-1]['text'] == 'اليوم' and k['report']['pct'] == 50, k['reports'])

# ---- إفادة وردت أمس وسجلت اليوم، وللأمس إفادة بوقت
yesterday = (today - timedelta(days=1)).isoformat()
with closing(desktop.sp.connect(a.db_path)) as con:
    con.execute("UPDATE topic_actions SET action_date=?, action_time='14:00' WHERE record_uuid=?", (yesterday, task(0)['reports'][-1]['id']))
    con.execute("UPDATE followup_reports SET report_date=? WHERE task_id=(SELECT task_id FROM followup_tasks WHERE record_uuid=?)", (yesterday, tid))
ok(a.entity_report({'task_id': tid, 'text': 'ثانية بتاريخ الأمس', 'pct': 50, 'date': yesterday, 'time': ''}))
k = task(0)
check('الأخيرة إدخالاً في اليوم نفسه هي الحالية', k['report']['text'] == k['reports'][-1]['text'] == 'ثانية بتاريخ الأمس', [x['text'] for x in k['reports']])

# ---- اتساق البيانات
def problems(api):
    out = []
    with closing(desktop.sp.connect(api.db_path)) as con:
        out += ['مفاتيح'] if con.execute('PRAGMA foreign_key_check').fetchall() else []
        out += ['سلامة'] if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' else []
        for r in con.execute('''SELECT r.*, s.status_code code, t.execution_percentage tpct, ts.status_code tcode
                FROM followup_reports r JOIN report_statuses s ON s.status_id=r.report_status_id
                JOIN followup_tasks t USING(task_id) JOIN task_statuses ts ON ts.status_id=t.task_status_id''').fetchall():
            live = app.report_entries(con, r['task_id'])
            if (r['code'] == 'DRAFT') != (not live): out.append(f"مسودة/قيود {r['code']} {len(live)}")
            if live and r['report_content'] != live[-1]['content']: out.append(f"الحالية {r['report_content']} != {live[-1]['content']}")
            if live and r['tpct'] != r['execution_percentage']: out.append(f"النسبة {r['tpct']} != {r['execution_percentage']}")
            want = 'NEW' if not live else 'COMPLETED' if r['execution_percentage'] >= 100 else 'IN_PROGRESS'
            if r['tcode'] != want: out.append(f"الحالة {r['tcode']} != {want}")
    return out
state = lambda api: sorted((k['id'], k['report'] and (k['report']['text'], k['report']['pct']), [x['text'] for x in k['reports']],
                            len(k.get('cancelled_reports') or [])) for k in tasks(api))

# ---- دورة عمل عشوائية: إضافة وتعديل وإلغاء ومزامنة
failures, conflicts, syncs, ops = [], 0, 0, 0
for seed in range(3):
    rnd = random.Random(seed); as_(a, 'm1'); trail = []
    for step in range(40):
        k = task(rnd.randrange(3)); op = rnd.choice(['new', 'new', 'old', 'edit', 'cancel'])
        if op in ('edit', 'cancel') and not (k['report'] and k['reports']):
            op = 'new'
        if op == 'new':
            r = a.entity_report({'task_id': k['id'], 'text': f'{seed}-{step}', 'pct': rnd.choice([25, 50, 100])})
        elif op == 'old':
            r = a.entity_report({'task_id': k['id'], 'text': f'{seed}-{step}-قديمة', 'pct': rnd.choice([25, 50, 100]),
                                 'date': (today - timedelta(days=rnd.randrange(1, 4))).isoformat(), 'time': ''})
        else:
            e = rnd.choice(k['reports'])
            r = a.edit_report(e['id'], f'{seed}-{step}-معدلة', rnd.choice([25, 50, 100])) if op == 'edit' else a.cancel_report(e['id'], 'سبب')
        ops += 1; trail.append(op)
        bad = problems(a) if r['ok'] else [r['error']]
        if bad:
            failures.append((seed, step, op, bad[:2])); break
        if step % 7 == 6 or step == 39:
            counts = send(a, 'm1', b, 'spec', f's{seed}-{step}'); syncs += 1; conflicts += counts['conflicts']
            as_(b, 'spec'); bad = problems(b)
            if bad: failures.append((seed, step, 'b', bad[:2]))
            theirs = state(b); as_(a, 'm1')
            if theirs != state(a): failures.append((seed, step, 'اختلف الجهازان', [x for x, y in zip(theirs, state(a)) if x != y][:1]))
check(f'{ops} عملية عشوائية دون خلل في البيانات', not failures, failures[:4])
check(f'{syncs} مزامنة دون اختلاف', conflicts == 0, conflicts)

print(f'\nالإجمالي: {passed + failed} | PASS: {passed} | FAIL: {failed}')
sys.exit(1 if failed else 0)
