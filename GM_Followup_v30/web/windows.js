/* ---------- نوافذ الأدوار: نسق واحد (شريط أدوات، جدول، ولوحة التفاصيل نفسها) ---------- */
const listState = {};
let keepTopic = null;
const stateOf = (name) => listState[name] || (listState[name] = {q: '', filter: 'all', sort: null, asc: true});

/* جدول عمل موحد: تصفية بالأزرار والنص، فرز بالأعمدة، والنقر يفتح التفاصيل */
function workTable(name, {columns, rows, onRow, filters, tools, empty, single}) {
  const st = stateOf(name), bar = h('div', {className: 'regtools'}), wrap = h('div', {className: 'regwrap'});
  const draw = () => {
    const q = rtlNorm(st.q), active = (filters || []).find((f) => f[0] === st.filter);
    let list = rows.filter((r) => (!active || !active[2] || active[2](r)) && (!q || rtlNorm(columns.map((c) => c.text(r)).join(' ')).includes(q)));
    if (st.sort !== null) list = list.slice().sort((a, b) => String(columns[st.sort].text(a)).localeCompare(String(columns[st.sort].text(b)), 'ar', {numeric: true}) * (st.asc ? 1 : -1));
    if (!list.length) return wrap.replaceChildren(h('div', {className: 'empty'}, rows.length ? 'لا نتائج مطابقة.' : empty));
    const total = list.length;
    list = list.slice(0, st.limit || 100);
    wrap.replaceChildren(h('table', {className: 'reg list'},
      h('colgroup', null, columns.map((c) => h('col', {style: c.width ? 'width:' + c.width + 'px' : ''}))),
      h('thead', null, h('tr', null, columns.map((c, i) => h('th', {onclick: () => { if (st.sort !== i) { st.sort = i; st.asc = true; } else if (st.asc) st.asc = false; else st.sort = null; draw(); }},
        c.title, st.sort === i ? (st.asc ? ' ▲' : ' ▼') : '')))),
      h('tbody', null, list.map((r) => h('tr', {tabIndex: 0, title: single ? '' : 'انقر مرتين للفتح', [single ? 'onclick' : 'ondblclick']: () => { getSelection().removeAllRanges(); onRow(r); }, onkeydown: (e) => { if (e.key === 'Enter' && e.target.tagName === 'TR') onRow(r); }},
        columns.map((c) => h('td', null, h('div', {className: 'cell'}, c.view ? c.view(r) : c.text(r)))))))),
      total > list.length ? h('button', {type: 'button', className: 'more', onclick: () => { st.limit = (st.limit || 100) + 100; draw(); }}, 'عرض المزيد (' + list.length + ' من ' + total + ')') : '');
  };
  const redraw = later(() => draw());
  const drawBar = () => bar.replaceChildren(...[
    ...(filters || []).map(([id, title, test]) => h('button', {type: 'button', className: 'seg' + (st.filter === id ? ' on' : ''), onclick: () => { st.filter = id; drawBar(); draw(); }},
      title, h('em', null, String(test ? rows.filter(test).length : rows.length)))),
    h('input', {className: 'grow', value: st.q, placeholder: 'تصفية…', 'aria-label': 'تصفية القائمة', oninput: (e) => { st.q = e.target.value; st.limit = 0; redraw(); }}),
    ...(tools || [])].filter(Boolean));
  drawBar(); draw();
  return h('section', {className: 'regpage'}, bar, wrap);
}
const textCol = (title, get, width) => ({title, width, text: (r) => get(r) || ''});
const clampCol = (title, get, width) => ({title, width, text: (r) => get(r) || '', view: (r) => h('div', {className: 'clamp'}, get(r) || '')});
const askedCol = (title, width) => ({title, width, text: (r) => r.k.text || '', view: (r) => repeats(r.k.text, [r.d.text, r.t.content, r.t.name])
  ? h('span', {className: 'muted'}, r.d.id ? 'كما في التوجيه' : 'كما في الموضوع') : h('div', {className: 'clamp'}, r.k.text)});
const stationView = (s) => s ? h('div', {className: 'station ' + s.state + (mineToAct(s) ? ' me' : '')}, s.at ? h('b', null, atName(s.at)) : null, h('span', null, s.next)) : null;
const flatTasks = () => data.topics.flatMap((t) => t.directives.flatMap((d) => d.tasks.map((k) => ({t, d, k}))));
const taskTarget = (r, kind) => ({topic: r.t.id, dir: r.d.id, task: r.k.id, kind, key: ''});

/* اختيار موضوع بالكتابة: الأسهم ثم Enter. التطابق التام يختار الموجود فلا يتكرر */
function topicBox(state, onPick, canCreate) {
  const list = h('div', {className: 'combo-list', hidden: true});
  let at = 0, items = [];
  const same = (name) => data.topics.find((t) => rtlNorm(t.name.trim()) === rtlNorm(name.trim()));
  const set = (id, name) => { const changed = state.topic_id !== id; state.topic_id = id; state.topic = name; if (changed) onPick(); };
  const pick = (item) => { input.value = item.t ? item.t.name : input.value.trim(); set(item.t ? item.t.id : null, input.value); list.hidden = true; mark(); };
  const note = h('div', {className: 'muted small'});
  const mark = () => { note.textContent = state.topic_id ? 'موضوع مسجل' : (state.topic || '').trim() ? (canCreate ? 'سيُنشأ موضوعاً جديداً' : 'اختر موضوعاً من القائمة') : ''; };
  const draw = () => {
    const q = rtlNorm(input.value.trim());
    items = data.topics.filter((t) => rtlNorm(t.name + ' ' + t.pretty + ' ' + (t.number || '')).includes(q)).slice(0, 8).map((t) => ({t}));
    if (canCreate && q && !same(input.value)) items.push({t: null});
    at = Math.min(at, Math.max(0, items.length - 1));
    list.replaceChildren(...items.map((item, i) => h('div', {className: 'combo-item' + (i === at ? ' on' : ''), onmousedown: (e) => { e.preventDefault(); pick(item); }},
      item.t ? [h('span', null, item.t.name), h('small', null, item.t.pretty || '')] : h('b', null, '＋ موضوع جديد: ' + input.value.trim()))));
    list.hidden = !items.length;
  };
  const input = h('input', {value: state.topic || '', placeholder: 'الموضوع: اكتب للبحث أو لإضافة جديد', 'aria-label': 'الموضوع', autocomplete: 'off',
    oninput: () => { at = 0; const hit = same(input.value); set(hit ? hit.id : null, input.value); mark(); draw(); },
    onfocus: () => { if (!state.topic_id) draw(); }, onblur: () => { list.hidden = true; const t = state.topic_id && data.topics.find((x) => x.id === state.topic_id); if (t) { input.value = t.name; state.topic = t.name; } },
    onkeydown: (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (list.hidden) draw(); else { at = (at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % Math.max(1, items.length); draw(); } }
      else if (e.key === 'Enter' && !e.ctrlKey && !list.hidden && items[at]) { e.preventDefault(); pick(items[at]); }
      else if (e.key === 'Escape') list.hidden = true;
    }});
  mark();
  return h('div', {className: 'combo'}, input, list, note);
}

