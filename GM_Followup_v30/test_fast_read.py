"""القراءة السريعة: لا تعاد البيانات إلا إن تغيرت، ولا يبقى قديم بعد أي كتابة."""
import sys, tempfile
from pathlib import Path
import desktop

results = []
def check(name, cond):
    results.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name)
def ok(r):
    assert r['ok'], r.get('error'); return r['data']

root = Path(tempfile.mkdtemp())
api = desktop.Api(root, root / 'cfg')
ok(api.first_run('d', 'admin', 'المدير الفني', 'Password-1'))
ok(api.login('admin', 'Password-1'))
for u, n, r in [('spec', 'المختص', 'SPECIALIST'), ('m1', 'المتابع 1', 'FOLLOWUP_MEMBER')]:
    ok(api.add_user(u, n, r, 'Password-1'))
ok(api.logout()); ok(api.login('spec', 'Password-1'))
m1 = next(s['id'] for s in ok(api.register())['staff'] if s['name'] == 'المتابع 1')
stamp = ''
def changed(name='register'):
    global stamp
    r = ok(api.since(name, stamp)); stamp = r['stamp']; return r['data']
check('أول طلب يعيد البيانات', changed() is not None)
check('دون تعديل لا تعاد', changed() is None and changed() is None)
for i in range(6):          # كتابات متتالية في وضع WAL
    ok(api.add_topic(f'موضوع {i}', 'x'))
    data = changed()
    check(f'الكتابة {i + 1} تظهر', data is not None and len(data['topics']) == i + 1)
topic = data['topics'][0]['id']
check('موضوع واحد دون تغيير', ok(api.register_topic(topic, stamp))['changed'] is False)
ok(api.quick_task({'topic_id': topic, 'assignees': [m1], 'text': 'المطلوب'}))
one = ok(api.register_topic(topic, stamp))
check('موضوع واحد بعد تعديله يطابق السجل الكامل',
      one['changed'] and one['topic'] == next(t for t in ok(api.register())['topics'] if t['id'] == topic))
totals = ok(api.since('overview', ''))['data']['totals']
check('أرقام لوحة التحكم', totals['open'] == 1 and totals['none'] == 1 and totals['done'] == 0)
changed(); ok(api.logout()); ok(api.login('m1', 'Password-1'))
mine = changed()
check('تبديل المستخدم لا يبقي بيانات غيره', mine is not None and len(mine['topics']) == 1)
ok(api.logout())
check('لا قراءة دون دخول', not api.since('register', '')['ok'])
print(f'الإجمالي: {len(results)} | PASS: {sum(results)} | FAIL: {len(results) - sum(results)}')
sys.exit(0 if all(results) else 1)
