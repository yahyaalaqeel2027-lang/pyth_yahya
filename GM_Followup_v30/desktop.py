"""برنامج سطح المكتب: نافذة pywebview فوق app_service و sync_prototype.
التشغيل: python desktop.py            (البيانات في مجلد المستخدم)
         python desktop.py D:\\GMData  (مجلد بيانات آخر)
"""
import functools, hashlib, json, os, shutil, sqlite3, subprocess, sys, traceback, logging
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import app_service as app
import register as reg
import report_output
import reports
import actions
import timeline
import package_view
import export_xlsx
import looks
import outside
import import_xlsx
import sync_prototype as sp

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / 'general_manager_followup_schema_v1_6.sql'
ROLES = {'SYSTEM_ADMIN': 'مدير النظام', 'SPECIALIST': 'الحساب المرجعي (A)', 'FOLLOWUP_MEMBER': 'متابع (B)'}
# دور المرسل ودور المستلم -> نوع الحزمة
ROUTES = {('SPECIALIST', 'FOLLOWUP_MEMBER'): 'TASK_EXPORT', ('FOLLOWUP_MEMBER', 'SPECIALIST'): 'REPORT_EXPORT'}


def _count_writes(owner, con):
    """يرفع عداد التغيير إن كتب هذا الاستدعاء شيئاً، فتعرف الواجهة أن ما عندها قديم."""
    try:
        changed = con.total_changes
    except sqlite3.ProgrammingError:          # أغلق الاتصال (استعادة نسخة)
        changed = True
    if changed:
        owner._writes += 1


def api(method):
    """كل استدعاء من الواجهة يعيد {ok, data} أو {ok:False, error}."""
    @functools.wraps(method)
    def run(self, *args):
        try:
            with closing(sp.connect(self.db_path)) as con:
                try:
                    return {'ok': True, 'data': method(self, con, *args)}
                finally:
                    _count_writes(self, con)
        except (app.AppError, sp.SyncError) as e:
            return {'ok': False, 'error': str(e)}
        except sqlite3.IntegrityError:
            return {'ok': False, 'error': 'رفضت القاعدة العملية: بيانات مكررة أو غير مكتملة'}
        except Exception:
            traceback.print_exc()
            return {'ok': False, 'error': 'خطأ غير متوقع؛ التفاصيل في نافذة الأوامر'}
    return run


def rows(con, sql, *args):
    return [dict(r) for r in con.execute(sql, args)]