/* ---------- التكليف السريع ---------- */
const copyCodes = (t, k) => copy(t.pretty + ' ' + k.pretty, 'نُسخ الرمز');
/* الرمز في خانات من أربعة أحرف؛ اللصق في أي خانة يوزع على الكل */
function codeBoxes(names) {
  const map = (v) => String(v || '').replace(/[٠-٩]/g, (d) => '٠١٢٣٤٥٦٧٨٩'.indexOf(d)).toUpperCase().replace(/O/g, '0').replace(/[IL]/g, '1').replace(/[^0-9A-HJKMNP-TV-Z]/g, '');
  const boxes = [];
  const shown = () => boxes.filter((b) => !b.hidden);
  const step = (box, by) => shown()[shown().indexOf(box) + by];
  /* الرموز القديمة 12 حرفاً: خانة ثالثة تظهر عند الحاجة */
  const longer = () => { boxes.forEach((b) => { b.hidden = false; }); toggle.hidden = true; };
  const shorter = () => { boxes.forEach((b, i) => { if (i % 3 === 2) { b.value = ''; b.hidden = true; } }); toggle.hidden = false; };
  const fill = (from, text) => { const list = shown(); let i = list.indexOf(from); while (text && i < list.length) { list[i].value = text.slice(0, 4); text = text.slice(4); i++; } list[Math.min(i, list.length - 1)].focus(); };
  const groups = names.map((name) => {
    const own = [1, 2, 3].map((n) => {
      const box = h('input', {className: 'code codebox4', hidden: n === 3, maxLength: 4, 'aria-label': name + '، الخانة ' + n, autocomplete: 'off', spellcheck: false, dir: 'ltr',
        oninput: (e) => { e.target.value = map(e.target.value).slice(0, 4); if (e.target.value.length === 4 && step(e.target, 1)) step(e.target, 1).focus(); },
        onkeydown: (e) => { if (e.key === 'Backspace' && !e.target.value && step(e.target, -1)) { e.preventDefault(); step(e.target, -1).focus(); } },
        onpaste: (e) => { const text = map(e.clipboardData.getData('text')); if (text.length > 4) { e.preventDefault();
          if (text.length === names.length * 12 || (names.length > 1 && text.length === 12)) longer();
          else if (text.length === names.length * 8) shorter();
          fill(text.length >= shown().length * 4 ? shown()[0] : e.target, text); } }});
      boxes.push(box); return box;
    });
    return {name, own};
  });
  const toggle = h('button', {type: 'button', className: 'mini oldcode', onclick: longer}, 'رمز قديم من 12 حرفاً');
  if (names[0] === 'رمز التعقيب') toggle.style.display = 'none';
  return {el: h('div', {className: 'codegroups'}, groups.map((g) => h('div', {className: 'codegroup'}, h('span', {className: 'muted small'}, g.name), h('div', {className: 'coderow', dir: 'ltr'}, g.own))), toggle),
    value: () => groups.map((g) => g.own.map((b) => b.value).join('')).join(' ').trim()};
}
function quick() {
  const topicBoxes = codeBoxes(['رمز الموضوع']);
  if (keepTopic === null) keepTopic = store.get('gm-keep-topic', false);
  if (!(form.assignees instanceof Set)) form = fresh();
  const card = h('div', {className: 'qgrid'});
  let staffQ = '';
  const topic = () => data.topics.find((t) => t.id === form.topic_id);
  const dirBox = h('div'), staffBox = h('div', {className: 'picks'}), saveBtn = h('button', {type: 'button', className: 'pri big'});
  const drawDirs = () => {
    const t = topic(), list = t ? t.directives.filter((d) => d.id && !d.cancelled) : [];
    dirBox.replaceChildren(...(list.length ? [h('label', null, 'التوجيه المتصل بالمتابعة', h('select', {value: form.response_id || '', onchange: (e) => {
      form.response_id = e.target.value || null; const d = list.find((x) => x.id === form.response_id);
      if (d && !form.text) { form.text = d.text; text.value = d.text; } }},
      h('option', {value: ''}, 'دون توجيه محدد'), list.map((d) => h('option', {value: d.id}, d.kind + ' ' + fmt(d.date) + ': ' + d.text.slice(0, 70)))))] : []));
  };
  const drawCount = () => { saveBtn.textContent = form.assignees.size > 1 ? 'حفظ (' + form.assignees.size + ' متابعين)' : 'حفظ المتابعة'; };
  const open = flatTasks().filter((r) => r.k.station.state !== 'done');
  const load = (name) => open.filter((r) => r.k.who === name).length;
  const drawStaff = () => staffBox.replaceChildren(...data.staff.filter((s) => rtlNorm(s.name).includes(rtlNorm(staffQ))).map((s) =>
    h('label', {className: 'pick' + (form.assignees.has(s.id) ? ' sel' : '')}, h('input', {type: 'checkbox', checked: form.assignees.has(s.id), onchange: (e) => {
      e.target.checked ? form.assignees.add(s.id) : form.assignees.delete(s.id); drawStaff(); drawCount(); }}), h('span', null, s.name, h('small', null, load(s.name) + ' مفتوحة')))));
  const dueBox = h('div');
  const drawDue = () => dueBox.replaceChildren(dateInput(form.due, (v) => { form.due = v; }, 'الاستحقاق (اختياري)'));
  drawDue();
  const save = async () => {
    const issued = await dateToDb(form.issued_date), due = await dateToDb(form.due);
    if (issued === undefined || due === undefined) return;
    const r = await call('quick_task', {topic_id: form.topic_id, topic: form.topic, response_id: form.response_id, text: form.text,
      assignees: [...form.assignees], units: [...form.units], issued_date: issued, topic_date: issued, urgent: form.urgent, due, visible: form.visible});
    if (!r) return;
    const last = r.ids, kept = keepTopic ? {topic: form.topic, topic_id: form.topic_id, response_id: form.response_id} : null, name = form.topic.trim();
    form = fresh(); form.last = last;
    if (kept) Object.assign(form, kept);
    toast(r.failed.length ? 'حُفظت المتابعة، وتعذر إرفاق: ' + r.failed.join('، ') : 'تم الحفظ', r.failed.length > 0);
    await refresh();
    if (kept && !form.topic_id) { const t = data.topics.find((x) => rtlNorm(x.name) === rtlNorm(name)); if (t) { form.topic_id = t.id; render(); } }
    const next = document.querySelector(kept ? 'textarea[aria-label="المطلوب"]' : '.combo input'); if (next) next.focus();
  };
  saveBtn.onclick = save;
  const text = h('textarea', {rows: 4, value: form.text, placeholder: 'المطلوب متابعته (اختياري) · Ctrl + Enter للحفظ', 'aria-label': 'المطلوب',
    oninput: (e) => { form.text = e.target.value; }});
  const priority = h('div', {className: 'row'});
  const drawPriority = () => priority.replaceChildren(...[[false, 'عادي'], [true, 'عاجل']].map(([v, n]) =>
    h('button', {type: 'button', className: 'seg grow' + (form.urgent === v ? ' on' : '') + (v ? ' urgent' : ''), onclick: () => { form.urgent = v; drawPriority(); }}, n)));
  const made = form.last.length ? flatTasks().filter((r) => form.last.includes(r.k.id)) : [];
  drawDirs(); drawStaff(); drawCount(); drawPriority();
  card.append(
    h('div', {className: 'card'},
      topicBox(form, () => { form.response_id = null; drawDirs(); }, data.can.topic),
      dirBox, text,
      h('div', {className: 'row'}, h('strong', {className: 'grow'}, 'المتابعون'),
        h('input', {placeholder: 'بحث عن متابع ثم Enter', 'aria-label': 'بحث عن موظف', style: 'width:200px', oninput: (e) => { staffQ = e.target.value; drawStaff(); },
          onkeydown: (e) => { if (e.key !== 'Enter' || e.ctrlKey) return; e.preventDefault(); const hit = data.staff.filter((s) => rtlNorm(s.name).includes(rtlNorm(staffQ)));
            if (staffQ && hit.length === 1) { form.assignees.has(hit[0].id) ? form.assignees.delete(hit[0].id) : form.assignees.add(hit[0].id); staffQ = ''; e.target.value = ''; drawStaff(); drawCount(); } }})),
      data.staff.length ? staffBox : h('div', {className: 'muted'}, 'لا يوجد متابعون. يضيفهم مدير النظام.'),
      h('strong', null, 'الجهات المعنية'), refPicker('entity', data.entities, form.units, data.can.refs)),
    h('div', {className: 'card'}, h('strong', null, 'الأولوية'), priority,
      dateInput(form.issued_date, (v) => { form.issued_date = v; }, 'تاريخ المتابعة'),
      dueBox,
      h('div', {className: 'row chipsrow'}, [[0, 'بلا'], [3, '3 أيام'], [7, 'أسبوع'], [14, 'أسبوعان']].map(([n, name]) => h('button', {type: 'button', className: 'mini', onclick: () => { form.due = n ? dueAfter(n) : ''; drawDue(); }}, name))),
      h('label', {className: 'inline'}, 'ظاهر للموظفين', h('input', {type: 'checkbox', checked: form.visible, onchange: (e) => { form.visible = e.target.checked; }})),
      fileButton(),
      h('label', {className: 'inline'}, 'إبقاء الموضوع للمتابعة التالية', h('input', {type: 'checkbox', checked: keepTopic, onchange: (e) => { keepTopic = e.target.checked; store.set('gm-keep-topic', keepTopic); }})),
      saveBtn, h('div', {className: 'muted small'}, 'Ctrl + Enter للحفظ من أي حقل'),
      h('details', null, h('summary', null, 'موضوع وصلك برمزه'),
        topicBoxes.el,
        h('input', {id: 'tn', placeholder: 'اسم مختصر (اختياري)'}),
        h('button', {type: 'button', onclick: async () => { if (await call('topic_code', topicBoxes.value(), val('tn'))) { toast('أضيف الموضوع'); await refresh(); } }}, 'إدخال برمز'))));
  return [card,
    made.length ? h('div', {className: 'card dictate'}, h('strong', null, 'للتبليغ دون مزامنة: أملِ الرمزين على المتابع'),
    made.map((r) => h('div', {className: 'row'}, h('b', null, r.k.who), 'الموضوع', h('span', {className: 'code'}, r.t.pretty || '—'), 'المتابعة', h('span', {className: 'code'}, r.k.pretty),
      r.k.message ? h('button', {type: 'button', onclick: () => copyCodes(r.t, r.k)}, 'نسخ الرمز') : null))) : null,
    h('div', {className: 'tablebox'}, workTable('quick', {
      rows: open, onRow: (r) => openDrawer(taskTarget(r, 'task')), empty: 'لا متابعات مفتوحة.',
      filters: [['all', 'الكل'], ['urgent', 'عاجلة', (r) => r.k.urgent], ['none', 'بلا إفادة', (r) => !r.k.report]],
      columns: [askedCol('المطلوب', 300), textCol('الموضوع', (r) => r.t.name, 200), textCol('المتابع', (r) => r.k.who, 130),
        textCol('الاستحقاق', (r) => fmt(r.k.due), 100),
        {title: 'متوقف عند', width: 180, text: (r) => r.k.station.at + ' ' + r.k.station.next, view: (r) => stationView(r.k.station)},
        {title: 'إجراء', width: 190, text: () => '', view: (r) => [workButton(r.t.id, r.k.id),
          r.k.message ? h('button', {type: 'button', className: 'mini', onclick: (e) => { e.stopPropagation(); copyCodes(r.t, r.k); }}, 'نسخ الرمز') : null,
          !r.k.report ? h('button', {type: 'button', className: 'mini', onclick: async (e) => { e.stopPropagation(); if (confirm('إلغاء هذه المتابعة؟') && await call('cancel', r.k.id)) await refresh(); }}, 'تراجع') : null]}]}))];
}

/* ---------- توجيهات المدير العام ---------- */
function directives() {
  const rows = data.topics.flatMap((t) => t.directives.filter((d) => d.id).map((d) => ({t, d}))).concat(flatTasks().flatMap((x) => x.k.obstacles.flatMap((o) => o.replies.map((p) => (
    {t: x.t, obstacle: x, d: {cancelled: p.cancelled, reason: p.reason, kind: 'تعقيب على عائق', text: p.text, date: p.date, number: '', tasks: [], files: p.files}})))));
  return workTable('directives', {
    rows, empty: 'لا توجيهات بعد.', onRow: (r) => openDrawer(r.obstacle ? taskTarget(r.obstacle, 'obstacle') : {topic: r.t.id, dir: r.d.id, kind: 'directive', key: ''}),
    filters: [['all', 'الكل'], ['none', 'بلا متابع', (r) => !r.obstacle && !r.d.cancelled && !r.d.tasks.length], ['ob', 'تعقيبات العوائق', (r) => !!r.obstacle], ['urgent', 'عاجل', (r) => r.d.urgent && !r.d.cancelled], ['void', 'ملغاة', (r) => !!r.d.cancelled]],
    tools: [data.can.directive ? h('button', {type: 'button', className: 'pri', onclick: () => openDrawer({kind: 'newdirective', key: ''})}, '＋ توجيه أو رد') : null],
    columns: [textCol('النوع', (r) => r.d.kind, 80), textCol('الموضوع', (r) => r.t.name, 200),
      {title: 'النص', width: 380, text: (r) => (r.d.cancelled ? 'ملغى: ' + r.d.reason + ' ' : '') + r.d.text, view: (r) => [r.d.urgent ? h('span', {className: 'tag red'}, 'عاجل') : null, r.d.cancelled ? h('span', {className: 'tag red', title: r.d.reason}, 'ملغى') : null, h('div', {className: 'clamp' + (r.d.cancelled ? ' void' : '')}, r.d.text)]},
      textCol('التاريخ', (r) => fmt(r.d.date), 100), textCol('الرقم', (r) => r.d.number, 80), textCol('المتابعات', (r) => String(r.d.tasks.length), 80),
      {title: 'المرفقات', width: 130, text: (r) => fileNames(r.d.files), view: (r) => chips(r.d.files)},
      data.can.task ? {title: 'إجراء', width: 90, text: () => '', view: (r) => r.obstacle || r.d.cancelled ? null : h('button', {type: 'button', className: 'mini', onclick: (e) => {
        e.stopPropagation(); openDrawer({topic: r.t.id, dir: r.d.id, kind: 'newtask', key: ''}); }}, '＋ متابعة')} : null].filter(Boolean)});
}

/* ---------- الإفادات ---------- */

/* ---------- تكليفاتي ---------- */
function mine() {
  const codes = codeBoxes(['رمز الموضوع', 'رمز المتابعة']);
  const extraCode = {name: h('input', {'aria-label': 'اسم الموضوع'}), content: h('textarea', {rows: 2, 'aria-label': 'مضمون الموضوع'}), medium: h('input', {'aria-label': 'وسيلة الإيصال'}),
    beneficiary: h('select', {'aria-label': 'الجهة المستفيدة'}, h('option', {value: ''}, '—'), data.entities.map((x) => h('option', {value: x.id}, x.name)))};
  const rows = flatTasks().filter((r) => r.k.mine);
  const table = workTable('mine', {
    rows, empty: 'لا متابعات بعد. استورد حزمة، أو أدخل الرمزين.', onRow: (r) => r.k.report ? openDrawer(taskTarget(r, 'report')) : openWork(r.t.id, r.k.id),
    filters: [['all', 'الكل'], ['do', 'مطلوب مني', (r) => r.k.station.at === me.name], ['done', 'منجز', (r) => r.k.station.state === 'done']],
    columns: [textCol('الجهة', (r) => (r.k.units || []).map((u) => u.name).join('، '), 150), askedCol('المطلوب', 240), textCol('الموضوع', (r) => r.t.name, 200), clampCol('التوجيه', (r) => r.d.id ? r.d.text : '', 220),
      textCol('الاستحقاق', (r) => fmt(r.k.due), 100), clampCol('إفادتي', (r) => r.k.report ? r.k.report.text : '', 220),
      {title: 'متوقف عند', width: 180, text: (r) => r.k.station.at + ' ' + r.k.station.next, view: (r) => stationView(r.k.station)}, {title: 'إجراء', width: 90, text: () => '', view: (r) => workButton(r.t.id, r.k.id)}]});
  return [h('details', {className: 'card codebox', open: !rows.length}, h('summary', null, 'استلام متابعة بالرمز'),
    h('div', {className: 'row'}, codes.el,
      h('input', {id: 'c3', className: 'grow', placeholder: 'ما بُلّغت به (اختياري)'}),
      h('button', {type: 'button', className: 'pri', onclick: async () => { const r = await call('task_code', codes.value(), val('c3'), Object.fromEntries(Object.entries(extraCode).map(([k, el]) => [k, el.value]))); if (r) { toast('فُتحت المتابعة'); await refresh(); } }}, 'فتح المتابعة')),
    h('div', {className: 'stack'}, h('label', null, 'اسم الموضوع (اختياري)', extraCode.name), h('label', null, 'مضمون الموضوع (اختياري)', extraCode.content),
      h('label', null, 'الجهة المستفيدة (اختياري)', extraCode.beneficiary), h('label', null, 'وسيلة الإيصال (اختياري)', extraCode.medium))), table];
}

/* ---------- الموضوعات ---------- */
function topicsView() {
  return workTable('topics', {
    rows: data.topics, empty: 'لا موضوعات بعد.', onRow: (t) => openDrawer({topic: t.id, kind: 'topic', key: ''}),
    filters: [['all', 'الكل'], ['open', 'قيد المتابعة', (t) => t.state !== 'done'], ['done', 'منجز', (t) => t.state === 'done']],
    tools: [data.can.topic ? h('button', {type: 'button', className: 'pri', onclick: () => openDrawer({kind: 'newtopic', key: ''})}, '＋ موضوع جديد') : null],
    columns: [textCol('الرقم', (t) => String(t.number || ''), 70), textCol('الموضوع', (t) => t.name, 300),
      {title: 'الرمز', width: 220, text: (t) => t.pretty, view: (t) => t.pretty ? [h('span', {className: 'code'}, t.pretty), h('button', {type: 'button', className: 'mini', onclick: (e) => { e.stopPropagation(); copy(t.pretty, 'نُسخ الرمز'); }}, 'نسخ')] : null},
      textCol('التاريخ', (t) => fmt(t.date), 100), textCol('التصنيف', (t) => t.classifications.map((c) => c.name).join('، '), 130),
      textCol('التوجيهات', (t) => String(t.directives.filter((d) => d.id).length), 90), textCol('المتابعات', (t) => String(tasksOf(t).length), 90), {title: 'إجراء', width: 90, text: () => '', view: (t) => workButton(t.id)},
      {title: 'المحطات', width: 160, text: (t) => STATE_NAME[t.state], view: (t) => [h('div', {className: 'stages'}, t.stages.map((ok) => h('i', {className: ok ? 'on' : ''}))), h('span', {className: 'tag state-' + t.state}, STATE_NAME[t.state])]}]});
}

