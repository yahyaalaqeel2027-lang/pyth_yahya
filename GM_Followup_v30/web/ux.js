/* ---------- أيقونات، تحميل سريع، لوحة التحكم، والتنقل ---------- */
function icon(name, cls) {
  const t = document.createElement('template');
  t.innerHTML = '<svg class="ic' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (LUCIDE[name] || '') + '</svg>';
  return t.content.firstChild;           /* ثوابت داخل البرنامج، لا بيانات مستخدم */
}
const NAV_ICON = {work: 'clipboard-list', sheet: 'layout-grid', home: 'gauge', quick: 'zap', directives: 'message-square', topics: 'folder', mine: 'user-check',
  outside: 'folder-open', reports: 'chart-column', timeline: 'clock', sync: 'arrow-left-right', settings: 'settings', admin: 'shield-check', import: 'file-up'};

/* البيانات تبقى في الذاكرة، ولا تعاد من القاعدة إلا إن تغيرت */
const cache = {};
async function fetchData(name) {
  const had = cache[name];
  const r = await call('since', name, had ? had.stamp : '');
  if (!r) return undefined;
  if (r.data) cache[name] = {stamp: r.stamp, data: r.data};
  return cache[name].data;
}
const clearCache = () => Object.keys(cache).forEach((k) => delete cache[k]);
/* بعد المعالجة: يستبدل الموضوع المعدل وحده في الذاكرة؛ وما تعذر يعيده التحميل التالي كاملاً */
async function patchTopic(id, openStamp) {
  const c = cache.register;
  if (!c || c.stamp !== openStamp.base) return;
  const r = await call('register_topic', id, c.stamp);
  if (!r || !r.changed) return;
  const i = c.data.topics.findIndex((t) => t.id === id);
  if (i < 0) return;
  if (r.topic) c.data.topics[i] = r.topic; else c.data.topics.splice(i, 1);
  c.stamp = r.stamp;
}

