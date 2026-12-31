/* ---------- سجل المتابعة: واجهة العمل الرئيسية ---------- */
const REG_COLS = [
  ['م', 46], ['رقم الموضوع', 118], ['تاريخ الموضوع', 98], ['مضمون الموضوع', 210], ['تصنيف الموضوع', 110],
  ['توجيهات وردود المدير العام', 230], ['تاريخ التوجيه أو الرد', 104], ['مرفقات التوجيهات', 120],
  ['الجهة/الجهات المعنية بالتنفيذ', 190], ['إفادات المعنيين', 230], ['تاريخ الإفادة', 100], ['مصدر الإفادة', 120],
  ['مرفقات الإفادات', 120], ['عوائق التنفيذ', 180], ['متوقف عند', 170], ['تعقيب ورد المدير العام على العائق', 200],
  ['تاريخ التعقيب', 100], ['مرفقات أخرى', 130], ['حالة الإنجاز', 170], ['ملاحظات عامة', 170],
  ['الجهة المستفيدة', 150], ['التغذية الراجعة بما تم إنجازه', 220],
  ['وسيلة الإيصال', 120]];
/* موضع العرض: العمودان المضافان في مكانهما، وتبقى أرقام الأعمدة السابقة (العروض المحفوظة تشير إليها) */
const COL_ORDER = [0, 1, 2, 3, 20, 22, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 21, 17, 18, 19];
const STATE_NAME = {done: 'منجز', stuck: 'متعطل', waiting: 'قيد المتابعة'};
const PAGE_SIZE = 30;
function later(fn, ms = 220) { let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); }; }
const reg = {filter: 'all', q: '', from: '', to: '', basis: 'topic', preset: '', sort: null, asc: true, freeze: true, scroll: [0, 0], focus: null, pinned: new Set(), open: null, form: {}, grid: [], last: null};
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* تفضيل محلي فقط */ } }
};
const regWidths = store.get('gm-reg-widths', {});
const widthOf = (i) => regWidths[i] || REG_COLS[i][1];
const rtlNorm = (s) => String(s || '').replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').toLowerCase();
const joinDot = (list) => list.filter(Boolean).join(' · ');
const tasksOf = (t) => t.directives.flatMap((d) => d.tasks);

/* ---------- القوائم المرجعية: اختيار بالتأشير، إضافة وتصحيح من المكان نفسه ---------- */
function refPicker(kind, items, selected, canManage, onChange) {
  const box = h('div', {className: 'refpick'});
  const title = kind === 'entity' ? 'جهة' : 'تصنيف';
  let q = '', editing = null, draft = '';
  const save = async (name, id) => {
    const rid = await call('ref_save', kind, name, id || null);
    if (!rid) return;
    const hit = items.find((x) => x.id === rid);
    if (hit) hit.name = name.trim(); else { items.push({id: rid, name: name.trim()}); selected.add(rid); }
    editing = null; draft = ''; draw(); if (onChange) onChange();
  };
  const list = h('div', {className: 'reflist'});
  const drawList = () => list.replaceChildren(...items.filter((x) => rtlNorm(x.name).includes(rtlNorm(q))).map((x) => {
    if (editing === x.id) {
      const input = h('input', {value: x.name, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); save(input.value, x.id); } }});
      return h('div', {className: 'refrow'}, input, h('button', {type: 'button', onclick: () => save(input.value, x.id)}, 'حفظ'),
        h('button', {type: 'button', onclick: () => { editing = null; drawList(); }}, 'رجوع'));
    }
    return h('div', {className: 'refrow' + (selected.has(x.id) ? ' sel' : '')},
      h('label', {className: 'grow'}, h('input', {type: 'checkbox', checked: selected.has(x.id), onchange: (e) => {
        e.target.checked ? selected.add(x.id) : selected.delete(x.id); drawList(); if (onChange) onChange(); }}), x.name),
      canManage ? h('button', {type: 'button', className: 'mini', title: 'تصحيح الاسم', 'aria-label': 'تصحيح اسم ' + x.name, onclick: () => { editing = x.id; drawList(); }}, '✎') : null);
  }));
  const draw = () => {
    const find = () => {
      const n = rtlNorm(draft.trim()), hits = items.filter((x) => rtlNorm(x.name).includes(n));
      return items.find((x) => rtlNorm(x.name) === n) || (hits.length === 1 ? hits[0] : null) || (hits.length ? 'many' : null);
    };
    const add = h('input', {value: draft, placeholder: canManage ? 'ابحث، أو اكتب اسماً جديداً ثم Enter' : 'بحث ثم Enter', 'aria-label': 'اسم ' + title + ' جديدة',
      oninput: (e) => { draft = e.target.value; q = draft; drawList(); },
      onkeydown: (e) => {
        if (e.key !== 'Enter' || e.ctrlKey) return;
        e.preventDefault();
        if (!draft.trim()) return;
        const hit = find();
        if (hit === 'many') return;
        if (hit) { selected.add(hit.id); draft = ''; q = ''; add.value = ''; drawList(); if (onChange) onChange(); }
        else if (canManage) { q = ''; save(add.value); }
      }});
    box.replaceChildren(h('div', {className: 'refrow'}, add, canManage ? h('button', {type: 'button', className: 'add-ref', onclick: () => { q = ''; save(add.value); }}, '＋ إضافة') : ''), list);
    drawList();
  };
  draw();
  return box;
}

/* ---------- البيانات المعروضة ---------- */
function mineToAct(station) {
  if (!station || station.state === 'done') return false;
  return station.at === data.can.name
    || (me.role === 'SPECIALIST' && (station.at === 'الحساب المرجعي' || station.at === 'المدير العام'));
}
const searchCache = new WeakMap();
const topicText = (t) => searchCache.get(t) || searchCache.set(t, rtlNorm([t.name, t.content, t.number, t.code, t.pretty, t.notes, t.medium, ...t.beneficiaries.map((x) => x.name), ...t.classifications.map((c) => c.name),
  ...t.directives.flatMap((d) => [d.text, d.number, ...d.tasks.flatMap((k) => [k.text, k.who, k.pretty, ...k.units.map((u) => u.name),
    k.report && k.report.text, ...k.obstacles.flatMap((o) => [o.text, ...o.replies.map((r) => r.text)])])])].join(' '))).get(t);
/* الفترات الجاهزة؛ الأسبوع يبدأ السبت */
const DATE_PRESETS = [['', 'كل التواريخ'], ['today', 'اليوم'], ['yesterday', 'أمس'], ['week', 'هذا الأسبوع'], ['lastweek', 'الأسبوع الماضي'],
  ['month', 'هذا الشهر'], ['lastmonth', 'الشهر الماضي'], ['year', 'هذه السنة'], ['lastyear', 'السنة الماضية']];
function presetRange(id, now = today()) {
  const [y, m, d] = now.split('-').map(Number);
  const iso = (yy, mm, dd) => new Date(Date.UTC(yy, mm - 1, dd)).toISOString().slice(0, 10);
  const saturday = d - (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 1) % 7;
  return {today: [now, now], yesterday: [iso(y, m, d - 1), iso(y, m, d - 1)],
    week: [iso(y, m, saturday), iso(y, m, saturday + 6)], lastweek: [iso(y, m, saturday - 7), iso(y, m, saturday - 1)],
    month: [iso(y, m, 1), iso(y, m + 1, 0)], lastmonth: [iso(y, m - 1, 1), iso(y, m, 0)],
    year: [iso(y, 1, 1), iso(y, 12, 31)], lastyear: [iso(y - 1, 1, 1), iso(y - 1, 12, 31)]}[id] || ['', ''];
}
const datesOf = (t) => reg.basis === 'directive' ? t.directives.filter((d) => d.id && !d.cancelled).map((d) => d.date)
  : reg.basis === 'report' ? tasksOf(t).flatMap((k) => (k.reports || []).map((r) => r.date)) : [t.date];
