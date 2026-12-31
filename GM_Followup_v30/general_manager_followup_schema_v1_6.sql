-- ============================================================================
-- نظام متابعة توجيهات وردود المدير العام
-- SQLite schema v1.6 (يتطلب SQLite 3.38 أو أحدث)
-- Encoding: UTF-8
--
-- ملاحظات:
-- 1) مخطط إنشاء قاعدة جديدة، وليس Migration. شغّله بـ: sqlite3 -bail new.db < file.sql
-- 2) عند كل اتصال: PRAGMA foreign_keys = ON; PRAGMA recursive_triggers = ON;
--    (الثانية تمنع INSERT OR REPLACE من تجاوز حماية السجلات التاريخية).
-- 3) التواريخ ISO-8601؛ القيم الافتراضية بتوقيت UTC وتنتهي بـ Z.
-- 4) المرفقات ملفات خارج SQLite بمسارات نسبية فقط.
-- 5) المعرفات العالمية UUID بصيغة 36 خانة يولدها التطبيق.
-- 6) سجلات التاريخ والتدقيق للإضافة فقط، ويكتبها التطبيق ضمن نفس transaction.
-- 7) وضع WAL لا يعمل على مجلد شبكي مشترك؛ لكل جهاز ملفه المحلي.
-- ============================================================================

PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

BEGIN TRANSACTION;

-- ---------------------------------------------------------------------------
-- 1. الأجهزة والحسابات والأدوار والصلاحيات
-- ---------------------------------------------------------------------------