/* ---------- لوحة التحكم ---------- */
function dashboard() {
  const d = data, n = d.totals;
  const toQuick = (filter) => { stateOf('quick').filter = filter; go('quick'); };
  const kpi = (title, value, note, ico, run) => h('button', {type: 'button', className: 'card dash-kpi', onclick: run},
    h('span', {className: 'kico'}, icon(ico)), h('small', null, title), h('b', {className: 'big-num'}, String(value)), h('small', {className: 'muted'}, note));
  const openTopic = (id) => showTopic(id);
  const panel = (title, ico, ...body) => h('div', {className: 'card dash-panel'}, h('h3', null, icon(ico), title), ...body);
  const bars = (list, empty) => {
    const max = Math.max(1, ...list.map((x) => x.open));
    return list.length ? h('div', {className: 'hbars'}, list.map((x) => h('div', {className: 'hbar', title: x.name + ': ' + x.open + ' مفتوحة، منها ' + x.none + ' بلا إفادة'},
      h('span', {className: 'hname'}, x.name),
      h('span', {className: 'htrack'}, h('i', {style: 'width:' + 100 * (x.open - x.none) / max + '%'}), h('i', {className: 'silent', style: 'width:' + 100 * x.none / max + '%'})),
      h('b', null, String(x.open))))) : h('div', {className: 'muted'}, empty);
  };
  const legend = h('div', {className: 'legend'}, h('span', null, h('i'), 'وردت إفادتها'), h('span', null, h('i', {className: 'silent'}), 'بلا إفادة'));
  const total = Math.max(1, n.none + n.answered);
  const has = (p) => PAGES[me.role].some((x) => x[0] === p);
  return h('div', {className: 'dashboard'},
    h('div', {className: 'quickbar'},
      has('quick') ? h('button', {type: 'button', className: 'pri', onclick: () => go('quick')}, icon('zap'), 'متابعة جديدة') : null,
      has('directives') ? h('button', {type: 'button', onclick: async () => { await go('sheet'); openDrawer({kind: 'newdirective', key: ''}); }}, icon('message-square'), 'توجيه أو رد') : null,
      h('button', {type: 'button', onclick: () => go('sheet')}, icon('layout-grid'), 'سجل المتابعة'),
      h('button', {type: 'button', onclick: openPalette}, icon('search'), 'انتقال سريع', h('kbd', null, 'Ctrl K'))),
    kpi('المتابعات المفتوحة', n.open, n.late ? n.late + ' تجاوزت الاستحقاق' : 'ضمن مواعيدها', 'folder', () => toQuick('all')),
    kpi('متابعات عاجلة', n.urgent, 'مفتوحة وعاجلة', 'triangle-alert', () => toQuick('urgent')),
    kpi('بلا إفادة', n.none, Math.round(100 * n.none / total) + '% مما ينتظر الإفادة', 'message-square', () => toQuick('none')),
    kpi('جهات أنجزت', n.done, 'بلغت إفادتها 100%', 'check', () => go('sheet')),
    panel('المفتوح لدى المتابعين', 'users', bars(d.staff, 'لا متابعات مفتوحة.'), d.staff.length ? legend : null),
    panel('المفتوح لدى الجهات', 'building-2', bars(d.entities, 'لا جهات مرتبطة بمتابعات مفتوحة.')),
    panel('تحتاج انتباهاً', 'triangle-alert', d.attention.length ? h('div', {className: 'dlist'}, d.attention.map((x) => h('button', {type: 'button', className: 'drow', onclick: () => openWork(x.topic_id, x.id)},
      h('span', {className: 'tags'}, x.urgent ? h('span', {className: 'tag red'}, 'عاجل') : null, x.silent ? h('span', {className: 'tag'}, 'بلا إفادة') : null),
      h('span', {className: 'grow'}, h('b', null, x.topic), h('span', {className: 'muted small'}, joinDot([x.who, x.due ? 'الاستحقاق ' + fmt(x.due) : '']))))))
      : h('div', {className: 'muted'}, 'لا عاجل ولا متأخر.')),
    panel('أحدث السجلات', 'clock', d.latest.length ? h('div', {className: 'dlist'}, d.latest.map((x) => h('button', {type: 'button', className: 'drow', onclick: () => openTopic(x.topic_id)},
      h('span', {className: 'tags'}, h('span', {className: 'tag'}, x.kind)),
      h('span', {className: 'grow'}, h('b', null, x.text || '—'), h('span', {className: 'muted small'}, joinDot([x.topic, fmt(x.date)])))))) : h('div', {className: 'muted'}, 'لا توجد سجلات بعد.')));
}
/* يفتح السجل مصفى على موضوع واحد */
async function showTopic(id) {
  reg.filter = 'all'; reg.from = reg.to = reg.preset = ''; reg.limit = 0; reg.q = ''; reg.only = id;
  await go('sheet');
}