function inRange(t) {
  if (!reg.from && !reg.to) return true;
  return datesOf(t).some((x) => { const on = String(x || '').slice(0, 10); return on && (!reg.from || on >= reg.from) && (!reg.to || on <= reg.to); });
}
function visibleTopics() {
  const q = rtlNorm(reg.q);
  let list = data.topics.filter((t) => (!reg.only || t.id === reg.only) && inRange(t) && (!q || topicText(t).includes(q)));
  const stations = (t) => [...tasksOf(t).map((k) => k.station), ...t.directives.map((d) => d.station)].filter(Boolean);
  if (reg.filter === 'mine') list = list.filter((t) => stations(t).some(mineToAct) || (t.ready && data.can.close));
  else if (reg.filter !== 'all') list = list.filter((t) => t.state === reg.filter);
  if (reg.sort !== null) {
    list = list.slice().sort((a, b) => cellText(a, a.directives[0], a.directives[0].tasks[0], reg.sort, 0)
      .localeCompare(cellText(b, b.directives[0], b.directives[0].tasks[0], reg.sort, 0), 'ar', {numeric: true}) * (reg.asc ? 1 : -1));
  }
  return list;
}
const TOPIC_COLS = new Set([0, 1, 2, 3, 4, 18, 19, 20, 22]), DIR_COLS = new Set([5, 6, 7]);
const colKind = (c) => TOPIC_COLS.has(c) ? 'topic' : DIR_COLS.has(c) ? 'directive'
  : [9, 10, 12].includes(c) ? 'report' : [13, 15, 16, 21].includes(c) ? 'obstacle' : 'task';
/* مصدر الإفادة كما أدخل في المعالجة، لا اسم المتابع */
const sourcesOf = (k) => k && k.report ? [...new Set((k.reports || []).map((e) => e.persons).filter(Boolean))] : [];
const otherFiles = (k) => k ? [...k.files, ...k.obstacles.flatMap((o) => [...o.files, ...o.replies.flatMap((r) => r.files)])] : [];
const fileNames = (fs) => fs.map((f) => f.name).join('\n');
/* نص الخلية: للتصدير والفرز */
function cellText(t, d, k, c, i) {
  const r = k && k.report, obs = k ? k.obstacles : [], replies = obs.flatMap((o) => o.replies);
  switch (c) {
    case 0: return String(i + 1);
    case 1: return String(t.number || t.pretty || '');
    case 2: return fmt(t.date);
    case 3: return [t.name, t.content].filter(Boolean).join('\n');
    case 4: return t.classifications.map((x) => x.name).join('، ');
    case 5: return d.id ? (d.cancelled ? '[ملغى: ' + d.reason + '] ' : '') + d.kind + (d.number ? ' ' + d.number : '') + ': ' + d.text : '';
    case 6: return fmt(d.date);
    case 7: return fileNames(d.files);
    case 8: return k ? [k.units.map((u) => u.name).join('، '), k.text].filter(Boolean).join('\n') : '';
    case 9: return r ? r.text + ' (' + r.pct + '% · ' + r.status_name + ')' : '';
    case 10: return r ? fmt(r.date) : '';
    case 11: return sourcesOf(k).join('\n');
    case 12: return r ? fileNames(r.files) : '';
    case 13: return obs.map((o) => o.text).join('\n');
    case 14: { const s = k ? k.station : d.station; return s ? (s.at ? L(s.at) + ': ' : '') + L(s.next) : ''; }
    case 15: return replies.map((x) => (x.cancelled ? '[ملغى: ' + x.reason + '] ' : '') + x.text).join('\n');
    case 16: return replies.map((x) => fmt(x.date)).join('\n');
    case 17: return fileNames(otherFiles(k));
    case 18: return STATE_NAME[t.state];
    case 22: return t.medium || '';
    case 20: return [...t.beneficiaries.map((x) => x.name), fileNames(t.beneficiary_files)].filter(Boolean).join('\n');
    case 21: return replies.filter((x) => !x.cancelled && x.feedback).map((x) => x.feedback.text).join('\n');
    default: return t.notes || '';
  }
}

/* ---------- رسم الخلايا ---------- */
/* لا يعاد عرض نص ظاهر في عمود مجاور */
const bare = (s) => rtlNorm(s).replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const repeats = (text, others) => { const x = bare(text); return !x || x === bare('متابعة تنفيذ المطلوب') || others.some((o) => { const y = bare(o); return y && (y === x || (x.length > 15 && y.includes(x))); }); };
const clamped = (text, cls) => h('div', {className: 'clamp' + (cls ? ' ' + cls : ''), title: text},
  String(text || '').split(/\n+/).filter((x) => x.trim()).map((x) => h('span', {className: 'ln'}, x.trim())));
/* من نص المتابعة: ما يزيد على التوجيه الظاهر في عموده فقط */
function extraText(text, others) {
  let rest = String(text || '');
  others.filter(Boolean).forEach((o) => { if (bare(o).length > 8) rest = rest.split(o.trim()).join(' '); });
  rest = rest.replace(/^[\s:\-–—،.]+|[\s:\-–—،]+$/g, '');
  if (repeats(rest, others) || /^(توجيه|التوجيه|المطلوب|تكليف|رد)$/.test(rest.trim())) return '';
  const words = (s) => new Set(bare(s).split(' '));
  const mine = words(rest);
  return others.filter(Boolean).some((o) => { const theirs = words(o), same = [...mine].filter((w) => theirs.has(w)).length;
    return same >= 0.85 * mine.size && same >= 0.85 * theirs.size; }) ? '' : rest;
}
/* يقارن بكل توجيهات الموضوع: قد ينسخ نص أحدها في متابعة تحت آخر */
const taskExtra = (t, k) => extraText(k.text, [...t.directives.map((x) => x.text), t.content, t.name]);
const expandAll = () => store.get('gm-reg-expand', false) === true;
const isExpanded = (id) => expandAll() || reg.focus === id || reg.pinned.has(id);
function applyExpanded() {
  document.querySelectorAll('.reg tr[data-topic]').forEach((tr) => tr.classList.toggle('x', isExpanded(tr.dataset.topic)));
  document.querySelectorAll('.reg .rowtoggle').forEach((b) => { const on = reg.pinned.has(b.dataset.topic); b.textContent = on ? '▴' : '▾'; b.setAttribute('aria-expanded', String(isExpanded(b.dataset.topic))); });
}
const rowToggle = (id) => h('button', {type: 'button', className: 'rowtoggle', 'data-topic': id, title: 'تثبيت التوسيع أو طيه', 'aria-label': 'توسيع الموضوع أو طيه',
  onkeydown: (e) => e.stopPropagation(), onclick: (e) => { e.stopPropagation();
    if (reg.pinned.has(id)) { reg.pinned.delete(id); reg.focus = null; } else reg.pinned.add(id); applyExpanded(); }}, reg.pinned.has(id) ? '▴' : '▾');
function focusTopic(id, td) {          /* الخلية المقصودة تبقى في موضعها حين يطوى ما فوقها */
  if (reg.focus === id) return;
  const wrap = $('regwrap'), before = td.getBoundingClientRect().top;
  reg.focus = id; applyExpanded();
  if (wrap) wrap.scrollTop += td.getBoundingClientRect().top - before;
}
function chips(files) {
  return files.map((f) => h('button', {type: 'button', className: 'chip', title: 'معاينة ' + f.name + (f.description ? ' — ' + f.description : ''),
    onclick: (e) => { e.stopPropagation(); showFile(f); }}, '📎 ' + fileLabel(f)));
}
const workButton = (topic, task) => h('button', {type: 'button', className: 'mini workbtn', title: 'فتح نافذة المعالجة (Shift+Enter)',
  onclick: (e) => { e.stopPropagation(); openWork(topic, task); }, onkeydown: (e) => e.stopPropagation()}, 'معالجة');