/* ---------- تبادل الحزم وحسم الاختلافات ---------- */
let syncScope = null;                 /* null = كل ما يخص المستلم؛ أو مجموعة موضوعات للسجلات السابقة */
let outgoing = null;                 /* معاينة الحزمة قبل تصديرها */
const SENT_STATE = {new: 'جديد', changed: 'معدل', sent: 'أرسل سابقاً'};
function exportPreview() {
  const v = outgoing, t = v.totals;
  let showSent = !(t.new + t.changed), sure = false;
  const list = h('div', {className: 'pklist'});
  const draw = () => {
    const groups = v.topics.map((g) => ({title: g.title, items: g.items.filter((x) => showSent || x.state !== 'sent')})).filter((g) => g.items.length);
    list.replaceChildren(...groups.map((g) => h('details', {open: groups.length <= 3}, h('summary', null, g.title + ' (' + g.items.length + ')'),
      g.items.map((x) => h('div', {className: 'pkitem ' + x.state}, h('span', {className: 'tag pk-' + x.state}, SENT_STATE[x.state]), h('b', null, L(x.type)), h('span', null, x.text))))));
  };
  draw();
  const confirmButton = h('button', {type: 'button', className: 'pri', disabled: true, onclick: async () => {
    if (!sure) return;
    const r = await call('export', v.to, v.token, v.topics_filter);
    if (r) { outgoing = null; toast('أنشئت الحزمة:\n' + r); render(); }
  }}, 'تأكيد وإنشاء الحزمة');
  return h('div', {className: 'card pkpreview'}, h('strong', null, 'محتوى الحزمة إلى ' + v.name),
    h('div', {className: 'row counts'}, [['جديد', t.new], ['معدل', t.changed], ['أرسل سابقاً', t.sent], ['مرفقات', t.files ? t.files + ' (' + Math.max(1, Math.round(t.size / 1024)) + ' ك.ب)' : 0], ['محجوب', t.masked]]
      .map(([n, x]) => h('span', {className: 'tag'}, n + ': ' + x))),
    v.delayed ? h('div', {className: 'note'}, 'تعديلات على سجلات سابقة خارج الموضوعات المختارة لن ترسل: ' + v.delayed) : null,
    t.new + t.changed ? null : h('div', {className: 'muted'}, 'لا جديد ولا تعديل منذ آخر حزمة إلى هذا المستخدم.'),
    t.sent ? h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: showSent, onchange: (e) => { showSent = e.target.checked; draw(); }}), 'عرض ما أرسل سابقاً') : null,
    list,
    h('label', {className: 'inline'}, h('input', {type: 'checkbox', onchange: (e) => { sure = e.target.checked; confirmButton.disabled = !sure; }}), 'راجعت المحتوى وأؤكد صحته'),
    h('div', {className: 'row'}, confirmButton, h('button', {type: 'button', onclick: () => { outgoing = null; render(); }}, 'إلغاء')));
}
const IN_STATE = {new: 'جديد', changed: 'تحديث', conflict: 'اختلاف'};
const incomingList = (groups) => groups.length ? h('div', {className: 'pklist'}, groups.map((g) => h('details', {open: groups.length <= 3},
  h('summary', null, g.title + ' (' + g.items.length + ')'), g.items.map((x) => h('div', {className: 'pkitem ' + x.state},
    h('span', {className: 'tag pk-' + x.state}, IN_STATE[x.state]), h('b', null, L(x.type)), h('span', null, x.text))))))
  : h('div', {className: 'muted'}, 'لا سجلات جديدة أو محدثة تعرض.');
const diffText = (parts) => parts.map(([text, changed]) => changed ? h('mark', null, text) : text);
function scopeBox() {
  const box = h('div', {className: 'stack'});
  let q = '', state = '', from = '', to = '';
  const draw = () => {
    const mode = h('select', {'aria-label': 'السجلات السابقة', onchange: (e) => { syncScope = e.target.value === 'all' ? null : new Set(); outgoing = null; render(); }},
      h('option', {value: 'all'}, 'كل السجلات السابقة'), h('option', {value: 'some'}, 'موضوعات أختارها'));
    mode.value = syncScope ? 'some' : 'all';
    box.replaceChildren(h('label', null, 'السجلات السابقة (الجديدة ترسل دائماً)', mode));
    if (!syncScope) return;
    const list = h('div', {className: 'pklist'}), count = h('span', {className: 'muted small'});
    const match = () => data.topics.filter((t) => (!q || rtlNorm(t.name + ' ' + (t.number || '')).includes(rtlNorm(q))) && (!state || t.state === state) && (!from || t.date >= from) && (!to || t.date <= to));
    const fill = () => { count.textContent = 'المختار: ' + syncScope.size;
      list.replaceChildren(...match().map((t) => h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: syncScope.has(t.id), onchange: (e) => { e.target.checked ? syncScope.add(t.id) : syncScope.delete(t.id); outgoing = null; fill(); }}), (t.number || '—') + ' · ' + t.name + ' · ' + fmt(t.date)))); };
    box.append(h('div', {className: 'row'}, h('input', {placeholder: 'بحث', 'aria-label': 'بحث في الموضوعات', oninput: (e) => { q = e.target.value; fill(); }}),
        h('select', {'aria-label': 'حالة الموضوع', onchange: (e) => { state = e.target.value; fill(); }}, h('option', {value: ''}, 'كل الحالات'), Object.entries(STATE_NAME).map(([id, n]) => h('option', {value: id}, n))),
        h('label', null, 'من', h('input', {type: 'date', onchange: (e) => { from = e.target.value; fill(); }})), h('label', null, 'إلى', h('input', {type: 'date', onchange: (e) => { to = e.target.value; fill(); }}))),
      h('div', {className: 'row'}, h('button', {type: 'button', className: 'mini', onclick: () => { match().forEach((t) => syncScope.add(t.id)); fill(); }}, 'تحديد المعروض'),
        h('button', {type: 'button', className: 'mini', onclick: () => { syncScope.clear(); fill(); }}, 'إلغاء التحديد'), count), list);
    fill();
  };
  draw();
  return box;
}
function editConflict(c) {
  const fields = c.diff.filter((d) => d.editable);
  if (!c.edit || !fields.length) return null;
  const boxes = fields.map((d) => [d.key, h('textarea', {rows: 2, value: d.local === '—' ? '' : d.local, 'aria-label': d.field}), d.field]);
  return h('details', null, h('summary', null, 'تحرير قيمة جديدة'), boxes.map(([, el, name]) => h('label', null, name, el)),
    h('button', {type: 'button', className: 'pri', onclick: async () => { if (await call('resolve', c.id, 'MANUAL', Object.fromEntries(boxes.map(([key, el]) => [key, el.value])))) { toast('ثبتت القيمة المحررة'); await refresh(); } }}, 'اعتماد القيمة المحررة'));
}
function syncHistory() {
  const rows = (data.sync && data.sync.history) || [];
  const line = (r) => h('tr', null, h('td', null, r.direction === 'OUT' ? 'إرسال' : 'استقبال'), h('td', null, r.at), h('td', {dir: 'ltr'}, r.name),
    h('td', null, (r.direction === 'OUT' ? 'إلى ' : 'من ') + r.peer), h('td', null, r.entities || '—'), h('td', null, r.note || ''));
  return h('div', {className: 'card'}, h('strong', null, 'سجل عمليات المزامنة'), rows.length ? h('div', {style: 'overflow:auto;max-height:320px'}, h('table', {style: 'width:100%'},
    h('thead', null, h('tr', null, ['العملية', 'التاريخ', 'اسم الحزمة', 'المرسل/المستلم', 'الجهات', 'النتيجة'].map((x) => h('th', null, x)))), h('tbody', null, rows.map(line)))) : h('div', {className: 'muted'}, 'لا عمليات بعد.'));
}
function conflictCard(c, settle) {
  return h('div', {className: 'obcard conflict'},
    h('div', null, h('span', {className: 'tag kind'}, L(c.label)), h('b', null, c.where)),
    h('div', {className: 'muted small'}, ['وردت من ' + c.sender, c.at ? fmt(c.at) : '', c.file].filter(Boolean).join(' · ')),
    c.diff.length ? h('table', {className: 'diff cmp'}, h('thead', null, h('tr', null, ['الحقل', 'على هذا الجهاز', 'الوارد من ' + c.sender].map((x) => h('th', null, x)))),
      h('tbody', null, c.diff.map((d) => h('tr', null, h('th', null, d.field), h('td', null, diffText(d.local_parts)), h('td', null, diffText(d.incoming_parts))))))
      : h('div', {className: 'muted'}, 'الاختلاف في بيانات داخلية غير معروضة.'),
    c.attached ? h('div', {className: 'muted'}, 'للنسخة الواردة توابع؛ تدمج يدوياً.') : null,
    c.keep || c.take ? h('div', {className: 'row'},
      c.keep ? h('button', {type: 'button', onclick: () => settle(c.id, 'KEEP_LOCAL')}, 'إبقاء ما على هذا الجهاز') : null,
      c.take ? h('button', {type: 'button', className: 'pri', onclick: () => settle(c.id, 'TAKE_INCOMING')}, 'اعتماد الوارد') : null)
      : h('div', {className: 'muted'}, 'لا توجد صلاحية للحسم.'), editConflict(c));
}
function sync() {
  const extra = data.sync || {conflicts: []};
  const send = h('div', {className: 'card'}, h('strong', null, 'إرسال حزمة'),
    data.people.length ? h('div', {className: 'row'}, h('select', {id: 'to', className: 'grow', onchange: () => { if (outgoing) { outgoing = null; render(); } }},
        data.people.map((p) => h('option', {value: p.id, selected: outgoing && outgoing.to === p.id}, p.name + ' — ' + ROLE[p.role]))),
      h('button', {type: 'button', className: 'pri', onclick: async () => { const r = await call('preview_export', val('to'), syncScope && [...syncScope]); if (r) { outgoing = r; render(); } }}, 'معاينة الحزمة'))
      : h('div', {className: 'muted'}, 'لا يوجد مستلمون لهذا الدور.'));
  if (data.people.length) send.append(scopeBox());
  const receive = h('div', {className: 'card'}, h('strong', null, 'استلام حزمة'),
    h('button', {type: 'button', className: 'dashed', onclick: async () => { const r = await call('open_package'); if (r) { pkg = r === true ? null : r; render(); } }}, 'اختيار ملف الحزمة'),
    pkg ? [h('div', null, pkg.file + (pkg.sender ? ' — من ' + pkg.sender : '')), h('div', {className: 'row counts'}, [['جديد', pkg.new], ['تحديث', pkg.updated], ['دون تغيير', pkg.same + pkg.kept_local], ['اختلاف', pkg.conflicts]].map(([n, v]) => h('span', {className: 'tag'}, n + ': ' + v))),
      incomingList(pkg.topics || []),
      h('div', {className: 'row'}, h('button', {type: 'button', className: 'pri', onclick: async () => { if (await call('approve_package')) { pkg = null; outgoing = null; drafts.clear(); toast('اعتمدت الحزمة'); await refresh(); } }}, 'اعتماد الحزمة'),
        h('button', {type: 'button', onclick: () => { pkg = null; render(); }}, 'عدم الاعتماد'))] : null);
  const settle = async (id, choice) => { if (await call('resolve', id, choice)) { toast('حُسم الاختلاف'); await refresh(); } };
  return [h('div', {className: 'two'}, send, receive), outgoing ? exportPreview() : null,
    h('div', {className: 'card'}, h('strong', null, 'اختلافات تنتظر الحسم (' + extra.conflicts.length + ')'),
      extra.conflicts.length ? extra.conflicts.map((c) => conflictCard(c, settle))
        : h('div', {className: 'muted'}, data.conflicts ? 'لا توجد صلاحية لعرضها.' : 'لا اختلافات.')), syncHistory()].filter(Boolean);
}

