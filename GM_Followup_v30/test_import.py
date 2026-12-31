"""استيراد Excel: التحليل، الفروقات، التثبيت، وإعادة استيراد ما صدره النظام."""
import sys
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

import openpyxl

import desktop
import export_xlsx

MODEL = None
passed = failed = 0


def check(name, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += not cond
    print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else f'  -> {extra}'))


def ok(r):
    assert r['ok'], r.get('error')
    return r['data']


def device():
    root = Path(tempfile.mkdtemp(prefix='gm_imp_'))
    api = desktop.Api(root, root / 'cfg')
    ok(api.first_run('A', 'admin', 'مدير', 'Password-1'))
    ok(api.login('admin', 'Password-1'))
    for user, name, role in (('spec', 'المختص', 'SPECIALIST'), ('mo', 'محمد', 'FOLLOWUP_MEMBER'),
                             ('ab', 'عبدالله', 'FOLLOWUP_MEMBER'), ('ali', 'علي', 'FOLLOWUP_MEMBER')):
        ok(api.add_user(user, name, role, 'Password-1'))
    ok(api.set_key('عبارة مزامنة طويلة 123'))
    api.logout()
    ok(api.login('spec', 'Password-1'))
    return api, root


def model(path, edit=None):
    """ملف بنية النموذج: العنوان في الصف 4 ورؤوس الأعمدة في الصف 5."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'ورقة1'
    ws.merge_cells('A4:T4')
    ws['A4'] = export_xlsx.TITLE
    ws.append([h if h != 'مصدر الإفادة' else 'مصدر الإفادة(المتابع)' for h in export_xlsx.HEADERS])   # ملف قديم بأسماء المتابعين
    assert ws.max_row == 5
    d = datetime
    rows = [
        [1, 1, d(2026, 12, 12), 'مقابلة بين المدير وبين الجهات المذكورة حول التقارير السنوية', 'التقارير',
         'توجيه: يتم الرفع بالتقارير السنوية والعمل على إنجازها قبل نهاية العام.\n', d(2026, 12, 12), 'المرفق الأول\nالمرفق الثاني',
         'الجهة الأولى\nالجهة الثانية\nالجهة الثالثة',
         'الجهة الأولى: تم البدء في إعداد الاحصائيات. (14/12/2026)\nالجهة الثانية : تم تشكيل فريق معني.(13/12/2026)\nالجهة الثالثة: لم يتم الإفادة بعد',
         d(2026, 12, 13), 'محمد(الجهة الأولى)\nعبدالله (الجهة الثانية)\nعبدالله (الجهة الثالثة)', 'وارد: الجهة الأولى(مرفق11.jpg)',
         'تم التواصل والمتابعة للجهة الثالثة دون تلقي أي افادة', 'الجهة الثالثة',
         'اصدار مذكرة تنبيه إلى الجهة الثالثة', d(2026, 12, 16), 'مذكرة تنبيه.jpg', 'قيد المتابعة', None],
        [2, 2, d(2026, 12, 15), 'مذكرة واردة بخصوص حصر الممتلكات', 'الحصر', 'توجيه: اصدار مذكرة تعميم', d(2026, 12, 16), None, 'عام',
         'ابلاغ السكرتارية بالتوجيهات.\nمركز1: تم تلقي المذكرة.(17/12/2026)\nمركز2: تم تلقي المذكرة.(18/12/2026)',
         d(2026, 12, 18), 'علي', None, None, 'متابعة عامة', '_', '_', None, '_', None],
    ] + [[n] for n in range(3, 13)]
    if edit:
        edit(rows)
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


def start(api, path, **extra):
    api._dialog = lambda multiple: [str(path)]
    picked = ok(api.import_pick())
    sheet = picked['sheets'][0]
    cols = ok(api.import_columns(sheet['name'], sheet['header']))
    spec = {'sheet': sheet['name'], 'header': sheet['header'], 'last': sheet['last'], 'year': 2026,
            'mapping': cols['mapping'], **extra}
    return picked, cols, spec


def followers(review):
    return {f['name']: f['user'] for f in review['followers']}


def topics(api):
    return sorted(ok(api.register())['topics'], key=lambda t: (t['date'][:4], int(t['number'])))


def tasks(topic):
    return [k for d in topic['directives'] for k in d['tasks']]


def main():
    api, root = device()
    path = model(root / 'سجل.xlsx')
    picked, cols, spec = start(api, path)
    check('صف العناوين يكتشف', picked['sheets'][0]['header'] == 5, picked)
    check('الأعمدة العشرون تطابق تلقائياً', len(cols['mapping']) == 20, cols['mapping'])
    review = ok(api.import_review(spec))
    check('صفان جديدان والصفوف المرقمة الفارغة تهمل', [r['status'] for r in review['rows']] == ['new', 'new'], review['rows'])
    check('المتابعون يطابقون المستخدمين', {f['name'] for f in review['followers']} == {'محمد', 'عبدالله', 'علي'}
          and review['me'] not in followers(review).values(), review['followers'])
    check('لا شيء يحفظ قبل التثبيت', not topics(api))
    result = ok(api.import_commit(spec, {}, followers(review)))
    check('أنشئ موضوعان مع نسخة احتياطية', result['created'] == 2 and (root / 'backups' / result['backup']).is_file(), result)
    a, b = topics(api)
    check('الرقم والتاريخ كما في الملف', (a['number'], a['date'][:10], b['number']) == ('1', '2026-12-12', '2'), (a['number'], a['date']))
    check('رمز لكل موضوع جديد', a['pretty'] and b['pretty'] and a['pretty'] != b['pretty'])
    got = {k['units'][0]['name']: (k['who'], (k['report'] or {}).get('text'), (k['report'] or {}).get('date')) for k in tasks(a)}
    check('لكل جهة متابعها وإفادتها وتاريخها', got == {
        'الجهة الأولى': ('محمد', 'تم البدء في إعداد الاحصائيات.', '2026-12-14'),
        'الجهة الثانية': ('عبدالله', 'تم تشكيل فريق معني.', '2026-12-13'),
        'الجهة الثالثة': ('عبدالله', None, None)}, got)
    third = [k for k in tasks(a) if k['units'][0]['name'] == 'الجهة الثالثة'][0]
    check('العائق وتعقيبه على الجهة الثالثة', len(third['obstacles']) == 1 and third['obstacles'][0]['replies'][0]['date'] == '2026-12-16', third)
    general = tasks(b)[0]
    check('الإفادة السردية لجهة واحدة تبقى كاملة', general['who'] == 'علي' and 'مركز1' in general['report']['text']
          and general['report']['text'].count('\n') == 2 and general['report']['date'] == '2026-12-18', general['report'])

    picked, cols, spec = start(api, path)
    again = ok(api.import_review(spec))
    check('إعادة استيراد الملف نفسه: مطابق', [r['status'] for r in again['rows']] == ['same', 'same'],
          [(r['status'], r['items']) for r in again['rows']])

    exported = Path(ok(api.export_board_xlsx([a['id'], b['id']])))
    picked, cols, spec = start(api, exported)
    back = ok(api.import_review(spec))
    check('استيراد ما صدره النظام: مطابق', [r['status'] for r in back['rows']] == ['same', 'same'],
          [(r['status'], r['items']) for r in back['rows']])

    def edit(rows):
        rows[0][3] = 'مقابلة المدير مع الجهات حول التقارير السنوية'
        rows[0][9] = rows[0][9].replace('الجهة الثالثة: لم يتم الإفادة بعد', 'الجهة الثالثة: بدأ التنفيذ (20/12/2026)')
        rows[0][9] = rows[0][9].replace('تم تشكيل فريق معني.', 'تم تشكيل فريق معني بالمسح.')
        rows[1][15], rows[1][16] = 'يستعجل', datetime(2026, 12, 20)
        rows[1][13] = 'تأخر مركز3'
        rows[0][4] = None
        rows.append([13, None, datetime(2026, 12, 21), 'موضوع بلا رقم'])
        rows.append([14, 1, datetime(2027, 1, 3), 'رقم واحد في سنة جديدة'])
        rows.append([15, 2, datetime(2026, 12, 22), 'رقم مكرر'])

    changed = model(root / 'محدث.xlsx', edit)
    picked, cols, spec = start(api, changed)
    review = ok(api.import_review(spec))
    states = [r['status'] for r in review['rows']]
    check('تصنيف الصفوف', states == ['changed', 'changed', 'invalid', 'new', 'duplicate'], states)
    items = {i['key']: i for i in review['rows'][0]['items']}
    check('التعديل يبقي الحالي والإضافة مختارة', not items['content']['take'] and items['content']['kind'] == 'change'
          and not items['report:' + desktop.import_xlsx.key('الجهة الثانية') + ':0']['take']
          and items['report:' + desktop.import_xlsx.key('الجهة الثالثة') + ':0']['take'], items)
    check('الخلية الفارغة لا تمسح', not any(k.startswith('class:') for k in items), items)
    row = str(review['rows'][2]['row'])
    spec['numbers'] = {row: '7'}
    review = ok(api.import_review(spec))
    check('إدخال الرقم يدوياً يفك الصف', review['rows'][2]['status'] == 'new', review['rows'][2])
    pick = {str(review['rows'][0]['row']): {'report:' + desktop.import_xlsx.key('الجهة الثانية') + ':0': {'take': True}}}
    result = ok(api.import_commit(spec, pick, followers(review)))
    check('ثبت الموضوعان الجديدان والتحديثان', (result['created'], result['updated']) == (2, 2), result)
    all_topics = topics(api)
    a = [t for t in all_topics if t['number'] == '1' and t['date'][:4] == '2026'][0]
    reports = {k['units'][0]['name']: (k['report'] or {}).get('text') for k in tasks(a)}
    check('اعتمد المختار فقط', a['content'].startswith('مقابلة بين') and reports['الجهة الثانية'] == 'تم تشكيل فريق معني بالمسح.'
          and reports['الجهة الثالثة'] == 'بدأ التنفيذ', (a['content'], reports))
    b = [t for t in all_topics if t['number'] == '2'][0]
    check('عائق وتعقيب مضافان', tasks(b)[0]['obstacles'][0]['replies'][0]['text'] == 'يستعجل', tasks(b)[0]['obstacles'])
    check('الرقم 1 يتكرر في 2027', sorted(t['date'][:4] for t in all_topics if t['number'] == '1') == ['2026', '2027'])

    before = [(t['number'], t['date'][:4]) for t in topics(api)]
    reopened = desktop.Api(root, root / 'cfg')
    ok(reopened.login('spec', 'Password-1'))
    check('إعادة التشغيل لا تغير الأرقام', [(t['number'], t['date'][:4]) for t in topics(reopened)] == before, topics(reopened))

    def loose(rows):
        rows[0][1] = 30
        rows[0][9] = 'وصلت ردود متفرقة\nالجهة الأولى: تم.'
    picked, cols, spec = start(api, model(root / 'حر.xlsx', loose))
    review = ok(api.import_review(spec))
    first = review['rows'][0]
    item = [i for i in first['items'] if i['key'] == 'loose']
    check('يعرض للمعالجة اليدوية غير مختار', item and not item[0]['take'] and len(item[0]['choices']) == 3, first['items'])
    ok(api.import_commit(spec, {str(first['row']): {'loose': {'take': True, 'entity': 'الجهة الثانية'}}}, followers(review)))
    t = [t for t in topics(api) if t['number'] == '30'][0]
    check('ربط بالجهة المختارة', [k['report']['text'] for k in tasks(t) if k['units'][0]['name'] == 'الجهة الثانية'] == ['وصلت ردود متفرقة'])

    api.logout()
    ok(api.login('mo', 'Password-1'))
    check('المتابع لا يستورد', not api.import_pick()['ok'])
    api.logout()
    ok(api.login('spec', 'Password-1'))
    with closing(desktop.sp.connect(api.db_path)) as con:
        to = con.execute("SELECT record_uuid FROM users WHERE username='mo'").fetchone()[0]
    package = ok(api.export(to))
    other, _ = device()
    other.logout()
    ok(other.login('mo', 'Password-1'))
    other._dialog = lambda multiple: [package]
    counts = ok(other.open_package())
    ok(other.approve_package())
    got = ok(other.register())['topics']
    check('المتابع يستلم ما استورد من متابعاته', got and all(k['mine'] for t in got for k in tasks(t))
          and any(k['report'] for t in got for k in tasks(t)), (counts, got))
    print(f'\nالإجمالي: {passed + failed} | PASS: {passed} | FAIL: {failed}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