class Api:
    def __init__(self, data_dir, config_dir=None):
        self._data = Path(data_dir)
        self._config = Path(config_dir or data_dir)
        for folder in (self._data / 'out', self._data / 'backups', self._config):
            folder.mkdir(parents=True, exist_ok=True)
        self.db_path = self._data / 'followup.db'
        if not self.db_path.exists():
            with closing(sqlite3.connect(self.db_path)) as con:
                con.executescript(SCHEMA.read_text(encoding='utf-8'))
        # ترحيل آمن: نسخة احتياطية قبل أي تعديل، ثم تعبئة أرقام الموضوعات القديمة دون حذف سجلات.
        if self.db_path.exists() and self.db_path.stat().st_size and not (self.db_path.with_suffix('.pre_v5.bak')).exists():
            import shutil; shutil.copy2(self.db_path, self.db_path.with_suffix('.pre_v5.bak'))
        with closing(sp.connect(self.db_path)) as con:
            cols = {r[1] for r in con.execute('PRAGMA table_info(topics)')}
            for table, column, definition in [('followup_tasks','issued_date',"TEXT NOT NULL DEFAULT '1970-01-01'"),('followup_reports','report_date',"TEXT NOT NULL DEFAULT '1970-01-01'"),('obstacles','obstacle_date',"TEXT NOT NULL DEFAULT '1970-01-01'")]:
                tcols={r[1] for r in con.execute(f'PRAGMA table_info({table})')}
                if column not in tcols:
                    con.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
                    source={'followup_tasks':'created_at','followup_reports':'submitted_at','obstacles':'reported_at'}[table]
                    con.execute(f"UPDATE {table} SET {column}=substr({source},1,10) WHERE {column}='1970-01-01'")
            if 'cancelled_at' not in {r[1] for r in con.execute('PRAGMA table_info(director_responses)')}:
                backup = self.db_path.with_suffix('.pre_cancel.bak')
                if not backup.exists():
                    with closing(sqlite3.connect(backup)) as copy:
                        con.backup(copy)
                app.ensure_cancel_columns(con)
            if not app.one(con, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='topic_actions'"):
                backup = self.db_path.with_suffix('.pre_actions.bak')
                if not backup.exists():
                    with closing(sqlite3.connect(backup)) as copy:
                        con.backup(copy)
            app.ensure_actions(con)
            app.ensure_attachment_details(con)
            app.ensure_extras(con)
            sp.ensure(con)
            outside.ensure(con)
            app.grant_reference_account(con)
            if 'topic_number' not in cols:
                con.execute('ALTER TABLE topics ADD COLUMN topic_number TEXT')
            # الرقم يتكرر كل سنة، ولا يعاد ترقيم ما سبق: يرقم الفارغ أو المكرر داخل سنته فقط.
            con.execute('DROP INDEX IF EXISTS ux_topics_number_origin')
            seen = set()
            todo = []
            for row in con.execute("""SELECT topic_id, substr(topic_date,1,4), topic_number FROM topics
                    WHERE is_placeholder=0 ORDER BY topic_date, topic_id""").fetchall():
                number = str(row[2] or '').strip()
                if number and (row[1], number) not in seen:
                    seen.add((row[1], number))
                else:
                    todo.append((row[0], row[1]))
            for topic_id, year in todo:
                number = 1
                while (year, str(number)) in seen:
                    number += 1
                seen.add((year, str(number)))
                con.execute('UPDATE topics SET topic_number=? WHERE topic_id=?', (str(number), topic_id))
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_topic_number_per_year ON topics(substr(topic_date,1,4), topic_number) WHERE topic_number GLOB '[0-9]*'")
            con.commit()
        self._actor, self._writes = None, 0
        self._files, self._package = [], None      # المسارات تبقى هنا ولا تأتي من الواجهة
        self._import = None
        self._window = None

    # ------------------------------------------------------------ أدوات داخلية
    def _me(self, con):
        row = con.execute("""SELECT u.record_uuid id, u.username, u.display_name name, r.role_code role
            FROM users u JOIN roles r USING(role_id) WHERE u.record_uuid=? AND u.is_active=1""",
                          (self._actor,)).fetchone()
        if not row:
            raise app.AppError('سجل الدخول أولاً')
        return dict(row)

    def _key(self):
        path = self._config / 'sync.key'
        if not path.exists():
            raise app.AppError('لم يضبط مدير النظام عبارة المزامنة على هذا الجهاز')
        return path.read_bytes()

    def _dialog(self, multiple):
        import webview
        kind = getattr(getattr(webview, 'FileDialog', None), 'OPEN', None)
        kind = kind if kind is not None else webview.OPEN_DIALOG
        return list(self._window.create_file_dialog(kind, allow_multiple=multiple) or [])

    def _attach(self, con, table, record, visible, purpose=None):
        failed = []
        for path in self._files:
            try:
                app.add_attachment(con, self._actor, table, record, path, self._data, visible, purpose)
            except (app.AppError, OSError, sqlite3.Error):
                failed.append(Path(path).name)
        self._files = []
        self._ben_files = []                 # مرفقات الجهة المختارة لموضوع لم يحفظ بعد
        self._last_export = None
        return failed

    # ------------------------------------------------------------ الدخول والتهيئة
    @api
    def state(self, con):
        setup = not app.one(con, 'SELECT count(*) FROM users WHERE password_hash IS NOT NULL')
        out = {'setup': setup, 'user': None if setup or not self._actor else self._me(con)}
        if not out['user']:                      # ما تحتاجه شاشة الدخول فقط
            pref = lambda k, d='': app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', f'app_pref:{k}') or d
            out['users'] = rows(con, f"""SELECT u.username, u.display_name name FROM users u JOIN roles r USING(role_id)
                WHERE u.is_active=1 AND u.password_hash IS NOT NULL AND r.role_code IN ({','.join('?' * len(ROLES))})
                ORDER BY r.role_code='SYSTEM_ADMIN', u.display_name""", *ROLES)
            out['brand'] = {'institution_name': pref('institution_name', 'متابعة التوجيهات'), 'colors': pref('colors'),
                            'theme': pref('theme', 'blue'), 'font_family': pref('font_family', 'Cairo'),
                            'login_opacity': pref('login_opacity', '15'), 'image': looks.image_data(self._data)}
        return out

    @api
    def first_run(self, con, device, username, name, password):
        if len(password) < 8:
            raise app.AppError('كلمة المرور 8 أحرف على الأقل')
        if app.one(con, 'SELECT count(*) FROM users WHERE password_hash IS NOT NULL'):
            raise app.AppError('الجهاز مهيأ من قبل')
        sp.init_device(con, device.strip() or 'device')
        app.add_user(con, None, username, name, 'SYSTEM_ADMIN')
        app.set_password(con, None, username.strip().lower(), password)

    @api
    def login(self, con, username, password):
        self._actor = app.login(con, username.strip().lower(), password)
        self._files, self._ben_files, self._package, self._last_export = [], [], None, None
        me = self._me(con)
        if me['role'] not in ROLES:       # حساب قديم: تبقى سجلاته ولا يدخل
            self._actor = None
            raise app.AppError('دور هذا الحساب لم يعد مستخدماً. راجع مدير النظام')
        return me

    @api
    def logout(self, con):
        self._actor, self._files, self._ben_files, self._package, self._last_export = None, [], [], None, None

    @api
    def change_password(self, con, password):
        app.set_password(con, self._actor, self._me(con)['username'], password)

    # ------------------------------------------------------------ البيانات المعروضة
    @api
    def board(self, con):
        me = self._me(con)
        uid = app.one(con, 'SELECT user_id FROM users WHERE record_uuid=?', self._actor)
        everyone = int(me['role'] != 'FOLLOWUP_MEMBER')
        hidden = int(sp.has_permission(con, uid, 'HIDDEN_VIEW'))
        tasks = rows(con, """SELECT t.record_uuid id, t.task_content text, t.is_urgent urgent, t.due_date due,
              t.ref_code code, t.issued_date task_date, tp.ref_code topic_code, tp.topic_name topic, tp.topic_number topic_number, tp.topic_date topic_date, tp.topic_content topic_content, tp.general_notes topic_notes, ts.status_name topic_status,
              (SELECT group_concat(c.classification_name, '، ') FROM topic_classifications tc JOIN classifications c USING(classification_id) WHERE tc.topic_id=tp.topic_id) topic_classifications,
              (SELECT group_concat(e.entity_name, '، ') FROM topic_entities te JOIN entities e USING(entity_id) WHERE te.topic_id=tp.topic_id AND COALESCE(te.removed,0)%2=0) topic_entities,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a WHERE a.topic_id=tp.topic_id AND a.is_active=1 AND (a.is_visible OR ?)) topic_files,
              u.display_name who, t.is_placeholder pending,
              s.status_code status, s.status_name status_name, t.execution_percentage pct,
              r.record_uuid report_id, r.report_content report, r.execution_percentage report_pct, r.report_date report_date, ru.display_name report_source,
              rs.status_code report_status, r.rejection_reason reason,
              (SELECT group_concat(e.entity_name, '، ') FROM followup_task_entities te
                 JOIN entities e USING(entity_id) WHERE te.task_id=t.task_id) units,
              (SELECT group_concat(o.obstacle_content || ' [' || os.status_name || '؛ ' || o.obstacle_date || '؛ رفعه ' || ou.display_name || ']', ' | ') FROM obstacles o JOIN obstacle_statuses os ON os.status_id=o.obstacle_status_id JOIN users ou ON ou.user_id=o.reported_by WHERE o.task_id=t.task_id AND (o.is_visible OR ?)) obstacles,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a WHERE a.task_id=t.task_id AND a.is_active=1 AND (a.is_visible OR ?)) task_files,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a WHERE a.report_id=r.report_id AND a.is_active=1 AND (a.is_visible OR ?)) report_files,
              (SELECT group_concat(od.directive_content || ' [' || ds.status_name || '؛ ' || od.recorded_at || ']', ' | ') FROM obstacle_directives od JOIN directive_statuses ds ON ds.status_id=od.directive_status_id WHERE od.topic_id=tp.topic_id AND od.cancelled_at IS NULL AND (od.is_visible OR ?)) obstacle_directives,
              (SELECT group_concat(od.recorded_at, ' | ') FROM obstacle_directives od WHERE od.topic_id=tp.topic_id AND od.cancelled_at IS NULL AND (od.is_visible OR ?)) obstacle_directive_dates,
              (SELECT group_concat(o.obstacle_content || ' — ' || os.status_name || '؛ أبلغ عنه ' || ou.display_name || ' بتاريخ ' || o.obstacle_date, ' | ') FROM obstacles o JOIN obstacle_statuses os ON os.status_id=o.obstacle_status_id JOIN users ou ON ou.user_id=o.reported_by WHERE o.task_id=t.task_id AND (o.is_visible OR ?)) obstacle_stopped,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a JOIN obstacle_directives od ON od.obstacle_directive_id=a.obstacle_directive_id WHERE od.topic_id=tp.topic_id AND a.is_active=1 AND (a.is_visible OR ?)) obstacle_directive_files,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a JOIN obstacles o ON o.obstacle_id=a.obstacle_id WHERE o.task_id=t.task_id AND a.is_active=1 AND (a.is_visible OR ?)) obstacle_files,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a WHERE a.response_id=t.response_id AND a.is_active=1 AND (a.is_visible OR ?)) response_files,
              (SELECT group_concat(a.display_name, '، ') FROM attachments a JOIN director_responses d ON d.response_id=a.response_id WHERE d.topic_id=tp.topic_id AND a.is_active=1 AND (a.is_visible OR ?)) topic_response_files,
              (SELECT group_concat(d.response_content || ' [' || d.response_date || ']', ' | ') FROM director_responses d WHERE d.topic_id=tp.topic_id AND d.cancelled_at IS NULL AND (d.is_visible OR ?)) topic_response_lines,
              (SELECT count(*) FROM attachments a WHERE a.task_id=t.task_id OR a.report_id=r.report_id) files
            FROM followup_tasks t JOIN topics tp USING(topic_id)
            JOIN users u ON u.user_id=t.assigned_user_id
            JOIN topic_statuses ts ON ts.status_id=tp.topic_status_id
            JOIN task_statuses s ON s.status_id=t.task_status_id
            LEFT JOIN followup_reports r ON r.task_id=t.task_id AND (r.is_visible OR ?) AND r.report_status_id<>(SELECT status_id FROM report_statuses WHERE status_code='DRAFT')
            LEFT JOIN report_statuses rs ON rs.status_id=r.report_status_id
            LEFT JOIN users ru ON ru.user_id=r.submitted_by
            WHERE (t.is_visible OR ?) AND (? OR t.assigned_user_id=?)
            ORDER BY t.is_urgent DESC, t.task_id DESC LIMIT 500""", hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, hidden, everyone, uid)
        for t in tasks:
            t['pretty'] = app.pretty(t['code']) if t['code'] else ''
            t['topic_pretty'] = app.pretty(t['topic_code']) if t['topic_code'] else ''
            t['message'] = (app.task_message(t['topic_code'], t['code'], t['text'])
                            if t['code'] and t['topic_code'] else '')
        topics = rows(con, """SELECT record_uuid id, topic_name name, ref_code code FROM topics
            WHERE merged_into_topic_id IS NULL ORDER BY topic_id DESC LIMIT 500""") if everyone else []
        for t in topics:
            t['pretty'] = app.pretty(t['code']) if t['code'] else ''
        responses = rows(con, """SELECT d.record_uuid id, d.response_content text, d.response_date date,
              d.response_number number, d.is_urgent urgent, d.is_visible visible, rt.type_name kind,
              tp.record_uuid topic_id, tp.topic_name topic, tp.ref_code topic_code,
              tp.topic_number topic_number, tp.topic_date topic_date, tp.topic_content topic_content, tp.general_notes topic_notes,
              (SELECT count(*) FROM followup_tasks t JOIN task_statuses s ON s.status_id=t.task_status_id
                 WHERE t.response_id=d.response_id AND s.status_code<>'CANCELLED') tasks,
              (SELECT count(*) FROM attachments a WHERE a.response_id=d.response_id) files
            FROM director_responses d JOIN topics tp USING(topic_id) JOIN response_types rt USING(response_type_id)
            WHERE d.cancelled_at IS NULL AND (d.is_visible OR ?) ORDER BY d.is_urgent DESC, d.response_date DESC, d.response_id DESC
            LIMIT 500""", hidden) if everyone else []
        for d in responses:
            d['topic_pretty'] = app.pretty(d['topic_code']) if d['topic_code'] else ''
        return {
            'tasks': tasks, 'topics': topics, 'responses': responses,
            'staff': rows(con, """SELECT u.record_uuid id, u.display_name name,
                    (SELECT count(*) FROM followup_tasks t JOIN task_statuses s ON s.status_id=t.task_status_id
                     WHERE t.assigned_user_id=u.user_id AND s.is_terminal=0) load
                FROM users u JOIN roles r USING(role_id)
                WHERE u.is_active=1 AND r.role_code IN ('FOLLOWUP_MEMBER','SPECIALIST') ORDER BY u.display_name"""),
            'entities': rows(con, """SELECT record_uuid id, entity_name name FROM entities
                WHERE is_active=1 AND record_uuid<>? ORDER BY sort_order, entity_name""", app.UNSPECIFIED),
            'people': [p for p in rows(con, """SELECT u.record_uuid id, u.display_name name, u.username,
                    r.role_code role FROM users u JOIN roles r USING(role_id) WHERE u.is_active=1
                    ORDER BY u.display_name""") if (me['role'], p['role']) in ROUTES],
            'conflicts': app.one(con, "SELECT count(*) FROM sync_conflicts WHERE resolution='PENDING'"),
        }

    # ------------------------------------------------------------ قراءة سريعة (لا تكتب شيئاً)
    def _stamp(self):
        """بصمة حالة القاعدة: عداد ما كتبه البرنامج، وملفا القاعدة (لكتابة من خارجه)، والمستخدم واليوم.
        القاعدة بوضع WAL، فلا يكفي وقت تعديل الملف الرئيسي وحده."""
        parts = [str(self._writes), str(self._actor), date.today().isoformat()]
        for path in (self.db_path, Path(f'{self.db_path}-wal')):
            try:
                info = os.stat(path)
            except OSError:
                continue
            if info.st_size:                  # ملف WAL الفارغ ينشئه أي اتصال قراءة
                parts.append(f'{info.st_size}-{info.st_mtime_ns}')
        return '.'.join(parts)

    @api
    def since(self, con, name, stamp=''):
        """يعيد البيانات فقط إن تغيرت منذ البصمة المرسلة."""
        self._me(con)
        read = {'register': lambda: reg.load(con, self._actor),
                'board': lambda: Api.board.__wrapped__(self, con),
                'overview': lambda: self._overview(con)}[name]
        current = self._stamp()
        return {'stamp': current, 'data': None if stamp == current else read()}

    @api
    def register_topic(self, con, topic, stamp=''):
        """موضوع واحد بعد تعديله في نافذة المعالجة، بدل إعادة تحميل السجل كله."""
        self._me(con)
        current = self._stamp()
        if stamp == current:
            return {'stamp': current, 'changed': False}
        found = reg.load(con, self._actor, only=str(topic))['topics']
        return {'stamp': current, 'changed': True, 'topic': found[0] if found else None}

    def _overview(self, con):
        """أرقام لوحة التحكم بتعريفاتها السابقة نفسها، محسوبة على كل السجلات."""
        me = self._me(con)
        uid = app.one(con, 'SELECT user_id FROM users WHERE record_uuid=?', self._actor)
        everyone = int(me['role'] != 'FOLLOWUP_MEMBER')
        hidden = int(sp.has_permission(con, uid, 'HIDDEN_VIEW'))
        base = """WITH w AS (SELECT t.task_id, t.record_uuid id, t.task_content text, t.is_urgent urgent, t.due_date due,
                u.display_name who, tp.record_uuid topic_id, tp.topic_name topic, tp.topic_date, tp.topic_number number,
                s.status_code NOT IN ('CANCELLED','COMPLETED') open, s.status_code='CANCELLED' void,
                r.report_id, r.report_content report, r.report_date, r.execution_percentage pct
            FROM followup_tasks t JOIN topics tp USING(topic_id) JOIN users u ON u.user_id=t.assigned_user_id
            JOIN task_statuses s ON s.status_id=t.task_status_id
            LEFT JOIN followup_reports r ON r.task_id=t.task_id AND (r.is_visible OR ?) AND r.report_status_id<>
                (SELECT status_id FROM report_statuses WHERE status_code='DRAFT')
            WHERE (t.is_visible OR ?) AND (? OR t.assigned_user_id=?)) """
        args = (hidden, hidden, everyone, uid)
        def query(sql, *extra):
            return rows(con, base + sql, *args, *extra)
        counts = """coalesce(sum(open),0) open, coalesce(sum(open AND urgent),0) urgent,
                    coalesce(sum(open AND report_id IS NULL),0) none, coalesce(sum(open AND due<?),0) late"""
        today = date.today().isoformat()
        totals = query(f"""SELECT {counts}, coalesce(sum(report_id IS NOT NULL AND NOT void),0) answered,
                           coalesce(sum(pct>=100),0) done FROM w""", today)[0]
        staff = query(f'SELECT who name, {counts} FROM w GROUP BY who HAVING sum(open)>0 ORDER BY sum(open) DESC, who LIMIT 8', today)
        entities = query("""SELECT e.entity_name name, count(*) open, coalesce(sum(report_id IS NULL),0) none
            FROM w JOIN followup_task_entities x USING(task_id) JOIN entities e USING(entity_id)
            WHERE open GROUP BY e.entity_id ORDER BY count(*) DESC, e.entity_name LIMIT 8""")
        attention = query("""SELECT id, topic_id, topic, number, who, text, due, urgent, report_id IS NULL silent FROM w
            WHERE open AND (urgent OR due<?) ORDER BY urgent DESC, due IS NULL, due, task_id LIMIT 8""", today)
        latest = query("""SELECT CASE WHEN report_id IS NULL THEN 'متابعة' ELSE 'إفادة' END kind, topic_id, topic,
              coalesce(report_date, topic_date) date, coalesce(report, text) text FROM w ORDER BY date DESC, task_id DESC LIMIT 8""")
        if everyone:
            latest += rows(con, """SELECT 'توجيه/رد' kind, tp.record_uuid topic_id, tp.topic_name topic, d.response_date date,
                  d.response_content text FROM director_responses d JOIN topics tp USING(topic_id)
                WHERE d.cancelled_at IS NULL AND (d.is_visible OR ?) ORDER BY d.response_date DESC, d.response_id DESC LIMIT 8""", hidden)
        latest = sorted(latest, key=lambda x: x['date'] or '', reverse=True)[:8]
        return {'totals': totals, 'staff': staff, 'entities': entities, 'attention': attention, 'latest': latest}

    # ------------------------------------------------------------ سجل المتابعة
    @api
    def register(self, con):
        self._me(con)
        return reg.load(con, self._actor)

    @api
    def cancel_record(self, con, table, record, reason):
        self._me(con)
        app.cancel_record(con, self._actor, table, record, reason)

    @api
    def history(self, con, record):
        self._me(con)
        return reg.history(con, self._actor, record)

    @api
    def ref_save(self, con, kind, name, record=None):
        self._me(con)
        return reg.ref_save(con, self._actor, kind, name, record)

    @api
    def set_classifications(self, con, topic, ids):
        self._me(con)
        reg.set_classifications(con, self._actor, topic, ids)
        return True

    @api
    def obstacle_reply(self, con, obstacle, text, on=None, visible=True):
        self._me(con)
        record = reg.obstacle_reply(con, self._actor, obstacle, text, on, visible)
        return record

    @api
    def edit(self, con, kind, record, values):
        self._me(con)
        reg.edit(con, self._actor, kind, record, values)
        return True

    @api
    def edit_attachment(self, con, record, name, number=None, description=None):
        self._me(con)
        reg.attachment(con, self._actor, record, self._data)          # لا يعدل ما لا يرى
        app.edit_attachment(con, self._actor, record, name, number, description)
        return True

    @api
    def delete_attachment(self, con, record):
        self._me(con)
        reg.attachment_row(con, self._actor, record)
        app.delete_attachment(con, self._actor, record)
        return True

    @api
    def add_files(self, con, table, record):
        self._me(con)
        purpose = None
        if table == 'topic_beneficiary':                 # مرفقات الجهة المستفيدة تحفظ مع الموضوع
            table, purpose = 'topics', 'BENEFICIARY'
        chosen = self._dialog(True)
        failed = []
        for path in chosen:
            try:
                app.add_attachment(con, self._actor, table, record, path, self._data, purpose=purpose)
            except (app.AppError, OSError) as error:
                failed.append(f'{Path(path).name}: {error}')
        return {'added': len(chosen) - len(failed), 'failed': failed}

    @api
    def preview(self, con, record):
        self._me(con)
        return reg.preview(con, self._actor, record, self._data)

    @api
    def open_attachment(self, con, record):
        self._me(con)
        path, _ = reg.attachment(con, self._actor, record, self._data)
        if path.suffix.lower() not in reg.OPENABLE:
            raise app.AppError('هذا النوع لا يفتح من البرنامج')
        if sys.platform == 'win32':
            os.startfile(path)
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(path)])
        return True

    @api
    def conflicts(self, con):
        me = self._me(con)
        uid = app.one(con, 'SELECT user_id FROM users WHERE record_uuid=?', self._actor)
        if not sp.has_permission(con, uid, 'SYNC_APPROVE'):
            return []
        return package_view.conflicts(con, self._actor)

    @api
    def resolve(self, con, conflict, choice, values=None):
        self._me(con)
        sp.resolve_conflict(con, conflict, choice, self._actor, values)
        return True

    @api
    def set_active(self, con, username, active):
        app.set_active(con, self._actor, username, active)
        return True

    @api
    def restore(self, con):
        """تستبدل البيانات الحالية بالنسخة، وتحفظ الحالية في مجلد before_restore."""
        app.require(con, self._actor, 'USER_MANAGE')
        chosen = self._dialog(False)
        if not chosen:
            return None
        stamp = sp.now().replace(':', '-')
        temp = self._data / f'restore_{stamp}'
        app.restore(chosen[0], temp)
        with closing(sqlite3.connect(temp / 'database.db')) as check:
            admin = check.execute("""SELECT 1 FROM users u JOIN roles r USING(role_id) WHERE r.role_code='SYSTEM_ADMIN'
                AND u.is_active=1 AND u.password_hash IS NOT NULL""").fetchone()
        if not admin:
            shutil.rmtree(temp)
            raise app.AppError('النسخة لا تحوي حساب مدير نظام')
        con.close()
        keep = self._data / f'before_restore_{stamp}'
        keep.mkdir()
        moves = [('followup.db', 'database.db'), ('attachments', 'attachments'), ('conflicts', 'conflicts')]
        for current, restored in moves:
            if (self._data / current).exists():
                os.replace(self._data / current, keep / current)
            if (temp / restored).exists():
                os.replace(temp / restored, self._data / current)
        shutil.rmtree(temp, ignore_errors=True)
        self._actor, self._files, self._ben_files, self._package, self._last_export = None, [], [], None, None
        return str(keep)

    @api
    def ref_all(self, con):
        self._me(con)
        return reg.ref_all(con, self._actor)

    @api
    def ref_active(self, con, kind, record, active):
        self._me(con)
        reg.ref_active(con, self._actor, kind, record, active)
        return True

    @api
    def pick_folder(self, con):
        self._me(con)
        import webview
        chosen = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        return str(chosen[0]) if chosen else None

    @api
    def search(self, con, query):
        self._me(con)
        return app.search(con, self._actor, query, 20)

    # ------------------------------------------------------------ الإدخال
    @api
    def pick_files(self, con, slot=None):
        self._me(con)
        chosen = self._dialog(True)
        if slot == 'beneficiary':            # قائمة مستقلة: لا تلتحق بمتابعة أو إفادة تحفظ قبل الموضوع
            self._ben_files = chosen
        else:
            self._files = chosen
        return [Path(p).name for p in chosen]

    @api
    def clear_files(self, con):
        self._files = []

    @api
    def quick_task(self, con, form):
        self._me(con)
        assignees, text = form.get('assignees') or [], (form.get('text') or '').strip() or 'متابعة تنفيذ المطلوب'
        if not assignees:
            raise app.AppError('اختر من يتابع')
        topic = form.get('topic_id')
        name = (form.get('topic') or '').strip()
        if not topic and not name:
            raise app.AppError('اختر الموضوع أو اكتب اسمه')
        due = form.get('due') or None
        with app.tx(con):  # إن تعذر التكليف لا يبقى موضوع يتيم
            if not topic:
                topic, _ = app.create_topic(con, self._actor, name, on_date=form.get('topic_date') or None)
            if app.one(con, """SELECT s.status_code FROM topics t JOIN topic_statuses s ON s.status_id=t.topic_status_id
                    WHERE t.record_uuid=?""", topic) == 'COMPLETED':
                raise app.AppError('الموضوع مغلق؛ أعد فتحه أولاً')
            made = []
            for unit in dict.fromkeys(form.get('units') or [None]):   # نطاق مستقل لكل جهة: إفادتها وعائقها وحالتها
                for person in dict.fromkeys(assignees):
                    if unit and app.one(con, """SELECT 1 FROM followup_tasks f JOIN topics t USING(topic_id)
                            JOIN users u ON u.user_id=f.assigned_user_id JOIN task_statuses s ON s.status_id=f.task_status_id
                            JOIN followup_task_entities x ON x.task_id=f.task_id JOIN entities e ON e.entity_id=x.entity_id
                            WHERE t.record_uuid=? AND u.record_uuid=? AND e.record_uuid=? AND s.status_code<>'CANCELLED'
                              AND f.response_id IS (SELECT response_id FROM director_responses WHERE record_uuid=?)""",
                                        topic, person, unit, form.get('response_id') or None):
                        raise app.AppError('هذه الجهة يتابعها المتابع نفسه في هذا الموضوع من قبل')
                    made += app.create_tasks(con, self._actor, topic, [person], text, [unit] if unit else [],
                                             bool(form.get('urgent')), due, bool(form.get('visible', True)),
                                             form.get('response_id') or None, form.get('issued_date') or None)
        files, failed = list(self._files), []
        for record, _, _ in made:
            self._files = list(files)
            failed += self._attach(con, 'followup_tasks', record, bool(form.get('visible', True)))
        return {'ids': [m[0] for m in made], 'failed': failed}

    @api
    def response(self, con, form):
        self._me(con)
        app.require(con, self._actor, 'DIRECTOR_RESPONSE_RECORD')
        content = (form.get('content') or '').strip()
        topic, name = form.get('topic_id'), (form.get('topic') or '').strip()
        if not content or not (topic or name):
            raise app.AppError('اختر الموضوع واكتب نص التوجيه')
        code = ''
        if not topic:
            topic, code = app.create_topic(con, self._actor, name, content, form.get('date') or None)
        visible = bool(form.get('visible', True))
        record = app.save_response(con, self._actor, topic, content, form.get('kind') or 'DIRECTIVE',
                                   form.get('date') or None, form.get('number'), bool(form.get('urgent')), visible)
        return {'failed': self._attach(con, 'director_responses', record, visible),
                'code': app.pretty(code) if code else ''}

    @api
    def close_topic(self, con, topic):
        self._me(con)
        app.close_topic(con, self._actor, topic)

    @api
    def reopen_topic(self, con, topic, reason):
        self._me(con)
        app.reopen_topic(con, self._actor, topic, reason)

    @api
    def cancel(self, con, task):
        app.cancel_task(con, self._actor, task)

    @api
    def add_topic(self, con, name, content, topic_date=None, beneficiaries=None, attach=False, medium=None):
        self._me(con)
        with app.tx(con):                                # الموضوع وجهته المستفيدة معاً أو لا شيء
            record, code = app.create_topic(con, self._actor, name, content, topic_date, medium)
            if beneficiaries:
                app.set_beneficiaries(con, self._actor, record, beneficiaries)
        if beneficiaries is None and not attach:
            return app.pretty(code)
        failed = []
        if attach:
            others, self._files, self._ben_files = self._files, self._ben_files, []
            failed = self._attach(con, 'topics', record, True, 'BENEFICIARY')
            self._files = others
        return {'code': app.pretty(code), 'id': record, 'failed': failed}

    @api
    def set_beneficiaries(self, con, topic, ids):
        self._me(con)
        app.set_beneficiaries(con, self._actor, topic, ids)
        return True

    @api
    def save_feedback(self, con, reply, text):
        self._me(con)
        app.save_feedback(con, self._actor, reply, text)
        return True

    @api
    def topic_code(self, con, code, name):
        self._me(con)
        return app.enter_topic_code(con, self._actor, code, name)

    @api
    def task_code(self, con, combined, text='', more=None):
        self._me(con)
        # مربع واحد يقبل الرمزين بفاصل أو سطر؛ لا يقبل رمزاً ناقصاً أو ملتبساً.
        parts = [x for x in __import__('re').split(r'[\s,;|]+', str(combined).strip()) if x]
        if len(parts) != 2:
            raise app.AppError('أدخل رمز الموضوع ورمز المتابعة معاً في المربع، وافصل بينهما بمسافة أو سطر')
        more = more or {}
        return app.enter_task_code(con, self._actor, parts[0], parts[1], text, str(more.get('name') or ''),
                                   more.get('content'), more.get('beneficiary') or None, more.get('medium'))

    @api
    def reply_code(self, con, obstacle, code, text):
        self._me(con)
        return app.enter_reply_code(con, self._actor, obstacle, code, text)

    @api
    def convert_calendar_date(self, con, value, direction):
        self._me(con)
        try:
            from hijridate import Gregorian, Hijri
            if direction == 'to_gregorian':
                y,m,d=map(int,str(value).split('-')); return Hijri(y,m,d).to_gregorian().isoformat()
            y,m,d=map(int,str(value).split('-')); return Gregorian(y,m,d).to_hijri().isoformat()
        except ImportError:
            raise app.AppError('مكتبة تحويل أم القرى غير مثبتة؛ شغّل تثبيت المتطلبات') from None
        except Exception:
            raise app.AppError('التاريخ غير صحيح أو خارج نطاق تقويم أم القرى') from None

    @api
    def get_settings(self, con):
        self._me(con)
        defaults = {'manager_title':app.MANAGER,'institution_name':'متابعة التوجيهات','theme':'blue','font_family':'Cairo','font_size':'14',
                    'calendar':'gregorian','due_days':'0','topic_number_start':'1','colors':'','xlsx_columns':'','xlsx_title':export_xlsx.TITLE,'xlsx_attach':'1','xlsx_head_color':'','xlsx_first_color':'','xlsx_head_dir':'','login_opacity':'15','visible_default':'1','sync_export_dir':str(self._data/'out'),'xlsx_export_dir':str(self._data/'out')}
        # قاعدة من إصدار سابق حُفظ فيها الخط الافتراضي القديم: تنتقل إلى Cairo مرة واحدة
        if con.execute("SELECT 1 FROM settings WHERE setting_key='app_pref:cairo'").fetchone() is None:
            con.execute("UPDATE settings SET setting_value='Cairo' WHERE setting_key='app_pref:font_family' AND setting_value='Tahoma'")
            con.execute("INSERT INTO settings(setting_key,setting_value,value_type,is_editable) VALUES('app_pref:cairo','1','text',0)")
        for k,v in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(setting_key,setting_value,value_type,is_editable) VALUES(?,?, 'text',1)",(f'app_pref:{k}',v))
        out = {k: app.one(con,'SELECT setting_value FROM settings WHERE setting_key=?',f'app_pref:{k}') for k in defaults}
        out['next_number'] = app.next_topic_number(con)
        out['xlsx_defaults'] = [app.relabel(x, out['manager_title']) for x in export_xlsx.HEADERS]
        out['xlsx_order'] = export_xlsx.ORDER
        out['has_image'] = bool(looks.image_path(self._data))
        for slot in looks.LETTER_SLOTS:
            out['letter_' + slot] = bool(looks.letter_path(self._data, slot))
        return out

    # ------------------------------------------------------------ المظهر: الخطوط وصورة شاشة الدخول
    @api
    def fonts(self, con):
        return looks.font_names(self._data)

    @api
    def font_data(self, con, name):
        return looks.font_data(self._data, name)

    @api
    def add_font(self, con):
        self._me(con)
        return looks.add_fonts(self._data, self._dialog(True))

    @api
    def open_fonts_folder(self, con):
        self._me(con)
        folder = looks.font_folder(self._data)
        if sys.platform == 'win32':
            os.startfile(folder)
        return str(folder)

    @api
    def pick_image(self, con):
        self._me(con)
        chosen = self._dialog(False)
        if not chosen:
            return False
        looks.set_image(self._data, chosen[0])
        return True

    @api
    def clear_image(self, con):
        self._me(con)
        looks.clear_image(self._data)
        return True

    @api
    def pick_letter(self, con, slot):
        self._me(con)
        chosen = self._dialog(False)
        if not chosen:
            return False
        looks.set_letter(self._data, slot, chosen[0])
        return True

    @api
    def clear_letter(self, con, slot):
        self._me(con)
        looks.clear_letter(self._data, slot)
        return True

    @api
    def save_settings(self, con, values):
        self._me(con)
        allowed = {'xlsx_head_color','xlsx_first_color','xlsx_head_dir','xlsx_attach','topic_number_start','colors','xlsx_columns','xlsx_title','login_opacity','due_days','visible_default','manager_title','institution_name','theme','font_family','font_size','calendar','sync_export_dir','xlsx_export_dir'}
        if not isinstance(values,dict): raise app.AppError('إعدادات غير صالحة')
        for k,v in values.items():
            if k not in allowed: continue
            v = str(v).strip()
            if k=='topic_number_start':
                if self._me(con)['role']=='FOLLOWUP_MEMBER': continue
                if not v.isdigit() or not 1<=int(v)<=999999: raise app.AppError('بداية الترقيم رقم بين 1 و999999')
            if k=='colors': v = looks.clean_colors(v)
            if k in ('xlsx_head_color','xlsx_first_color') and v and not __import__('re').fullmatch('#[0-9a-fA-F]{6}', v): raise app.AppError('لون غير صالح')
            if k=='xlsx_head_dir' and v not in export_xlsx.HEAD_DIRECTIONS: raise app.AppError('اتجاه غير صالح')
            if k=='xlsx_columns': v = export_xlsx.clean_columns(v)
            if k=='login_opacity' and (not v.isdigit() or not 3<=int(v)<=100): raise app.AppError('شفافية الخلفية بين 3 و100')
            if k=='manager_title':
                v = ' '.join(v.split()) or app.MANAGER
                if len(v) > 40 or any(c in v for c in '<>[]{}'): raise app.AppError('مسمى المدير قصير دون رموز (40 حرفاً على الأكثر)')
            if k=='xlsx_title' and len(v)>120: raise app.AppError('عنوان الملف طويل')
            if k=='institution_name' and not v: raise app.AppError('اسم المؤسسة مطلوب')
            if k=='font_size' and (not v.isdigit() or not 10<=int(v)<=22): raise app.AppError('حجم الخط بين 10 و22')
            if k=='due_days' and (not v.isdigit() or int(v)>365): raise app.AppError('مهلة الاستحقاق بين 0 و365 يوماً')
            if k=='visible_default' and v not in ('0','1'): raise app.AppError('قيمة الظهور غير صالحة')
            if k=='calendar' and v not in ('gregorian','umm_al_qura'): raise app.AppError('تقويم غير صالح')
            con.execute("INSERT INTO settings(setting_key,setting_value,value_type,is_editable) VALUES(?,?, 'text',1) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",(f'app_pref:{k}',v))
        return True

    @api
    def report(self, con, task, content, percent, obstacle, visible, report_date=None, obstacle_date=None):
        self._me(con)
        record = app.save_report(con, self._actor, task, content, int(percent), obstacle, bool(visible), report_date, obstacle_date)
        return {'failed': self._attach(con, 'followup_reports', record, bool(visible))}

    @api
    def edit_report(self, con, record, content, percent=None, visible=None):
        self._me(con)
        app.edit_report(con, self._actor, record, content, None if percent is None else int(percent), visible)

    @api
    def cancel_report(self, con, record, reason):
        self._me(con)
        app.cancel_report(con, self._actor, record, reason)

    @api
    def export_board_xlsx(self, con, topic_ids):
        """ملف Excel للموضوعات المعروضة، بترتيبها، وبحسب ما يحق للمستخدم رؤيته."""
        from datetime import datetime
        self._me(con)
        if not isinstance(topic_ids, list) or not topic_ids:
            raise app.AppError('لا يوجد ما يصدر')
        by_id = {t['id']: t for t in reg.load(con, self._actor)['topics']}
        topics = [by_id[i] for i in topic_ids if i in by_id]
        if not topics:
            raise app.AppError('لا يوجد ما يصدر')
        out = Path(app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', 'app_pref:xlsx_export_dir') or str(self._data/'out'))
        out.mkdir(parents=True, exist_ok=True)
        pref = lambda k: app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', f'app_pref:{k}')
        stamp = f'سجل_المتابعة_{datetime.now():%Y%m%d_%H%M%S}'
        files = [(t, group, f) for t in topics for group, f in export_xlsx.topic_files(t)] if pref('xlsx_attach') != '0' else []
        if files:                                        # الملف ومرفقاته في مجلد واحد داخل مجلد التصدير
            folder, n = out / stamp, 1
            while folder.exists():
                n += 1
                folder = out / f'{stamp}_{n}'
            folder.mkdir()
        else:
            folder = out
        path = folder / f'{stamp}.xlsx'
        export_xlsx.write(path, topics, pref('xlsx_columns'), pref('xlsx_title'),
                          {slot: looks.letter_path(self._data, slot) for slot in looks.LETTER_SLOTS},
                          pref('xlsx_head_color') or '', pref('xlsx_first_color') or '', pref('xlsx_head_dir') or '', app.manager_title(con))
        copied, failed = 0, []
        for t, group, f in files:                        # f من السجل كما يراه المستخدم: المحجوب عنه لا يخرج
            try:
                source, name = reg.attachment_file(con, f['id'], self._data)
                number = str(t['number'] or '').strip() or t['id'][:8]
                target = folder / 'المرفقات' / export_xlsx.safe_name(f'{number}-{str(t["date"])[:4]}', 40) / group
                target.mkdir(parents=True, exist_ok=True)
                name = export_xlsx.safe_name((f"{f['number']} - " if f.get('number') else '') + name)
                stem, suffix, i = Path(name).stem, Path(name).suffix, 1
                while (target / name).exists():
                    i += 1
                    name = f'{stem} ({i}){suffix}'
                shutil.copyfile(source, target / name)
                copied += 1
            except (app.AppError, OSError) as error:
                failed.append(f"{f['name']}: {error}")
        self._last_export = {'folder': str(folder), 'copied': copied, 'failed': failed}
        return str(path)

    @api
    def export_info(self, con):
        self._me(con)
        return self._last_export

    @api
    def open_export_folder(self, con):
        """يفتح مجلد آخر تصدير فقط؛ المسار لا يأتي من الواجهة."""
        self._me(con)
        folder = (self._last_export or {}).get('folder')
        if not folder or not Path(folder).is_dir():
            raise app.AppError('لا يوجد تصدير لفتح مجلده')
        if sys.platform == 'win32':
            os.startfile(folder)
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', folder])
        return folder

    @api
    def topic_work(self, con, topic_id):
        self._me(con)
        return dict(actions.work(con, self._actor, topic_id), stamp=self._stamp())

    @api
    def add_action(self, con, values):
        self._me(con)
        return actions.add(con, self._actor, values or {})

    @api
    def cancel_action(self, con, record, reason):
        self._me(con)
        actions.cancel(con, self._actor, record, reason)

    @api
    def entity_report(self, con, v):
        """إفادة جديدة لجهة: تضاف إلى تاريخها وتصبح الحالية."""
        self._me(con)
        pct = v.get('pct')
        current = app.one(con, '''SELECT r.execution_percentage FROM followup_reports r JOIN followup_tasks t USING(task_id)
            WHERE t.record_uuid=?''', v.get('task_id'))
        if pct not in (25, 50, 100) and (pct is None or pct not in (0, current)):     # القديمة تبقى بنسبتها
            raise app.AppError('حدد حالة التنفيذ')
        visible = bool(v.get('visible', True))
        saved = app.save_report(con, self._actor, v.get('task_id'), str(v.get('text') or ''), int(pct),
                                str(v.get('obstacle') or ''), visible, v.get('date') or None, v.get('date') or None,
                                new_entry=True, at=v.get('time'), persons=' '.join(str(v.get('persons') or '').split()),
                                medium=str(v.get('medium') or '').strip())
        if not v.get('attach'):          # الملفات المختارة ترفق بالإفادة فقط إن طلبتها الواجهة
            return saved
        report = app.one(con, 'SELECT r.record_uuid FROM followup_reports r JOIN followup_tasks t USING(task_id) WHERE t.record_uuid=?', v.get('task_id'))
        return {'id': saved, 'failed': self._attach(con, 'followup_reports', report, visible)}

    # ------------------------------------------------------------ السجل الزمني
    @api
    def timeline(self, con, filters=None):
        self._me(con)
        return timeline.build(con, self._actor, filters)

    @api
    def print_timeline(self, con, filters=None):
        """صفحة للطباعة تفتح في متصفح الجهاز."""
        me = self._me(con)
        data = timeline.build(con, self._actor, filters)
        if not data['total']:
            raise app.AppError('لا يوجد ما يطبع')
        f = filters or {}
        topic = dict(map(tuple, data['topics'])).get(f.get('topic'))
        notes = [f"الموضوع {topic}" if topic else 'كل الموضوعات',
                 f"من {timeline.day(f['from'])}" if f.get('from') else '',
                 f"إلى {timeline.day(f['to'])}" if f.get('to') else '',
                 f"بحث: {f['q']}" if f.get('q') else '', f"أعده: {me['name']}"]
        folder = self._data / 'out'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'timeline_{datetime.now():%Y%m%d_%H%M%S}.html'
        fonts = Path(__file__).resolve().parent / 'web' / 'fonts.css'
        timeline.write_html(path, data, 'السجل الزمني للمتابعة', ' · '.join(x for x in notes if x), not topic,
                            fonts.read_text(encoding='utf-8') if fonts.is_file() else '')
        self._open(path)
        return str(path)

    # ------------------------------------------------------------ التقارير
    def _report(self, con, filters, group):
        me = self._me(con)
        if me['role'] == 'SYSTEM_ADMIN':
            raise app.AppError('التقارير للحساب المرجعي والمتابعين')
        data = reg.load(con, self._actor)                    # الصلاحيات ونطاق الرؤية كالسجل العام
        report = reports.build(data, filters, group)
        return me, data, report_output.localize(report, app.manager_title(con))

    def _out(self, con, key, name):
        row = app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', 'app_pref:' + key)
        folder = Path(row or self._data / 'out')
        folder.mkdir(parents=True, exist_ok=True)
        stem, dot, ext = name.rpartition('.')
        path, n = folder / f'{stem}_{datetime.now():%Y%m%d_%H%M%S}.{ext}', 1
        while path.exists():
            n += 1
            path = folder / f'{stem}_{datetime.now():%Y%m%d_%H%M%S}_{n}.{ext}'
        return path

    @api
    def report_view(self, con, filters=None, group='unit', view='topics'):
        _, _, report = self._report(con, filters, group)
        details = report.pop('details')
        report['views'] = [[key, t['title'], len(t['rows'])] for key, t in details.items()]
        report['table'] = details.get(view) or details['topics']
        return report

    @api
    def report_excel(self, con, filters=None, group='unit', sections=None):
        me, _, report = self._report(con, filters, group)
        path = self._out(con, 'xlsx_export_dir', 'report.xlsx')
        report_output.excel(path, report, sections, 'تقرير متابعة التوجيهات · أعده: ' + me['name'])
        return str(path)

    @api
    def report_print(self, con, filters=None, group='unit', sections=None, pdf=False):
        """pdf: ملف PDF؛ وإلا صفحة معاينة تفتح في المتصفح وتطبع منها."""
        me, _, report = self._report(con, filters, group)
        page = report_output.html(report, sections, 'تقرير متابعة التوجيهات', me['name'])
        path = self._out(con, 'xlsx_export_dir', 'report.html')
        path.write_text(page, encoding='utf-8')
        if pdf:
            path = report_output.to_pdf(path, path.with_suffix('.pdf'))
        self._open(path)
        return str(path)

    @api
    def report_photos(self, con, topics):
        if self._me(con)['role'] == 'SYSTEM_ADMIN':
            raise app.AppError('التقارير للحساب المرجعي والمتابعين')
        return report_output.photo_list(reg.load(con, self._actor), topics)

    @api
    def report_photos_print(self, con, topics, selection, options=None):
        me = self._me(con)
        if me['role'] == 'SYSTEM_ADMIN':
            raise app.AppError('التقارير للحساب المرجعي والمتابعين')
        groups = report_output.photo_list(reg.load(con, self._actor), topics)     # لا يقبل مرفقاً غير مرئي ولو طلب بمعرفه
        dates = {r['record_uuid']: str(r['uploaded_at'])[:10] for r in con.execute('SELECT record_uuid,uploaded_at FROM attachments')}
        o = options or {}
        page, count, broken = report_output.photos_html(con, groups, selection, self._data, o.get('order'), o.get('columns'), dates, me['name'])
        path = self._out(con, 'xlsx_export_dir', 'photos.html')
        path.write_text(page, encoding='utf-8')
        if o.get('pdf'):
            path = report_output.to_pdf(path, path.with_suffix('.pdf'))
        self._open(path)
        return {'path': str(path), 'count': count, 'broken': broken}

    # ------------------------------------------------------------ متابعات خارج المصفوفة
    @api
    def outside_list(self, con):
        return outside.topics(con, self._actor)

    @api
    def outside_save(self, con, ext_id, title, content='', percent=0):
        return outside.save_topic(con, self._actor, ext_id, title, content, percent)

    @api
    def outside_entry(self, con, ext_id, values):
        outside.add_entry(con, self._actor, ext_id, values)
        return True

    @api
    def outside_cancel(self, con, entry_id, reason):
        outside.cancel_entry(con, self._actor, entry_id, reason)
        return True

    @api
    def outside_print(self, con, options=None):
        me = self._me(con)
        o = options or {}
        chosen, total, days = outside.timeline(con, self._actor, o)
        if not total:
            raise app.AppError('لا يوجد ما يطبع')
        one = chosen[0] if o.get('topic') and chosen else None
        title = str(o.get('title') or '').strip()[:120] or 'سجل متابعات خارج المصفوفة'
        notes = [f"{one['title']} — {one['percent']}%" if one else 'كل الموضوعات',
                 one['content'] if one and o.get('content') else '',
                 f"من {timeline.day(o['from'])}" if o.get('from') else '',
                 f"إلى {timeline.day(o['to'])}" if o.get('to') else '', f"أعده: {me['name']}"]
        folder = self._data / 'out'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'outside_{datetime.now():%Y%m%d_%H%M%S}.html'
        fonts = Path(__file__).resolve().parent / 'web' / 'fonts.css'
        timeline.write_html(path, {'days': days}, title, ' · '.join(x for x in notes if x), not one,
                            fonts.read_text(encoding='utf-8') if fonts.is_file() else '')
        self._open(path)
        return str(path)

    def _open(self, path):
        import webbrowser
        if hasattr(os, 'startfile'):
            os.startfile(path)
        else:
            webbrowser.open(path.as_uri())

    @api
    def get_templates(self, con):
        self._me(con)
        return timeline.templates(con)

    @api
    def save_templates(self, con, values):
        self._me(con)
        timeline.save_templates(con, values)

    # ------------------------------------------------------------ استيراد Excel
    def _template(self, con):
        raw = app.one(con, "SELECT setting_value FROM settings WHERE setting_key='app_pref:import_map'")
        return json.loads(raw) if raw else {}

    def _import_path(self):
        if not self._import:
            raise app.AppError('اختر ملف Excel أولاً')
        path, stamp = self._import
        if not path.is_file() or path.stat().st_mtime_ns != stamp:
            raise app.AppError('تغير الملف بعد اختياره؛ اختره من جديد')
        return path

    @api
    def import_pick(self, con):
        self._me(con)
        app.require(con, self._actor, 'TOPIC_EDIT')
        chosen = self._dialog(False)
        if not chosen:
            return None
        path = Path(chosen[0])
        found = import_xlsx.sheets(path, self._template(con))
        self._import = (path, path.stat().st_mtime_ns)
        return {'file': path.name, 'sheets': found, 'year': __import__('datetime').date.today().year}

    @api
    def import_columns(self, con, sheet, header):
        self._me(con)
        app.require(con, self._actor, 'TOPIC_EDIT')
        return import_xlsx.columns(self._import_path(), sheet, header, self._template(con))

    @api
    def import_review(self, con, spec):
        self._me(con)
        entries = import_xlsx.analyze(con, self._actor, self._import_path(), spec)
        people = rows(con, """SELECT u.record_uuid id, u.display_name name FROM users u JOIN roles r USING(role_id)
            WHERE u.is_active=1 AND r.role_code IN ('FOLLOWUP_MEMBER','SPECIALIST') ORDER BY u.display_name""")
        names = dict.fromkeys(n for e in entries for items in e['data']['sources'].values() for n in items)
        known = {import_xlsx.key(p['name']): p['id'] for p in people}
        return {'rows': [{k: e[k] for k in ('row', 'number', 'year', 'title', 'status', 'warnings', 'items')}
                         | {'problem': e.get('problem', ''), 'code': (e['topic'] or {}).get('pretty', '')} for e in entries],
                'followers': [{'name': n, 'user': known.get(import_xlsx.key(n), self._actor)} for n in names],
                'people': people, 'me': self._actor}

    @api
    def import_commit(self, con, spec, decisions, followers):
        self._me(con)
        path = self._import_path()
        backup = self._data / 'backups' / f'before_import_{__import__("datetime").datetime.now():%Y%m%d_%H%M%S_%f}.db'
        entries = import_xlsx.analyze(con, self._actor, path, spec)
        with closing(sqlite3.connect(backup)) as copy:
            con.backup(copy)
        result = import_xlsx.commit(con, self._actor, entries, decisions or {}, followers or {})
        # قاعدة المطابقة تحفظ قالباً للمرة القادمة
        titles = {c['col']: c['title'] for c in import_xlsx.columns(path, spec['sheet'], spec['header'])['columns']}
        saved = {import_xlsx.header_key(titles[int(c)]): f for f, c in (spec.get('mapping') or {}).items() if c and int(c) in titles}
        con.execute("""INSERT INTO settings(setting_key, setting_value, is_editable) VALUES('app_pref:import_map',?,1)
            ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""",
                    (json.dumps(saved, ensure_ascii=False),))
        return result | {'backup': backup.name}

    # ------------------------------------------------------------ تبادل الحزم
    def _roots(self, con, to):
        """ما ستحمله الحزمة إلى هذا المستخدم: (نوعها، سجلاتها الجذرية). دون أي تغيير."""
        me = self._me(con)
        role = app.one(con, 'SELECT r.role_code FROM users u JOIN roles r USING(role_id) WHERE u.record_uuid=?', to)
        kind = ROUTES.get((me['role'], role))
        if not kind:
            raise app.AppError('لا يرسل هذا الدور حزمة إلى ذلك المستخدم')
        base = """SELECT t.record_uuid FROM followup_tasks t JOIN users u ON u.user_id=t.assigned_user_id """
        if kind == 'TOPIC_EXPORT':
            roots = [('topics', r[0]) for r in con.execute('SELECT record_uuid FROM topics WHERE is_placeholder=0')]
        else:
            if kind == 'TASK_EXPORT':
                found = con.execute(base + 'WHERE u.record_uuid=?', (to,))
            elif kind == 'REPORT_EXPORT':   # كل ما يتابعه، ليصل المرجعي أيضاً ما حسمه من اختلافات
                found = con.execute(base + 'WHERE u.record_uuid=?', (self._actor,))
            else:
                found = con.execute(base + 'JOIN followup_reports r ON r.task_id=t.task_id')
            roots = [('followup_tasks', r[0]) for r in found]
            if kind == 'REPORT_EXPORT':   # يوميات المتابع وإفاداته تنتقل إلى الحساب المرجعي
                roots += [('topic_actions', r[0]) for r in con.execute('''SELECT a.record_uuid FROM topic_actions a
                    JOIN users u ON u.user_id=a.created_by WHERE u.record_uuid=?''', (self._actor,))]
            if kind == 'TASK_EXPORT':   # المتابع يطلع على توجيهات الموضوعات التي يتابعها
                # إفاداته فقط؛ يوميات المرسل لا تنتقل
                roots += [('topic_actions', r[0]) for r in con.execute('''SELECT a.record_uuid FROM topic_actions a
                    JOIN followup_tasks t ON t.task_id=a.task_id JOIN users u ON u.user_id=t.assigned_user_id
                    WHERE u.record_uuid=? AND (a.kind IN ('REPORT','FEEDBACK') OR a.created_by=u.user_id)''', (to,))]
                roots += [('director_responses', r[0]) for r in con.execute("""SELECT record_uuid FROM director_responses
                    WHERE topic_id IN (SELECT t.topic_id FROM followup_tasks t JOIN users u ON u.user_id=t.assigned_user_id
                        WHERE u.record_uuid=?)""", (to,))]
                roots += [('topics', r[0]) for r in con.execute("""SELECT record_uuid FROM topics WHERE is_placeholder=0
                    AND topic_id IN (SELECT t.topic_id FROM followup_tasks t JOIN users u ON u.user_id=t.assigned_user_id
                        WHERE u.record_uuid=?) AND NOT EXISTS(SELECT 1 FROM obstacle_directives o WHERE o.topic_id=topics.topic_id)""", (to,))]
                # توابع الموضوع تُرسل صراحة: بعد صدور تعقيب على عائق لا يُوسَّع الموضوع (كي لا تنتقل تعقيبات غيره)
                for table in ('topic_entities', 'topic_classifications', 'attachments'):
                    roots += [(table, r[0]) for r in con.execute(f"""SELECT c.record_uuid FROM {table} c
                        JOIN topics p ON p.topic_id=c.topic_id WHERE p.is_placeholder=0 AND c.topic_id IN
                        (SELECT t.topic_id FROM followup_tasks t JOIN users u ON u.user_id=t.assigned_user_id
                            WHERE u.record_uuid=?)""", (to,))]
        if not roots:
            raise app.AppError('لا يوجد ما يرسل إلى هذا المستخدم')
        # الجداول المرجعية ترافق كل حزمة: الجديد يضاف، والمختلف يعرض للحسم
        for table in ('entities', 'classifications'):
            roots += [(table, r[0]) for r in con.execute(f'SELECT record_uuid FROM {table} WHERE record_uuid<>?', (app.UNSPECIFIED,))]
        return kind, roots

    def _records(self, con, to, roots, topics=None):
        """(السجلات، عدد التعديلات المؤجلة بسبب التصفية)."""
        see = sp.has_permission(con, sp.user_id(con, to), 'HIDDEN_VIEW')
        records = sp.select_records(con, [*roots, ('users', self._actor)], see)
        return package_view.scope(con, records, to, topics) if topics is not None else (records, 0)

    @api
    def preview_export(self, con, to, topics=None):
        kind, roots = self._roots(con, to)
        records, delayed = self._records(con, to, roots, topics)
        view = package_view.describe(con, records, to)
        name = app.one(con, 'SELECT display_name FROM users WHERE record_uuid=?', to)
        return view | {'to': to, 'name': name, 'delayed': delayed, 'topics_filter': topics}

    @api
    def export(self, con, to, seen=None, topics=None):
        kind, roots = self._roots(con, to)
        records, _ = self._records(con, to, roots, topics)
        if seen and seen != package_view.token(records):
            raise app.AppError('تغيرت البيانات بعد المعاينة؛ عاينها من جديد')
        out_dir = Path(app.one(con, 'SELECT setting_value FROM settings WHERE setting_key=?', 'app_pref:sync_export_dir') or str(self._data/'out'))
        out_dir.mkdir(parents=True, exist_ok=True)
        sent = []

        def keep(all_records):
            if topics is not None:
                all_records = package_view.scope(con, all_records, to, topics)[0]
            sent.extend(all_records)
            return all_records

        path = sp.export_package(con, kind, roots, None, to, self._actor, out_dir, self._data, self._key(), keep=keep)
        self._log_package(con, 'OUT', path.name, app.one(con, 'SELECT package_uuid FROM sync_packages ORDER BY package_id DESC LIMIT 1'),
                          app.one(con, 'SELECT display_name FROM users WHERE record_uuid=?', to), sent)
        return str(path)

    def _log_package(self, con, direction, name, package, peer, records, note=''):
        con.execute('INSERT INTO sync_log(at, direction, package_name, package_uuid, peer, entities, topics, note) '
                    'VALUES(?,?,?,?,?,?,?,?)', (__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M'), direction, name, package, peer,
                                         package_view.entity_names(con, records),
                                         sum(r['table'] == 'topics' for r in records), note))

    @api
    def sync_history(self, con):
        self._me(con)
        return rows(con, 'SELECT at, direction, package_name name, peer, entities, topics, note FROM sync_log ORDER BY log_id DESC LIMIT 100')

    @api
    def open_package(self, con):
        self._me(con)
        chosen = self._dialog(False)
        self._package = None
        if not chosen:
            return None
        counts = sp.inspect_package(con, chosen[0], self._actor, self._data, self._key(), detail=package_view.incoming)
        self._package = chosen[0]
        return {'file': Path(chosen[0]).name, **counts}

    @api
    def approve_package(self, con):
        self._me(con)
        if not self._package:
            raise app.AppError('اختر الحزمة أولاً')
        manifest, records, _ = sp.read_package(self._package, self._key())
        counts = sp.import_package(con, self._package, self._actor, self._data, self._key())
        self._log_package(con, 'IN', Path(self._package).name, manifest['package_uuid'],
                          manifest.get('sender_name') or app.one(con, 'SELECT display_name FROM users WHERE record_uuid=?', manifest['created_by']),
                          records, f"جديد {counts['new']}، تحديث {counts['updated']}، اختلاف {counts['conflicts']}")
        self._package = None
        return counts

    # ------------------------------------------------------------ مدير النظام
    @api
    def admin(self, con):
        app.require(con, self._actor, 'USER_MANAGE')
        return {'users': rows(con, """SELECT u.username, u.display_name name, r.role_code role,
                    u.password_hash IS NOT NULL has_password, u.is_active active FROM users u JOIN roles r USING(role_id)
                    ORDER BY u.display_name"""),
                'entities': [r[0] for r in con.execute(
                    'SELECT entity_name FROM entities WHERE record_uuid<>? ORDER BY entity_name', (app.UNSPECIFIED,))],
                'has_key': (self._config / 'sync.key').exists(), 'folder': str(self._data)}

    @api
    def add_user(self, con, username, name, role, password):
        if password and len(password) < 8:
            raise app.AppError('كلمة المرور 8 أحرف على الأقل، أو اتركها فارغة')
        app.add_user(con, self._actor, username, name, role)
        if password:
            app.set_password(con, self._actor, username.strip().lower(), password)

    @api
    def reset_password(self, con, username, password):
        app.require(con, self._actor, 'USER_MANAGE')
        app.set_password(con, self._actor, username, password)

    @api
    def set_key(self, con, phrase):
        app.require(con, self._actor, 'USER_MANAGE')
        if len(phrase) < 12:
            raise app.AppError('عبارة المزامنة 12 حرفاً على الأقل')
        key = hashlib.scrypt(phrase.encode(), salt=b'gm-followup-sync', n=2 ** 14, r=8, p=1)
        (self._config / 'sync.key').write_bytes(key)

    @api
    def backup(self, con):
        app.require(con, self._actor, 'USER_MANAGE')
        name = f"backup_{sp.now().replace(':', '-')}.zip"
        return str(app.backup(con, self._data, self._data / 'backups' / name))


def report_fatal(message):
    # النسخة المحزمة تعمل دون نافذة أوامر، فتظهر الرسالة في مربع حوار.
    if getattr(sys, 'frozen', False) and sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, 'متابعة التوجيهات', 0x10)
    else:
        print(message)
        traceback.print_exc()
        input('اضغط Enter للإغلاق...')