const atName = (at) => L(at && at === data.can.name ? 'أنت' : at);   /* للعرض فقط؛ التصدير والفرز بالاسم */
const addHint = (text) => h('span', {className: 'hint'}, text);
function cellView(t, d, k, c, i) {
  const can = data.can, r = k && k.report;
  switch (c) {
    case 3: return [t.content && bare(t.content).startsWith(bare(t.name)) ? clamped(t.content, 'subject') : [h('b', null, t.name), t.content ? clamped(t.content) : null],
      t.files.length ? chips(t.files) : null];
    case 4: return t.classifications.map((x) => h('span', {className: 'tag'}, x.name));
    case 5: { const before = t.directives.slice(0, t.directives.indexOf(d));
      const again = d.id && !d.cancelled && before.some((x) => x.id && !x.cancelled && bare(x.text) === bare(d.text));
      return d.id ? [h('span', {className: 'tag kind'}, d.kind), d.urgent ? h('span', {className: 'tag red'}, 'عاجل') : null,
      d.visible ? null : h('span', {className: 'tag'}, 'محجوب'), d.cancelled ? h('span', {className: 'tag red', title: d.reason}, 'ملغى') : null, again ? h('div', {className: 'muted small', title: d.text}, 'نص التوجيه السابق نفسه') : clamped(d.text, d.cancelled ? 'void' : '')] : (can.directive ? addHint('＋ توجيه') : null); }
    case 7: return d.files.length ? chips(d.files) : null;
    case 8: return k ? [h('div', null, k.units.map((u) => h('span', {className: 'tag unit'}, u.name)), k.urgent ? h('span', {className: 'tag red'}, 'عاجل') : null),
      taskExtra(t, k) ? clamped(taskExtra(t, k), 'muted extra') : null] : (can.task ? addHint('＋ متابعة') : null);
    case 9: return r ? [clamped(r.text), r.pct ? h('div', {className: 'progress'}, h('div', {className: 'bar', title: r.pct + '%'}, h('i', {style: 'width:' + r.pct + '%'})), h('small', null, r.pct + '%')) : null,
      r.status === 'RETURNED' ? h('span', {className: 'tag st-' + r.status}, r.status_name) : null] : (k && k.mine && can.report ? addHint('＋ إفادة') : null);
    case 12: return r && r.files.length ? chips(r.files) : null;
    case 13: return k && k.obstacles.length ? k.obstacles.map((o) => clamped(o.text, 'obstacle' + (o.open ? ' open' : ''))) : null;
    case 14: { const s = k ? k.station : d.station; if (!s) return null;
      return h('div', {className: 'station ' + s.state + (mineToAct(s) ? ' me' : '')}, s.at ? h('b', null, atName(s.at)) : null, h('span', null, s.next)); }
    case 15: { const list = k ? k.obstacles.flatMap((o) => o.replies) : [];
      const open = k && k.obstacles.some((o) => !o.replies.some((x) => !x.cancelled));
      const shown = list.map((x) => h('div', {className: 'clamp' + (x.cancelled ? ' void' : ''), title: x.cancelled ? 'ملغى: ' + x.reason : ''}, x.text));
      if (list.some((x) => !x.cancelled)) return shown;
      return open ? shown.concat(h('span', {className: 'pending'}, can.obstacle_reply ? L('＋ تعقيب المدير') : L('بانتظار تعقيب المدير'))) : shown; }
    case 17: return chips(otherFiles(k));
    case 20: return [t.beneficiaries.map((x) => h('span', {className: 'tag unit'}, x.name)), t.beneficiary_files.length ? chips(t.beneficiary_files) : null];
    case 21: { const list = k ? k.obstacles.flatMap((o) => o.replies).filter((x) => !x.cancelled) : [];
      const done = list.filter((x) => x.feedback).map((x) => h('div', {className: 'clamp', title: x.feedback.text}, x.feedback.text));
      return done.length ? done : list.length ? h('span', {className: 'pending'}, k.mine && data.can.report ? '＋ التغذية الراجعة' : 'بانتظار التغذية الراجعة') : null; }
    case 18: return [h('div', {className: 'stages', title: data.stages.map((n, x) => (t.stages[x] ? '✓ ' : '○ ') + n).join(' ← ')},
        t.stages.map((ok) => h('i', {className: ok ? 'on' : ''}))),
      h('span', {className: 'tag state-' + t.state, title: t.stages.every(Boolean) ? '' : 'المتبقي: ' + data.stages.filter((n, x) => !t.stages[x]).join('، ')},
        t.ready ? 'جاهز للإغلاق' : STATE_NAME[t.state])];
    case 1: return [h('span', {className: 'num'}, cellText(t, d, k, c, i)), workButton(t.id, k && k.id)];
    case 0: return [h('span', null, String(i + 1)), rowToggle(t.id)];
    default: return cellText(t, d, k, c, i);
  }
}

