"""تصدير Excel: صف واحد لكل موضوع، ولكل جهة سطر، على نمط النموذج."""
import tempfile
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

import desktop
import export_xlsx


def ok(r):
    assert r['ok'], r.get('error')
    return r['data']


def build():
    """جهاز تجريبي ببيانات النموذج المرجعي."""
    root = Path(tempfile.mkdtemp(prefix='gm_xlsx_'))
    api = desktop.Api(root, root / 'cfg')
    ok(api.first_run('A', 'admin', 'مدير', 'Password-1'))
    ok(api.login('admin', 'Password-1'))
    for user, name, role in (('spec', 'المختص', 'SPECIALIST'), ('mo', 'محمد', 'FOLLOWUP_MEMBER'),
                             ('ab', 'عبدالله', 'FOLLOWUP_MEMBER'), ('ali', 'علي', 'FOLLOWUP_MEMBER')):
        ok(api.add_user(user, name, role, 'Password-1'))

    def as_(user):
        api.logout()
        ok(api.login(user, 'Password-1'))

    def attach(names):
        paths = []
        for n in names:
            (root / n).write_bytes(b'\xff\xd8\xff' + n.encode())
            paths.append(str(root / n))
        api._dialog = lambda multiple: paths
        return paths

    def topic(content, on, classification, directive, directive_on, files):
        as_('spec')
        if files:
            attach(files)
            ok(api.pick_files())
        ok(api.add_topic(content, content, on))
        t = ok(api.register())['topics'][0]
        ok(api.response({'topic_id': t['id'], 'topic': content, 'content': directive, 'kind': 'DIRECTIVE', 'date': directive_on}))
        ok(api.set_classifications(t['id'], [ok(api.ref_save('classification', classification))]))
        return ok(api.register())['topics'][0]

    def assign(t, person, entity, on):
        as_('spec')
        staff = {s['name']: s['id'] for s in ok(api.register())['staff']}
        unit = ok(api.ref_save('entity', entity))
        ok(api.quick_task({'topic_id': t['id'], 'response_id': t['directives'][0]['id'], 'assignees': [staff[person]],
                           'units': [unit], 'issued_date': on, 'visible': True}))
        return ok(api.register())

    def report(user, entity, text, pct, on, obstacle='', files=(), topic_id=None, persons=''):
        as_(user)
        t = [x for x in ok(api.register())['topics'] if x['id'] == topic_id][0]
        task = [k for d in t['directives'] for k in d['tasks'] if k['mine'] and k['units'][0]['name'] == entity][0]
        if files:
            attach(files)
            ok(api.pick_files())
        ok(api.entity_report({'task_id': task['id'], 'text': text, 'pct': pct, 'obstacle': obstacle, 'date': on,
                              'persons': persons, 'attach': bool(files)}))

    a = topic('مقابلة بين المدير وبين الجهات المذكورة حول التقارير السنوية', '2026-12-12', 'التقارير',
              'يتم الرفع بالتقارير السنوية والعمل على إنجازها قبل نهاية العام.', '2026-12-12',
              ['المرفق الأول.jpg', 'المرفق الثاني.jpg'])
    for person, entity in (('محمد', 'الجهة الأولى'), ('عبدالله', 'الجهة الثانية'), ('عبدالله', 'الجهة الثالثة')):
        assign(a, person, entity, '2026-12-12')
    report('mo', 'الجهة الأولى', 'تم البدء في إعداد الاحصائيات والكشوفات التفصيلية.', 50, '2026-12-14',
           files=['مرفق11.jpg'], topic_id=a['id'], persons='مدير المركز')
    report('ab', 'الجهة الثانية', 'تم تشكيل فريق معني بدراسة ومسح البيانات الميدانية وتقييم سير العمل.', 50, '2026-12-13',
           files=['مرفق12.jpg'], topic_id=a['id'], persons='سكرتير الإدارة')
    report('ab', 'الجهة الثالثة', export_xlsx.NO_REPORT, 0, '2026-12-13',
           'تم التواصل والمتابعة للجهة الثالثة في البدء بالتنفيذ دون تلقي أي افادة', topic_id=a['id'])
    as_('spec')
    t = [x for x in ok(api.register())['topics'] if x['id'] == a['id']][0]
    obstacle = [o for d in t['directives'] for k in d['tasks'] for o in k['obstacles']][0]
    rid = ok(api.obstacle_reply(obstacle['id'], 'اصدار مذكرة تنبيه إلى الجهة الثالثة لسرعة العمل بما تم في التوجيهات',
                                '2026-12-16', True))
    attach(['مذكرة تنبيه صادر إلى الجهة الثالثة.jpg'])
    assert ok(api.add_files('obstacle_directives', rid))['added'] == 1

    b = topic('مذكرة واردة من الجهات العليا بخصوص : عليكم اجراء الحصر للمتلكات في كافة مراكز المؤسسة والرفع قبل نهاية العام',
              '2026-12-15', 'الحصر',
              'اصدار مذكرة تعميم على مسؤولي المراكز في اجراء الحصر الشامل والرفع بها قبل نهاية العام بخمسة أيام',
              '2026-12-16', ['مذكرة وارد من الجهة العليا 1124.jpg'])
    assign(b, 'علي', 'عام', '2026-12-16')
    report('ali', 'عام', 'ابلاغ السكرتارية بالتوجيهات وقام بتحرير وتوزيع مذكرة صادر إلى مسؤولي المراكز في (16/12/2026).\n'
           'كانت الافادات كالتالي:\nمركز1: تم تلقي المذكرة ونعمل على تنفيذ ما ورد.(17/12/2026)\n'
           'مركز2: تم تلقي المذكرة ونعمل على تنفيذ ما ورد.(17/12/2026)\n'
           'مركز3: تم تلقي المذكرة ونعمل على تنفيذ ما ورد.(18/12/2026)', 50, '2026-12-18',
           files=['مذكرة صادر رقم 32.jpg'], topic_id=b['id'], persons='السكرتارية')
    as_('spec')
    return api, [a['id'], b['id']]