/* ---------- مركز الإعدادات ---------- */
let setSection = null;
function settingsView() {
  const v = prefs, isAdmin = me.role === 'SYSTEM_ADMIN';
  if (!v) return h('div', {className: 'card'}, 'تعذر تحميل الإعدادات');
  const sections = [
    isAdmin ? ['users', 'users', 'المستخدمون'] : null,
    v.refs.can ? ['refs', 'list', 'القوائم المرجعية'] : null,
    ['defaults', 'check', 'القيم الافتراضية'],
    ['identity', 'building-2', 'هوية المؤسسة'],
    ['export', 'file-spreadsheet', 'تصدير Excel'],
    ['look', 'palette', 'المظهر والخط'],
    ['templates', 'type', 'قوالب الصياغة'],
    ['folders', 'folder-open', 'مجلدات التصدير'],
    isAdmin ? ['safety', 'database', 'المزامنة والنسخ الاحتياطي'] : null].filter(Boolean);
  if (!sections.some((s) => s[0] === setSection)) setSection = sections[0][0];
  const panel = h('div', {className: 'card setpanel'});
  const menu = h('nav', {className: 'card setmenu'}, sections.map(([id, ico, name]) => h('button', {type: 'button', className: id === setSection ? 'on' : '', onclick: () => { setSection = id; render(); }}, h('span', {'aria-hidden': 'true'}, icon(ico)), name)));
  const field_ = (key, label, attrs) => h('label', null, label, h('input', Object.assign({value: v[key], 'aria-label': label, oninput: (e) => { v[key] = e.target.value; }}, attrs || {})));
  const choose = (key, label, options) => h('label', null, label, h('select', {value: v[key], 'aria-label': label, onchange: (e) => { v[key] = e.target.value; }}, options.map(([id, name]) => h('option', {value: id}, name))));
  const saveBtn = h('button', {type: 'button', className: 'pri', onclick: async () => {
    const vals = {};
    ['institution_name', 'manager_title', 'theme', 'font_family', 'font_size', 'calendar', 'sync_export_dir', 'xlsx_export_dir', 'due_days', 'visible_default',
      'topic_number_start', 'colors', 'xlsx_columns', 'xlsx_title', 'xlsx_attach', 'xlsx_head_color', 'xlsx_first_color', 'xlsx_head_dir', 'login_opacity'].forEach((k) => { vals[k] = v[k]; });
    if (await call('save_settings', vals)) { await applyPrefs(vals); toast('حُفظت الإعدادات'); await refresh(); }
  }}, 'حفظ الإعدادات');
  const title = (t, note) => [h('h2', null, t), note ? h('div', {className: 'muted'}, note) : null];
  let content;
  if (setSection === 'identity') content = [title('هوية المؤسسة', 'تظهر أعلى الشريط الجانبي وفي شاشة الدخول على هذا الجهاز.'), identityPanel(v, saveBtn, field_)];
  else if (setSection === 'look') content = [title('المظهر والخط'), lookPanel(v, saveBtn, field_)];
  else if (setSection === 'export') content = [title('تصدير Excel', 'يطبق على زر «تصدير Excel» في السجل على هذا الجهاز.'), exportPanel(v, saveBtn, field_)];
  else if (setSection === 'defaults') content = [title('القيم الافتراضية', 'تظهر جاهزة في نماذج الإدخال، ويمكن تغييرها عند كل إدخال.'),
    choose('calendar', 'التقويم', [['gregorian', 'ميلادي'], ['umm_al_qura', 'هجري (أم القرى)']]),
    field_('due_days', 'مهلة الاستحقاق الافتراضية بالأيام (0 = دون استحقاق)', {type: 'number', min: 0, max: 365}),
    choose('visible_default', 'ظهور المدخلات للموظفين', [['1', 'ظاهرة'], ['0', 'محجوبة']]),
    me.role === 'FOLLOWUP_MEMBER' ? null : [h('h3', null, 'رقم الموضوع'), field_('topic_number_start', 'يبدأ ترقيم الموضوعات من', {type: 'number', min: 1}),
      h('div', {className: 'muted small'}, 'الرقم التالي لموضوع بتاريخ اليوم: ' + v.next_number + '. ينطبق على كل سنة، ولا يعيد ترقيم ما سبق، ولا يعطي رقماً أقل من آخر رقم مستعمل.')],
    saveBtn];
  else if (setSection === 'folders') content = [title('مجلدات التصدير'), ...[['sync_export_dir', 'مجلد حزم المزامنة'], ['xlsx_export_dir', 'مجلد ملفات Excel']].map(([key, label]) =>
    h('div', {className: 'row end'}, h('div', {className: 'grow'}, field_(key, label)), h('button', {type: 'button', onclick: async () => {
      const r = await call('pick_folder'); if (typeof r === 'string') { v[key] = r; render(); } }}, 'اختيار…'))), saveBtn];
  else if (setSection === 'refs') content = [title('القوائم المرجعية', 'التعطيل يخفي الاسم من الاختيار ولا يغير السجلات السابقة.'), refTable('entity', 'الجهات', 'جهة'), refTable('classification', 'التصنيفات', 'تصنيف')];
  else if (setSection === 'templates') content = [title('قوالب الصياغة', 'تستعمل في السجل الزمني على هذا الجهاز. ما بين [ ] يسقط إذا كان حقله فارغاً.'), templatesPanel()];
  else if (setSection === 'users') content = [title('المستخدمون', 'أضف على كل جهاز الحسابات باسم الدخول نفسه.'), usersPanel()];
  else content = [title('المزامنة والنسخ الاحتياطي'), safetyPanel()];
  panel.append(...content.flat(Infinity).filter(Boolean));
  return h('div', {className: 'setlayout'}, menu, panel);
}
function templatesPanel() {
  const box = h('div', {className: 'sec'}, h('div', {className: 'muted'}, 'جارٍ التحميل…'));
  window.pywebview.api.get_templates().then((r) => {
    if (!r.ok) return toast(r.error, true);
    const inputs = r.data.map((t) => [t, h('input', {value: t.text, 'aria-label': 'قالب ' + t.label})]);
    const save = async (values) => { if (await call('save_templates', values)) { toast('حُفظت القوالب'); render(); } };
    box.replaceChildren(h('div', {className: 'small muted'}, 'الحقول: {الجهة} {الأشخاص} {الوسيلة} {المضمون}'),
      ...inputs.map(([t, input]) => h('label', null, t.label, input)),
      h('div', {className: 'row'}, h('button', {type: 'button', className: 'pri', onclick: () => save(Object.fromEntries(inputs.map(([t, i]) => [t.key, i.value])))}, 'حفظ القوالب'),
        h('button', {type: 'button', onclick: () => { if (confirm('إعادة كل القوالب إلى أصلها؟')) save({}); }}, 'استعادة الأصلية')));
  });
  return box;
}
function refTable(kind, heading, one) {
  const list = prefs.refs[kind];
  const run = async (promise, message) => { if (await promise) { toast(message); await refresh(); } };
  return h('div', {className: 'sec'}, h('h3', null, heading + ' (' + list.length + ')'),
    h('div', {className: 'row'}, h('input', {id: 'new_' + kind, className: 'grow', placeholder: 'اسم ' + one + ' جديد', 'aria-label': 'اسم ' + one + ' جديد'}),
      h('button', {type: 'button', className: 'pri', onclick: () => run(call('ref_save', kind, val('new_' + kind)), 'أضيف')}, '＋ إضافة')),
    list.length ? h('table', {className: 'diff'}, h('thead', null, h('tr', null, ['الاسم', 'الاستعمال', 'الحالة', ''].map((x) => h('th', null, x)))),
      h('tbody', null, list.map((x) => { const name = h('input', {value: x.name, 'aria-label': 'اسم ' + x.name});
        return h('tr', {className: x.active ? '' : 'off'}, h('td', null, name), h('td', null, String(x.used)), h('td', null, x.active ? 'مفعّل' : 'معطّل'),
          h('td', null, h('button', {type: 'button', className: 'mini', onclick: () => run(call('ref_save', kind, name.value, x.id), 'حُفظ الاسم')}, 'حفظ'),
            h('button', {type: 'button', className: 'mini', onclick: () => run(call('ref_active', kind, x.id, !x.active), x.active ? 'عُطّل' : 'فُعّل')}, x.active ? 'تعطيل' : 'تفعيل'))); }))) : null);
}
function usersPanel() {
  return [h('div', {className: 'row wrap'}, h('input', {id: 'u1', placeholder: 'اسم الدخول', style: 'width:140px'}), h('input', {id: 'u2', placeholder: 'الاسم الظاهر', style: 'width:170px'}),
    h('select', {id: 'u3', style: 'width:190px'}, ['FOLLOWUP_MEMBER', 'SPECIALIST', 'SYSTEM_ADMIN'].map((r) => h('option', {value: r}, ROLE[r]))),
    h('input', {id: 'u4', type: 'password', placeholder: 'كلمة المرور (لمن يدخل هنا)', style: 'width:210px'}),
    h('button', {type: 'button', className: 'pri', onclick: async () => { if (await call('add_user', val('u1'), val('u2'), val('u3'), val('u4'))) { toast('أضيف'); await refresh(); } }}, 'إضافة')),
    h('table', {className: 'diff'}, h('thead', null, h('tr', null, ['المستخدم', 'الدور', 'الدخول هنا', 'كلمة مرور جديدة', 'الحالة'].map((x) => h('th', null, x)))),
      h('tbody', null, adm.users.map((u) => { const p = h('input', {type: 'password', placeholder: 'كلمة مرور جديدة', 'aria-label': 'كلمة مرور ' + u.username});
        return h('tr', {className: u.active ? '' : 'off'}, h('td', null, u.name, h('div', {className: 'muted small'}, u.username)), h('td', null, ROLE[u.role] || 'دور لم يعد مستخدماً'), h('td', null, u.has_password ? 'نعم' : '—'),
          h('td', null, h('div', {className: 'row'}, p, h('button', {type: 'button', className: 'mini', onclick: async () => { if (await call('reset_password', u.username, p.value)) { toast('حُفظت'); await refresh(); } }}, 'ضبط'))),
          h('td', null, h('button', {type: 'button', className: 'mini', onclick: async () => { if (await call('set_active', u.username, !u.active)) await refresh(); }}, u.active ? 'تعطيل' : 'تفعيل'))); })))];
}
function safetyPanel() {
  return [h('div', {className: 'sec'}, h('h3', null, 'عبارة المزامنة'), h('div', {className: 'muted'}, adm.has_key ? 'مضبوطة. يجب أن تتطابق على كل الأجهزة.' : 'غير مضبوطة، ولا تعمل المزامنة دونها.'),
    h('div', {className: 'row'}, h('input', {id: 'kp', type: 'password', className: 'grow', placeholder: '12 حرفاً على الأقل'}),
      h('button', {type: 'button', className: 'pri', onclick: async () => { if (await call('set_key', val('kp'))) { toast('حُفظت العبارة'); await refresh(); } }}, 'حفظ العبارة'))),
    h('div', {className: 'sec'}, h('h3', null, 'النسخ الاحتياطي'), h('div', {className: 'muted'}, 'مجلد البيانات: ' + adm.folder),
      h('div', {className: 'row'}, h('button', {type: 'button', className: 'pri', onclick: async () => { const r = await call('backup'); if (r) toast('النسخة في:\n' + r); }}, 'إنشاء نسخة'),
        h('button', {type: 'button', onclick: async () => {
          if (!confirm('ستُستبدل البيانات الحالية بالنسخة المختارة، وتُحفظ الحالية في مجلد مستقل. متابعة؟')) return;
          const r = await call('restore'); if (typeof r === 'string') { toast('استُعيدت النسخة. البيانات السابقة في:\n' + r); loginScreen(); } }}, 'استعادة نسخة')))];
}
const adminView = settingsView;

/* ---------- استيراد Excel ---------- */
let imp = {step: 1};
const IMP_STATES = [['all', 'الكل'], ['changed', 'متغير'], ['new', 'جديد'], ['same', 'مطابق'], ['duplicate', 'مكرر'], ['invalid', 'يحتاج إصلاحاً']];
const impSpec = () => ({sheet: imp.sheet, header: imp.header, last: imp.last, year: imp.year, mapping: imp.mapping, numbers: imp.numbers});
const impName = (s) => (IMP_STATES.find((x) => x[0] === s) || ['', ''])[1];
const impTaken = (row, item) => { const d = ((imp.decisions[row.row] || {})[item.key]) || {}; return d.take === undefined ? item.take : d.take; };
function impDecide(row, item, change) {
  const r = imp.decisions[row.row] || (imp.decisions[row.row] = {});
  r[item.key] = Object.assign(r[item.key] || {}, change);
}
function impPickSheet(name) {
  const s = imp.picked.sheets.find((x) => x.name === name) || imp.picked.sheets[0];
  Object.assign(imp, {sheet: s.name, header: s.header, last: s.last, merged: s.merged});
}
async function impOpen() {
  const picked = await call('import_pick');
  if (!picked || picked === true) return;
  imp = {step: 1, picked, year: picked.year, numbers: {}, decisions: {}};
  impPickSheet(picked.sheets[0].name); render();
}
async function impColumns() {
  const r = await call('import_columns', imp.sheet, imp.header);
  if (!r) return;
  Object.assign(imp, {cols: r.columns, fields: r.fields, mapping: r.mapping, step: 2}); render();
}
async function impReview() {
  const r = await call('import_review', impSpec());
  if (!r) return;
  const followers = Object.fromEntries(r.followers.map((f) => [f.name, (imp.followers || {})[f.name] || f.user]));
  const first = r.rows.find((x) => x.status === 'changed') || r.rows.find((x) => x.status !== 'same') || r.rows[0];
  const keep = r.rows.find((x) => x.row === imp.current);
  Object.assign(imp, {review: r, followers, step: 3, filter: imp.filter || 'all', current: (keep || first).row}); render();
}
const impWillSave = () => imp.review.rows.filter((r) => (r.status === 'new' || r.status === 'changed') && !(imp.decisions[r.row] || {}).skip
  && (r.status === 'new' || r.items.some((i) => impTaken(r, i))));