CREATE TABLE devices (
    device_id       INTEGER PRIMARY KEY,
    device_uuid     TEXT NOT NULL UNIQUE CHECK (device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    device_name     TEXT NOT NULL,
    device_notes    TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    last_seen_at    TEXT
);

CREATE TABLE roles (
    role_id         INTEGER PRIMARY KEY,
    role_code       TEXT NOT NULL UNIQUE,
    role_name       TEXT NOT NULL UNIQUE,
    role_description TEXT,
    is_system_role  INTEGER NOT NULL DEFAULT 0 CHECK (is_system_role IN (0,1)),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE users (
    user_id         INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT,  -- NULL: مستخدم مستورد للمرجعية ولا يسجل الدخول
    display_name    TEXT NOT NULL,
    role_id         INTEGER NOT NULL REFERENCES roles(role_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    last_login_at   TEXT
);

-- يتيح أكثر من دور للحساب مستقبلاً، مع إبقاء الدور الافتراضي في users.
CREATE TABLE user_roles (
    user_id         INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    role_id         INTEGER NOT NULL REFERENCES roles(role_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    assigned_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    assigned_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (user_id, role_id)
);

CREATE TABLE user_device_access (
    user_id         INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    device_id       INTEGER NOT NULL REFERENCES devices(device_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    granted_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    granted_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (user_id, device_id)
);

CREATE TABLE permissions (
    permission_id   INTEGER PRIMARY KEY,
    permission_code TEXT NOT NULL UNIQUE,
    permission_name TEXT NOT NULL UNIQUE,
    permission_description TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE role_permissions (
    role_id         INTEGER NOT NULL REFERENCES roles(role_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    permission_id   INTEGER NOT NULL REFERENCES permissions(permission_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    granted_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    granted_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (role_id, permission_id)
);

-- ---------------------------------------------------------------------------
-- 2. القيم المرجعية القابلة للإدارة من الإعدادات أو الإضافة السريعة
-- ---------------------------------------------------------------------------

CREATE TABLE classifications (
    classification_id INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    classification_code TEXT,
    classification_name TEXT NOT NULL COLLATE NOCASE,
    description     TEXT,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE entities (
    entity_id       INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    entity_code     TEXT,
    entity_name     TEXT NOT NULL COLLATE NOCASE,
    entity_type     TEXT,
    parent_entity_id INTEGER REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    contact_notes   TEXT,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (parent_entity_id IS NULL OR parent_entity_id <> entity_id)
);

CREATE TABLE topic_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_terminal     INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0,1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE task_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_terminal     INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0,1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE report_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_terminal     INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0,1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE obstacle_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_terminal     INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0,1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE directive_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    is_terminal     INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0,1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE sync_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE response_types (
    response_type_id INTEGER PRIMARY KEY,
    type_code       TEXT NOT NULL UNIQUE,
    type_name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE attachment_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE sync_record_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE manual_entry_statuses (
    status_id       INTEGER PRIMARY KEY,
    status_code     TEXT NOT NULL UNIQUE,
    status_name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE sync_package_types (
    package_type_id INTEGER PRIMARY KEY,
    type_code       TEXT NOT NULL UNIQUE,
    type_name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE setting_groups (
    setting_group_id INTEGER PRIMARY KEY,
    group_code      TEXT NOT NULL UNIQUE,
    group_name      TEXT NOT NULL UNIQUE
);

CREATE TABLE settings (
    setting_id      INTEGER PRIMARY KEY,
    setting_key     TEXT NOT NULL UNIQUE,
    setting_value   TEXT,
    value_type      TEXT NOT NULL DEFAULT 'text'
                    CHECK (value_type IN ('text','integer','real','boolean','json')),
    setting_group_id INTEGER REFERENCES setting_groups(setting_group_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    description     TEXT,
    is_editable     INTEGER NOT NULL DEFAULT 1 CHECK (is_editable IN (0,1)),
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (setting_value IS NULL OR CASE value_type
        WHEN 'integer' THEN ltrim(setting_value,'-') <> '' AND ltrim(setting_value,'-') NOT GLOB '*[^0-9]*'
                            AND setting_value NOT LIKE '--%'
        WHEN 'real'    THEN CASE WHEN json_valid(setting_value) THEN json_type(setting_value) IN ('integer','real') ELSE 0 END
        WHEN 'boolean' THEN setting_value IN ('0','1','true','false')
        WHEN 'json'    THEN json_valid(setting_value)
        ELSE 1 END)
);

-- ---------------------------------------------------------------------------
-- 3. الموضوعات الأصلية والتصنيفات والجهات المعنية
-- ---------------------------------------------------------------------------

CREATE TABLE topics (
    ref_code TEXT CHECK (ref_code IS NULL OR (length(ref_code)=8 AND ref_code GLOB '[0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z]') OR (length(ref_code)=12 AND ref_code GLOB '[0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z]')),
    is_placeholder INTEGER NOT NULL DEFAULT 0 CHECK (is_placeholder IN (0,1)),
    topic_id        INTEGER PRIMARY KEY,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    definition_status TEXT NOT NULL DEFAULT 'APPROVED' CHECK (definition_status IN ('PROVISIONAL','APPROVED')),
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    merged_into_topic_id INTEGER REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT CHECK (merged_into_topic_id IS NULL OR merged_into_topic_id <> topic_id),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_number    TEXT,
    topic_date      TEXT NOT NULL CHECK (julianday(topic_date) IS NOT NULL AND date(julianday(substr(topic_date,1,10))) IS substr(topic_date,1,10)),
    topic_name      TEXT NOT NULL,
    topic_content   TEXT NOT NULL,
    topic_status_id INTEGER NOT NULL REFERENCES topic_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    general_notes   TEXT,
    delivery_medium TEXT,
    created_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    completed_at    TEXT,
    reopened_at     TEXT,
    CHECK (topic_number IS NULL OR length(trim(topic_number)) > 0),
    CHECK (length(trim(topic_name)) > 0)
);

CREATE TABLE topic_classifications (
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    record_uuid TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    classification_id INTEGER NOT NULL REFERENCES classifications(classification_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    added_by        INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    added_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (topic_id, classification_id)
);

CREATE TABLE topic_entities (
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    record_uuid TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    entity_id       INTEGER NOT NULL REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    is_primary      INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
    added_by        INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    added_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (topic_id, entity_id)
);

CREATE UNIQUE INDEX ux_topic_entity_one_primary
ON topic_entities(topic_id) WHERE is_primary = 1;

-- ---------------------------------------------------------------------------
-- 4. توجيهات وردود المدير العام
-- ---------------------------------------------------------------------------

CREATE TABLE director_responses (
    is_urgent INTEGER NOT NULL DEFAULT 0 CHECK (is_urgent IN (0,1)),
    response_id     INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    response_number TEXT,
    response_date   TEXT NOT NULL CHECK (julianday(response_date) IS NOT NULL AND date(julianday(substr(response_date,1,10))) IS substr(response_date,1,10)),
    response_type_id INTEGER NOT NULL REFERENCES response_types(response_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    response_content TEXT NOT NULL,
    recorded_by     INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    cancelled_at    TEXT,
    cancelled_by    INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    cancel_reason   TEXT,
    CHECK (length(trim(response_content)) > 0)
);

CREATE UNIQUE INDEX ux_director_response_number_topic
ON director_responses(topic_id, coalesce(origin_device_uuid,''), response_number)
WHERE response_number IS NOT NULL AND trim(response_number) <> '';

CREATE TRIGGER trg_response_topic_change_guard
BEFORE UPDATE OF topic_id ON director_responses
WHEN NEW.topic_id <> OLD.topic_id
BEGIN
    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM followup_tasks t WHERE t.response_id = OLD.response_id
    ) OR EXISTS (
        SELECT 1 FROM obstacle_directives d WHERE d.director_response_id = OLD.response_id
    ) THEN RAISE(ABORT, 'cannot move response to another topic after it has been referenced') END;
END;

-- ---------------------------------------------------------------------------
-- 5. التكليفات العادية والاستثنائية
-- ---------------------------------------------------------------------------

CREATE TABLE followup_tasks (
    ref_code TEXT CHECK (ref_code IS NULL OR (length(ref_code)=8 AND ref_code GLOB '[0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z]') OR (length(ref_code)=12 AND ref_code GLOB '[0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z][0-9A-HJKMNP-TV-Z]')),
    is_placeholder INTEGER NOT NULL DEFAULT 0 CHECK (is_placeholder IN (0,1)),
    is_urgent INTEGER NOT NULL DEFAULT 0 CHECK (is_urgent IN (0,1)),
    due_date TEXT CHECK (due_date IS NULL OR date(julianday(due_date)) IS due_date),
    task_id         INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    issued_on_provisional INTEGER NOT NULL DEFAULT 0 CHECK (issued_on_provisional IN (0,1)),
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    task_number     TEXT,
    issued_date    TEXT NOT NULL DEFAULT (date('now')) CHECK (date(julianday(issued_date)) IS issued_date),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    response_id     INTEGER REFERENCES director_responses(response_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_id     INTEGER REFERENCES obstacles(obstacle_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_directive_id INTEGER REFERENCES obstacle_directives(obstacle_directive_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    assigned_user_id INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    assigned_entity_id INTEGER NOT NULL REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_content    TEXT NOT NULL,
    task_status_id  INTEGER NOT NULL REFERENCES task_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    execution_percentage REAL NOT NULL DEFAULT 0 CHECK (execution_percentage >= 0 AND execution_percentage <= 100),
    is_exceptional  INTEGER NOT NULL DEFAULT 0 CHECK (is_exceptional IN (0,1)),
    exception_reason TEXT,
    created_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    exported_at     TEXT,
    completed_at    TEXT,
    cancelled_at    TEXT,
    CHECK (length(trim(task_content)) > 0),
    CHECK (obstacle_directive_id IS NULL OR obstacle_id IS NOT NULL),
    CHECK (
      (is_exceptional = 0 AND (response_id IS NOT NULL OR obstacle_directive_id IS NOT NULL OR issued_on_provisional = 1))
      OR
      (is_exceptional = 1 AND exception_reason IS NOT NULL AND length(trim(exception_reason)) > 0)
    )
);

-- ضمان أن التوجيه مرتبط بالموضوع نفسه، وكذلك منع الربط بعائق/توجيه معالجة من موضوع آخر.
CREATE TRIGGER trg_task_response_topic_insert
BEFORE INSERT ON followup_tasks
WHEN NEW.response_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM director_responses r
        WHERE r.response_id = NEW.response_id AND (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = r.topic_id)
          = (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = NEW.topic_id)
    ) THEN RAISE(ABORT, 'response_id must belong to the same topic') END;
END;

CREATE TRIGGER trg_task_response_topic_update
BEFORE UPDATE OF response_id, topic_id ON followup_tasks
WHEN NEW.response_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM director_responses r
        WHERE r.response_id = NEW.response_id AND (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = r.topic_id)
          = (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = NEW.topic_id)
    ) THEN RAISE(ABORT, 'response_id must belong to the same topic') END;
END;

CREATE TRIGGER trg_task_directive_obstacle_match_insert
BEFORE INSERT ON followup_tasks
WHEN NEW.obstacle_directive_id IS NOT NULL AND NEW.obstacle_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM obstacle_directives d
        WHERE d.obstacle_directive_id = NEW.obstacle_directive_id
          AND d.obstacle_id = NEW.obstacle_id
          AND d.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle and directive must refer to the same obstacle/topic') END;
END;

CREATE TRIGGER trg_task_directive_obstacle_match_update
BEFORE UPDATE OF obstacle_directive_id, obstacle_id, topic_id ON followup_tasks
WHEN NEW.obstacle_directive_id IS NOT NULL AND NEW.obstacle_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM obstacle_directives d
        WHERE d.obstacle_directive_id = NEW.obstacle_directive_id
          AND d.obstacle_id = NEW.obstacle_id
          AND d.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle and directive must refer to the same obstacle/topic') END;
END;

-- ---------------------------------------------------------------------------
-- 6. إفادة حالية واحدة لكل تكليف، مع تاريخ مستقل لكل تعديل
-- ---------------------------------------------------------------------------

CREATE TABLE followup_reports (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    report_id       INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    task_id         INTEGER NOT NULL UNIQUE REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    report_content  TEXT NOT NULL,
    execution_percentage REAL NOT NULL DEFAULT 0 CHECK (execution_percentage >= 0 AND execution_percentage <= 100),
    report_status_id INTEGER NOT NULL REFERENCES report_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    submitted_by    INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    report_date     TEXT NOT NULL DEFAULT (date('now')) CHECK (date(julianday(report_date)) IS report_date),
    submitted_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    reviewed_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    reviewed_at     TEXT,
    rejection_reason TEXT,
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (length(trim(report_content)) > 0)
);

CREATE TABLE followup_report_history (
    report_history_id INTEGER PRIMARY KEY,
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    report_id       INTEGER NOT NULL REFERENCES followup_reports(report_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    revision_number INTEGER NOT NULL CHECK (revision_number > 0),
    old_content     TEXT,
    new_content     TEXT NOT NULL,
    old_percentage REAL CHECK (old_percentage IS NULL OR (old_percentage >= 0 AND old_percentage <= 100)),
    new_percentage REAL NOT NULL CHECK (new_percentage >= 0 AND new_percentage <= 100),
    old_status_id   INTEGER REFERENCES report_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES report_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    change_reason   TEXT,
    changed_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    changed_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- ---------------------------------------------------------------------------
-- 7. العوائق وتوجيهات معالجة العوائق
-- ---------------------------------------------------------------------------

CREATE TABLE obstacles (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    obstacle_id     INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_id         INTEGER NOT NULL REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_content TEXT NOT NULL,
    obstacle_status_id INTEGER NOT NULL REFERENCES obstacle_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    reported_by     INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_date   TEXT NOT NULL DEFAULT (date('now')) CHECK (date(julianday(obstacle_date)) IS obstacle_date),
    reported_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_by      INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    resolved_at     TEXT,
    CHECK (length(trim(obstacle_content)) > 0)
);

CREATE TRIGGER trg_obstacle_task_topic_insert
BEFORE INSERT ON obstacles
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM followup_tasks t
        WHERE t.task_id = NEW.task_id AND t.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'obstacle task must belong to the same topic') END;
END;

CREATE TRIGGER trg_obstacle_task_topic_update
BEFORE UPDATE OF task_id, topic_id ON obstacles
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM followup_tasks t
        WHERE t.task_id = NEW.task_id AND t.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'obstacle task must belong to the same topic') END;
END;

CREATE TABLE obstacle_directives (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    obstacle_directive_id INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    obstacle_id     INTEGER NOT NULL REFERENCES obstacles(obstacle_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    director_response_id INTEGER REFERENCES director_responses(response_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    directive_content TEXT NOT NULL,
    ref_code TEXT,
    is_placeholder INTEGER,
    directive_status_id INTEGER NOT NULL REFERENCES directive_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    recorded_by     INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    recorded_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    cancelled_at    TEXT,
    cancelled_by    INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    cancel_reason   TEXT,
    CHECK (length(trim(directive_content)) > 0)
);

CREATE TRIGGER trg_obstacle_directive_topic_insert
BEFORE INSERT ON obstacle_directives
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM obstacles o
        WHERE o.obstacle_id = NEW.obstacle_id AND o.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'directive obstacle must belong to the same topic') END;
    SELECT CASE WHEN NEW.director_response_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM director_responses r
        WHERE r.response_id = NEW.director_response_id AND (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = r.topic_id)
          = (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = NEW.topic_id)
    ) THEN RAISE(ABORT, 'director response must belong to the same topic') END;
END;

CREATE TRIGGER trg_obstacle_directive_topic_update
BEFORE UPDATE OF obstacle_id, topic_id, director_response_id ON obstacle_directives
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM obstacles o
        WHERE o.obstacle_id = NEW.obstacle_id AND o.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'directive obstacle must belong to the same topic') END;
    SELECT CASE WHEN NEW.director_response_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM director_responses r
        WHERE r.response_id = NEW.director_response_id AND (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = r.topic_id)
          = (SELECT coalesce(merged_into_topic_id, topic_id) FROM topics WHERE topic_id = NEW.topic_id)
    ) THEN RAISE(ABORT, 'director response must belong to the same topic') END;
END;

-- إضافة روابط العائق وتوجيه المعالجة إلى التكليف مع تحققها من الموضوع.
CREATE TRIGGER trg_task_obstacle_links_insert
BEFORE INSERT ON followup_tasks
WHEN NEW.obstacle_id IS NOT NULL OR NEW.obstacle_directive_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NEW.obstacle_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM obstacles o WHERE o.obstacle_id = NEW.obstacle_id AND o.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle must belong to the same topic') END;
    SELECT CASE WHEN NEW.obstacle_directive_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM obstacle_directives d WHERE d.obstacle_directive_id = NEW.obstacle_directive_id AND d.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle directive must belong to the same topic') END;
END;

CREATE TRIGGER trg_task_obstacle_links_update
BEFORE UPDATE OF obstacle_id, obstacle_directive_id, topic_id ON followup_tasks
WHEN NEW.obstacle_id IS NOT NULL OR NEW.obstacle_directive_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NEW.obstacle_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM obstacles o WHERE o.obstacle_id = NEW.obstacle_id AND o.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle must belong to the same topic') END;
    SELECT CASE WHEN NEW.obstacle_directive_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM obstacle_directives d WHERE d.obstacle_directive_id = NEW.obstacle_directive_id AND d.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'task obstacle directive must belong to the same topic') END;
END;

-- ---------------------------------------------------------------------------
-- 8. سجل تغيّر الحالات، سجل التدقيق، وإعادة فتح الموضوع
-- ---------------------------------------------------------------------------

CREATE TABLE topic_status_history (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    history_id      INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    old_status_id   INTEGER REFERENCES topic_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES topic_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    change_reason   TEXT,
    changed_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    changed_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE task_status_history (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    history_id      INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    task_id         INTEGER NOT NULL REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    old_status_id   INTEGER REFERENCES task_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES task_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    change_reason   TEXT,
    changed_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    changed_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE obstacle_status_history (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    history_id      INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    obstacle_id     INTEGER NOT NULL REFERENCES obstacles(obstacle_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    old_status_id   INTEGER REFERENCES obstacle_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES obstacle_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    change_reason   TEXT,
    changed_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    changed_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE directive_status_history (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    history_id      INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    obstacle_directive_id INTEGER NOT NULL REFERENCES obstacle_directives(obstacle_directive_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    old_status_id   INTEGER REFERENCES directive_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES directive_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    change_reason   TEXT,
    changed_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    changed_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE topic_reopen_history (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    reopen_id       INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    previous_status_id INTEGER NOT NULL REFERENCES topic_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_status_id   INTEGER NOT NULL REFERENCES topic_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    reopen_reason   TEXT NOT NULL,
    reopened_by     INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    reopened_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (length(trim(reopen_reason)) > 0)
);

-- سجل عام للتغييرات الحساسة. entity_type/entity_id مرجع مرن؛ التفاصيل المهمة
-- يجب أيضاً أن تحفظ في جداول التاريخ الخاصة بالكيانات.
CREATE TABLE audit_logs (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    audit_id        INTEGER PRIMARY KEY,
    entity_uuid TEXT CHECK (entity_uuid IS NULL OR entity_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    user_id         INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    device_id       INTEGER REFERENCES devices(device_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    action_code     TEXT NOT NULL,
    entity_type     TEXT NOT NULL,
    entity_id       INTEGER,
    old_data_json   TEXT CHECK (old_data_json IS NULL OR json_valid(old_data_json)),
    new_data_json   TEXT CHECK (new_data_json IS NULL OR json_valid(new_data_json)),
    reason          TEXT,
    occurred_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- ---------------------------------------------------------------------------
-- 9. المرفقات: FK واضح حسب نوع السجل، مع CHECK يفرض وجهة واحدة فقط
-- ---------------------------------------------------------------------------

CREATE TABLE attachments (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    attachment_id  INTEGER PRIMARY KEY,
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0,1)),
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    record_uuid    TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id       INTEGER REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    response_id    INTEGER REFERENCES director_responses(response_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_id        INTEGER REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    report_id      INTEGER REFERENCES followup_reports(report_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_id    INTEGER REFERENCES obstacles(obstacle_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    obstacle_directive_id INTEGER REFERENCES obstacle_directives(obstacle_directive_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    attachment_number INTEGER,
    display_name   TEXT NOT NULL,
    stored_file_name TEXT NOT NULL,
    relative_path  TEXT NOT NULL,
    mime_type      TEXT,
    file_size      INTEGER CHECK (file_size IS NULL OR file_size >= 0),
    sha256_hash    TEXT,
    attachment_status_id INTEGER NOT NULL REFERENCES attachment_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    uploaded_by    INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    uploaded_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    CHECK (
      (topic_id IS NOT NULL) +
      (response_id IS NOT NULL) +
      (task_id IS NOT NULL) +
      (report_id IS NOT NULL) +
      (obstacle_id IS NOT NULL) +
      (obstacle_directive_id IS NOT NULL) = 1
    ),
    CHECK (length(trim(display_name)) > 0),
    CHECK (length(trim(relative_path)) > 0),
    CHECK (substr(relative_path,1,1) NOT IN ('/','\') AND instr(relative_path,':') = 0
           AND instr('/' || replace(relative_path,'\','/') || '/', '/../') = 0),
    CHECK (instr(stored_file_name,'/') = 0 AND instr(stored_file_name,'\') = 0
           AND stored_file_name NOT IN ('','.','..')),
    CHECK (sha256_hash IS NULL OR (length(sha256_hash) = 64 AND sha256_hash NOT GLOB '*[^0-9A-Fa-f]*'))
);

CREATE INDEX ix_attachments_topic ON attachments(topic_id);
CREATE INDEX ix_attachments_response ON attachments(response_id);
CREATE INDEX ix_attachments_task ON attachments(task_id);
CREATE INDEX ix_attachments_report ON attachments(report_id);
CREATE INDEX ix_attachments_obstacle ON attachments(obstacle_id);
CREATE INDEX ix_attachments_directive ON attachments(obstacle_directive_id);

-- ---------------------------------------------------------------------------
-- 10. المزامنة: حزم، سجلات الحزم، أخطاء الاستيراد، وإدخال يدوي
-- ---------------------------------------------------------------------------

CREATE TABLE sync_packages (
    package_id      INTEGER PRIMARY KEY,
    schema_version INTEGER NOT NULL CHECK (schema_version > 0),
    previous_package_uuid TEXT CHECK (previous_package_uuid IS NULL OR previous_package_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    package_uuid    TEXT NOT NULL UNIQUE CHECK (package_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    package_type_id INTEGER NOT NULL REFERENCES sync_package_types(package_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    source_device_uuid TEXT NOT NULL CHECK (source_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    target_device_uuid TEXT CHECK (target_device_uuid IS NULL OR target_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    target_user_id  INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    sync_status_id  INTEGER NOT NULL REFERENCES sync_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    file_name       TEXT,
    file_hash       TEXT,
    created_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    inspected_by    INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    inspected_at    TEXT,
    approved_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    approved_at     TEXT,
    rejection_reason TEXT,
    imported_at     TEXT,
    CHECK (previous_package_uuid IS NULL OR previous_package_uuid <> package_uuid)
);

CREATE TABLE sync_records (
    sync_record_id  INTEGER PRIMARY KEY,
    record_version INTEGER NOT NULL DEFAULT 1 CHECK (record_version > 0),
    base_version INTEGER CHECK (base_version IS NULL OR base_version > 0),
    package_id      INTEGER NOT NULL REFERENCES sync_packages(package_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entity_type     TEXT NOT NULL CHECK (entity_type IN ('topic','director_response','task','report','report_history','obstacle',
      'obstacle_directive','attachment','task_status_history','obstacle_status_history','manual_entry',
      'user','entity','classification','topic_classification','topic_entity','task_entity',
      'topic_status_history','directive_status_history','topic_reopen_history','audit_log','topic_action')),
    source_record_uuid TEXT NOT NULL CHECK (source_record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    source_record_id INTEGER,
    target_record_id INTEGER,
    record_hash     TEXT,
    record_status_id INTEGER NOT NULL REFERENCES sync_record_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (package_id, entity_type, source_record_uuid)
);

CREATE TABLE sync_import_errors (
    import_error_id INTEGER PRIMARY KEY,
    package_id      INTEGER NOT NULL REFERENCES sync_packages(package_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    sync_record_id  INTEGER REFERENCES sync_records(sync_record_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    error_code      TEXT NOT NULL,
    error_message   TEXT NOT NULL,
    error_details_json TEXT CHECK (error_details_json IS NULL OR json_valid(error_details_json)),
    resolved_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    resolved_at     TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE manual_task_entries (
    origin_device_uuid TEXT NOT NULL CHECK (origin_device_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    manual_entry_id INTEGER PRIMARY KEY,
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    entry_uuid      TEXT NOT NULL UNIQUE CHECK (entry_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    topic_id        INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_id         INTEGER REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entered_task_number TEXT,
    entered_task_content TEXT NOT NULL,
    entered_by      INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entered_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    reviewed_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    reviewed_at     TEXT,
    review_status_id INTEGER NOT NULL REFERENCES manual_entry_statuses(status_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    review_notes    TEXT,
    CHECK (length(trim(entered_task_content)) > 0)
);

CREATE TRIGGER trg_manual_task_topic_insert
BEFORE INSERT ON manual_task_entries
WHEN NEW.task_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM followup_tasks t
        WHERE t.task_id = NEW.task_id AND t.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'manual entry task must belong to the same topic') END;
END;

CREATE TRIGGER trg_manual_task_topic_update
BEFORE UPDATE OF task_id, topic_id ON manual_task_entries
WHEN NEW.task_id IS NOT NULL
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM followup_tasks t
        WHERE t.task_id = NEW.task_id AND t.topic_id = NEW.topic_id
    ) THEN RAISE(ABORT, 'manual entry task must belong to the same topic') END;
END;

-- ---------------------------------------------------------------------------
-- 11. فهارس تشغيلية
-- ---------------------------------------------------------------------------

CREATE INDEX ix_topics_date_status ON topics(topic_date, topic_status_id);
CREATE INDEX ix_topics_created_by ON topics(created_by);
CREATE INDEX ix_topic_classifications_classification ON topic_classifications(classification_id, topic_id);
CREATE INDEX ix_topic_entities_entity ON topic_entities(entity_id, topic_id);
CREATE INDEX ix_director_responses_topic_date ON director_responses(topic_id, response_date);
CREATE INDEX ix_tasks_topic_status ON followup_tasks(topic_id, task_status_id);
CREATE INDEX ix_tasks_assigned_user_status ON followup_tasks(assigned_user_id, task_status_id);
CREATE INDEX ix_tasks_entity_status ON followup_tasks(assigned_entity_id, task_status_id);
CREATE INDEX ix_tasks_response ON followup_tasks(response_id);
CREATE INDEX ix_tasks_obstacle ON followup_tasks(obstacle_id);
CREATE INDEX ix_tasks_obstacle_directive ON followup_tasks(obstacle_directive_id);
CREATE INDEX ix_reports_status_submitted ON followup_reports(report_status_id, submitted_at);
CREATE INDEX ix_obstacles_task_status ON obstacles(task_id, obstacle_status_id);
CREATE INDEX ix_obstacles_topic_status ON obstacles(topic_id, obstacle_status_id);
CREATE INDEX ix_obstacle_directives_obstacle ON obstacle_directives(obstacle_id, recorded_at);
CREATE INDEX ix_topic_status_history_topic_date ON topic_status_history(topic_id, changed_at);
CREATE INDEX ix_task_status_history_task_date ON task_status_history(task_id, changed_at);
CREATE INDEX ix_obstacle_status_history_obstacle_date ON obstacle_status_history(obstacle_id, changed_at);
CREATE INDEX ix_audit_logs_entity_date ON audit_logs(entity_type, entity_id, occurred_at);
CREATE INDEX ix_audit_logs_user_date ON audit_logs(user_id, occurred_at);
CREATE INDEX ix_sync_packages_status_date ON sync_packages(sync_status_id, created_at);
CREATE INDEX ix_sync_records_package_status ON sync_records(package_id, record_status_id);
CREATE INDEX ix_sync_errors_package ON sync_import_errors(package_id, created_at);

-- ---------------------------------------------------------------------------
-- 12. قيم أولية أساسية (قابلة للتعديل من الواجهة، ولا تحذف بعد الاستخدام)
-- ---------------------------------------------------------------------------

INSERT OR IGNORE INTO roles (role_code, role_name, role_description, is_system_role) VALUES
('GENERAL_MANAGER', 'المدير العام', 'اعتماد وتسجيل التوجيهات والردود وفق صلاحياته', 1),
('SPECIALIST', 'المختص', 'استلام وتوثيق الموضوعات وتوجيهات المدير العام', 1),
('FOLLOWUP_LEAD', 'رئيس فريق المتابعين', 'استلام الموضوعات وتوزيع التكليفات ومراجعة الإفادات', 1),
('FOLLOWUP_MEMBER', 'متابع', 'تنفيذ التكليفات ورفع الإفادات والعوائق', 1);

INSERT OR IGNORE INTO topic_statuses (status_code, status_name, is_terminal, sort_order) VALUES
('COMPLETED', 'منجز', 1, 1),
('IN_FOLLOWUP', 'قيد المتابعة', 0, 2),
('LONG_TERM', 'مسار عملي طويل', 0, 3);

INSERT OR IGNORE INTO task_statuses (status_code, status_name, is_terminal, sort_order) VALUES
('NEW', 'جديد', 0, 1),
('APPROVED', 'معتمد', 0, 2),
('EXPORTED', 'مصدّر', 0, 3),
('IN_PROGRESS', 'قيد التنفيذ', 0, 4),
('ON_HOLD', 'متوقف', 0, 5),
('COMPLETED', 'مكتمل', 1, 6),
('CANCELLED', 'ملغى', 1, 7);

INSERT OR IGNORE INTO report_statuses (status_code, status_name, is_terminal, sort_order) VALUES
('DRAFT', 'مسودة', 0, 1),
('SUBMITTED', 'مرسلة للمراجعة', 0, 2),
('ACCEPTED', 'مقبولة', 1, 3),
('RETURNED', 'مرفوضة للتصحيح', 0, 4);

INSERT OR IGNORE INTO obstacle_statuses (status_code, status_name, is_terminal, sort_order) VALUES
('NEW', 'جديد', 0, 1),
('RAISED_TO_SPECIALIST', 'مرفوع للمختص', 0, 2),
('UNDER_PROCESSING', 'قيد المعالجة', 0, 3),
('WAITING_MANAGER', 'بانتظار توجيه المدير', 0, 4),
('MANAGER_RESPONSE', 'ورد توجيه المدير', 0, 5),
('WITH_FOLLOWUP_LEAD', 'لدى رئيس الفريق', 0, 6),
('ASSIGNED', 'وزع للتنفيذ', 0, 7),
('RESOLVED', 'محلول', 1, 8),
('UNRESOLVED', 'غير محلول', 1, 9);

INSERT OR IGNORE INTO directive_statuses (status_code, status_name, is_terminal, sort_order) VALUES
('RECORDED', 'مسجل', 0, 1),
('WITH_FOLLOWUP_LEAD', 'لدى رئيس الفريق', 0, 2),
('DISTRIBUTING', 'قيد توزيع التكليف', 0, 3),
('DISTRIBUTED', 'وزع', 0, 4),
('PROCESSED', 'مكتمل المعالجة', 1, 5);

INSERT OR IGNORE INTO sync_statuses (status_code, status_name, sort_order) VALUES
('LOCAL', 'محلي', 1),
('READY_EXPORT', 'جاهز للتصدير', 2),
('EXPORTED', 'مصدّر', 3),
('IMPORTED', 'مستورد', 4),
('UNDER_INSPECTION', 'قيد الفحص', 5),
('WAITING_APPROVAL', 'بانتظار الاعتماد', 6),
('APPROVED', 'معتمد', 7),
('REJECTED', 'مرفوض', 8),
('NEEDS_FIX', 'يتطلب معالجة', 9),
('DUPLICATE', 'سبق استيراده', 10);

INSERT OR IGNORE INTO response_types (type_code, type_name, sort_order) VALUES
('DIRECTIVE', 'توجيه', 1),
('REPLY', 'رد', 2),
('CLARIFICATION', 'إيضاح', 3);

INSERT OR IGNORE INTO attachment_statuses (status_code, status_name, sort_order) VALUES
('LOCAL', 'محلي', 1),
('READY_TO_SYNC', 'جاهز للمزامنة', 2),
('IMPORTED', 'مستورد', 3),
('APPROVED', 'معتمد', 4),
('MISSING', 'مفقود', 5),
('INVALID', 'غير صالح', 6);

INSERT OR IGNORE INTO sync_record_statuses (status_code, status_name, sort_order) VALUES
('PENDING', 'بانتظار الفحص', 1),
('VALIDATED', 'تم التحقق', 2),
('IMPORTED', 'مستورد', 3),
('APPROVED', 'معتمد', 4),
('REJECTED', 'مرفوض', 5),
('ERROR', 'خطأ', 6),
('DUPLICATE', 'مكرر', 7);

INSERT OR IGNORE INTO manual_entry_statuses (status_code, status_name, sort_order) VALUES
('PENDING', 'بانتظار المراجعة', 1),
('ACCEPTED', 'مقبول', 2),
('REJECTED', 'مرفوض', 3),
('LINKED', 'مرتبط بتكليف موجود', 4);

INSERT OR IGNORE INTO sync_package_types (type_code, type_name, sort_order) VALUES
('TASK_EXPORT', 'تصدير تكليفات', 1),
('REPORT_IMPORT', 'استيراد إفادات', 2),
('GENERAL_SYNC', 'مزامنة عامة', 3);

INSERT OR IGNORE INTO permissions (permission_code, permission_name, permission_description) VALUES
('TOPIC_CREATE', 'إنشاء موضوع', 'إنشاء موضوع أصلي وتوثيق بياناته'),
('TOPIC_EDIT', 'تعديل موضوع', 'تعديل بيانات الموضوع وفق الصلاحية'),
('TOPIC_REOPEN', 'إعادة فتح موضوع', 'إعادة فتح موضوع منجز مع تسجيل السبب'),
('DIRECTOR_RESPONSE_RECORD', 'توثيق توجيه أو رد', 'توثيق توجيهات وردود المدير العام'),
('TASK_CREATE', 'إنشاء تكليف', 'إنشاء تكليف عادي أو استثنائي'),
('TASK_ASSIGN', 'إسناد تكليف', 'إسناد التكليف لمتابع وجهة'),
('TASK_SELF_ASSIGN', 'تكليف النفس', 'السماح لرئيس الفريق بإسناد تكليف لنفسه'),
('TASK_EXPORT', 'تصدير تكليف', 'تصدير التكليف ضمن حزمة مزامنة'),
('REPORT_CREATE', 'تسجيل إفادة', 'تسجيل إفادة متابعة'),
('REPORT_EDIT_REOPEN', 'إعادة فتح إفادة للتعديل', 'إعادة فتح إفادة مصدرة وتوثيق التعديل'),
('REPORT_REVIEW', 'مراجعة إفادة', 'قبول الإفادة أو إعادتها للتصحيح'),
('OBSTACLE_RAISE', 'رفع عائق', 'تسجيل عائق ورفعه للجهة المختصة'),
('SYNC_IMPORT', 'استيراد حزمة', 'استيراد حزمة مزامنة'),
('SYNC_INSPECT', 'فحص حزمة', 'فحص الحزمة قبل الاعتماد'),
('SYNC_APPROVE', 'اعتماد حزمة', 'اعتماد حزمة بعد الفحص'),
('REFERENCE_MANAGE', 'إدارة القيم المرجعية', 'إضافة أو تعديل أو تعطيل القيم المرجعية'),
('ATTACHMENT_ADD', 'إضافة مرفق', 'إرفاق ملف بسجل'),
('AUDIT_VIEW', 'عرض السجل التاريخي', 'عرض تاريخ التعديلات والإجراءات');

INSERT OR IGNORE INTO setting_groups (group_code, group_name) VALUES
('GENERAL', 'إعدادات عامة'),
('SYNC', 'إعدادات المزامنة'),
('ATTACHMENTS', 'إعدادات المرفقات'),
('SECURITY', 'إعدادات الأمان');

INSERT OR IGNORE INTO settings (setting_key, setting_value, value_type, setting_group_id, description)
SELECT 'attachment_root_folder', 'attachments', 'text', setting_group_id, 'المجلد الجذري للمرفقات'
FROM setting_groups WHERE group_code = 'ATTACHMENTS';

INSERT OR IGNORE INTO settings (setting_key, setting_value, value_type, setting_group_id, description)
SELECT 'sync_package_compression', 'zip', 'text', setting_group_id, 'صيغة ضغط حزم المزامنة'
FROM setting_groups WHERE group_code = 'SYNC';

-- ---------------------------------------------------------------------------
-- 13. قيود الاتساق المضافة في النسخة 1.2
-- ---------------------------------------------------------------------------

CREATE TRIGGER trg_obstacle_move_guard
BEFORE UPDATE OF topic_id, task_id ON obstacles
WHEN (NEW.topic_id <> OLD.topic_id OR NEW.task_id <> OLD.task_id) AND
 (EXISTS (SELECT 1 FROM obstacle_directives d WHERE d.obstacle_id = OLD.obstacle_id)
  OR EXISTS (SELECT 1 FROM followup_tasks t WHERE t.obstacle_id = OLD.obstacle_id))
BEGIN
    SELECT RAISE(ABORT, 'cannot move a referenced obstacle');
END;

CREATE TRIGGER trg_task_topic_move_guard
BEFORE UPDATE OF topic_id ON followup_tasks
WHEN NEW.topic_id <> OLD.topic_id AND
 (EXISTS (SELECT 1 FROM obstacles o WHERE o.task_id = OLD.task_id)
  OR EXISTS (SELECT 1 FROM manual_task_entries m WHERE m.task_id = OLD.task_id))
BEGIN
    SELECT RAISE(ABORT, 'cannot move a referenced task to another topic');
END;

CREATE TRIGGER trg_directive_move_guard
BEFORE UPDATE OF obstacle_id, topic_id ON obstacle_directives
WHEN (NEW.obstacle_id <> OLD.obstacle_id OR NEW.topic_id <> OLD.topic_id) AND
 EXISTS (SELECT 1 FROM followup_tasks t WHERE t.obstacle_directive_id = OLD.obstacle_directive_id)
BEGIN
    SELECT RAISE(ABORT, 'cannot move a referenced obstacle directive');
END;

CREATE TRIGGER trg_task_self_obstacle_guard
BEFORE UPDATE OF obstacle_id ON followup_tasks
WHEN EXISTS (SELECT 1 FROM obstacles o WHERE o.obstacle_id = NEW.obstacle_id AND o.task_id = NEW.task_id)
BEGIN
    SELECT RAISE(ABORT, 'task cannot be created from its own obstacle');
END;

CREATE TRIGGER trg_entity_cycle_guard
BEFORE UPDATE OF parent_entity_id ON entities
WHEN NEW.parent_entity_id IS NOT NULL AND EXISTS (
    WITH RECURSIVE up(id) AS (
        SELECT NEW.parent_entity_id
        UNION
        SELECT e.parent_entity_id FROM entities e JOIN up ON e.entity_id = up.id
        WHERE e.parent_entity_id IS NOT NULL
    ) SELECT 1 FROM up WHERE id = OLD.entity_id)
BEGIN
    SELECT RAISE(ABORT, 'entity hierarchy cycle');
END;

CREATE TRIGGER trg_followup_report_history_no_update
BEFORE UPDATE ON followup_report_history
BEGIN
    SELECT RAISE(ABORT, 'followup_report_history is append-only');
END;

CREATE TRIGGER trg_followup_report_history_no_delete
BEFORE DELETE ON followup_report_history
BEGIN
    SELECT RAISE(ABORT, 'followup_report_history is append-only');
END;

CREATE TRIGGER trg_topic_status_history_no_update
BEFORE UPDATE ON topic_status_history
BEGIN
    SELECT RAISE(ABORT, 'topic_status_history is append-only');
END;

CREATE TRIGGER trg_topic_status_history_no_delete
BEFORE DELETE ON topic_status_history
BEGIN
    SELECT RAISE(ABORT, 'topic_status_history is append-only');
END;

CREATE TRIGGER trg_task_status_history_no_update
BEFORE UPDATE ON task_status_history
BEGIN
    SELECT RAISE(ABORT, 'task_status_history is append-only');
END;

CREATE TRIGGER trg_task_status_history_no_delete
BEFORE DELETE ON task_status_history
BEGIN
    SELECT RAISE(ABORT, 'task_status_history is append-only');
END;

CREATE TRIGGER trg_obstacle_status_history_no_update
BEFORE UPDATE ON obstacle_status_history
BEGIN
    SELECT RAISE(ABORT, 'obstacle_status_history is append-only');
END;

CREATE TRIGGER trg_obstacle_status_history_no_delete
BEFORE DELETE ON obstacle_status_history
BEGIN
    SELECT RAISE(ABORT, 'obstacle_status_history is append-only');
END;

CREATE TRIGGER trg_directive_status_history_no_update
BEFORE UPDATE ON directive_status_history
BEGIN
    SELECT RAISE(ABORT, 'directive_status_history is append-only');
END;

CREATE TRIGGER trg_directive_status_history_no_delete
BEFORE DELETE ON directive_status_history
BEGIN
    SELECT RAISE(ABORT, 'directive_status_history is append-only');
END;

CREATE TRIGGER trg_topic_reopen_history_no_update
BEFORE UPDATE ON topic_reopen_history
BEGIN
    SELECT RAISE(ABORT, 'topic_reopen_history is append-only');
END;

CREATE TRIGGER trg_topic_reopen_history_no_delete
BEFORE DELETE ON topic_reopen_history
BEGIN
    SELECT RAISE(ABORT, 'topic_reopen_history is append-only');
END;

CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is append-only');
END;

CREATE TRIGGER trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is append-only');
END;

CREATE TRIGGER trg_report_return_reason_insert
BEFORE INSERT ON followup_reports
WHEN length(trim(coalesce(NEW.rejection_reason,''))) = 0 AND
 EXISTS (SELECT 1 FROM report_statuses s WHERE s.status_id = NEW.report_status_id AND s.status_code = 'RETURNED')
BEGIN
    SELECT RAISE(ABORT, 'returned report requires rejection_reason');
END;

CREATE TRIGGER trg_report_return_reason_update
BEFORE UPDATE OF report_status_id, rejection_reason ON followup_reports
WHEN length(trim(coalesce(NEW.rejection_reason,''))) = 0 AND
 EXISTS (SELECT 1 FROM report_statuses s WHERE s.status_id = NEW.report_status_id AND s.status_code = 'RETURNED')
BEGIN
    SELECT RAISE(ABORT, 'returned report requires rejection_reason');
END;

CREATE TRIGGER trg_manual_linked_insert
BEFORE INSERT ON manual_task_entries
WHEN NEW.task_id IS NULL AND
 EXISTS (SELECT 1 FROM manual_entry_statuses s WHERE s.status_id = NEW.review_status_id AND s.status_code = 'LINKED')
BEGIN
    SELECT RAISE(ABORT, 'LINKED manual entry requires task_id');
END;

CREATE TRIGGER trg_manual_linked_update
BEFORE UPDATE OF review_status_id, task_id ON manual_task_entries
WHEN NEW.task_id IS NULL AND
 EXISTS (SELECT 1 FROM manual_entry_statuses s WHERE s.status_id = NEW.review_status_id AND s.status_code = 'LINKED')
BEGIN
    SELECT RAISE(ABORT, 'LINKED manual entry requires task_id');
END;

CREATE TRIGGER trg_roles_code_immutable
BEFORE UPDATE OF role_code ON roles
WHEN NEW.role_code <> OLD.role_code
BEGIN
    SELECT RAISE(ABORT, 'roles.role_code is immutable');
END;

CREATE TRIGGER trg_permissions_code_immutable
BEFORE UPDATE OF permission_code ON permissions
WHEN NEW.permission_code <> OLD.permission_code
BEGIN
    SELECT RAISE(ABORT, 'permissions.permission_code is immutable');
END;

CREATE TRIGGER trg_topic_statuses_code_immutable
BEFORE UPDATE OF status_code ON topic_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'topic_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_task_statuses_code_immutable
BEFORE UPDATE OF status_code ON task_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'task_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_report_statuses_code_immutable
BEFORE UPDATE OF status_code ON report_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'report_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_obstacle_statuses_code_immutable
BEFORE UPDATE OF status_code ON obstacle_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'obstacle_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_directive_statuses_code_immutable
BEFORE UPDATE OF status_code ON directive_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'directive_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_sync_statuses_code_immutable
BEFORE UPDATE OF status_code ON sync_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'sync_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_response_types_code_immutable
BEFORE UPDATE OF type_code ON response_types
WHEN NEW.type_code <> OLD.type_code
BEGIN
    SELECT RAISE(ABORT, 'response_types.type_code is immutable');
END;

CREATE TRIGGER trg_attachment_statuses_code_immutable
BEFORE UPDATE OF status_code ON attachment_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'attachment_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_sync_record_statuses_code_immutable
BEFORE UPDATE OF status_code ON sync_record_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'sync_record_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_manual_entry_statuses_code_immutable
BEFORE UPDATE OF status_code ON manual_entry_statuses
WHEN NEW.status_code <> OLD.status_code
BEGIN
    SELECT RAISE(ABORT, 'manual_entry_statuses.status_code is immutable');
END;

CREATE TRIGGER trg_sync_package_types_code_immutable
BEFORE UPDATE OF type_code ON sync_package_types
WHEN NEW.type_code <> OLD.type_code
BEGIN
    SELECT RAISE(ABORT, 'sync_package_types.type_code is immutable');
END;

-- users.role_id هو الدور الافتراضي، وuser_roles هي قائمة الأدوار الفعلية.
CREATE TRIGGER trg_user_default_role_insert
AFTER INSERT ON users
BEGIN
    INSERT OR IGNORE INTO user_roles (user_id, role_id) VALUES (NEW.user_id, NEW.role_id);
END;

CREATE TRIGGER trg_user_default_role_update
AFTER UPDATE OF role_id ON users
WHEN NEW.role_id <> OLD.role_id
BEGIN
    INSERT OR IGNORE INTO user_roles (user_id, role_id) VALUES (NEW.user_id, NEW.role_id);
    DELETE FROM user_roles WHERE user_id = NEW.user_id AND role_id = OLD.role_id;
END;

CREATE TRIGGER trg_user_default_role_keep
BEFORE DELETE ON user_roles
WHEN OLD.role_id = (SELECT role_id FROM users WHERE user_id = OLD.user_id)
BEGIN
    SELECT RAISE(ABORT, 'cannot remove the default role of a user');
END;

CREATE INDEX ix_topics_topic_status_id ON topics(topic_status_id);

CREATE INDEX ix_obstacle_directives_topic_id ON obstacle_directives(topic_id);

CREATE INDEX ix_obstacle_directives_director_response_id ON obstacle_directives(director_response_id);

CREATE INDEX ix_manual_task_entries_topic_id ON manual_task_entries(topic_id);

CREATE INDEX ix_manual_task_entries_task_id ON manual_task_entries(task_id);

CREATE INDEX ix_directive_status_history_obstacle_directive_id ON directive_status_history(obstacle_directive_id);

CREATE INDEX ix_topic_reopen_history_topic_id ON topic_reopen_history(topic_id);

CREATE INDEX ix_sync_import_errors_sync_record_id ON sync_import_errors(sync_record_id);

CREATE INDEX ix_entities_parent_entity_id ON entities(parent_entity_id);

CREATE INDEX ix_users_role_id ON users(role_id);

CREATE INDEX ix_user_roles_role_id ON user_roles(role_id);

CREATE INDEX ix_role_permissions_permission_id ON role_permissions(permission_id);

CREATE INDEX ix_user_device_access_device_id ON user_device_access(device_id);

-- ---------------------------------------------------------------------------
-- 14. قواعد المزامنة غير المتزامنة (النسخة 1.3)
-- ---------------------------------------------------------------------------

CREATE TABLE sync_package_attachments (
    package_id      INTEGER NOT NULL REFERENCES sync_packages(package_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    attachment_uuid TEXT NOT NULL CHECK (attachment_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    file_name       TEXT NOT NULL,
    file_size       INTEGER NOT NULL CHECK (file_size >= 0),
    sha256_hash     TEXT NOT NULL CHECK (length(sha256_hash) = 64 AND sha256_hash NOT GLOB '*[^0-9A-Fa-f]*'),
    PRIMARY KEY (package_id, attachment_uuid)
);

CREATE TABLE sync_conflicts (
    conflict_id     INTEGER PRIMARY KEY,
    record_uuid TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    package_id      INTEGER NOT NULL REFERENCES sync_packages(package_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entity_type     TEXT NOT NULL,
    local_entity_uuid TEXT NOT NULL CHECK (local_entity_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    incoming_entity_uuid TEXT NOT NULL CHECK (incoming_entity_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    local_data_json    TEXT NOT NULL CHECK (json_valid(local_data_json)),
    incoming_data_json TEXT NOT NULL CHECK (json_valid(incoming_data_json)),
    resolution      TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (resolution IN ('PENDING','KEEP_LOCAL','TAKE_INCOMING','MANUAL')),
    resolved_data_json TEXT CHECK (resolved_data_json IS NULL OR json_valid(resolved_data_json)),
    resolved_by     INTEGER REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    resolved_at     TEXT,
    notes           TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (resolution = 'PENDING' OR (resolved_by IS NOT NULL AND resolved_at IS NOT NULL))
);

CREATE TRIGGER trg_conflict_snapshot_immutable
BEFORE UPDATE OF record_uuid, package_id, entity_type, local_entity_uuid, incoming_entity_uuid, local_data_json, incoming_data_json ON sync_conflicts
BEGIN
    SELECT RAISE(ABORT, 'conflict snapshot is immutable');
END;

CREATE TRIGGER trg_conflict_no_delete
BEFORE DELETE ON sync_conflicts
BEGIN
    SELECT RAISE(ABORT, 'conflicts cannot be deleted');
END;

CREATE TRIGGER trg_topic_merge_insert
BEFORE INSERT ON topics
WHEN NEW.merged_into_topic_id IS NOT NULL AND (
 EXISTS (SELECT 1 FROM topics t WHERE t.topic_id = NEW.merged_into_topic_id AND t.merged_into_topic_id IS NOT NULL)
 OR EXISTS (SELECT 1 FROM topics c WHERE c.merged_into_topic_id = NEW.topic_id))
BEGIN
    SELECT RAISE(ABORT, 'topic merge must be a single level');
END;

CREATE TRIGGER trg_topic_merge_update
BEFORE UPDATE OF merged_into_topic_id ON topics
WHEN NEW.merged_into_topic_id IS NOT NULL AND (
 EXISTS (SELECT 1 FROM topics t WHERE t.topic_id = NEW.merged_into_topic_id AND t.merged_into_topic_id IS NOT NULL)
 OR EXISTS (SELECT 1 FROM topics c WHERE c.merged_into_topic_id = NEW.topic_id))
BEGIN
    SELECT RAISE(ABORT, 'topic merge must be a single level');
END;

CREATE TRIGGER trg_package_import_once
BEFORE UPDATE OF imported_at ON sync_packages
WHEN OLD.imported_at IS NOT NULL AND NEW.imported_at IS NOT OLD.imported_at
BEGIN
    SELECT RAISE(ABORT, 'package already imported');
END;

CREATE TRIGGER trg_package_uuid_immutable
BEFORE UPDATE OF package_uuid ON sync_packages
WHEN NEW.package_uuid <> OLD.package_uuid
BEGIN
    SELECT RAISE(ABORT, 'package_uuid is immutable');
END;

CREATE TRIGGER trg_package_imported_no_delete
BEFORE DELETE ON sync_packages
WHEN OLD.imported_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'imported package cannot be deleted');
END;

CREATE TRIGGER trg_users_uuid_immutable
BEFORE UPDATE OF record_uuid ON users
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'users.record_uuid is immutable');
END;

CREATE TRIGGER trg_classifications_uuid_immutable
BEFORE UPDATE OF record_uuid ON classifications
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'classifications.record_uuid is immutable');
END;

CREATE TRIGGER trg_entities_uuid_immutable
BEFORE UPDATE OF record_uuid ON entities
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'entities.record_uuid is immutable');
END;

CREATE TRIGGER trg_topics_uuid_immutable
BEFORE UPDATE OF record_uuid ON topics
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'topics.record_uuid is immutable');
END;

CREATE TRIGGER trg_topic_classifications_uuid_immutable
BEFORE UPDATE OF record_uuid ON topic_classifications
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'topic_classifications.record_uuid is immutable');
END;

CREATE TRIGGER trg_topic_entities_uuid_immutable
BEFORE UPDATE OF record_uuid ON topic_entities
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'topic_entities.record_uuid is immutable');
END;

CREATE TRIGGER trg_director_responses_uuid_immutable
BEFORE UPDATE OF record_uuid ON director_responses
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'director_responses.record_uuid is immutable');
END;

CREATE TRIGGER trg_followup_tasks_uuid_immutable
BEFORE UPDATE OF record_uuid ON followup_tasks
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'followup_tasks.record_uuid is immutable');
END;

CREATE TRIGGER trg_followup_reports_uuid_immutable
BEFORE UPDATE OF record_uuid ON followup_reports
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'followup_reports.record_uuid is immutable');
END;

CREATE TRIGGER trg_followup_report_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON followup_report_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'followup_report_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_obstacles_uuid_immutable
BEFORE UPDATE OF record_uuid ON obstacles
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'obstacles.record_uuid is immutable');
END;

CREATE TRIGGER trg_obstacle_directives_uuid_immutable
BEFORE UPDATE OF record_uuid ON obstacle_directives
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'obstacle_directives.record_uuid is immutable');
END;

CREATE TRIGGER trg_topic_status_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON topic_status_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'topic_status_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_task_status_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON task_status_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'task_status_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_obstacle_status_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON obstacle_status_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'obstacle_status_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_directive_status_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON directive_status_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'directive_status_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_topic_reopen_history_uuid_immutable
BEFORE UPDATE OF record_uuid ON topic_reopen_history
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'topic_reopen_history.record_uuid is immutable');
END;

CREATE TRIGGER trg_audit_logs_uuid_immutable
BEFORE UPDATE OF record_uuid ON audit_logs
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'audit_logs.record_uuid is immutable');
END;

CREATE TRIGGER trg_attachments_uuid_immutable
BEFORE UPDATE OF record_uuid ON attachments
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'attachments.record_uuid is immutable');
END;

CREATE TRIGGER trg_manual_task_entries_uuid_immutable
BEFORE UPDATE OF record_uuid ON manual_task_entries
WHEN NEW.record_uuid <> OLD.record_uuid
BEGIN
    SELECT RAISE(ABORT, 'manual_task_entries.record_uuid is immutable');
END;

CREATE VIEW v_topic_effective AS
SELECT topic_id, coalesce(merged_into_topic_id, topic_id) AS effective_topic_id FROM topics;


CREATE UNIQUE INDEX ux_tasks_number_origin ON followup_tasks(coalesce(origin_device_uuid,''), task_number);

CREATE UNIQUE INDEX ux_report_revision_origin ON followup_report_history(report_id, origin_device_uuid, revision_number);

CREATE INDEX ix_classifications_name ON classifications(classification_name);

CREATE INDEX ix_entities_name ON entities(entity_name);

CREATE INDEX ix_topics_merged ON topics(merged_into_topic_id);

CREATE INDEX ix_conflicts_package ON sync_conflicts(package_id, resolution);

INSERT INTO sync_package_types (type_code, type_name, sort_order) VALUES
('TOPIC_EXPORT', 'تصدير موضوع وتوجيه', 4),
('REPORT_EXPORT', 'تصدير إفادات', 5),
('SPECIALIST_EXPORT', 'رفع إفادات وتقارير للمختص', 6);

INSERT INTO permissions (permission_code, permission_name, permission_description) VALUES
('HIDDEN_VIEW', 'عرض المحجوب', 'رؤية العناصر المحجوبة عن الموظفين');

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.role_id, p.permission_id FROM roles r, permissions p
WHERE p.permission_code = 'HIDDEN_VIEW' AND r.role_code IN ('GENERAL_MANAGER','SPECIALIST','FOLLOWUP_LEAD');

-- ---------------------------------------------------------------------------
-- 15. الإصدار التلقائي وثبات جهاز المنشأ (النسخة 1.4)
-- ---------------------------------------------------------------------------

CREATE TRIGGER trg_topics_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON topics
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid AND OLD.is_placeholder = 0
BEGIN
    SELECT RAISE(ABORT, 'topics.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_director_responses_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON director_responses
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'director_responses.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_followup_tasks_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON followup_tasks
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid AND OLD.is_placeholder = 0
BEGIN
    SELECT RAISE(ABORT, 'followup_tasks.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_followup_reports_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON followup_reports
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'followup_reports.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_obstacles_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON obstacles
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'obstacles.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_obstacle_directives_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON obstacle_directives
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'obstacle_directives.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_attachments_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON attachments
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'attachments.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_manual_task_entries_origin_immutable
BEFORE UPDATE OF origin_device_uuid ON manual_task_entries
WHEN NEW.origin_device_uuid IS NOT OLD.origin_device_uuid
BEGIN
    SELECT RAISE(ABORT, 'manual_task_entries.origin_device_uuid is immutable');
END;

CREATE TRIGGER trg_topics_version_bump
AFTER UPDATE OF ref_code, is_placeholder, definition_status, merged_into_topic_id, topic_number, topic_date, topic_name, topic_content, topic_status_id, general_notes, created_by, completed_at, reopened_at ON topics
WHEN NEW.version_number = OLD.version_number AND (
    NEW.ref_code IS NOT OLD.ref_code
    OR NEW.is_placeholder IS NOT OLD.is_placeholder
    OR NEW.definition_status IS NOT OLD.definition_status
    OR NEW.merged_into_topic_id IS NOT OLD.merged_into_topic_id
    OR NEW.topic_number IS NOT OLD.topic_number
    OR NEW.topic_date IS NOT OLD.topic_date
    OR NEW.topic_name IS NOT OLD.topic_name
    OR NEW.topic_content IS NOT OLD.topic_content
    OR NEW.topic_status_id IS NOT OLD.topic_status_id
    OR NEW.general_notes IS NOT OLD.general_notes
    OR NEW.created_by IS NOT OLD.created_by
    OR NEW.completed_at IS NOT OLD.completed_at
    OR NEW.reopened_at IS NOT OLD.reopened_at)
BEGIN
    UPDATE topics SET version_number = OLD.version_number + 1 WHERE topic_id = NEW.topic_id;
END;

CREATE TRIGGER trg_topics_version_monotonic
BEFORE UPDATE OF version_number ON topics
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'topics.version_number cannot decrease');
END;

CREATE TRIGGER trg_director_responses_version_bump
AFTER UPDATE OF is_urgent, is_visible, topic_id, response_number, response_date, response_type_id, response_content, recorded_by ON director_responses
WHEN NEW.version_number = OLD.version_number AND (
    NEW.is_urgent IS NOT OLD.is_urgent
    OR NEW.is_visible IS NOT OLD.is_visible
    OR NEW.topic_id IS NOT OLD.topic_id
    OR NEW.response_number IS NOT OLD.response_number
    OR NEW.response_date IS NOT OLD.response_date
    OR NEW.response_type_id IS NOT OLD.response_type_id
    OR NEW.response_content IS NOT OLD.response_content
    OR NEW.recorded_by IS NOT OLD.recorded_by)
BEGIN
    UPDATE director_responses SET version_number = OLD.version_number + 1 WHERE response_id = NEW.response_id;
END;

CREATE TRIGGER trg_director_responses_version_monotonic
BEFORE UPDATE OF version_number ON director_responses
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'director_responses.version_number cannot decrease');
END;

CREATE TRIGGER trg_followup_tasks_version_bump
AFTER UPDATE OF ref_code, is_placeholder, is_urgent, due_date, is_visible, issued_on_provisional, task_number, topic_id, response_id, obstacle_id, obstacle_directive_id, assigned_user_id, assigned_entity_id, task_content, task_status_id, execution_percentage, is_exceptional, exception_reason, created_by, completed_at, cancelled_at ON followup_tasks
WHEN NEW.version_number = OLD.version_number AND (
    NEW.ref_code IS NOT OLD.ref_code
    OR NEW.is_placeholder IS NOT OLD.is_placeholder
    OR NEW.is_urgent IS NOT OLD.is_urgent
    OR NEW.due_date IS NOT OLD.due_date
    OR NEW.is_visible IS NOT OLD.is_visible
    OR NEW.issued_on_provisional IS NOT OLD.issued_on_provisional
    OR NEW.task_number IS NOT OLD.task_number
    OR NEW.topic_id IS NOT OLD.topic_id
    OR NEW.response_id IS NOT OLD.response_id
    OR NEW.obstacle_id IS NOT OLD.obstacle_id
    OR NEW.obstacle_directive_id IS NOT OLD.obstacle_directive_id
    OR NEW.assigned_user_id IS NOT OLD.assigned_user_id
    OR NEW.assigned_entity_id IS NOT OLD.assigned_entity_id
    OR NEW.task_content IS NOT OLD.task_content
    OR NEW.task_status_id IS NOT OLD.task_status_id
    OR NEW.execution_percentage IS NOT OLD.execution_percentage
    OR NEW.is_exceptional IS NOT OLD.is_exceptional
    OR NEW.exception_reason IS NOT OLD.exception_reason
    OR NEW.created_by IS NOT OLD.created_by
    OR NEW.completed_at IS NOT OLD.completed_at
    OR NEW.cancelled_at IS NOT OLD.cancelled_at)
BEGIN
    UPDATE followup_tasks SET version_number = OLD.version_number + 1 WHERE task_id = NEW.task_id;
END;

CREATE TRIGGER trg_followup_tasks_version_monotonic
BEFORE UPDATE OF version_number ON followup_tasks
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'followup_tasks.version_number cannot decrease');
END;

CREATE TRIGGER trg_followup_reports_version_bump
AFTER UPDATE OF is_visible, task_id, report_content, execution_percentage, report_status_id, submitted_by, submitted_at, reviewed_by, reviewed_at, rejection_reason ON followup_reports
WHEN NEW.version_number = OLD.version_number AND (
    NEW.is_visible IS NOT OLD.is_visible
    OR NEW.task_id IS NOT OLD.task_id
    OR NEW.report_content IS NOT OLD.report_content
    OR NEW.execution_percentage IS NOT OLD.execution_percentage
    OR NEW.report_status_id IS NOT OLD.report_status_id
    OR NEW.submitted_by IS NOT OLD.submitted_by
    OR NEW.submitted_at IS NOT OLD.submitted_at
    OR NEW.reviewed_by IS NOT OLD.reviewed_by
    OR NEW.reviewed_at IS NOT OLD.reviewed_at
    OR NEW.rejection_reason IS NOT OLD.rejection_reason)
BEGIN
    UPDATE followup_reports SET version_number = OLD.version_number + 1 WHERE report_id = NEW.report_id;
END;

CREATE TRIGGER trg_followup_reports_version_monotonic
BEFORE UPDATE OF version_number ON followup_reports
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'followup_reports.version_number cannot decrease');
END;

CREATE TRIGGER trg_obstacles_version_bump
AFTER UPDATE OF is_visible, topic_id, task_id, obstacle_content, obstacle_status_id, reported_by, reported_at, resolved_at ON obstacles
WHEN NEW.version_number = OLD.version_number AND (
    NEW.is_visible IS NOT OLD.is_visible
    OR NEW.topic_id IS NOT OLD.topic_id
    OR NEW.task_id IS NOT OLD.task_id
    OR NEW.obstacle_content IS NOT OLD.obstacle_content
    OR NEW.obstacle_status_id IS NOT OLD.obstacle_status_id
    OR NEW.reported_by IS NOT OLD.reported_by
    OR NEW.reported_at IS NOT OLD.reported_at
    OR NEW.resolved_at IS NOT OLD.resolved_at)
BEGIN
    UPDATE obstacles SET version_number = OLD.version_number + 1 WHERE obstacle_id = NEW.obstacle_id;
END;

CREATE TRIGGER trg_obstacles_version_monotonic
BEFORE UPDATE OF version_number ON obstacles
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'obstacles.version_number cannot decrease');
END;

CREATE TRIGGER trg_obstacle_directives_version_bump
AFTER UPDATE OF is_visible, obstacle_id, topic_id, director_response_id, directive_content, directive_status_id, recorded_by, recorded_at ON obstacle_directives
WHEN NEW.version_number = OLD.version_number AND (
    NEW.is_visible IS NOT OLD.is_visible
    OR NEW.obstacle_id IS NOT OLD.obstacle_id
    OR NEW.topic_id IS NOT OLD.topic_id
    OR NEW.director_response_id IS NOT OLD.director_response_id
    OR NEW.directive_content IS NOT OLD.directive_content
    OR NEW.directive_status_id IS NOT OLD.directive_status_id
    OR NEW.recorded_by IS NOT OLD.recorded_by
    OR NEW.recorded_at IS NOT OLD.recorded_at)
BEGIN
    UPDATE obstacle_directives SET version_number = OLD.version_number + 1 WHERE obstacle_directive_id = NEW.obstacle_directive_id;
END;

CREATE TRIGGER trg_obstacle_directives_version_monotonic
BEFORE UPDATE OF version_number ON obstacle_directives
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'obstacle_directives.version_number cannot decrease');
END;

CREATE TRIGGER trg_attachments_version_bump
AFTER UPDATE OF is_visible, topic_id, response_id, task_id, report_id, obstacle_id, obstacle_directive_id, attachment_number, display_name, stored_file_name, relative_path, mime_type, file_size, sha256_hash, attachment_status_id, uploaded_by, uploaded_at, is_active ON attachments
WHEN NEW.version_number = OLD.version_number AND (
    NEW.is_visible IS NOT OLD.is_visible
    OR NEW.topic_id IS NOT OLD.topic_id
    OR NEW.response_id IS NOT OLD.response_id
    OR NEW.task_id IS NOT OLD.task_id
    OR NEW.report_id IS NOT OLD.report_id
    OR NEW.obstacle_id IS NOT OLD.obstacle_id
    OR NEW.obstacle_directive_id IS NOT OLD.obstacle_directive_id
    OR NEW.attachment_number IS NOT OLD.attachment_number
    OR NEW.display_name IS NOT OLD.display_name
    OR NEW.stored_file_name IS NOT OLD.stored_file_name
    OR NEW.relative_path IS NOT OLD.relative_path
    OR NEW.mime_type IS NOT OLD.mime_type
    OR NEW.file_size IS NOT OLD.file_size
    OR NEW.sha256_hash IS NOT OLD.sha256_hash
    OR NEW.attachment_status_id IS NOT OLD.attachment_status_id
    OR NEW.uploaded_by IS NOT OLD.uploaded_by
    OR NEW.uploaded_at IS NOT OLD.uploaded_at
    OR NEW.is_active IS NOT OLD.is_active)
BEGIN
    UPDATE attachments SET version_number = OLD.version_number + 1 WHERE attachment_id = NEW.attachment_id;
END;

CREATE TRIGGER trg_attachments_version_monotonic
BEFORE UPDATE OF version_number ON attachments
WHEN NEW.version_number < OLD.version_number
BEGIN
    SELECT RAISE(ABORT, 'attachments.version_number cannot decrease');
END;

-- ---------------------------------------------------------------------------
-- 16. توزيع الصلاحيات المعتمد (النسخة 1.5)
-- ---------------------------------------------------------------------------
INSERT INTO roles (role_code, role_name, role_description, is_system_role) VALUES
('SYSTEM_ADMIN','مدير النظام','إدارة المستخدمين والأدوار والقيم المرجعية',1);

INSERT INTO permissions (permission_code, permission_name, permission_description) VALUES
('TOPIC_EXPORT','تصدير موضوع','تصدير الموضوع والتوجيه لرئيس الفريق'),
('REPORT_EXPORT','تصدير إفادة','تصدير الإفادات والتقارير'),
('USER_MANAGE','إدارة المستخدمين','إدارة المستخدمين والأدوار');

WITH g(role_code, permission_code) AS (VALUES
('SPECIALIST','TOPIC_CREATE'),
('FOLLOWUP_LEAD','TOPIC_CREATE'),
('SPECIALIST','TOPIC_EDIT'),
('SPECIALIST','TOPIC_EXPORT'),
('GENERAL_MANAGER','TOPIC_REOPEN'),
('SPECIALIST','TOPIC_REOPEN'),
('GENERAL_MANAGER','DIRECTOR_RESPONSE_RECORD'),
('SPECIALIST','DIRECTOR_RESPONSE_RECORD'),
('FOLLOWUP_LEAD','TASK_CREATE'),
('FOLLOWUP_LEAD','TASK_ASSIGN'),
('FOLLOWUP_LEAD','TASK_EXPORT'),
('FOLLOWUP_LEAD','TASK_SELF_ASSIGN'),
('FOLLOWUP_LEAD','REPORT_CREATE'),
('FOLLOWUP_MEMBER','REPORT_CREATE'),
('FOLLOWUP_LEAD','OBSTACLE_RAISE'),
('FOLLOWUP_MEMBER','OBSTACLE_RAISE'),
('FOLLOWUP_LEAD','REPORT_EXPORT'),
('FOLLOWUP_MEMBER','REPORT_EXPORT'),
('FOLLOWUP_LEAD','REPORT_REVIEW'),
('FOLLOWUP_LEAD','REPORT_EDIT_REOPEN'),
('SPECIALIST','SYNC_IMPORT'),
('FOLLOWUP_LEAD','SYNC_IMPORT'),
('FOLLOWUP_MEMBER','SYNC_IMPORT'),
('SPECIALIST','SYNC_INSPECT'),
('FOLLOWUP_LEAD','SYNC_INSPECT'),
('FOLLOWUP_MEMBER','SYNC_INSPECT'),
('SPECIALIST','SYNC_APPROVE'),
('FOLLOWUP_LEAD','SYNC_APPROVE'),
('FOLLOWUP_MEMBER','SYNC_APPROVE'),
('SPECIALIST','REFERENCE_MANAGE'),
('SYSTEM_ADMIN','REFERENCE_MANAGE'),
('SPECIALIST','ATTACHMENT_ADD'),
('FOLLOWUP_LEAD','ATTACHMENT_ADD'),
('FOLLOWUP_MEMBER','ATTACHMENT_ADD'),
('GENERAL_MANAGER','AUDIT_VIEW'),
('SPECIALIST','AUDIT_VIEW'),
('FOLLOWUP_LEAD','AUDIT_VIEW'),
('SYSTEM_ADMIN','USER_MANAGE'))
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.role_id, p.permission_id FROM g JOIN roles r USING(role_code) JOIN permissions p USING(permission_code);

-- ---------------------------------------------------------------------------
-- 17. الرمز المختصر والإدخال السريع (النسخة 1.6)
-- ---------------------------------------------------------------------------
CREATE TABLE followup_task_entities (
    record_uuid     TEXT NOT NULL UNIQUE CHECK (record_uuid GLOB '[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-4[0-9a-f][0-9a-f][0-9a-f]-[89ab][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    task_id         INTEGER NOT NULL REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    entity_id       INTEGER NOT NULL REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    PRIMARY KEY (task_id, entity_id)
);
CREATE INDEX ix_task_entities_entity ON followup_task_entities(entity_id);

-- جهة افتراضية بمعرف ثابت على كل الأجهزة، للإدخال العاجل دون تحديد جهة.
INSERT INTO entities (record_uuid, entity_code, entity_name, sort_order)
VALUES ('00000000-0000-4000-8000-000000000001', 'UNSPECIFIED', 'غير محددة', 999);

CREATE UNIQUE INDEX ux_topics_ref ON topics(ref_code);

CREATE UNIQUE INDEX ux_tasks_ref ON followup_tasks(ref_code);

CREATE INDEX ix_tasks_urgent_due ON followup_tasks(is_urgent, due_date);

CREATE TRIGGER trg_topics_no_new_placeholder
BEFORE UPDATE OF is_placeholder ON topics
WHEN OLD.is_placeholder = 0 AND NEW.is_placeholder = 1
BEGIN
    SELECT RAISE(ABORT, 'a complete record cannot become a placeholder');
END;

CREATE TRIGGER trg_followup_tasks_no_new_placeholder
BEFORE UPDATE OF is_placeholder ON followup_tasks
WHEN OLD.is_placeholder = 0 AND NEW.is_placeholder = 1
BEGIN
    SELECT RAISE(ABORT, 'a complete record cannot become a placeholder');
END;

PRAGMA user_version = 16;

CREATE TABLE IF NOT EXISTS topic_actions (
    action_id INTEGER PRIMARY KEY,
    record_uuid TEXT NOT NULL UNIQUE,
    origin_device_uuid TEXT NOT NULL,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    topic_id INTEGER NOT NULL REFERENCES topics(topic_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    task_id INTEGER REFERENCES followup_tasks(task_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    entity_id INTEGER REFERENCES entities(entity_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    kind TEXT NOT NULL,
    medium TEXT,
    direction TEXT NOT NULL DEFAULT 'NONE' CHECK (direction IN ('IN','OUT','NONE')),
    persons TEXT,
    content TEXT,
    action_date TEXT NOT NULL CHECK (date(julianday(action_date)) IS action_date),
    action_time TEXT,
    created_by INTEGER NOT NULL REFERENCES users(user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    cancelled_at TEXT,
    cancel_reason TEXT
);
CREATE INDEX IF NOT EXISTS ix_topic_actions_topic ON topic_actions(topic_id, action_date);
CREATE INDEX IF NOT EXISTS ix_topic_actions_task ON topic_actions(task_id);

COMMIT;

-- ============================================================================
-- نهاية المخطط
-- ============================================================================