if __name__ == '__main__':
    api, ids = build()
    sheet = load_workbook(ok(api.export_board_xlsx(ids))).active
    assert sheet['A4'].value == export_xlsx.TITLE
    assert [c.value for c in sheet[5]] == [export_xlsx.HEADERS[i] for i in export_xlsx.ORDER]
    assert sheet.max_row == 7 and sheet.max_column == 23 and sheet.sheet_view.rightToLeft
    assert [str(m) for m in sheet.merged_cells.ranges] == ['A4:W4']
    orig = lambda n: [sheet[n][export_xlsx.ORDER.index(i)].value for i in range(len(export_xlsx.HEADERS))]
    row = orig(6)
    assert row[2] == datetime(2026, 12, 12) and row[3].startswith('مقابلة بين المدير')
    assert row[8].split('\n') == ['الجهة الأولى', 'الجهة الثانية', 'الجهة الثالثة']
    lines = row[9].split('\n')
    assert len(lines) == 3 and lines[0].endswith('(14/12/2026)') and lines[2] == 'الجهة الثالثة: لم يتم الإفادة بعد', lines
    assert row[11].split('\n') == ['مدير المركز (الجهة الأولى)', 'سكرتير الإدارة (الجهة الثانية)']
    assert row[10] == datetime(2026, 12, 14) and row[14] == 'الجهة الثالثة' and row[16] == datetime(2026, 12, 16)
    assert row[5].startswith('توجيه: ') and row[18] == 'قيد المتابعة' and 'مذكرة تنبيه' in row[17]
    general = orig(7)
    assert general[9].endswith('(18/12/2026)') and not general[9].endswith('(18/12/2026) (18/12/2026)')
    assert general[8] == 'عام' and general[11] == 'السكرتارية' and general[14] == 'متابعة عامة' and general[13] is None
    assert not api.export_board_xlsx([])['ok']
    print('PASS: صف واحد لكل موضوع، أسطر متقابلة للجهات، العنوان وأعمدة النموذج مع العمودين المضافين')