async function impCommit() {
  const r = await call('import_commit', impSpec(), imp.decisions, imp.followers);
  if (!r) return;
  imp.result = r; imp.step = 5; toast('اكتمل الاستيراد'); render();
}
function impNumber(label, value, onChange) {
  return h('label', null, label, h('input', {type: 'number', value, 'aria-label': label, onchange: (e) => onChange(Number(e.target.value))}));
}
function importView() {
  const head = h('div', {className: 'row impsteps'}, ['الملف والنطاق', 'مطابقة الأعمدة', 'مراجعة الفروقات', 'التثبيت'].map((n, i) =>
    h('span', {className: 'seg' + (imp.step === i + 1 ? ' on' : '')}, (i + 1) + '. ' + n)));
  return [head, [null, impFile, impMapping, impRows, impConfirm, impDone][imp.step]()];
}
function impFile() {
  const pick = h('button', {type: 'button', className: imp.picked ? '' : 'pri', onclick: impOpen}, imp.picked ? 'اختيار ملف آخر' : 'اختيار ملف Excel');
  if (!imp.picked) return h('div', {className: 'card'}, h('p', null, 'لا يُحفظ شيء قبل أن تراجعه وتثبّته.'), pick);
  return h('div', {className: 'card impfile'}, h('div', {className: 'row'}, h('b', {className: 'grow'}, imp.picked.file), pick),
    h('label', null, 'ورقة العمل', h('select', {'aria-label': 'ورقة العمل', value: imp.sheet, onchange: (e) => { impPickSheet(e.target.value); render(); }},
      imp.picked.sheets.map((s) => h('option', {value: s.name}, s.name)))),
    h('div', {className: 'row'}, impNumber('صف العناوين', imp.header, (v) => { imp.header = v; }), impNumber('آخر صف', imp.last, (v) => { imp.last = v; }),
      impNumber('سنة الملف (للصفوف بلا تاريخ)', imp.year, (v) => { imp.year = v; })),
    imp.merged ? h('div', {className: 'tag red'}, 'تنبيه: في نطاق البيانات خلايا مدمجة') : null,
    h('button', {type: 'button', className: 'pri', onclick: impColumns}, 'التالي: مطابقة الأعمدة'));
}
function impMapping() {
  const sample = (f) => (imp.cols.find((c) => c.col === imp.mapping[f]) || {}).sample || '';
  return h('div', {className: 'card'}, h('table', {className: 'diff imptable'},
    h('thead', null, h('tr', null, h('th', null, 'حقل النظام'), h('th', null, 'عمود الملف'), h('th', null, 'معاينة'))),
    h('tbody', null, imp.fields.map((f) => h('tr', null, h('th', null, f.label + (f.required ? ' *' : '')),
      h('td', null, h('select', {'aria-label': 'عمود ' + f.label, value: String(imp.mapping[f.key] || ''), onchange: (e) => {
        if (e.target.value) imp.mapping[f.key] = Number(e.target.value); else delete imp.mapping[f.key]; render(); }},
        h('option', {value: ''}, '— لا يستورد —'), imp.cols.map((c) => h('option', {value: String(c.col)}, c.letter + ': ' + c.title)))),
      h('td', {className: 'muted'}, sample(f.key)))))),
    h('div', {className: 'muted small'}, 'تحفظ المطابقة قالباً بعد أول تثبيت.'),
    h('div', {className: 'row'}, h('button', {type: 'button', onclick: () => { imp.step = 1; render(); }}, 'السابق'),
      h('button', {type: 'button', className: 'pri', onclick: impReview}, 'التالي: المراجعة')));
}
function impRows() {
  const rows = imp.review.rows, count = (id) => rows.filter((r) => id === 'all' || r.status === id).length;
  const shown = rows.filter((r) => imp.filter === 'all' || r.status === imp.filter);
  const row = shown.find((r) => r.row === imp.current) || shown[0];
  const people = imp.review.people;
  return h('div', {className: 'impreview'},
    h('div', {className: 'row'}, IMP_STATES.map(([id, name]) => h('button', {type: 'button', className: 'seg' + (imp.filter === id ? ' on' : ''),
      onclick: () => { imp.filter = id; render(); }}, name, h('em', null, String(count(id)))))),
    imp.review.followers.length ? h('div', {className: 'card row impfollow'}, h('b', null, 'المتابعون في الملف:'), imp.review.followers.map((f) =>
      h('label', {className: 'inline'}, f.name + ' ←', h('select', {'aria-label': 'المتابع ' + f.name, value: imp.followers[f.name],
        onchange: (e) => { imp.followers[f.name] = e.target.value; }}, people.map((p) => h('option', {value: p.id}, p.name))),
        people.some((p) => rtlNorm(p.name) === rtlNorm(f.name)) ? null : h('span', {className: 'tag red'}, 'لا يوجد مستخدم بهذا الاسم'))),
      h('div', {className: 'muted small'}, 'من لا حساب له تسند متابعته إلى من تختاره. راجع الأسماء قبل التثبيت.')) : null,
    h('div', {className: 'impgrid'},
      h('div', {className: 'card implist'}, shown.map((r) => h('button', {type: 'button', className: 'improw' + (row && r.row === row.row ? ' on' : ''),
        onclick: () => { imp.current = r.row; render(); }},
        h('b', null, (r.number || '؟') + ' / ' + r.year), h('span', {className: 'tag' + (r.status === 'invalid' || r.status === 'duplicate' ? ' red' : '')}, impName(r.status)),
        h('span', {className: 'muted small'}, r.title)))),
      row ? impDetail(row) : h('div', {className: 'card muted'}, 'لا صفوف في هذا التصنيف')),
    h('div', {className: 'row'}, h('button', {type: 'button', onclick: () => { imp.step = 2; render(); }}, 'السابق'),
      h('button', {type: 'button', className: 'pri', onclick: () => { imp.step = 4; render(); }}, 'التالي: التثبيت')));
}
function impDetail(row) {
  const all = (take) => { row.items.forEach((i) => impDecide(row, i, {take: take && !i.problem && (i.key !== 'loose' || !!((imp.decisions[row.row] || {}).loose || {}).entity)})); render(); };
  const editable = (i) => !['date', 'close'].includes(i.key) && !i.key.startsWith('class:');
  const value = (i) => (((imp.decisions[row.row] || {})[i.key]) || {}).value;
  return h('div', {className: 'card impdetail'},
    h('div', {className: 'row'}, h('h3', {className: 'grow'}, 'الموضوع ' + (row.number || '؟') + ' / ' + row.year),
      h('span', {className: 'muted small'}, 'الصف ' + row.row + (row.code ? ' · الرمز ' + row.code : '')),
      h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: !!(imp.decisions[row.row] || {}).skip, onchange: (e) => {
        (imp.decisions[row.row] || (imp.decisions[row.row] = {})).skip = e.target.checked; }}), 'تجاهل هذا الصف')),
    row.problem ? h('div', {className: 'tag red'}, row.problem) : null,
    row.status === 'invalid' || row.status === 'duplicate' ? h('div', {className: 'row'},
      h('input', {'aria-label': 'رقم الموضوع', placeholder: 'أدخل رقم الموضوع', value: imp.numbers[row.row] || '', oninput: (e) => { imp.numbers[row.row] = e.target.value.trim(); }}),
      h('button', {type: 'button', onclick: impReview}, 'إعادة الفحص')) : null,
    row.warnings.map((w) => h('div', {className: 'muted small'}, '⚠ ' + w)),
    row.status === 'same' ? h('div', {className: 'muted'}, 'مطابق لما في النظام؛ لا شيء يضاف.') : null,
    row.items.length ? [h('div', {className: 'row'}, h('button', {type: 'button', onclick: () => all(true)}, 'قبول كل ما في الملف'),
      h('button', {type: 'button', onclick: () => all(false)}, 'إبقاء كل ما في النظام')),
    h('table', {className: 'diff imptable'}, h('thead', null, h('tr', null, ['الحقل', 'في النظام الآن', 'الوارد في الملف', 'اعتماد'].map((n) => h('th', null, n)))),
      h('tbody', null, row.items.map((i) => h('tr', null,
        h('th', null, i.label, h('div', {className: 'muted small'}, i.kind === 'change' ? 'تعديل' : 'إضافة')),
        h('td', null, i.current || h('span', {className: 'muted'}, '—')),
        h('td', null, editable(i) ? h('textarea', {rows: Math.min(6, Math.max(1, Math.ceil(i.incoming.length / 55))), 'aria-label': 'الوارد ' + i.label,
          value: value(i) || i.incoming, oninput: (e) => impDecide(row, i, {value: e.target.value})}) : i.incoming,
          i.source ? h('div', {className: 'muted small'}, 'المتابع: ' + i.source) : null,
          i.problem ? h('div', {className: 'tag red'}, i.problem) : null,
          i.choices ? h('select', {'aria-label': 'جهة السطر', value: (((imp.decisions[row.row] || {}).loose) || {}).entity || '',
            onchange: (e) => { impDecide(row, i, {entity: e.target.value, take: !!e.target.value}); render(); }},
            h('option', {value: ''}, '— اختر الجهة —'), i.choices.map((c) => h('option', {value: c}, c))) : null),
        h('td', null, h('input', {type: 'checkbox', 'aria-label': 'اعتماد ' + i.label, checked: impTaken(row, i), disabled: !!i.problem,
          onchange: (e) => impDecide(row, i, {take: e.target.checked})})))))) ] : null);
}
function impConfirm() {
  const list = impWillSave(), fresh_ = list.filter((r) => r.status === 'new').length;
  const bad = imp.review.rows.filter((r) => r.status === 'invalid' || r.status === 'duplicate').length;
  return h('div', {className: 'card'}, h('h3', null, 'ملخص ما سيحفظ'),
    h('div', null, 'موضوعات جديدة: ' + fresh_), h('div', null, 'موضوعات ستحدّث: ' + (list.length - fresh_)),
    h('div', null, 'صفوف لن تستورد (تحتاج إصلاحاً أو مكررة): ' + bad),
    h('div', {className: 'muted small'}, 'تؤخذ نسخة احتياطية من القاعدة قبل الحفظ.'),
    h('div', {className: 'row'}, h('button', {type: 'button', onclick: () => { imp.step = 3; render(); }}, 'السابق'),
      h('button', {type: 'button', className: 'pri', disabled: !list.length, onclick: impCommit}, 'تثبيت (Ctrl+Enter)')));
}
function impDone() {
  const r = imp.result;
  return h('div', {className: 'card'}, h('h3', null, 'اكتمل الاستيراد'),
    h('div', null, 'أنشئ: ' + r.created + ' · حُدّث: ' + r.updated), r.notes.map((n) => h('div', {className: 'muted small'}, '⚠ ' + n)),
    h('div', {className: 'muted small'}, 'النسخة الاحتياطية: ' + r.backup),
    h('div', {className: 'row'}, h('button', {type: 'button', className: 'pri', onclick: () => go('sheet')}, 'فتح سجل المتابعة'),
      h('button', {type: 'button', onclick: () => { imp = {step: 1}; render(); }}, 'استيراد ملف آخر')));
}

/* ---------- نافذة معالجة الموضوع ---------- */
let work = null;
const nowTime = () => new Date().toTimeString().slice(0, 5);
const freshDiary = () => ({kind: 'CALL', direction: 'OUT', medium: 'هاتف', task_id: '', persons: '', content: '', date: today(), time: ''});
let lastWork = null;
const freshEntry = () => ({attach: [], text: '', pct: null, persons: '', medium: 'هاتف', obstacle: '', date: today(), visible: null});
const workDrafts = new Map();
const draftOf = (key, make) => workDrafts.get(key) || workDrafts.set(key, make()).get(key);
const entryOf = (task) => draftOf('e|' + task, freshEntry);
const typed = (key) => { const x = workDrafts.get(key); return !!x && !!(x.text || x.obstacle || x.persons || x.content); };
const draftNote = (key, reset) => typed(key) ? h('div', {className: 'note draft'}, 'مسودة لم تحفظ. ',
  h('button', {type: 'button', className: 'mini', onclick: () => { workDrafts.delete(key); reset(); drawWork(); }}, 'مسح المسودة')) : null;