/* ---------- الجدول ---------- */
function freezeOffsets() { let x = 0; return [0, 1, 2, 3].map((i) => { const at = x; x += widthOf(i); return at; }); }
function buildTable() {
  const all = visibleTopics(), topics = all.slice(0, reg.limit || PAGE_SIZE), offs = freezeOffsets();
  const cols = [];                                      /* مفهرسة برقم العمود، وتضاف بترتيب العرض */
  COL_ORDER.forEach((i) => { cols[i] = h('col', {style: 'width:' + widthOf(i) + 'px'}); });
  const table = h('table', {className: 'reg' + (reg.freeze ? ' freeze' : ''), style: 'width:' + REG_COLS.reduce((s, c, i) => s + widthOf(i), 0) + 'px'});
  const head = h('tr', null, COL_ORDER.map((i) => { const name = REG_COLS[i][0];
    const th = h('th', {className: i < 4 ? 'fz' : '', style: i < 4 ? 'right:' + offs[i] + 'px' : '', title: 'انقر للفرز، واسحب الحافة لتغيير العرض',
      onclick: () => { if (reg.sort !== i) { reg.sort = i; reg.asc = true; } else if (reg.asc) reg.asc = false; else reg.sort = null; drawTable(); }},
      L(name), reg.sort === i ? h('span', null, reg.asc ? ' ▲' : ' ▼') : null);
    const grip = h('span', {className: 'grip', onclick: (e) => e.stopPropagation(), ondblclick: () => { delete regWidths[i]; store.set('gm-reg-widths', regWidths); drawTable(); },
      onpointerdown: (e) => {
        e.preventDefault(); const start = e.clientX, w = widthOf(i);
        let moved = false;                     /* النقر دون سحب لا يعيد الرسم، ليعمل النقر المزدوج */
        const move = (ev) => { moved = true; regWidths[i] = Math.round(Math.max(44, Math.min(700, w + start - ev.clientX))); cols[i].style.width = regWidths[i] + 'px';
          table.style.width = REG_COLS.reduce((s, c, x) => s + widthOf(x), 0) + 'px'; };
        const up = () => { removeEventListener('pointermove', move); if (moved) { store.set('gm-reg-widths', regWidths); drawTable(); } };
        addEventListener('pointermove', move); addEventListener('pointerup', up, {once: true});
      }});
    th.append(grip);
    return th;
  }));
  const body = h('tbody');
  reg.grid = [];
  addRows(body, topics, 0, offs, cols);
  table.append(h('colgroup', null, COL_ORDER.map((i) => cols[i])), h('thead', null, head), body);
  reg.more = null;
  if (!topics.length) return h('div', {className: 'empty'}, reg.from && reg.to && reg.from > reg.to ? 'تاريخ البداية بعد تاريخ النهاية.' : data.topics.length ? 'لا نتائج مطابقة للتصفية.' : 'لا موضوعات بعد. ابدأ من زر «موضوع جديد» أو استورد حزمة.');
  if (all.length <= topics.length) return table;
  /* الدفعة التالية تضاف تحت الموجود دون إعادة رسمه */
  let shown = topics.length;
  const more = h('button', {type: 'button', className: 'more'});
  const label = () => { more.textContent = 'عرض المزيد (' + shown + ' من ' + all.length + ' موضوعاً)'; };
  reg.more = () => {
    if (shown >= all.length || !more.isConnected) return;
    addRows(body, all.slice(shown, shown + PAGE_SIZE), shown, offs, cols);
    shown = Math.min(all.length, shown + PAGE_SIZE); reg.limit = shown; label(); markOpen();
    if (shown >= all.length) more.remove();
  };
  more.onclick = () => reg.more();
  label();
  return h('div', null, table, more);
}
function addRows(body, list_, from_, offs, cols) {
  list_.forEach((t, n_) => {
    const ti = from_ + n_;
    const total = t.directives.reduce((s, d) => s + Math.max(1, d.tasks.length), 0);
    let row = 0;
    t.directives.forEach((d) => {
      const list = d.tasks.length ? d.tasks : [null];
      list.forEach((k, ki) => {
        const tr = h('tr', {className: (row === 0 ? 'first ' : '') + (ti % 2 ? 'alt ' : '') + 'st-' + t.state + (isExpanded(t.id) ? ' x' : ''), 'data-topic': t.id}), line = [];
        const above = reg.grid[reg.grid.length - 1];
        COL_ORDER.forEach((c, pos) => {
          const span = TOPIC_COLS.has(c) ? (row === 0 ? total : 0) : DIR_COLS.has(c) ? (ki === 0 ? list.length : 0) : 1;
          if (!span) { line[pos] = above[pos]; return; }
          const kind = colKind(c);
          const key = [t.id, kind === 'topic' ? '' : d.id || 'none', kind === 'topic' || kind === 'directive' ? '' : (k ? k.id : 'none'), c].join('|');
          const open = () => kind === 'report' && k && !k.report && k.mine && data.can.report ? openWork(t.id, k.id)     /* لا إفادة بعد: إلى الإدخال مباشرة */
            : c === 21 && k && k.mine && data.can.report && k.obstacles.some((o) => o.replies.some((x) => !x.cancelled && !x.feedback)) ? openFeedback(t.id, k.id)
            : openDrawer({topic: t.id, dir: d.id, task: k && k.id, kind, key});
          const td = h('td', {rowSpan: span, tabIndex: 0, className: (c < 4 ? 'fz ' : '') + (TOPIC_COLS.has(c) ? 'tc' : DIR_COLS.has(c) ? 'dc' : ''),
            style: c < 4 ? 'right:' + offs[c] + 'px' : '',
            /* نقرة توسع، ونقرتان تفتحان التفاصيل؛ وخانة «＋ إفادة» تبقى بنقرة لأنها تفتح الإدخال لا اللوحة */
            onclick: () => { if (kind === 'report' && k && !k.report && k.mine && data.can.report) openWork(t.id, k.id); else focusTopic(t.id, td); },
            ondblclick: () => { getSelection().removeAllRanges(); open(); },
            onfocus: () => { if (td.matches(':focus-visible')) focusTopic(t.id, td); }, onkeydown: (e) => { if (e.key === 'Enter' && e.shiftKey) { e.preventDefault(); openWork(t.id, k && k.id); } else cellKeys(e, td, open); }},
            h('div', {className: 'cell' + (span > 1 ? ' hold' : '')}, cellView(t, d, k, c, ti)));
          if (c === 0) td.classList.add('edge');
          td.dataset.key = key;
          line[pos] = td; tr.append(td);
        });
        reg.grid.push(line); body.append(tr); row++;
      });
    });
  });
}
async function openFeedback(topic, task) { if (await openWork(topic, task)) { work.tab = 'obs'; drawWork(); } }
function cellKeys(e, td, open) {
  if (e.key === 'Enter') { e.preventDefault(); open(); return; }
  const step = {ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowRight: [0, -1], ArrowLeft: [0, 1]}[e.key];
  if (!step) return;
  e.preventDefault();
  let r = reg.grid.findIndex((l) => l.includes(td)); let c = reg.grid[r].indexOf(td);
  while (reg.grid[r] && reg.grid[r][c] === td) { r += step[0]; c += step[1]; }
  if (reg.grid[r] && reg.grid[r][c]) reg.grid[r][c].focus();
}
function drawTable() {
  const wrap = $('regwrap');
  if (!wrap) return;
  const pos = [wrap.scrollLeft, wrap.scrollTop];
  wrap.replaceChildren(buildTable());
  wrap.scrollLeft = pos[0]; wrap.scrollTop = pos[1];
  markOpen();
}
function markOpen() {
  document.querySelectorAll('.reg td.open').forEach((x) => x.classList.remove('open'));
  if (!reg.open) return;
  const td = [...document.querySelectorAll('.reg td')].find((x) => x.dataset.key === reg.open.key);
  if (td) td.classList.add('open');
}
function sheetView() {
  const can = data.can;
  const count = (f) => f === 'all' ? data.topics.length : f === 'mine'
    ? data.topics.filter((t) => (t.ready && data.can.close) || [...tasksOf(t).map((k) => k.station), ...t.directives.map((d) => d.station)].some((s) => mineToAct(s))).length
    : data.topics.filter((t) => t.state === f).length;
  const bar = h('div', {className: 'regtools'}), redraw = later(drawTable);
  const drawBar = () => bar.replaceChildren(
    ...[['all', 'الكل'], ['mine', 'بانتظاري'], ['stuck', 'متعطل'], ['waiting', 'قيد المتابعة'], ['done', 'منجز']].map(([id, name]) =>
      h('button', {type: 'button', className: 'seg f-' + id + (reg.filter === id ? ' on' : ''), onclick: () => { reg.filter = id; reg.limit = 0; drawBar(); drawTable(); }}, name, h('em', null, String(count(id))))),
    reg.only ? h('button', {type: 'button', className: 'seg on onlyone', onclick: () => { reg.only = null; reg.limit = 0; drawBar(); drawTable(); }}, 'موضوع واحد', icon('x')) : '',
    h('input', {className: 'grow', value: reg.q, placeholder: 'تصفية: موضوع، توجيه، جهة، متابع، رمز…', 'aria-label': 'تصفية السجل', oninput: (e) => { reg.q = e.target.value; reg.limit = 0; redraw(); }}),
    h('button', {type: 'button', className: 'datebtn' + (reg.from || reg.to ? ' on' : ''), 'aria-expanded': String(datesOpen()), onclick: () => { store.set('gm-reg-dates', !datesOpen()); dates.hidden = !datesOpen(); drawBar(); }}, icon('calendar'), 'التاريخ'),
    h('button', {type: 'button', className: 'expandall', onclick: () => { store.set('gm-reg-expand', !expandAll()); reg.pinned.clear(); reg.focus = null; drawBar(); applyExpanded(); }}, icon('list-collapse'), expandAll() ? 'طي الصفوف' : 'توسيع الصفوف'),
    PAGES[me.role].some((x) => x[0] === 'import') ? h('button', {type: 'button', title: 'استيراد Excel', 'aria-label': 'استيراد Excel', onclick: () => go('import')}, icon('file-up'), 'استيراد Excel') : '',
    h('button', {type: 'button', title: 'تصدير Excel', 'aria-label': 'تصدير Excel', onclick: exportRegister}, icon('file-down'), 'تصدير Excel'),
    exportLink(),
    can.topic ? h('button', {type: 'button', className: 'pri', onclick: () => openDrawer({kind: 'newtopic', key: ''})}, '＋ موضوع جديد') : '');
  const period = () => { reg.limit = 0; drawBar(); drawTable(); };
  const preset = h('select', {'aria-label': 'فترة جاهزة', onchange: (e) => { reg.preset = e.target.value; [reg.from, reg.to] = presetRange(reg.preset); from.value = reg.from; to.value = reg.to; period(); }},
    DATE_PRESETS.map(([id, name]) => h('option', {value: id}, name)));
  const bound = (key, label) => h('input', {type: 'date', value: reg[key], 'aria-label': label, onchange: (e) => { reg[key] = e.target.value; reg.preset = ''; preset.value = ''; period(); }});
  const from = bound('from', 'من تاريخ'), to = bound('to', 'إلى تاريخ');
  preset.value = reg.preset;
  const basis = h('select', {'aria-label': 'التاريخ المقصود', onchange: (e) => { reg.basis = e.target.value; period(); }},
    [['topic', 'تاريخ الموضوع'], ['directive', 'تاريخ التوجيه أو الرد'], ['report', 'تاريخ الإفادة']].map(([id, name]) => h('option', {value: id}, name)));
  basis.value = reg.basis;
  const dates = h('div', {className: 'regdates', hidden: !datesOpen()}, h('span', null, 'التاريخ'), basis, preset, h('label', null, 'من', from), h('label', null, 'إلى', to),
    h('button', {type: 'button', onclick: () => { reg.from = reg.to = reg.preset = ''; from.value = to.value = preset.value = ''; period(); }}, 'مسح'),
    h('label', {className: 'inline freeze-toggle'}, h('input', {type: 'checkbox', checked: reg.freeze, onchange: (e) => { reg.freeze = e.target.checked; drawTable(); }}), 'تثبيت الأعمدة'));
  drawBar(); reg.drawBar = drawBar;
  const wrap = h('div', {id: 'regwrap', className: 'regwrap', onscroll: (e) => { const w = e.target; reg.scroll = [w.scrollLeft, w.scrollTop]; if (reg.more && w.scrollHeight - w.scrollTop - w.clientHeight < 600) reg.more(); }}, buildTable());
  setTimeout(() => { wrap.scrollLeft = reg.scroll[0]; wrap.scrollTop = reg.scroll[1]; markOpen(); }, 0);
  return h('section', {className: 'regpage'}, bar, dates, wrap);
}
const datesOpen = () => store.get('gm-reg-dates', false) === true || !!(reg.from || reg.to);
async function exportRegister() {
  const ids = visibleTopics().map((t) => t.id);
  if (!ids.length) return toast('لا يوجد ما يصدر', true);
  const path = await call('export_board_xlsx', ids);
  if (!path) return;
  const info = await call('export_info');
  reg.exported = info && info.folder;
  if (info && info.failed.length) toast('أنشئ الملف، وتعذر إخراج ' + info.failed.length + ' من المرفقات:\n' + info.failed.join('\n'), true);
  else toast('أنشئ الملف' + (info && info.copied ? ' ومعه ' + info.copied + ' من المرفقات' : '') + ':\n' + path);
  if (reg.drawBar) reg.drawBar();
}
const exportLink = () => reg.exported ? h('button', {type: 'button', className: 'exportlink', title: reg.exported,
  onclick: async () => { const r = await call('open_export_folder'); if (typeof r === 'string') toast('مجلد التصدير:\n' + r); }}, icon('folder-open'), 'فتح مجلد التصدير') : '';