def selftest(report):
    """فحص النسخة المحزمة بعد البناء: الملفات المرفقة والمكتبات وإنشاء قاعدة مؤقتة."""
    import tempfile
    lines, ok = [], True
    try:
        for path in (SCHEMA, HERE / 'web' / 'index.html', HERE / 'web' / 'fonts.css'):
            if not path.is_file():
                raise FileNotFoundError(str(path))
        lines.append('resources OK')
        import webview, openpyxl, PIL.Image
        from hijridate import Gregorian
        Gregorian(2026, 1, 1).to_hijri()
        if sys.platform == 'win32':
            import clr
            import webview.platforms.edgechromium
        lines.append('libraries OK')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            Api(folder, Path(folder) / 'config')
        lines.append('database OK')
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    lines.append('PASS' if ok else 'FAIL')
    Path(report).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return 0 if ok else 1


def main():
    try:
        import webview
    except ImportError:
        sys.exit('المكتبة غير مثبتة. نفذ: python -m pip install pywebview')
    if len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        sys.exit(selftest(sys.argv[2] if len(sys.argv) > 2 else 'selftest.log'))
    if len(sys.argv) > 1:
        data, config = Path(sys.argv[1]), Path(sys.argv[1]) / 'config'
    else:
        data = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'GMFollowup'
        config = Path(os.environ.get('APPDATA', Path.home() / '.config')) / 'GMFollowup'
    data.mkdir(parents=True, exist_ok=True)
    log_path = data / 'desktop_startup.log'
    logging.basicConfig(filename=str(log_path), level=logging.INFO, encoding='utf-8',
                        format='%(asctime)s %(levelname)s %(message)s')
    try:
        logging.info('Starting desktop app; Python=%s; pywebview=%s; data=%s', sys.version, getattr(webview, '__version__', 'unknown'), data)
        bridge = Api(data, config)
        html_path = HERE / 'web' / 'index.html'
        if not html_path.exists():
            raise FileNotFoundError(f'واجهة HTML غير موجودة: {html_path}')
        bridge._window = webview.create_window('متابعة التوجيهات', html_path.as_uri(), js_api=bridge,
                                               width=1280, height=820, min_size=(900, 600), text_select=True)
        # Windows: اختر Edge Chromium بوضوح لتفادي محرك غير مناسب أو غير متاح.
        webview.start(gui='edgechromium' if sys.platform == 'win32' else None, debug=bool(os.environ.get('GM_DEBUG')))
        logging.info('webview.start returned normally')
    except Exception:
        logging.exception('Fatal desktop startup error')
        report_fatal(f'تعذر تشغيل واجهة البرنامج. التفاصيل في: {log_path}')
        raise


if __name__ == '__main__':
    main()