async function openWork(topicId, taskId) {
  const from = work ? work.from : page;
  const all = await fetchData('register');                  /* القائمة التي يتنقل بينها */
  if (!all) return false;
  const base = cache.register.stamp;
  const d = await call('topic_work', topicId);
  if (!d) return false;
  closeDrawer(); data = all;
  const tasks = tasksOf(d.topic);
  const first = tasks.find((t) => t.id === taskId) || tasks.find((t) => t.mine && t.station.state !== 'done')
    || tasks.find((t) => t.station.state !== 'done') || tasks[0];
  work = {id: topicId, from, openStamp: {base: base === d.stamp ? base : null}, d, task: null, group: 'open', tab: 'new', diary: draftOf('d|' + topicId, freshDiary), entry: freshEntry()};
  lastWork = topicId;
  if (first) selectTask(first);
  page = 'work'; render();
  const box = document.querySelector('#work .entryform textarea');
  if (box) box.focus();
  return true;
}
/* صفحة المعالجة: الموضوع المفتوح، أو قائمة الاختيار */
function workPage() {
  if (work) return buildWork();
  const mine = (t) => tasksOf(t).some((k) => k.mine && k.station.state !== 'done');
  return workTable('workpick', {
    rows: data.topics, single: true, empty: 'لا موضوعات بعد.', onRow: (t) => openWork(t.id),
    filters: [['all', 'الكل'], ['mine', 'مطلوب مني', mine], ['open', 'قيد المتابعة', (t) => t.state !== 'done'], ['done', 'منجز', (t) => t.state === 'done']],
    columns: [textCol('الرقم', (t) => String(t.number || ''), 80), textCol('الموضوع', (t) => t.name, 380), textCol('التاريخ', (t) => fmt(t.date), 110),
      textCol('الجهات', (t) => [...new Set(tasksOf(t).flatMap((k) => k.units.map((u) => u.name)))].join('، '), 260),
      {title: 'الحالة', width: 120, text: (t) => STATE_NAME[t.state], view: (t) => h('span', {className: 'tag state-' + t.state}, STATE_NAME[t.state])}]});
}
function selectTask(k) {
  work.task = k.id; work.entry = entryOf(k.id); work.group = k.station.state === 'done' ? 'done' : 'open';
  if (work.tab !== 'diary' && work.tab !== 'files') work.tab = k.mine && work.d.can.report ? 'new' : 'log';
}
async function reloadWork() {
  const d = await call('topic_work', work.id);
  if (!d) return;
  work.d = d;
  const k = tasksOf(d.topic).find((x) => x.id === work.task);
  if (k) work.group = k.station.state === 'done' ? 'done' : 'open';     /* الجهة المحددة تنتقل مع حالتها */
  drawWork();
}
async function closeWork() {
  const was = work; if (!was) return;
  work = null; page = was.from;
  if (was.from === 'work') lastWork = null;
  await patchTopic(was.id, was.openStamp);
  await refresh();                 /* القائمة التي أتى منها كما تركها */
}
function chipsRow(label, options, value, onPick) {
  return h('div', {className: 'chiprow', role: 'group', 'aria-label': label}, options.map(([id, name]) =>
    h('button', {type: 'button', className: 'seg' + (value === id ? ' on' : ''), 'aria-pressed': String(value === id), onclick: (e) => {
      onPick(id); e.currentTarget.parentNode.querySelectorAll('button').forEach((b) => { b.classList.remove('on'); b.setAttribute('aria-pressed', 'false'); });
      e.currentTarget.classList.add('on'); e.currentTarget.setAttribute('aria-pressed', 'true'); }}, name)));
}
function wfield(state, key, label, props, rows) {
  const el = h(rows ? 'textarea' : 'input', Object.assign({value: state[key], 'aria-label': label, oninput: (e) => { state[key] = e.target.value; }}, props || {}));
  if (rows) el.rows = rows;
  return h('label', null, label, el);
}
function pickOne(state, key, label, options) {
  return h('label', null, label, h('select', {'aria-label': label, value: state[key], onchange: (e) => { state[key] = e.target.value; }},
    options.map(([v, n]) => h('option', {value: v}, n))));
}
async function saveDiary() {
  const f = work.diary;
  const r = await call('add_action', Object.assign({topic_id: work.id}, f, {time: f.time || (f.date === today() ? nowTime() : '')}));
  if (!r) return;
  work.diary = Object.assign(freshDiary(), {kind: f.kind, direction: f.direction, medium: f.medium, task_id: f.task_id});
  workDrafts.set('d|' + work.id, work.diary);
  toast('سُجل في اليوميات'); await reloadWork();
}
async function saveEntry() {
  const f = work.entry;
  const r = await call('entity_report', Object.assign({task_id: work.task, time: f.date === today() ? nowTime() : ''}, f, {attach: f.attach.length > 0}));
  if (!r) return;
  if (r.failed && r.failed.length) toast('حُفظت الإفادة، وتعذر إرفاق: ' + r.failed.join('، '), true);
  workDrafts.delete('e|' + work.task); work.entry = entryOf(work.task); if (!(r.failed && r.failed.length)) toast('حُفظت الإفادة'); await reloadWork();
  return true;
}
/* ---------- التنقل داخل نافذة المعالجة ---------- */
const workOrder = () => {                      /* ترتيب القائمة التي أتى منها */
  if (!data || !data.topics) return [];
  if (work && work.from === 'sheet') return visibleTopics().map((t) => t.id);
  return data.topics.map((t) => t.id);
};
function neighbour(step) { const list = workOrder(), i = list.indexOf(work.id); return i < 0 ? null : list[i + step] || null; }
async function goTopic(id, keepFocus) {
  if (!id || !work) return;
  const openStamp = work.openStamp, previous = work.id, log = work.log;
  await patchTopic(previous, openStamp);
  await openWork(id);
  if (work && log) { work.log = true; drawWork(); }
}
const pendingMine = (k) => k.mine && k.station.state !== 'done';
async function saveAndNext() {
  const order = tasksOf(work.d.topic).map((k) => k.id), from = order.indexOf(work.task), was = work.id;
  if (!await saveEntry()) return;
  const tasks = tasksOf(work.d.topic);
  const later_ = order.slice(from + 1).map((id) => tasks.find((k) => k.id === id)).find((k) => k && pendingMine(k));
  if (later_) { selectTask(later_); work.tab = 'new'; drawWork(); }
  else {
    const list = workOrder();
    const next = list.slice(list.indexOf(was) + 1).find((id) => { const t = data.topics.find((x) => x.id === id); return t && tasksOf(t).some(pendingMine); });
    if (!next) return toast('لا توجد متابعة تالية تنتظرك');
    await goTopic(next);
  }
  const box = document.querySelector('#work .entryform textarea'); if (box) box.focus();
}

/* حالة الجهة: لون ونص معاً */
const waitingObstacle = (o) => o.open && !o.replies.some((r) => !r.cancelled);
function entityState(k) {
  if (k.station.state === 'done') return ['done', 'منجزة'];
  if (k.station.state === 'stuck' || k.obstacles.some(waitingObstacle)) return ['stuck', 'متعثرة'];
  return k.report ? ['active', 'قيد التنفيذ'] : ['none', 'بلا إفادة'];
}
const unitNames = (x) => (x.units || []).map((u) => u.name).join('، ') || x.who;

/* ما سبق إدخاله: يختار بنقرة، ويكتمل أثناء الكتابة */
let suggestSeq = 0;
function sfield(state, key, label, options, props, rows, append) {
  const field = wfield(state, key, label, props, rows), el = field.lastChild;
  const list = (options || []).filter(Boolean);
  if (!rows && list.length) {
    const id = 'sg' + (++suggestSeq); el.setAttribute('list', id);
    field.append(h('datalist', {id}, list.map((v) => h('option', {value: v}))));
  }
  return h('div', {className: 'sfield'}, field, list.length ? h('div', {className: 'suggest', role: 'group', 'aria-label': 'مقترحات ' + label},
    list.map((v) => h('button', {type: 'button', title: v, onclick: () => {
      state[key] = append && state[key].trim() && !state[key].includes(v) ? state[key].trim() + ' ' + v : v;
      el.value = state[key]; el.focus(); }}, v))) : null);
}
function dayChips(state) {
  const back = (n) => { const x = new Date(today() + 'T00:00:00Z'); x.setUTCDate(x.getUTCDate() - n); return x.toISOString().slice(0, 10); };
  const field = wfield(state, 'date', 'التاريخ', {type: 'date'});
  return h('div', {className: 'sfield'}, field, h('div', {className: 'suggest'}, [['اليوم', 0], ['أمس', 1]].map(([name, n]) =>
    h('button', {type: 'button', onclick: () => { state.date = back(n); field.lastChild.value = state.date; }}, name))));
}
const mediumChips = (state) => h('div', {className: 'fieldline'}, h('span', null, 'الوسيلة'),
  chipsRow('الوسيلة', work.d.media.map((m) => [m, m]), state.medium, (v) => { state.medium = v; }));

function sidePanel() {
  const tasks = tasksOf(work.d.topic);
  const groups = {open: tasks.filter((k) => k.station.state !== 'done'), done: tasks.filter((k) => k.station.state === 'done')};
  const order = {stuck: 0, none: 1, active: 2, done: 3};
  const shown = groups[work.group].slice().sort((a, b) => order[entityState(a)[0]] - order[entityState(b)[0]]);
  const pick = (k, focus) => { selectTask(k); drawWork(); if (focus) document.querySelector('#work .entlist .on').focus(); };
  return h('aside', {className: 'card workside'},
    h('div', {className: 'grouptabs', role: 'tablist'}, [['open', 'قيد المتابعة'], ['done', 'المكتملة']].map(([id, name]) =>
      h('button', {type: 'button', role: 'tab', 'aria-selected': String(work.group === id), className: work.group === id ? 'on' : '',
        onclick: () => { work.group = id; if (groups[id].length && !groups[id].some((k) => k.id === work.task)) { selectTask(groups[id][0]); work.group = id; } drawWork(); }},
        name, h('em', null, String(groups[id].length))))),
    h('div', {className: 'entlist', role: 'listbox', 'aria-label': 'الجهات'}, shown.map((x, i) => {
      const [state, name] = entityState(x);
      return h('button', {type: 'button', role: 'option', 'aria-selected': String(x.id === work.task), className: 'improw es-' + state + (x.id === work.task ? ' on' : ''),
        onclick: () => pick(x), onkeydown: (e) => { const to = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : -1; if (!shown[to]) return;
          e.preventDefault(); pick(shown[to], true); }},
        h('b', {title: unitNames(x)}, unitNames(x)),
        h('span', {className: 'esline'}, h('span', {className: 'esbadge'}, name), h('span', {className: 'muted'}, x.who + (typed('e|' + x.id) ? ' · مسودة' : ''))));
    }), shown.length ? null : h('div', {className: 'muted small'}, work.group === 'done' ? 'لم تكتمل جهة بعد.' : tasks.length ? 'اكتملت جميع الجهات.' : 'لم تحدد جهات لهذا الموضوع بعد.')));
}
function newTab(k) {
  if (!(k.mine && work.d.can.report)) return h('div', {className: 'muted'}, 'يسجل الإفادة متابع هذه الجهة: ' + k.who);
  const f = work.entry, sg = work.d.suggest;
  const now = (k.report && k.report.pct) || 0;
  if (f.pct === null) f.pct = now || 25;          // لا تتراجع الحالة بإفادة جديدة، ولو كانت نسبة قديمة (75%)
  if (f.visible === null) f.visible = k.report ? !!k.report.visible : visibleDefault();
  const last = k.reports[k.reports.length - 1];
  return h('div', {className: 'entryform'},
    draftNote('e|' + k.id, () => { work.entry = entryOf(k.id); }),
    sfield(f, 'text', 'إفادة الجهة أو ما تم معها', sg.reports, null, 3, true),
    h('div', {className: 'fieldline'}, h('span', null, 'حالة التنفيذ'), chipsRow('حالة التنفيذ', STATES, f.pct, (v) => { f.pct = v; }), oldState(now), visibleBox(f)),
    h('div', {className: 'cols2'}, sfield(f, 'persons', 'مصدر الإفادة', sg.persons[k.id]), dayChips(f)),
    mediumChips(f),
    sfield(f, 'obstacle', 'عائق (إن وجد)', sg.obstacles),
    work.d.can.attach ? h('div', {className: 'row attachrow'}, h('button', {type: 'button', className: 'mini', onclick: async () => {
      const r = await call('pick_files'); if (!Array.isArray(r)) return;
      workDrafts.forEach((x) => { if (x.attach) x.attach = []; }); f.attach = r; drawWork(); }}, icon('paperclip'), 'إرفاق ملفات بالإفادة'),
      h('span', {className: 'muted small'}, f.attach.join('، '))) : null,
    h('div', {className: 'row savebar'}, h('button', {type: 'button', className: 'pri grow', onclick: saveEntry}, 'حفظ الإفادة (Ctrl+Enter)'),
      h('button', {type: 'button', className: 'nextbtn', title: 'Ctrl+Shift+Enter', onclick: saveAndNext}, 'حفظ والتالية')),
    last ? h('div', {className: 'entry last'}, h('span', {className: 'muted small'}, 'آخر إفادة · ' + [fmt(last.date), last.persons].filter(Boolean).join(' · ')),
      h('div', {title: last.text}, last.text)) : null);
}
function logTab(k) {
  const t = work.d.topic, gone = k.cancelled_reports || [];
  return [
    k.reports.length ? k.reports.slice().reverse().map((r, i) => h('div', {className: 'entry'},
      h('div', {className: 'muted small'}, [fmt(r.date), r.time, r.persons, r.medium].filter(Boolean).join(' · ') + (i === 0 ? ' · الحالية' : '')),
      h('div', null, r.text),
      r.id && k.mine && work.d.can.report ? reportActions(k, r, i === 0) : null)) : h('div', {className: 'muted'}, 'لم يتم الإفادة بعد'),
    gone.length ? h('details', {className: 'gone'}, h('summary', null, 'الملغاة (' + gone.length + ')'),
      gone.map((r) => h('div', {className: 'entry'}, h('div', {className: 'muted small'}, fmt(r.date) + ' · ملغاة: ' + r.reason), h('del', null, r.text)))) : null,
    k.report ? h('button', {type: 'button', className: 'attachbtn', onclick: () => { work.tab = 'files'; drawWork(); }}, icon('paperclip'), 'المرفقات') : null];
}
/* حقل واحد بما أنجز على ضوء التعقيب؛ يكتبه متابع الجهة */
function feedbackBox(k, r) {
  const label = 'التغذية الراجعة بما تم إنجازه', f = r.feedback;
  if (!(k.mine && work.d.can.report) || work.d.topic.state === 'done') return f ? h('div', {className: 'feedback'}, h('b', null, label + ': '), f.text) : h('div', {className: 'muted small'}, 'لم ترد التغذية الراجعة بعد');
  const key = 'f|' + r.id;
  const box = h('textarea', {rows: 3, value: workDrafts.has(key) ? workDrafts.get(key).text : (f ? f.text : ''), 'aria-label': label,
    oninput: (e) => { workDrafts.set(key, {text: e.target.value}); }});
  const save = async () => { if (await call('save_feedback', r.id, box.value)) { workDrafts.delete(key); toast('حُفظت التغذية الراجعة'); await reloadWork(); } };
  return h('div', {className: 'feedback edit'}, h('label', null, label, box),
    h('button', {type: 'button', className: 'mini pri', onclick: save}, f ? 'حفظ التعديل' : 'حفظ التغذية الراجعة'));
}
function replyCodeBox(k, o) {
  if (!k.mine || !work.d.can.report || me.role !== 'FOLLOWUP_MEMBER') return null;
  const codes = codeBoxes(['رمز التعقيب']), text = h('textarea', {rows: 2, 'aria-label': 'نص التعقيب كما بلغك'});
  return h('details', {className: 'codebox'}, h('summary', null, 'إدخال تعقيب بالرمز (قبل وصول الحزمة)'), codes.el,
    h('label', null, 'نص التعقيب كما بلغك', text),
    h('button', {type: 'button', className: 'mini pri', onclick: async () => { if (await call('reply_code', o.id, codes.value(), text.value)) { toast('أضيف التعقيب؛ اكتب التغذية الراجعة'); await reloadWork(); } }}, 'إضافة التعقيب'));
}
const obstacleTab = (k) => k.obstacles.length ? k.obstacles.map((o) => h('div', {className: 'obcard'}, h('b', null, 'عائق: ' + o.text), h('span', {className: 'muted small'}, fmt(o.date)),
  replyCodeBox(k, o),
  o.replies.filter((r) => !r.cancelled).map((r) => h('div', {className: 'reply'}, h('div', null, L('تعقيب المدير') + ' (' + fmt(r.date) + '): ' + r.text), feedbackBox(k, r))),
  waitingObstacle(o) ? h('span', {className: 'tag state-waiting'}, L('بانتظار تعقيب المدير')) : null))
  : h('div', {className: 'muted'}, 'لا عوائق. يسجل العائق مع الإفادة.');