/* ---------- الانتقال السريع ---------- */
async function openPalette() {
  if (!me || me.role === 'SYSTEM_ADMIN' || $('palette')) return;
  const registerData = cache.register ? cache.register.data : await fetchData('register');
  if (!registerData) return;
  let at = 0, items = [];
  const close = () => box.remove();
  const list = h('div', {className: 'pal-list', role: 'listbox'});
  const run = async (item, inRegister) => {
    close();
    if (item.page) return go(item.page);
    if (inRegister) return showTopic(item.topic.id);
    openWork(item.topic.id);
  };
  const draw = () => {
    const q = rtlNorm(input.value.trim());
    const pages = PAGES[me.role].filter(([, name]) => !q || rtlNorm(name).includes(q)).map(([id, name]) => ({page: id, name}));
    const topics = q ? registerData.topics.filter((t) => topicText(t).includes(q)).slice(0, 12).map((topic) => ({topic})) : [];
    items = topics.concat(pages);
    at = Math.max(0, Math.min(at, items.length - 1));
    list.replaceChildren(...(items.length ? items.map((item, i) => h('button', {type: 'button', role: 'option', 'aria-selected': String(i === at), className: 'pal-item' + (i === at ? ' on' : ''),
      onclick: (e) => run(item, e.shiftKey)},
      icon(item.page ? NAV_ICON[item.page] : 'folder'),
      item.page ? h('span', {className: 'grow'}, item.name) : h('span', {className: 'grow'}, h('b', null, item.topic.name), h('span', {className: 'muted small'}, joinDot([item.topic.number ? 'رقم ' + item.topic.number : '', fmt(item.topic.date), STATE_NAME[item.topic.state]])))))
      : [h('div', {className: 'muted'}, 'لا نتائج.')]));
    const on = list.querySelector('.on'); if (on) on.scrollIntoView({block: 'nearest'});
  };
  const input = h('input', {placeholder: 'اكتب اسم موضوع أو رقمه أو جهة، أو اسم نافذة…', 'aria-label': 'بحث الانتقال السريع', autocomplete: 'off',
    oninput: later(() => { at = 0; draw(); }, 120),
    onkeydown: (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % Math.max(1, items.length); draw(); }
      else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); if (items[at]) run(items[at], e.shiftKey); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    }});
  const box = h('div', {id: 'palette', className: 'viewer', onclick: (e) => { if (e.target === box) close(); }},
    h('div', {className: 'palbox', role: 'dialog', 'aria-label': 'الانتقال السريع'}, input, list,
      h('div', {className: 'muted small'}, 'Enter: نافذة المعالجة · Shift+Enter: في السجل · Esc: إغلاق')));
  document.body.append(box); draw(); input.focus();
}
const SHORTCUTS = [['Ctrl + K', 'الانتقال السريع إلى موضوع أو نافذة'], ['/', 'التصفية في النافذة الحالية'], ['Ctrl + Enter', 'حفظ'],
  ['Ctrl + Shift + Enter', 'حفظ الإفادة والانتقال إلى التالية'], ['Alt + PageDown / PageUp', 'الموضوع التالي / السابق في نافذة المعالجة'],
  ['Alt + 1 … 5', 'تبويبات المعالجة'], ['نقرتان', 'فتح لوحة التفاصيل من السجل'], ['Shift + Enter', 'فتح المعالجة من خلية السجل'], ['Esc', 'إغلاق'], ['?', 'هذه القائمة']];
function showShortcuts() {
  if ($('shortcuts')) return;
  const box = h('div', {id: 'shortcuts', className: 'viewer', onclick: (e) => { if (e.target === box) box.remove(); }},
    h('div', {className: 'palbox'}, h('div', {className: 'row'}, h('b', {className: 'grow'}, 'اختصارات لوحة المفاتيح'), h('button', {type: 'button', onclick: () => box.remove()}, 'إغلاق')),
      h('dl', {className: 'keys'}, SHORTCUTS.map(([k, v]) => [h('dt', null, h('kbd', null, k)), h('dd', null, v)]))));
  document.body.append(box);
}
addEventListener('keydown', (e) => {
  if (!me) return;
  const typing = e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'checkbox';
  const top = $('palette') || $('shortcuts');
  if (e.key === 'Escape' && top) { e.preventDefault(); e.stopImmediatePropagation(); top.remove(); return; }
  if ((e.ctrlKey || e.metaKey) && e.code === 'KeyK') { e.preventDefault(); openPalette(); return; }
  if (typing || e.ctrlKey || e.altKey || top) return;
  if (e.key === '/') {
    const box = document.querySelector('[aria-label="تصفية السجل"],[aria-label="تصفية القائمة"],[aria-label="بحث في السجل الزمني"]') || $('q');
    if (box) { e.preventDefault(); box.focus(); }
  } else if (e.key === '?') { e.preventDefault(); showShortcuts(); }
}, true);