/* ---------- المعاينة ---------- */
async function showFile(f) {
  const p = await call('preview', f.id);
  if (!p) return;
  const close = () => box.remove();
  const box = h('div', {className: 'viewer', onclick: (e) => { if (e.target === box) close(); }},
    h('div', {className: 'viewbox'},
      h('div', {className: 'row'}, h('b', {className: 'grow'}, p.name),
        h('button', {type: 'button', className: 'pri', onclick: () => call('open_attachment', f.id)}, 'فتح ببرنامج الجهاز'),
        h('button', {type: 'button', onclick: close}, 'إغلاق')),
      p.data ? h('img', {src: p.data, alt: p.name}) : p.text !== undefined ? h('pre', null, p.text)
        : h('div', {className: 'muted'}, 'لا معاينة داخلية لهذا النوع؛ افتحه ببرنامج الجهاز.')));
  document.body.append(box);
}

/* ---------- لوحة التفاصيل ---------- */
/* ما كتب ولم يحفظ يبقى مسودة لهذا المكان ما دام المستخدم داخلاً */
const drafts = new Map();
const draftKey = (x) => [x.kind, x.topic, x.dir, x.task].join('|');
function keepDraft() { if (reg.open && reg.dirty) drafts.set(draftKey(reg.open), reg.form); reg.dirty = false; }
function closeDrawer() { keepDraft(); const d = $('drawer'); if (d) d.remove(); reg.open = null; reg.form = {}; markOpen(); }
function openDrawer(target) {
  keepDraft();
  const key = draftKey(target);
  reg.open = target; reg.form = drafts.get(key) || {}; reg.restored = reg.dirty = drafts.delete(key);
  markOpen(); drawDrawer();
  if (['newtopic', 'newtask', 'newdirective'].includes(target.kind) || (target.kind === 'directive' && !target.dir) || (target.kind === 'task' && !target.task)) {
    const first = document.querySelector('#drawer .body textarea, #drawer .body input:not([type=checkbox]):not([type=date])'); if (first) first.focus();
  }
}
async function reloadRegister() {
  if (!await loadPage()) return;
  render(); drawDrawer();
}
/* حفظ ثم إعادة قراءة السجل مع البقاء في الموضع نفسه */
async function saved(result, message) {
  if (!result) return false;
  if (result.failed && result.failed.length) toast('تعذر إرفاق: ' + result.failed.join('، '), true); else toast(message || 'تم الحفظ');
  reg.form = {}; reg.dirty = reg.restored = false;
  await reloadRegister();
  return true;
}
const section = (title, ...kids) => h('div', {className: 'sec'}, h('h3', null, title), ...kids);
/* كل بيان في بطاقة: التسمية فوق قيمتها، والقصير منها متجاور */
const WIDE_INFO = new Set(['الاسم', 'المضمون', 'ملاحظات', 'الجهة المستفيدة', 'النص', 'التوجيه', 'المطلوب', 'الإفادة']);
const info = (pairs) => h('dl', null, pairs.filter((p) => p[1]).map(([k, v]) => h('div', {className: 'fact' + (WIDE_INFO.has(k) || String(v).length > 18 ? ' wide' : '')}, h('dt', null, k), h('dd', null, v))));
function input(key, label, initial, rows) {
  if (reg.form[key] === undefined) reg.form[key] = initial || '';
  const el = h(rows ? 'textarea' : 'input', {value: reg.form[key], oninput: (e) => { reg.form[key] = e.target.value; reg.dirty = true; }});
  if (rows) el.rows = rows;
  el.setAttribute('aria-label', label);
  return h('label', null, label, el);
}
function check(key, label, initial) {
  if (reg.form[key] === undefined) reg.form[key] = !!initial;
  return h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: reg.form[key], onchange: (e) => { reg.form[key] = e.target.checked; }}), label);
}
function dateField(key, label, initial) {
  if (reg.form[key] === undefined) reg.form[key] = initial === undefined ? calendarToday : initial;
  return dateInput(reg.form[key], (v) => { reg.form[key] = v; }, label);
}
function filesBlock(files, table, id) {
  return h('div', {className: 'sec'}, fileGroup('المرفقات', files, table, id, data.can.attach, data.can, reloadRegister));
}
function historyBlock(id) {
  const box = h('div', {className: 'history'});
  return section('سجل التغييرات', h('button', {type: 'button', onclick: async () => {
    const list = await call('history', id);
    if (Array.isArray(list)) box.replaceChildren(...(list.length ? list.map((x) => h('div', null, h('b', null, x.what), h('div', {className: 'muted small'}, joinDot([x.at.replace('T', ' ').slice(0, 16), x.by]))))
      : [h('div', {className: 'muted'}, 'لا تغييرات مسجلة')])); }}, 'عرض'), box);
}
const fold = (title, open, build) => h('details', {open}, h('summary', null, title), build());

