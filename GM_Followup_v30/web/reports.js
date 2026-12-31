/* ---------- التقارير: الأرقام والمخططات من الخلفية، وهذه الواجهة تعرضها وتصفيها ---------- */
const REP_TABS = [['overview', 'المؤشرات والمخططات'], ['details', 'التقارير التفصيلية'], ['group', 'ملخص مجمّع'], ['photos', 'المرفقات المصورة']];
const REP_SECTIONS = [['summary', 'الملخص'], ['charts', 'المخططات'], ['group', 'المجمّع'], ['topics', 'الموضوعات'], ['directives', 'التوجيهات'],
  ['tasks', 'التكليفات'], ['reports', 'الإفادات'], ['obstacles', 'العوائق والتعقيبات']];
const REP_PAGE = 100;
let rep;
function repReset() {
  rep = {filters: {}, group: 'unit', view: 'topics', tab: 'overview', page: 0, sections: new Set(['summary', 'charts', 'group']),
    topics: new Set(), q: '', photos: null, picked: new Set(), order: 'seq', columns: '2'};
}
repReset();
const repFetch = () => call('report_view', rep.filters, rep.group, rep.tab === 'photos' ? 'topics' : rep.view);
function repSet(change, tab) {
  Object.assign(rep.filters, change); Object.keys(rep.filters).forEach((k) => { if (!rep.filters[k]) delete rep.filters[k]; });
  if (tab) rep.tab = tab;
  rep.page = 0; rep.photos = null; refresh();
}
/* من مؤشر أو شريط في مخطط إلى السجلات التي كونته */
function repDrill(key, value) {
  if (key === 'month') {
    const [y, m] = value.split('-').map(Number);
    rep.view = 'topics'; return repSet({from: value + '-01', to: value + '-' + String(new Date(y, m, 0).getDate()).padStart(2, '0')}, 'details');
  }
  if (value === 'غير محدد') return;
  rep.view = key === 'unit' || key === 'follower' ? 'tasks' : 'topics';
  repSet({[key]: value}, 'details');
}
function repFilters() {
  const f = rep.filters, o = data.options;
  const pick = (key, label, list) => h('label', null, label, h('select', {'aria-label': label, value: f[key] || '', onchange: (e) => repSet({[key]: e.target.value})},
    h('option', {value: ''}, 'الكل'), list.map((x) => Array.isArray(x) ? h('option', {value: x[0]}, x[1]) : h('option', {value: x}, x))));
  const input = (key, label, type) => h('label', null, label, h('input', {type, 'aria-label': label, value: f[key] || '', onchange: (e) => repSet({[key]: e.target.value})}));
  const flag = (key, label) => h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: !!f[key], onchange: (e) => repSet({[key]: e.target.checked ? '1' : ''})}), label);
  return h('div', {className: 'card repfilters'},
    h('div', {className: 'repgrid'}, input('from', 'من تاريخ', 'date'), input('to', 'إلى تاريخ', 'date'), input('number', 'رقم الموضوع', 'text'), input('q', 'بحث', 'search'),
      pick('state', 'حالة الموضوع', Object.entries(STATE_NAME)), pick('unit', 'جهة التنفيذ', o.unit), pick('beneficiary', 'الجهة المستفيدة', o.beneficiary),
      pick('classification', 'التصنيف', o.classification), pick('follower', 'المتابع', o.follower), pick('medium', 'وسيلة الإيصال', o.medium), pick('kind', 'نوع التوجيه', o.kind)),
    h('div', {className: 'row'}, flag('urgent', 'العاجل فقط'), flag('late', 'المتأخر فقط'),
      h('span', {className: 'muted small grow'}, data.criteria + ' · ' + data.basis),
      h('button', {type: 'button', className: 'mini', onclick: () => { rep.filters = {}; repSet({}); }}, 'مسح التصفية')));
}
function repExport() {
  const run = async (name, ...more) => { const r = await call(name, rep.filters, rep.group, [...rep.sections], ...more); if (typeof r === 'string') toast('حُفظ الملف:\n' + r); };
  return h('details', {className: 'card repexport'}, h('summary', null, icon('file-up'), 'التصدير والطباعة'),
    h('div', {className: 'row wrap'}, REP_SECTIONS.map(([id, name]) => h('label', {className: 'inline'},
      h('input', {type: 'checkbox', checked: rep.sections.has(id), onchange: (e) => { e.target.checked ? rep.sections.add(id) : rep.sections.delete(id); }}), name))),
    h('div', {className: 'row wrap'}, h('button', {type: 'button', className: 'pri', onclick: () => run('report_excel')}, 'تصدير Excel'),
      h('button', {type: 'button', onclick: () => run('report_print', true)}, 'تصدير PDF'),
      h('button', {type: 'button', onclick: () => run('report_print', false)}, 'معاينة وطباعة')));
}
function repOverview() {
  const prev = data.previous;
  const cards = data.indicators.map((i) => h('button', {type: 'button', className: 'card repkpi k-' + i.key,
    onclick: () => { rep.view = i.view; repSet(i.set || {}, 'details'); }}, h('small', null, i.label), h('b', {className: 'big-num'}, String(i.value)),
    prev ? h('small', {className: 'muted'}, 'السابقة ' + prev.values[i.key] + (i.value === prev.values[i.key] ? '' : ' (' + (i.value > prev.values[i.key] ? '+' : '') + (i.value - prev.values[i.key]) + ')')) : null));
  const charts = data.charts.map((c) => {
    const box = h('div', {className: 'chartbox'});
    box.innerHTML = c.svg;            /* رسم من الخلفية، ونصوصه مهربة هناك */
    box.onclick = (e) => { const g = e.target.closest('[data-k]'); if (g) repDrill(g.dataset.k, g.dataset.v); };
    box.onkeydown = (e) => { if (e.key === 'Enter') box.onclick(e); };
    return h('div', {className: 'card repchart'}, h('h3', null, c.title), box);
  });
  return [h('div', {className: 'repkpis'}, cards), prev ? h('div', {className: 'muted small'}, 'الفترة السابقة المساوية: ' + fmt(prev.from) + ' إلى ' + fmt(prev.to))
    : h('div', {className: 'muted small'}, 'حدد «من» و«إلى» للمقارنة بالفترة السابقة.'),
    charts.length ? h('div', {className: 'repcharts'}, charts) : h('div', {className: 'empty'}, 'لا بيانات مطابقة للتصفية.')];
}
function repTable(table, onRow) {
  const pages = Math.max(1, Math.ceil(table.rows.length / REP_PAGE));
  rep.page = Math.min(rep.page, pages - 1);
  const from = rep.page * REP_PAGE;
  if (!table.rows.length) return h('div', {className: 'empty'}, 'لا سجلات مطابقة.');
  const step = (d) => () => { rep.page += d; render(); };
  return h('div', {className: 'card'}, h('div', {className: 'reptable'}, h('table', null, h('thead', null, h('tr', null, table.columns.map((c) => h('th', null, c)))),
    h('tbody', null, table.rows.slice(from, from + REP_PAGE).map((row, i) => h('tr', onRow ? {tabIndex: 0, className: 'go', onclick: () => onRow(from + i), onkeydown: (e) => { if (e.key === 'Enter') onRow(from + i); }} : null,
      row.map((v) => h('td', null, h('div', {className: 'clip', title: String(v)}, String(v))))))))),
    h('div', {className: 'row'}, h('span', {className: 'muted small grow'}, table.rows.length + ' سجل · صفحة ' + (rep.page + 1) + ' من ' + pages),
      h('button', {type: 'button', className: 'mini', disabled: rep.page === 0, onclick: step(-1)}, 'السابق'),
      h('button', {type: 'button', className: 'mini', disabled: rep.page >= pages - 1, onclick: step(1)}, 'التالي')));
}
function repDetails() {
  return [h('div', {className: 'regtools'}, data.views.map(([key, title, n]) => h('button', {type: 'button', className: 'seg' + (rep.view === key ? ' on' : ''),
    onclick: () => { rep.view = key; rep.page = 0; refresh(); }}, title, h('em', null, String(n))))),
    h('div', {className: 'muted small'}, 'اضغط الصف لفتح الموضوع في السجل.'),
    repTable(data.table, (i) => showTopic(data.table.ids[i]))];
}
function repGroup() {
  const key = rep.group;
  return [h('label', {className: 'repby'}, 'التجميع حسب', h('select', {'aria-label': 'التجميع حسب', value: key, onchange: (e) => { rep.group = e.target.value; rep.page = 0; refresh(); }},
    Object.entries(data.groups).map(([id, name]) => h('option', {value: id}, name)))),
    ['unit', 'beneficiary', 'classification', 'follower'].includes(key) ? h('div', {className: 'muted small'}, 'الموضوع المرتبط بأكثر من قيمة يظهر في كل منها، فقد يزيد مجموع الصفوف على الإجمالي.') : null,
    repTable(data.group, ['unit', 'beneficiary', 'classification', 'follower', 'medium', 'state', 'month'].includes(key) ? (i) => {
      const name = data.group.rows[i][0];
      repDrill(key, key === 'state' ? Object.keys(STATE_NAME).find((k) => STATE_NAME[k] === name) : name);
    } : null)];
}
function repPhotos() {
  const t = data.table, list = h('div', {className: 'pklist'}), count = h('span', {className: 'muted small'});
  const shown = () => t.ids.map((id, i) => ({id, number: t.rows[i][0], name: t.rows[i][2]})).filter((x) => !rep.q || rtlNorm(x.number + ' ' + x.name).includes(rtlNorm(rep.q)));
  const drop = () => { if (rep.photos) { rep.photos = null; render(); } };
  const fill = () => {
    const rows = shown(); count.textContent = 'المختار: ' + rep.topics.size + ' من ' + rows.length;
    list.replaceChildren(...rows.slice(0, 200).map((x) => h('label', {className: 'inline'},
      h('input', {type: 'checkbox', checked: rep.topics.has(x.id), onchange: (e) => { e.target.checked ? rep.topics.add(x.id) : rep.topics.delete(x.id); count.textContent = 'المختار: ' + rep.topics.size + ' من ' + rows.length; drop(); }}),
      (x.number || '—') + ' · ' + x.name)));
  };
  fill();
  const chooser = h('div', {className: 'card stack'}, h('h3', null, '1. اختر الموضوعات'),
    h('input', {type: 'search', placeholder: 'بحث في الموضوعات', 'aria-label': 'بحث موضوعات الصور', value: rep.q, oninput: (e) => { rep.q = e.target.value; fill(); }}),
    h('div', {className: 'row wrap'}, h('button', {type: 'button', className: 'mini', onclick: () => { shown().forEach((x) => rep.topics.add(x.id)); drop(); fill(); }}, 'تحديد المعروض'),
      h('button', {type: 'button', className: 'mini', onclick: () => { rep.topics.clear(); rep.photos = null; render(); }}, 'إلغاء التحديد'), count), list,
    h('button', {type: 'button', className: 'pri', onclick: async () => {
      if (!rep.topics.size) return toast('اختر موضوعاً على الأقل', true);
      const r = await call('report_photos', [...rep.topics]);
      if (r) { rep.photos = Array.isArray(r) ? r : []; rep.picked = new Set(rep.photos.flatMap((g) => g.items.map((f) => f.id))); render(); }
    }}, 'عرض المرفقات المصورة'));
  if (!rep.photos) return [chooser];
  if (!rep.photos.length) return [chooser, h('div', {className: 'empty'}, 'لا مرفقات مصورة ظاهرة لك في الموضوعات المختارة.')];
  const total = h('b', null, ''), sum = () => { total.textContent = 'الصور المختارة: ' + rep.picked.size; };
  sum();
  const choose = (key, label, options) => h('label', null, label, h('select', {'aria-label': label, value: rep[key], onchange: (e) => { rep[key] = e.target.value; }}, options.map(([id, n]) => h('option', {value: id}, n))));
  const print = async (pdf) => {
    const r = await call('report_photos_print', [...rep.topics], [...rep.picked], {order: rep.order, columns: rep.columns, pdf});
    if (r && r.path) toast('حُفظ الملف (' + r.count + ' صورة):\n' + r.path + (r.broken.length ? '\nتعذر: ' + r.broken.join('، ') : ''), r.broken.length > 0);
  };
  return [chooser, h('div', {className: 'card stack'}, h('h3', null, '2. اختر الصور'),
    h('div', {className: 'pklist tall'}, rep.photos.map((g) => h('div', null, h('b', null, 'الموضوع ' + (g.number || '—') + ': ' + g.name), g.items.map((f) => h('div', {className: 'row'},
      h('label', {className: 'inline grow'}, h('input', {type: 'checkbox', checked: rep.picked.has(f.id), onchange: (e) => { e.target.checked ? rep.picked.add(f.id) : rep.picked.delete(f.id); sum(); }}),
        (f.number !== '' ? 'رقم ' + f.number + ' · ' : '') + f.name + ' · ' + f.place),
      h('button', {type: 'button', className: 'mini', onclick: () => showFile(f)}, 'عرض'))))),
    ), total,
    h('div', {className: 'repgrid'}, choose('order', 'ترتيب الصور', [['seq', 'تسلسل السجل'], ['number', 'رقم المرفق'], ['date', 'تاريخ الإضافة'], ['name', 'الاسم']]),
      choose('columns', 'صور في الصف', [['1', '1'], ['2', '2'], ['3', '3']])),
    h('div', {className: 'row wrap'}, h('button', {type: 'button', className: 'pri', onclick: () => print(true)}, 'تصدير PDF'),
      h('button', {type: 'button', onclick: () => print(false)}, 'معاينة وطباعة')))];
}
function reportsView() {
  return h('div', {className: 'reports'}, repFilters(),
    h('div', {className: 'regtabs', role: 'navigation', 'aria-label': 'عروض التقارير'}, REP_TABS.map(([id, name]) =>
      h('button', {type: 'button', className: rep.tab === id ? 'on' : '', onclick: () => { rep.tab = id; rep.page = 0; refresh(); }}, name))),
    rep.tab === 'photos' ? null : repExport(),
    ...(rep.tab === 'overview' ? repOverview() : rep.tab === 'details' ? repDetails() : rep.tab === 'group' ? repGroup() : repPhotos()));
}