function filesTab(k) {
  const t = work.d.topic, can = work.d.can, ref = can.task, own = !!k && (k.mine || ref);
  const group = (title, files, table, id, canAdd) => fileGroup(title, files, table, id, can.attach && canAdd, can, reloadWork);
  const out = [];
  if (k) {
    if (k.report) out.push(group('مرفقات الإفادة', k.report.files, 'followup_reports', k.report.id, own));
    out.push(group('مرفقات متابعة الجهة', k.files, 'followup_tasks', k.id, own));
    k.obstacles.forEach((o) => { out.push(group('مرفقات العائق: ' + o.text.slice(0, 40), o.files, 'obstacles', o.id, own));
      o.replies.filter((r) => !r.cancelled).forEach((r) => out.push(group(L('مرفقات تعقيب المدير') + ' (' + fmt(r.date) + ')', r.files, 'obstacle_directives', r.id, ref))); });
  }
  t.directives.filter((d) => d.id && !d.cancelled).forEach((d) => out.push(group('مرفقات ' + d.kind + ' ' + fmt(d.date), d.files, 'director_responses', d.id, ref)));
  out.push(group('مرفقات الموضوع', t.files, 'topics', t.id, ref));
  if (t.beneficiaries.length || t.beneficiary_files.length) out.push(group('مرفقات الجهة المستفيدة (' + (t.beneficiaries.map((x) => x.name).join('، ') || '—') + ')', t.beneficiary_files, 'topic_beneficiary', t.id, ref));
  return h('div', {className: 'filestab'}, out);
}
const fileCount = (k) => [...work.d.topic.files, ...work.d.topic.beneficiary_files, ...work.d.topic.directives.flatMap((d) => d.files || []),
  ...(k ? [...k.files, ...(k.report ? k.report.files : []), ...k.obstacles.flatMap((o) => [...o.files, ...o.replies.flatMap((r) => r.files)])] : [])].length;
function mainPanel() {
  const t = work.d.topic, k = tasksOf(t).find((x) => x.id === work.task);
  const latest = t.directives.filter((d) => d.id && !d.cancelled).pop();
  const tabs = [['new', 'إفادة جديدة'], ['log', 'الإفادات', k && k.reports.length], ['obs', 'العوائق', k && k.obstacles.length],
    ['diary', 'اليوميات', work.d.diary.filter((a) => !a.cancelled).length], ['files', 'المرفقات', fileCount(k)]];
  const [state, name] = k ? entityState(k) : ['none', ''];
  const body = work.tab === 'diary' ? diaryTab() : work.tab === 'files' ? filesTab(k) : !k ? h('p', {className: 'muted'}, 'لم تحدد جهات لهذا الموضوع بعد.')
    : work.tab === 'new' ? newTab(k) : work.tab === 'log' ? logTab(k) : obstacleTab(k);
  return h('section', {className: 'card workpane'},
    k ? h('div', {className: 'panehead es-' + state}, h('h3', null, unitNames(k)), h('span', {className: 'esbadge'}, name), h('span', {className: 'muted small'}, 'المتابع: ' + k.who),
      repeats(k.text, [latest && latest.text, t.content, t.name]) ? null : h('span', {className: 'muted small want', title: k.text}, 'المطلوب: ' + k.text)) : null,
    h('div', {className: 'worktabs', role: 'tablist'}, tabs.map(([id, label, count], i) =>
      h('button', {type: 'button', role: 'tab', 'aria-selected': String(work.tab === id), className: work.tab === id ? 'on' : '', title: 'Alt+' + (i + 1),
        onclick: () => { work.tab = id; drawWork(); }}, label, count ? h('em', null, String(count)) : null))),
    h('div', {className: 'panebody tab-' + work.tab}, body));
}
const STATES = [[25, 'بدأ التنفيذ'], [50, 'العمل مستمر'], [100, 'أنجز (نهائية)']];
const oldState = (pct) => pct && !STATES.some(([v]) => v === pct) ? h('div', {className: 'muted small'}, 'الحالية ' + pct + '%، وتبقى ما لم تختر حالة.') : null;
const visibleBox = (state) => h('label', {className: 'inline'},
  h('input', {type: 'checkbox', checked: state.visible, onchange: (e) => { state.visible = e.target.checked; }}), 'ظاهر للموظفين');
function reportActions(k, r, current) {
  const v = {pct: (k.report && k.report.pct) || 0, visible: !!(k.report && k.report.visible)};
  const text = h('textarea', {rows: 3, value: r.text, 'aria-label': 'نص الإفادة'}), why = h('input', {placeholder: 'سبب الإلغاء', 'aria-label': 'سبب إلغاء الإفادة', list: 'reasons'});
  const done = async (ok, msg) => { if (ok) { if (current && !typed('e|' + k.id)) workDrafts.delete('e|' + k.id); work.entry = entryOf(k.id); toast(msg); await reloadWork(); } };
  return h('div', {className: 'row entryops'},
    h('details', null, h('summary', null, 'تعديل'), text,
      current ? [chipsRow('حالة التنفيذ', STATES, v.pct, (x) => { v.pct = x; }), oldState(v.pct), visibleBox(v)] : null,
      h('button', {type: 'button', className: 'mini pri', onclick: async () => done(await call('edit_report', r.id, text.value, current ? v.pct : null, current ? v.visible : null), 'عدلت الإفادة')}, 'حفظ التعديل')),
    h('details', null, h('summary', null, 'إلغاء'), why,
      h('button', {type: 'button', className: 'mini danger', onclick: async () => done(await call('cancel_report', r.id, why.value), 'ألغيت الإفادة')}, 'تأكيد الإلغاء')));
}
function diaryTab() {
  const f = work.diary, tasks = tasksOf(work.d.topic), sg = work.d.suggest;
  const people = [...new Set(sg.diary_persons.concat(work.d.people))];
  return h('div', {className: 'diarygrid'},
    h('div', {className: 'diaryform'},
      draftNote('d|' + work.id, () => { work.diary = draftOf('d|' + work.id, freshDiary); }),
      chipsRow('نوع الإجراء', Object.entries(work.d.kinds), f.kind, (v) => { f.kind = v; }),
      h('div', {className: 'fieldline'}, h('span', null, 'الاتجاه'), chipsRow('الاتجاه', [['OUT', 'صادر'], ['IN', 'وارد'], ['NONE', 'داخلي']], f.direction, (v) => { f.direction = v; })),
      mediumChips(f),
      h('div', {className: 'cols2'}, pickOne(f, 'task_id', 'الجهة', [['', '—']].concat(tasks.map((x) => [x.id, unitNames(x) + ' (' + x.who + ')']))),
        sfield(f, 'persons', 'الأشخاص', people.slice(0, 5))),
      sfield(f, 'content', 'المضمون', sg.notes, null, 2, true),
      h('div', {className: 'cols2'}, dayChips(f), wfield(f, 'time', 'الوقت (الآن إن ترك)', {type: 'time'})),
      h('button', {type: 'button', className: 'pri', onclick: saveDiary}, 'إضافة إلى اليوميات (Ctrl+Enter)')),
    h('div', {className: 'diarylist'}, h('div', {className: 'muted small'}, 'لا تظهر اليوميات في سجل المتابعة العام'),
      work.d.diary.length ? work.d.diary.map((a) => h('div', {className: 'entry' + (a.cancelled ? ' void' : '')},
        h('div', {className: 'muted small'}, [fmt(a.date), a.time, a.label, {IN: 'وارد', OUT: 'صادر'}[a.direction], a.medium, a.by].filter(Boolean).join(' · ')),
        h('div', null, [a.entity, a.persons].filter(Boolean).join(' — ')), a.content ? h('div', null, a.content) : null,
        a.cancelled ? h('div', {className: 'voidnote'}, 'ملغى: ' + a.reason)
          : a.mine ? h('details', null, h('summary', null, 'إلغاء'), h('input', {'aria-label': 'سبب إلغاء الإجراء', placeholder: 'سبب الإلغاء', list: 'reasons'}),
            h('button', {type: 'button', className: 'mini danger', onclick: async (e) => {
              const why = e.target.parentNode.querySelector('input').value;
              if (await call('cancel_action', a.id, why)) await reloadWork(); }}, 'تأكيد')) : null)) : h('div', {className: 'muted'}, 'لا إجراءات بعد.')));
}
function buildWork() {
  const t = work.d.topic;
  const latest = t.directives.filter((d) => d.id && !d.cancelled).pop();
  const title = 'الموضوع ' + t.number + ' / ' + t.date.slice(0, 4) + ' — ' + (t.content || t.name);
  const direct = latest ? latest.kind + ': ' + latest.text : '';
  const back = work.from === 'work' ? 'قائمة المعالجة' : (PAGES[me.role].find((x) => x[0] === work.from) || [, 'السابق'])[1];
  return h('div', {id: 'work', role: 'region', 'aria-label': 'نافذة معالجة الموضوع'},
    h('div', {className: 'workhead'},
      h('div', {className: 'grow'}, h('h2', {title}, title),
        h('div', {className: 'muted small oneline', title: direct}, [t.pretty ? 'الرمز ' + t.pretty : '', fmt(t.date), t.classifications.map((c) => c.name).join('، '), direct].filter(Boolean).join(' · '))),
      h('div', {className: 'topicnav'},
        h('button', {type: 'button', title: 'الموضوع السابق (Alt+PageUp)', 'aria-label': 'الموضوع السابق', disabled: !neighbour(-1), onclick: () => goTopic(neighbour(-1))}, icon('chevron-right')),
        h('button', {type: 'button', title: 'الموضوع التالي (Alt+PageDown)', 'aria-label': 'الموضوع التالي', disabled: !neighbour(1), onclick: () => goTopic(neighbour(1))}, icon('chevron-left'))),
      h('button', {type: 'button', 'aria-pressed': String(!!work.log), onclick: () => { work.log = !work.log; drawWork(); }}, work.log ? 'العودة إلى المعالجة' : 'السجل الزمني'),
      h('button', {type: 'button', className: 'closework', title: 'Esc', onclick: closeWork}, work.from === 'work' ? 'اختيار موضوع آخر' : 'العودة إلى ' + back)),
    work.log ? timelinePanel({topic: work.id}) : h('div', {className: 'workgrid'}, sidePanel(), mainPanel()),
    h('datalist', {id: 'reasons'}, work.d.suggest.reasons.map((v) => h('option', {value: v}))));
}
function drawWork() {
  const old = $('work');
  if (!old) return;
  const keep = [...old.querySelectorAll('.panebody,.entlist,.diarylist')].map((c) => c.scrollTop);
  const box = buildWork();
  old.replaceWith(box);
  box.querySelectorAll('.panebody,.entlist,.diarylist').forEach((c, i) => { c.scrollTop = keep[i] || 0; });
}
addEventListener('keydown', (e) => {
  if (!work || document.querySelector('.viewer') || $('drawer')) return;
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeWork(); }
  else if (e.key === 'Enter' && e.ctrlKey && !work.log) {
    e.preventDefault(); e.stopImmediatePropagation();
    if (document.querySelector('#work .diaryform')) saveDiary(); else if (document.querySelector('#work .entryform')) (e.shiftKey ? saveAndNext : saveEntry)();
  } else if (e.altKey && (e.key === 'PageDown' || e.key === 'PageUp')) {
    e.preventDefault(); goTopic(neighbour(e.key === 'PageDown' ? 1 : -1));
  } else if (e.altKey && !work.log && /^Digit[1-5]$/.test(e.code)) {
    e.preventDefault(); work.tab = ['new', 'log', 'obs', 'diary', 'files'][+e.code.slice(5) - 1]; drawWork();
  }
}, true);

