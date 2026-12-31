"""اختبارات السجل الزمني: الصياغة، القوالب، الخصوصية، البحث والتصفية، والطباعة."""
from pathlib import Path
import actions, timeline, desktop
exec(Path(__file__).with_name('test_work.py').read_text(encoding='utf-8').split("a, _ = device('A')")[0])

a, _ = device('A'); b, _ = device('B')
as_(a, 'spec')
ok(a.response({'topic': 'التقارير السنوية', 'content': 'يرفع التقرير', 'kind': 'DIRECTIVE', 'date': '2026-12-12'}))
e1 = ok(a.ref_save('entity', 'الجهة الأولى'))
t = topic(a); who = [s for s in ok(a.register())['staff'] if s['name'] == 'm1'][0]['id']
ok(a.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [who], 'units': [e1], 'text': 'إعداد', 'visible': True}))
ok(a.add_action({'topic_id': t['id'], 'kind': 'CALL', 'direction': 'OUT', 'persons': 'محمد', 'content': 'إبلاغه بالموضوع <b>', 'date': '2026-12-12', 'time': '15:30'}))
send(a, 'spec', b, 'm1'); as_(b, 'm1')
k = tasks(b)[0]
ok(b.add_action({'topic_id': t['id'], 'task_id': k['id'], 'kind': 'REMINDER', 'content': 'موعد التنفيذ', 'date': '2026-12-13', 'time': '07:10'}))
ok(b.entity_report({'task_id': k['id'], 'text': 'تم البدء في التنفيذ', 'pct': 25, 'date': '2026-12-13', 'obstacle': 'نقص البيانات'}))
ok(b.add_action({'topic_id': t['id'], 'kind': 'OTHER', 'content': 'قيد ملغى'}))
gone = [x for x in diary(b) if x['content'] == 'قيد ملغى'][0]; ok(b.cancel_action(gone['id'], 'خطأ'))

def lines(api, **f):
    return [l['text'] for d in ok(api.timeline(f))['days'] for u in d['users'] for l in u['lines']]

mine = lines(b)
check('المتابع لا يرى سجل المرجعي', not any('محمد' in x for x in mine), mine)
check('صياغة التذكير', 'تذكير الجهة الأولى: موعد التنفيذ.' in mine, mine)
check('صياغة الإفادة', 'إفادة واردة من الجهة الأولى عبر هاتف: تم البدء في التنفيذ.' in mine or any(x.startswith('إفادة واردة من الجهة الأولى') and x.endswith('تم البدء في التنفيذ.') for x in mine), mine)
check('العائق في السجل', 'ظهور عائق لدى الجهة الأولى: نقص البيانات.' in mine, mine)
check('الملغى لا يظهر', not any('قيد ملغى' in x for x in mine))
report = [l for d in ok(b.timeline({}))['days'] for u in d['users'] for l in u['lines'] if 'تم البدء' in l['text']][0]
check('إفادة بتاريخ سابق لا ينسب إليها وقت الإدخال', report['time'] == '', report)
send(b, 'm1', a, 'spec'); as_(a, 'spec')
ob = tasks(a)[0]['obstacles'][0]; ok(a.obstacle_reply(ob['id'], 'توفر البيانات'))
data = ok(a.timeline({}))
dates = [d['date'] for d in data['days']]
check('الأيام مرتبة', dates == sorted(dates) and dates[0] == '2026-12-12', dates)
first = data['days'][0]['users'][0]['lines'][0]
check('صياغة الاتصال ووقته', first['time'] == '15:30' and first['text'].startswith('الاتصال مع محمد: إبلاغه'), first)
check('المرجعي يرى المتابع والتعقيب', any('تعقيب المدير العام على عائق الجهة الأولى: توفر البيانات.' == x for x in lines(a)) and len(data['users']) == 2, lines(a))
m1 = [i for i, n in data['users'] if n == 'm1'][0]
check('تصفية بالموظف', not any('محمد' in x for x in lines(a, user=m1)) and lines(a, user=m1))
check('تصفية بالتاريخ', all('محمد' in x for x in lines(a, to='2026-12-12')) and len(lines(a, to='2026-12-12')) == 1, lines(a, to='2026-12-12'))
check('البحث يتجاهل الهمزة', len(lines(a, q='ابلاغه محمد')) == 1, lines(a, q='ابلاغه محمد'))
check('مدى تاريخ معكوس يرفض', not a.timeline({'from': '2026-12-20', 'to': '2026-12-01'})['ok'])
# الجهة العامة لا تذكر، وتعقيب بتاريخ دون وقت
ok(a.response({'topic': 'عام الموضوع', 'content': 'توجيه', 'kind': 'DIRECTIVE', 'date': '2026-12-01'}))
g = [x for x in ok(a.register())['topics'] if x['name'] == 'عام الموضوع'][0]
ok(a.quick_task({'topic_id': g['id'], 'response_id': g['directives'][0]['id'], 'assignees': [[s for s in ok(a.register())['staff'] if s['name'] == 'spec'][0]['id']], 'units': [], 'text': 'x', 'visible': True}))
gk = [x for x in ok(a.register())['topics'] if x['id'] == g['id']][0]['directives'][0]['tasks'][0]
ok(a.entity_report({'task_id': gk['id'], 'text': 'تم', 'pct': 25, 'obstacle': 'ع', 'date': '2026-12-02'}))
gk = [x for x in ok(a.register())['topics'] if x['id'] == g['id']][0]['directives'][0]['tasks'][0]
ok(a.obstacle_reply(gk['obstacles'][0]['id'], 'رد قديم', '2026-12-03'))
old = lines(a, topic=g['id'])
check('الجهة العامة لا تذكر', not any('عام:' in x or 'الجهة العامة' in x for x in old) and any(x.startswith('إفادة واردة') and 'من' not in x.split(':')[0] for x in old), old)
reply = [l for d in ok(a.timeline({'topic': g['id'], 'from': '2026-12-03', 'to': '2026-12-03'}))['days'] for u in d['users'] for l in u['lines']]
check('تعقيب بتاريخ دون وقت', len(reply) == 1 and reply[0]['time'] == '', reply)
# القوالب
check('حقل مجهول يرفض', not a.save_templates({'CALL.OUT': 'اتصال {الهاتف}'})['ok'])
check('قوس ناقص يرفض', not a.save_templates({'CALL.OUT': 'اتصال [ {الجهة}'})['ok'] and not a.save_templates({'CALL.OUT': 'اتصال {الجهة'})['ok'])
ok(a.save_templates({'CALL.OUT': 'تم التواصل[ مع {الأشخاص}]'}))
check('القالب المعدل يطبق', 'تم التواصل مع محمد.' in lines(a), lines(a))
ok(a.save_templates({}))
check('استعادة الأصلي', any(x.startswith('الاتصال مع محمد') for x in lines(a)))
check('المضمون لا يفسر كقالب', timeline.render('[{المضمون}]', {'المضمون': '{الجهة} [x]'}) == '{الجهة} [x].')
# الطباعة
opened = []; a._open = opened.append
path = Path(ok(a.print_timeline({'topic': t['id']})))
page = path.read_text(encoding='utf-8')
check('صفحة الطباعة', opened == [path] and '12-12-2026' in page and '03:30م' in page and 'التقارير السنوية' in page)
check('النص مهرَّب', '&lt;b&gt;' in page and 'الموضوع <b>' not in page)
check('لا طباعة لفراغ', not a.print_timeline({'q': 'لا وجود له'})['ok'])
print(f'\n{passed} passed, {failed} failed')