function directiveForm(t) {
  if (!reg.form.kind) reg.form.kind = 'DIRECTIVE';
  const kinds = h('div', {className: 'kinds'}), fields = h('div', {className: 'stack'});
  const types = [['DIRECTIVE', 'توجيه'], ['REPLY', 'رد'], ['CLARIFICATION', 'إيضاح']].concat(data.can.obstacle_reply ? [['OBSTACLE', 'تعقيب على عائق']] : []);
  const draw = () => {
    kinds.replaceChildren(...types.map(([id, name]) => h('button', {type: 'button', className: 'seg' + (reg.form.kind === id ? ' on' : ''), onclick: () => { reg.form.kind = id; draw(); }}, name)));
    fields.replaceChildren(...[reg.form.kind === 'OBSTACLE' ? obstacleReplyFields(t) : [
      input('dtext', 'نص التوجيه أو الرد', '', 4), dateField('ddate', 'التاريخ'), input('dnum', 'الرقم (اختياري)'),
      check('durgent', 'عاجل'), check('dvisible', 'ظاهر للموظفين', visibleDefault()),
      h('button', {type: 'button', className: 'pri big', onclick: async () => {
        const date = await dateToDb(reg.form.ddate); if (date === undefined) return;
        saved(await call('response', {topic_id: t.id, topic: t.name, content: reg.form.dtext, kind: reg.form.kind, date,
          number: reg.form.dnum, urgent: reg.form.durgent, visible: reg.form.dvisible}), 'حُفظ التوجيه'); }}, 'حفظ التوجيه')]].flat(Infinity).filter(Boolean));
  };
  draw();
  return [kinds, fields];
}
function obstacleReplyFields(t) {
  const list = tasksOf(t).flatMap((k) => k.obstacles.map((o) => ({k, o})));
  if (!list.length) return h('div', {className: 'note'}, 'لا عوائق مسجلة على هذا الموضوع. يسجلها المتابع مع إفادة الجهة، وتصل بحزمته.');
  if (!list.some((x) => x.o.id === reg.form.obstacle)) reg.form.obstacle = (list.find((x) => !x.o.replies.some((r) => !r.cancelled)) || list[0]).o.id;
  return [h('label', null, 'العائق', h('select', {value: reg.form.obstacle, 'aria-label': 'العائق', onchange: (e) => { reg.form.obstacle = e.target.value; }},
      list.map((x) => h('option', {value: x.o.id}, x.k.who + ': ' + x.o.text.slice(0, 80) + (x.o.replies.some((r) => !r.cancelled) ? ' (عليه تعقيب)' : ''))))),
    input('otext', L('تعقيب أو رد المدير العام'), '', 4), dateField('odate', 'تاريخ التعقيب'), check('ovisible', 'ظاهر للموظفين', visibleDefault()),
    h('button', {type: 'button', className: 'pri big', onclick: async () => {
      const date = await dateToDb(reg.form.odate); if (date === undefined) return;
      saved(await call('obstacle_reply', reg.form.obstacle, reg.form.otext, date, reg.form.ovisible), 'سُجل التعقيب على العائق'); }}, 'حفظ التعقيب')];
}
function taskForm(t, d) {
  if (!reg.form.who) { reg.form.who = new Set(); reg.form.units = new Set(); }
  const f = reg.form;
  return [input('ttext', 'المطلوب من المتابع (اختياري)', d && d.id ? d.text : '', 3),
    h('label', null, 'المتابعون'), h('div', {className: 'reflist'}, data.staff.length ? data.staff.map((s) => h('div', {className: 'refrow'},
      h('label', {className: 'grow'}, h('input', {type: 'checkbox', checked: f.who.has(s.id), onchange: (e) => { e.target.checked ? f.who.add(s.id) : f.who.delete(s.id); }}), s.name)))
      : h('div', {className: 'muted'}, 'لا يوجد متابعون. يضيفهم مدير النظام.')),
    h('label', null, 'الجهات المعنية'), refPicker('entity', data.entities, f.units, data.can.refs),
    dateField('tdate', 'تاريخ المتابعة'), dateField('tdue', 'الاستحقاق (اختياري)', defaultDue()), check('turgent', 'عاجل'), check('tvisible', 'ظاهر للموظفين', visibleDefault()),
    h('button', {type: 'button', className: 'pri big', onclick: async () => {
      const issued = await dateToDb(f.tdate), due = await dateToDb(f.tdue); if (issued === undefined || due === undefined) return;
      saved(await call('quick_task', {topic_id: t.id, response_id: d && d.id, text: f.ttext, assignees: [...f.who], units: [...f.units],
        issued_date: issued, due, urgent: f.turgent, visible: f.tvisible}), 'حُفظت المتابعة'); }}, 'حفظ المتابعة')];
}
const taskLabel = (k, d, t) => [k.who, k.units.map((u) => u.name).join('، '), repeats(k.text, [d.text, t.content, t.name]) ? '' : k.text].filter(Boolean).join(' — ');
function reportSection(k, t) {
  const r = k.report, out = [];
  if (r) out.push(info([['الإفادة', r.text], ['نسبة التنفيذ', r.pct + '%'], ['التاريخ', fmt(r.date)], ['مصدر الإفادة', sourcesOf(k).join('، ')], ['المتابع', k.who],
    ['سبب الإعادة', r.status === 'RETURNED' ? r.reason : '']]));
  if (k.mine && data.can.report) out.push(h('button', {type: 'button', className: 'pri openreport', onclick: () => openWork(t.id, k.id)},
    r ? 'إفادة جديدة أو تعديل' : 'تسجيل الإفادة'));
  else if (!r) out.push(h('div', {className: 'muted'}, 'لم ترد إفادة من ' + k.who + ' بعد.'));
  return section('الإفادة', ...out);
}
/* الإلغاء مع سبب: لا حذف؛ يبقى السجل مشطوباً بسببه */
function cancelBox(table, id, title, warning) {
  const key = 'void_' + id;
  return fold(title, false, () => [warning ? h('div', {className: 'note'}, warning) : null, input(key, 'سبب الإلغاء'),
    h('button', {type: 'button', className: 'danger', onclick: async () => {
      if (!(reg.form[key] || '').trim()) return toast('اكتب سبب الإلغاء', true);
      if (!confirm(title + '؟ لا يمكن التراجع عنه.')) return;
      saved(await call('cancel_record', table, id, reg.form[key]), 'تم الإلغاء'); }}, 'تأكيد الإلغاء')].filter(Boolean));
}
function obstacleSection(k) {
  if (!k.obstacles.length) return section('العوائق', h('div', {className: 'muted'}, 'لا عوائق مسجلة'));
  return section(L('العوائق وتعقيب المدير العام'), ...k.obstacles.map((o) => h('div', {className: 'obcard'},
    h('b', null, o.text), h('div', {className: 'muted small'}, joinDot([o.status, fmt(o.date), o.by])), chips(o.files),
    o.replies.map((x) => h('div', {className: 'reply'}, h('div', {className: x.cancelled ? 'void' : ''}, x.text), h('div', {className: 'muted small'}, joinDot([fmt(x.date), x.by, x.placeholder ? 'مدخل بالرمز بانتظار الأصل' : ''])), chips(x.files),
      data.can.directive && x.code && !x.cancelled ? h('div', {className: 'row'}, h('span', {className: 'muted small'}, 'رمز التعقيب'), h('span', {className: 'code', dir: 'ltr'}, x.code), h('button', {type: 'button', className: 'mini', onclick: () => copy(x.code, 'نُسخ الرمز')}, 'نسخ')) : null,
      x.feedback ? h('div', {className: 'feedback'}, h('b', null, 'التغذية الراجعة: '), x.feedback.text) : null,
      x.cancelled ? h('div', {className: 'voidnote'}, joinDot(['ملغى: ' + x.reason, x.cancelled_name])) : null,
      data.can.directive && !x.cancelled ? cancelBox('obstacle_directives', x.id, 'إلغاء التعقيب') : null,
      data.can.attach && !x.cancelled ? h('button', {type: 'button', className: 'mini', onclick: async () => { const z = await call('add_files', 'obstacle_directives', x.id); if (z && (z.added || z.failed.length)) await saved(z, 'أرفق الملف'); }}, '＋ إرفاق') : null)),
    data.can.obstacle_reply ? [input('ob_' + o.id, L('تعقيب أو رد المدير العام'), '', 2),
      h('button', {type: 'button', className: 'pri', onclick: async () => saved(await call('obstacle_reply', o.id, reg.form['ob_' + o.id]), 'سُجل التعقيب')}, 'حفظ التعقيب')] : null)));
}
/* الجهة المستفيدة ومرفقاتها؛ تعدلها صلاحية الموضوع */
function beneficiarySection(t) {
  const can = data.can.topic || data.can.topic_edit;
  if (!can && !t.beneficiaries.length && !t.beneficiary_files.length) return null;
  if (!reg.form.ben) reg.form.ben = new Set(t.beneficiaries.map((x) => x.id));
  return section('الجهة المستفيدة',
    can ? [refPicker('entity', data.entities, reg.form.ben, data.can.refs),
      h('button', {type: 'button', onclick: async () => saved(await call('set_beneficiaries', t.id, [...reg.form.ben]), 'حُفظت الجهة')}, 'حفظ الجهة')]
      : h('div', null, t.beneficiaries.map((x) => h('span', {className: 'tag unit'}, x.name))),
    fileGroup('مرفقات الجهة', t.beneficiary_files, 'topic_beneficiary', t.id, can && data.can.attach, data.can, reloadRegister));
}
function drawDrawer() {
  const target = reg.open;
  if (!target || !data || !data.can || page === 'settings' || page === 'admin') return;
  const old = $('drawer'), keep = old ? old.querySelector('.body').scrollTop : 0;
  if (old) old.remove();
  let title = 'موضوع جديد', content = [], trail = '';
  if (target.kind === 'newtopic') {
    if (!reg.form.ben) { reg.form.ben = new Set(); reg.form.benFiles = []; }
    const picked = h('span', {className: 'muted small'}, reg.form.benFiles.join('، '));
    content = [input('name', 'اسم الموضوع'), input('body', 'مضمون الموضوع', '', 4), dateField('date', 'تاريخ الموضوع'), input('medium', 'وسيلة الإيصال (كيف وصل المطلب)'),
      h('label', null, 'الجهة (المستفيدة من التوجيه، اختياري)'), refPicker('entity', data.entities, reg.form.ben, data.can.refs),
      data.can.attach ? h('div', {className: 'row attachrow'}, h('button', {type: 'button', className: 'mini', onclick: async () => {
        const r = await call('pick_files', 'beneficiary'); if (!Array.isArray(r)) return;
        reg.form.benFiles = r; reg.dirty = true; picked.textContent = r.join('، '); }}, icon('paperclip'), 'مرفقات الجهة'), picked) : null,
      h('button', {type: 'button', className: 'pri big', onclick: async () => {
        const date = await dateToDb(reg.form.date); if (date === undefined) return;
        const r = await call('add_topic', reg.form.name, reg.form.body, date, [...reg.form.ben], reg.form.benFiles.length > 0, reg.form.medium || '');
        if (!r) return;
        const withFiles = reg.form.benFiles.length > 0;
        reg.dirty = false; closeDrawer(); reg.form = {}; await reloadRegister();
        if (withFiles) openDrawer({topic: r.id, kind: 'topic', key: ''});           /* لتسمية المرفقات وترقيمها */
        toast(r.failed.length ? 'حُفظ الموضوع، وتعذر إرفاق: ' + r.failed.join('، ') : 'حُفظ. رمز الموضوع: ' + r.code, r.failed.length > 0); }}, 'حفظ الموضوع')];
  } else if (target.kind === 'newdirective') {
    title = 'توجيه أو رد جديد';
    const formBox = h('div', {className: 'stack'});
    const drawForm = () => { const chosen = data.topics.find((x) => x.id === reg.form.topic_id); formBox.replaceChildren(...(chosen ? directiveForm(chosen) : [])); };
    drawForm();
    content = [topicBox(reg.form, drawForm, false),
      data.can.topic ? h('button', {type: 'button', onclick: () => openDrawer({kind: 'newtopic', key: ''})}, '＋ موضوع جديد') : null, formBox];
  } else {
    const t = data.topics.find((x) => x.id === target.topic);
    if (!t) return closeDrawer();
    const d = t.directives.find((x) => x.id === target.dir) || t.directives[0];
    const k = target.task ? tasksOf(t).find((x) => x.id === target.task) : null;
    trail = t.name;
    const go_ = (kind, extra) => openDrawer(Object.assign({}, target, {kind}, extra || {}));
    if (target.kind === 'topic') {
      title = 'الموضوع';
      if (!reg.form.cls) reg.form.cls = new Set(t.classifications.map((x) => x.id));
      content = [
        info([['الاسم', t.name], ['الجهة المستفيدة', t.beneficiaries.map((x) => x.name).join('، ')], ['وسيلة الإيصال', t.medium], ['المضمون', t.content], ['التاريخ', fmt(t.date)], ['الرقم', t.number], ['الرمز', t.pretty], ['الحالة', t.status], ['ملاحظات', t.notes]]),
        t.pretty ? h('button', {type: 'button', onclick: () => copy(t.pretty, 'نُسخ الرمز')}, 'نسخ رمز الموضوع') : null,
        t.ready && data.can.close ? h('button', {type: 'button', className: 'pri big', onclick: async () => {
          if (confirm('إغلاق الموضوع بوصفه منجزاً؟')) saved(await call('close_topic', t.id), 'أغلق الموضوع'); }}, 'إغلاق الموضوع (منجز)') : null,
        t.state === 'done' && data.can.reopen ? fold('إعادة فتح الموضوع', false, () => [input('reason', 'سبب إعادة الفتح'),
          h('button', {type: 'button', onclick: async () => saved(await call('reopen_topic', t.id, reg.form.reason), 'أعيد فتح الموضوع')}, 'إعادة الفتح')]) : null,
        section('المحطات', h('ol', {className: 'timeline'}, data.stages.map((n, i) => h('li', {className: t.stages[i] ? 'on' : ''}, n)))),
        data.can.directive || data.can.task ? h('div', {className: 'row'},
          data.can.directive ? h('button', {type: 'button', className: 'grow', onclick: () => go_('directive', {dir: null, task: null})}, '＋ توجيه أو رد') : null,
          data.can.task && t.state !== 'done' ? h('button', {type: 'button', className: 'grow', onclick: () => go_('task', {dir: null, task: null})}, '＋ متابعين وجهات') : null) : null,
        data.can.topic || data.can.topic_edit ? section('التصنيف', refPicker('classification', data.classifications, reg.form.cls, data.can.refs),
          h('button', {type: 'button', onclick: async () => saved(await call('set_classifications', t.id, [...reg.form.cls]), 'حُفظ التصنيف')}, 'حفظ التصنيف')) : null,
        beneficiarySection(t),
        filesBlock(t.files, 'topics', t.id),
        data.can.topic_edit || (data.can.topic && t.definition === 'PROVISIONAL') ? fold('تعديل الموضوع', false, () => [
          input('ename', 'اسم الموضوع', t.name), input('ebody', 'المضمون', t.content, 3), input('enotes', 'ملاحظات عامة', t.notes, 2), input('emedium', 'وسيلة الإيصال', t.medium), dateField('edate', 'تاريخ الموضوع', t.date),
          h('button', {type: 'button', className: 'pri', onclick: async () => saved(await call('edit', 'topic', t.id, {name: reg.form.ename, text: reg.form.ebody, notes: reg.form.enotes, medium: reg.form.emedium, date: await dateToDb(reg.form.edate)}))}, 'حفظ التعديل')]) : null,
        historyBlock(t.id)];
    } else if (target.kind === 'directive') {
      title = d.id ? d.kind + ' ' + boss : 'توجيه جديد';
      content = d.id && d.cancelled ? [
        h('div', {className: 'voidnote'}, joinDot(['ملغى: ' + d.reason, d.cancelled_name])),
        h('div', {className: 'quote void'}, d.text), info([['التاريخ', fmt(d.date)], ['الرقم', d.number]]),
        d.tasks.length ? section('متابعاته (ما زالت قائمة)', ...d.tasks.map((x) => h('button', {type: 'button', className: 'linkrow', onclick: () => go_('task', {task: x.id})}, taskLabel(x, d, t)))) : null,
        filesBlock(d.files, 'director_responses', d.id),
        data.can.directive ? fold('＋ تسجيل البديل الصحيح', false, () => directiveForm(t)) : null,
        historyBlock(d.id)]
        : d.id ? [
        h('div', {className: 'quote'}, d.text), info([['التاريخ', fmt(d.date)], ['الرقم', d.number], ['الأولوية', d.urgent ? 'عاجل' : '']]),
        d.tasks.length ? section('متابعاته', ...d.tasks.map((x) => h('button', {type: 'button', className: 'linkrow', onclick: () => go_('task', {task: x.id})}, taskLabel(x, d, t)))) : null,
        data.can.task ? h('button', {type: 'button', className: 'pri', onclick: () => go_('newtask', {task: null})}, '＋ متابعين لهذا التوجيه') : null,
        filesBlock(d.files, 'director_responses', d.id),
        data.can.directive ? fold('تعديل التوجيه', false, () => [input('etext', 'النص', d.text, 4), input('enum', 'الرقم', d.number), check('eurg', 'عاجل', d.urgent), check('evis', 'ظاهر للموظفين', d.visible),
          h('button', {type: 'button', className: 'pri', onclick: async () => saved(await call('edit', 'directive', d.id, {text: reg.form.etext, number: reg.form.enum, urgent: reg.form.eurg, visible: reg.form.evis}))}, 'حفظ التعديل')]) : null,
        data.can.directive ? fold('＋ توجيه أو رد جديد', false, () => directiveForm(t)) : null,
        data.can.directive ? cancelBox('director_responses', d.id, 'إلغاء ' + d.kind,
          d.tasks.length ? 'عليه ' + d.tasks.length + ' من المتابعات، وستبقى قائمة بعد الإلغاء.' : '') : null,
        historyBlock(d.id)]
        : data.can.directive ? directiveForm(t) : [h('div', {className: 'muted'}, 'لا توجيه مسجلاً. يوثقه الحساب المرجعي.')];
    } else if (target.kind === 'newtask' || !k) {
      title = target.kind === 'report' ? 'الإفادة' : 'متابعة جديدة';
      content = data.can.task ? taskForm(t, d) : [h('div', {className: 'muted'}, 'لا متابعة بعد. يحددها الحساب المرجعي.')];
    } else {
      title = {task: 'المتابعة', report: 'الإفادة', obstacle: 'العوائق'}[target.kind];
      const s = k.station;
      const head = [h('div', {className: 'station big ' + s.state}, s.at ? h('b', null, 'متوقف عند: ' + atName(s.at)) : null, h('span', null, (s.at ? 'الإجراء التالي: ' : '') + s.next)),
        info([['التوجيه', d.id ? d.text : ''], ['المطلوب', repeats(k.text, [d.text]) ? '' : k.text], ['المتابع', k.who], ['الجهات', k.units.map((u) => u.name).join('، ')],
          ['تاريخ المتابعة', fmt(k.date)], ['الاستحقاق', fmt(k.due)], ['الحالة', k.status], ['رمز المتابعة', k.pretty]])];
      const more = [filesBlock(k.files, 'followup_tasks', k.id),
        data.can.task && !k.pending ? fold('تعديل المتابعة', false, () => [input('etext', 'المطلوب', k.text, 3), dateField('edue', 'الاستحقاق', fmt(k.due)),
          check('eurg', 'عاجل', k.urgent), check('evis', 'ظاهر للموظفين', k.visible),
          h('button', {type: 'button', className: 'pri', onclick: async () => {
            const due = await dateToDb(reg.form.edue); if (due === undefined) return;
            saved(await call('edit', 'task', k.id, {text: reg.form.etext, due, urgent: reg.form.eurg, visible: reg.form.evis})); }}, 'حفظ التعديل')]) : null,
        data.can.task ? h('button', {type: 'button', onclick: () => go_('newtask', {task: null})}, '＋ متابعة جهة أخرى') : null,
        historyBlock(k.id)];
      if (target.kind === 'report') content = [...head, reportSection(k, t), k.report ? filesBlock(k.report.files, 'followup_reports', k.report.id) : null,
        obstacleSection(k), historyBlock(k.report ? k.report.id : k.id)];
      else if (target.kind === 'obstacle') content = [...head, obstacleSection(k), reportSection(k, t), historyBlock(k.id)];
      else content = [...head, reportSection(k, t), obstacleSection(k), ...more];
    }
  }
  const body = h('div', {className: 'body'});
  if (reg.restored) body.append(h('div', {className: 'note draft'}, 'استعيد ما كتبته ولم تحفظه. ',
    h('button', {type: 'button', className: 'mini', onclick: () => { reg.form = {}; reg.dirty = reg.restored = false; drawDrawer(); }}, 'تجاهل المسودة')));
  body.append(...content.flat(Infinity).filter(Boolean));
  const drawer = h('aside', {id: 'drawer'}, h('div', {className: 'dhead'}, h('div', {className: 'grow'}, h('strong', null, title), h('div', {className: 'muted small'}, trail)),
    target.topic ? h('button', {type: 'button', className: 'pri openwork', onclick: () => openWork(target.topic, target.task)}, 'نافذة المعالجة') : null,
    h('button', {type: 'button', title: 'إغلاق (Esc)', onclick: closeDrawer}, '✕')), body);
  document.body.append(drawer);
  body.scrollTop = keep;
}
addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.ctrlKey) {
    if (page === 'import' && !$('drawer')) { e.preventDefault(); if (imp.step === 4) impCommit(); return; }
    const inside = document.activeElement && document.activeElement.closest('#drawer .sec, #drawer .obcard, #drawer details');
    const btn = $('drawer') ? (inside && inside.querySelector('button.pri')) || document.querySelector('#drawer button.pri.big, #drawer .body>button.pri') : document.querySelector('.qgrid button.pri.big');
    if (btn) { e.preventDefault(); btn.click(); }
    return;
  }
  if (e.key !== 'Escape') return;
  const v = document.querySelector('.viewer');
  if (v) v.remove(); else if ($('drawer')) closeDrawer();
});