/* ---------- السجل الزمني: قراءة فقط، ببحث وتصفية وطباعة ---------- */
const tl = {q: '', from: '', to: '', user: '', topic: ''};
const tlDay = (d) => d.split('-').reverse().join('-');
const tlClock = (t) => { if (!t) return ''; const [hh, mm] = t.split(':'); return String(+hh % 12 || 12).padStart(2, '0') + ':' + mm + (+hh < 12 ? 'ص' : 'م'); };
function timelinePanel(f) {
  const fixed = f.topic !== undefined && f !== tl;            /* داخل نافذة المعالجة: موضوع واحد */
  const out = h('div', {className: 'tlbody', 'aria-live': 'polite'});
  const users = h('select', {'aria-label': 'الموظف', onchange: (e) => { f.user = e.target.value; load(); }});
  const topics = fixed ? null : h('select', {'aria-label': 'الموضوع', onchange: (e) => { f.topic = e.target.value; load(); }});
  let seq = 0, shown = 150;                                    /* عدد الأسطر المعروضة */
  const options = (select, all, list, current) => { select.replaceChildren(h('option', {value: ''}, all), ...list.map(([id, name]) => h('option', {value: id}, name))); select.value = current || ''; };
  async function load() {
    const mine = ++seq;                                        /* تُهمل نتيجة بحث سبقها أحدث */
    const r = await window.pywebview.api.timeline(f);
    if (mine !== seq) return;
    if (!r.ok) { out.replaceChildren(h('div', {className: 'muted'}, r.error)); return; }
    const d = r.data;
    options(users, 'كل الموظفين', d.users, f.user);
    if (topics) options(topics, 'كل الموضوعات', d.topics, f.topic);
    const total = d.days.reduce((s, day) => s + day.users.reduce((n, u) => n + u.lines.length, 0), 0);
    let left = shown;
    const days = [];
    for (const day of d.days) {
      if (left <= 0) break;
      const users_ = [];
      for (const u of day.users) { if (left <= 0) break; users_.push({name: u.name, lines: u.lines.slice(0, left)}); left -= u.lines.length; }
      days.push({date: day.date, users: users_});
    }
    out.replaceChildren(...(days.length ? days.map((day) => h('section', null, h('h3', null, '— ' + tlDay(day.date) + ' —'),
      day.users.map((u) => h('div', null, h('h4', null, u.name + ':'), h('ul', null, u.lines.map((x) => h('li', null,
        x.time ? h('b', null, tlClock(x.time) + ': ') : null, x.text, fixed || f.topic ? null : h('span', {className: 'muted small'}, ' [موضوع ' + x.topic + ']')))))))) : [h('div', {className: 'muted'}, 'لا يوجد ما يعرض.')]),
      ...(total > shown ? [h('button', {type: 'button', className: 'more', onclick: () => { shown += 300; load(); }}, 'عرض الأقدم (' + shown + ' من ' + total + ' سطراً)')] : []));
  }
  const search = later(() => { shown = 150; load(); });
  const date = (key, label) => h('label', null, label, h('input', {type: 'date', value: f[key] || '', 'aria-label': label, onchange: (e) => { f[key] = e.target.value; load(); }}));
  const bar = h('div', {className: 'tlbar'},
    h('input', {type: 'search', className: 'grow', value: f.q || '', placeholder: 'بحث في السجل…', 'aria-label': 'بحث في السجل الزمني', oninput: (e) => { f.q = e.target.value; search(); }}),
    date('from', 'من'), date('to', 'إلى'), users, topics,
    h('button', {type: 'button', className: 'pri', onclick: async () => { if (await call('print_timeline', f)) toast('فُتحت صفحة الطباعة في المتصفح'); }}, 'طباعة'));
  load();
  return h('div', {className: 'card tlpanel'}, bar, out);
}
function timelineView() { return timelinePanel(tl); }

/* ---------- متابعات خارج المصفوفة: خاصة بصاحبها، لا تدخل السجل العام ولا المزامنة ---------- */
const freshExtEntry = () => ({direction: 'OUT', medium: 'هاتف', entity: '', persons: '', content: '', date: today(), time: ''});
const ext = {owner: '', list: [], open: null, filter: 'open', drafts: new Map(), print: {from: '', to: '', title: '', whole: false, newest: false, content: true, entity: true, persons: true, medium: true}};
const extDirections = [['OUT', 'صادر'], ['IN', 'وارد'], ['NONE', 'داخلي']];
async function extReload() { await refresh(); }
function outsideView() {
  if (ext.owner !== me.name) { ext.owner = me.name; ext.open = null; ext.drafts.clear(); ext.filter = 'open'; }
  const done = (t) => t.percent >= 100;
  const shown = ext.list.filter((t) => done(t) === (ext.filter === 'done'));
  const t = ext.open === 'new' ? null : ext.list.find((x) => x.id === ext.open) || shown[0] || null;
  if (t) ext.open = t.id;
  const key = t ? t.id : 'new';
  if (!ext.drafts.has(key)) ext.drafts.set(key, {title: t ? t.title : '', content: t ? t.content : '', percent: t ? t.percent : 0, entry: freshExtEntry()});
  const f = ext.drafts.get(key), e = f.entry;
  const field = (state, name, label, props, rows) => wfield(state, name, label, props, rows);
  const seg = (id, name) => h('button', {type: 'button', className: 'seg' + (ext.filter === id ? ' on' : ''), onclick: () => { ext.filter = id; ext.open = null; render(); }},
    name, h('em', null, String(ext.list.filter((x) => done(x) === (id === 'done')).length)));
  const side = h('aside', {className: 'card extside'}, h('button', {type: 'button', className: 'pri', onclick: () => { ext.open = 'new'; render(); }}, '＋ موضوع'),
    h('div', {className: 'row'}, seg('open', 'قيد المتابعة'), seg('done', 'المكتملة')),
    shown.length ? shown.map((x) => h('button', {type: 'button', className: 'extitem' + (t && x.id === t.id ? ' on' : ''), onclick: () => { ext.open = x.id; render(); }},
      h('b', null, x.title), h('span', {className: 'muted small'}, x.percent + '% · ' + fmt(x.date)))) : h('div', {className: 'muted small'}, 'لا موضوعات'));
  const saveTopic = async () => {
    const id = await call('outside_save', t ? t.id : null, f.title, f.content, f.percent);
    if (!id) return;
    if (!t) { ext.drafts.delete('new'); ext.open = id; }
    ext.filter = Number(f.percent) >= 100 ? 'done' : 'open'; toast('حُفظ الموضوع'); await extReload();
  };
  const head = h('div', {className: 'card extcard'}, h('h3', null, t ? 'الموضوع' : 'موضوع جديد'),
    field(f, 'title', 'اسم الموضوع'), field(f, 'content', 'المضمون', {}, 2),
    h('div', {className: 'fieldline'}, h('span', null, 'نسبة الإنجاز'), chipsRow('نسبة الإنجاز', [0, 25, 50, 75, 100].map((n) => [n, n === 100 ? 'مكتمل' : n + '%']), Number(f.percent), (v) => { f.percent = v; })),
    h('button', {type: 'button', className: 'pri', onclick: saveTopic}, 'حفظ الموضوع'));
  if (!t) return h('div', {className: 'extpage'}, side, h('div', {className: 'extmain'}, head));
  const addEntry = async () => { if (await call('outside_entry', t.id, e)) { f.entry = freshExtEntry(); toast('أضيفت المتابعة'); await extReload(); } };
  const entry = h('div', {className: 'card extcard'}, h('h3', null, 'متابعة جديدة'),
    h('div', {className: 'fieldline'}, h('span', null, 'الاتجاه'), chipsRow('الاتجاه', extDirections, e.direction, (v) => { e.direction = v; })),
    h('div', {className: 'fieldline'}, h('span', null, 'الوسيلة'), chipsRow('الوسيلة', ['هاتف', 'واتساب', 'مقابلة', 'مذكرة', 'بريد'].map((m) => [m, m]), e.medium, (v) => { e.medium = v; })),
    h('div', {className: 'cols2'},
      h('label', null, 'الجهة', h('input', {value: e.entity, list: 'extentities', 'aria-label': 'الجهة', oninput: (x) => { e.entity = x.target.value; }}),
        h('datalist', {id: 'extentities'}, data.entities.map((x) => h('option', {value: x.name})))),
      field(e, 'persons', 'الأشخاص')),
    field(e, 'content', 'ما تم', {}, 3),
    h('div', {className: 'cols2'}, field(e, 'date', 'التاريخ', {type: 'date'}), field(e, 'time', 'الوقت', {type: 'time'})),
    h('button', {type: 'button', className: 'pri', onclick: addEntry}, 'إضافة المتابعة'));
  const line = (x) => h('div', {className: 'entry'},
    h('div', {className: 'muted small'}, joinDot([fmt(x.date), x.time, (extDirections.find((d) => d[0] === x.direction) || [])[1], x.medium, x.entity, x.persons, x.cancelled ? 'ملغى: ' + x.cancelled : ''])),
    x.cancelled ? h('del', null, x.content) : h('div', null, x.content),
    x.cancelled ? null : h('button', {type: 'button', className: 'mini', onclick: async () => {
      const reason = prompt('سبب الإلغاء'); if (reason && await call('outside_cancel', x.id, reason)) await extReload(); }}, 'إلغاء'));
  const p = ext.print;
  const tick = (name, label) => h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: p[name], onchange: (x) => { p[name] = x.target.checked; }}), label);
  const printBox = h('details', {className: 'card extcard'}, h('summary', null, 'طباعة السجل الزمني'),
    field(p, 'title', 'عنوان الصفحة'),
    h('div', {className: 'cols2'}, field(p, 'from', 'من تاريخ', {type: 'date'}), field(p, 'to', 'إلى تاريخ', {type: 'date'})),
    h('div', {className: 'row extticks'}, tick('whole', 'كل الموضوعات'), tick('newest', 'الأحدث أولاً'), tick('content', 'مضمون الموضوع'), tick('entity', 'الجهة'), tick('persons', 'الأشخاص'), tick('medium', 'الوسيلة')),
    h('button', {type: 'button', className: 'pri', onclick: async () => { const r = await call('outside_print', Object.assign({}, p, {topic: p.whole ? '' : t.id})); if (r) toast('فُتحت صفحة الطباعة'); }}, 'طباعة'));
  return h('div', {className: 'extpage'}, side, h('div', {className: 'extmain'}, head, entry,
    h('div', {className: 'card extcard'}, h('h3', null, 'السجل الزمني (' + t.entries.length + ')'), t.entries.length ? t.entries.map(line) : h('div', {className: 'muted'}, 'لا متابعات بعد')), printBox));
}
