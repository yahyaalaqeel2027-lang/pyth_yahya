/* ---------- المظهر والخطوط، المرفقات، تخصيص التصدير، وشاشة الدخول ---------- */
/* مفتاح اللون: [العنوان, الافتراضي] */
const COLOR_FIELDS = {sidebar: ['الشريط الجانبي', '#172b4d'], accent: ['الأزرار والتمييز', '#168b86'], bg: ['خلفية النوافذ', '#f3f6fa'],
  header: ['الشريط العلوي', '#ffffff'], surface: ['البطاقات والجداول', '#ffffff'], ink: ['النصوص', '#243247'], title: ['العناوين', '#172b4d'], head: ['رؤوس الجداول', '#172b4d']};
const preset = (name, v) => ({name, colors: v ? Object.fromEntries(Object.keys(COLOR_FIELDS).map((k, i) => [k, v.split(' ')[i]])) : {}});
const PRESETS = [preset('الأساسي'),                 /* الشريط، الأزرار، الخلفية، العلوي، البطاقات، النص، العناوين، الرؤوس */
  preset('أزرق رسمي', '#0f2a4a #1d5fa8 #f2f5fa #ffffff #ffffff #1f2d3d #0f2a4a #16406e'),
  preset('أخضر زيتي', '#23351f #4d7c33 #f4f6f0 #ffffff #ffffff #27301f #2e4626 #3a5230'),
  preset('بنفسجي', '#2e2147 #6d4bb0 #f6f4fa #ffffff #ffffff #2b2438 #3d2b63 #463366'),
  preset('عنابي', '#44182a #9b2f4f #faf4f5 #ffffff #ffffff #33232a #5a1f36 #632a40'),
  preset('رملي دافئ', '#4a3b2a #a86b1f #f7f3ea #fffdf8 #fffdf8 #3a2f22 #5b4325 #6a5235'),
  preset('رمادي هادئ', '#2f3742 #56667a #f1f3f5 #ffffff #ffffff #262d36 #2f3742 #46505e'),
  preset('شريط فاتح', '#e8eef6 #1f6f8b #f7f9fc #ffffff #ffffff #243247 #1c3553 #dbe5f1'),
  preset('كحلي وذهبي', '#101c33 #9a7419 #f5f4f0 #ffffff #ffffff #222a38 #101c33 #1c2c4c'),
  preset('بحري', '#073b4c #087e8b #eef7f8 #ffffff #ffffff #16323a #07475a #0b5668'),
  preset('ورقي مريح', '#3b4a3f #5b7a62 #efeadd #f8f4e8 #fbf8ef #33362c #3b4a3f #56665a'),
  preset('عالي الوضوح', '#000000 #0047b3 #ffffff #ffffff #ffffff #000000 #000000 #111111')];
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const lum = (hex) => { const [r, g, b] = rgb(hex).map((x) => { const v = x / 255; return v <= .04 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
const contrast = (a, b) => (Math.max(lum(a), lum(b)) + .05) / (Math.min(lum(a), lum(b)) + .05);
const onColor = (bg) => contrast(bg, '#ffffff') >= contrast(bg, '#172b4d') ? '#ffffff' : '#172b4d';
const parseJson = (text, fallback) => { try { return JSON.parse(text) || fallback; } catch (e) { return fallback; } };

/* يطبق الألوان على المتغيرات؛ الفارغ يعيد التصميم الأصلي */
function paint(colors, theme) {
  const legacy = {green: '#3b8067', purple: '#7555a4', dark: '#64748b'}[theme];      /* إعداد «لون الواجهة» السابق */
  const root = document.documentElement, set = (k, v) => root.style.setProperty(k, v);
  const c = Object.assign(Object.fromEntries(Object.entries(COLOR_FIELDS).map(([k, [, d]]) => [k, d])), legacy ? {accent: legacy} : {}, colors || {});
  Object.entries(c).forEach(([k, v]) => set('--' + k, v));
  set('--navy', c.head);
  ['sidebar', 'accent', 'header', 'head'].forEach((k) => set('--on-' + k, onColor(c[k])));
}

/* ---------- الخطوط ---------- */
const SYSTEM_FONTS = ['Cairo', 'Segoe UI', 'Tahoma', 'Arial', 'Times New Roman', 'Traditional Arabic', 'Simplified Arabic', 'Sakkal Majalla'];
const loadedFonts = new Set();
async function loadFont(name) {
  if (!name || SYSTEM_FONTS.includes(name) || loadedFonts.has(name)) return;
  const r = await window.pywebview.api.font_data(name);           /* خارج قفل الانشغال: قد تعمل مع طلب آخر */
  if (!r.ok || !r.data) return;
  try { const face = new FontFace(name, `url(${r.data})`); document.fonts.add(await face.load()); loadedFonts.add(name); }
  catch (e) { toast('تعذرت قراءة ملف الخط: ' + name, true); }
}
const fontStack = (name) => `'${String(name || 'Cairo').replace(/['\\]/g, '')}', 'Cairo', 'Segoe UI', sans-serif`;

/* ---------- المرفقات ---------- */
const kb = (size) => size >= 1048576 ? (size / 1048576).toFixed(1) + ' م.ب' : Math.max(1, Math.round((size || 0) / 1024)) + ' ك.ب';
const fileLabel = (f) => (f.number ? '[' + f.number + '] ' : '') + f.name;
/* سطر مرفق: معاينة، وتعديل الاسم والرقم والتفاصيل لمن رفعه أو للحساب المرجعي */
function fileRow(f, can, done) {
  const editor = h('div', {className: 'fileedit', hidden: true});
  const open = () => {
    if (!editor.hidden) { editor.hidden = true; return; }
    const name = h('input', {value: f.name, 'aria-label': 'اسم المرفق'}), number = h('input', {value: f.number || '', 'aria-label': 'رقم المرفق'}),
      about = h('textarea', {rows: 2, value: f.description || '', 'aria-label': 'تفاصيل المرفق'});
    const save = async () => { if (await call('edit_attachment', f.id, name.value, number.value, about.value)) { toast('حُفظت بيانات المرفق'); await done(); } };
    editor.replaceChildren(h('div', {className: 'cols2'}, h('label', null, 'اسم المرفق', name), h('label', null, 'رقم المرفق', number)),
      h('label', null, 'تفاصيل المرفق', about), h('button', {type: 'button', className: 'mini pri', onclick: save}, 'حفظ بيانات المرفق'));
    editor.hidden = false; name.focus();
  };
  return h('div', {className: 'filerow'},
    h('div', {className: 'fileline'}, icon('paperclip'), f.number ? h('span', {className: 'tag'}, f.number) : null,
      h('button', {type: 'button', className: 'filename', title: 'معاينة', onclick: () => showFile(f)}, f.name),
      h('span', {className: 'muted small'}, kb(f.size)),
      can.attach && (f.own || can.task) ? h('button', {type: 'button', className: 'mini', title: 'تعديل بيانات المرفق', 'aria-label': 'تعديل بيانات ' + f.name, onclick: open}, icon('pencil'), 'تعديل') : null,
      can.attach && (f.own || can.task) ? h('button', {type: 'button', className: 'mini delfile', title: 'حذف المرفق', 'aria-label': 'حذف ' + f.name, onclick: async () => {
        if (!confirm('حذف المرفق «' + f.name + '»؟')) return;
        if (await call('delete_attachment', f.id)) { toast('حُذف المرفق'); await done(); } }}, icon('trash')) : null),
    f.description ? h('div', {className: 'muted small filedesc'}, f.description) : null, editor);
}
function fileGroup(title, files, table, id, canAdd, can, done) {
  return h('div', {className: 'filegroup'},
    h('div', {className: 'row'}, h('h4', {className: 'grow'}, title + (files.length ? ' (' + files.length + ')' : '')),
      canAdd && id ? h('button', {type: 'button', className: 'mini addfile', 'aria-label': 'إرفاق ملف: ' + title, onclick: async () => {
        const r = await call('add_files', table, id);
        if (!r || !(r.added || r.failed.length)) return;
        if (r.failed.length) toast('تعذر إرفاق: ' + r.failed.join('، '), true); else toast('أرفق الملف');
        await done(); }}, icon('plus'), 'إرفاق ملف') : null),
    files.length ? files.map((f) => fileRow(f, can, done)) : h('div', {className: 'muted small'}, 'لا مرفقات'));
}

/* ---------- أقسام الإعدادات ---------- */
function lookPanel(v, saveBtn, field_) {
  const colors = () => parseJson(v.colors, {});
  const apply = () => { paint(colors(), v.theme); };
  const swatches = h('div', {className: 'presets'}), pickers = h('div', {className: 'colorgrid'});
  const draw = () => {
    const now = colors();
    swatches.replaceChildren(...PRESETS.map((p) => {
      const c = (k) => p.colors[k] || COLOR_FIELDS[k][1], text = Object.keys(p.colors).length ? JSON.stringify(p.colors) : '';
      return h('button', {type: 'button', className: 'preset' + (v.colors === text || JSON.stringify(now) === JSON.stringify(p.colors) ? ' on' : ''), 'aria-label': 'نموذج ' + p.name,
        onclick: () => { v.colors = text; v.theme = 'blue'; apply(); draw(); }},
        h('span', {className: 'sw'}, ['sidebar', 'head', 'accent', 'bg'].map((k) => h('i', {style: 'background:' + c(k)}))), p.name);
    }));
    pickers.replaceChildren(...Object.entries(COLOR_FIELDS).map(([k, [name, base]]) => h('label', {className: 'colorpick'},
      h('input', {type: 'color', value: now[k] || base, 'aria-label': 'لون ' + name, oninput: (e) => {
        v.colors = JSON.stringify(Object.assign(colors(), {[k]: e.target.value})); apply(); warn(); }, onchange: draw}), h('span', null, name))));
    warn();
  };
  const note = h('div', {className: 'note', hidden: true}, 'تنبيه: لون النص قريب من لون الخلفية، وقد تصعب القراءة.');
  const warn = () => { const c = colors(), get = (k) => c[k] || COLOR_FIELDS[k][1]; note.hidden = contrast(get('ink'), get('surface')) >= 4 && contrast(get('ink'), get('bg')) >= 4 && contrast(get('title'), get('bg')) >= 3; };
  const fontSelect = h('select', {'aria-label': 'نوع الخط', onchange: async (e) => { v.font_family = e.target.value; await loadFont(v.font_family); document.body.style.fontFamily = fontStack(v.font_family); }});
  const drawFonts = async () => {
    const r = await window.pywebview.api.fonts(), own = r.ok ? r.data : [];
    const all = [...new Set([...SYSTEM_FONTS, ...own, v.font_family])];
    fontSelect.replaceChildren(...all.map((n) => h('option', {value: n}, own.includes(n) ? n + ' (من مجلد الخطوط)' : n)));
    fontSelect.value = v.font_family;
  };
  draw(); drawFonts();
  return [h('h3', null, 'نماذج جاهزة'), swatches, h('h3', null, 'تخصيص الألوان'), h('div', {className: 'muted small'}, 'يظهر التغيير فوراً، ولا يثبت إلا بالحفظ.'), pickers, note,
    h('h3', null, 'الخط'), h('div', {className: 'cols2'}, h('label', null, 'نوع الخط', fontSelect), field_('font_size', 'حجم الخط', {type: 'number', min: 10, max: 22})),
    h('div', {className: 'row'},
      h('button', {type: 'button', onclick: async () => { const r = await call('add_font'); if (Array.isArray(r) && r.length) { v.font_family = r[0]; await loadFont(r[0]); document.body.style.fontFamily = fontStack(r[0]); await drawFonts(); toast('أضيف الخط'); } }}, icon('plus'), 'إضافة خط'),
      h('button', {type: 'button', onclick: async () => { const r = await call('open_fonts_folder'); if (typeof r === 'string') toast('مجلد الخطوط:\n' + r); await drawFonts(); }}, icon('folder-open'), 'مجلد الخطوط')),
    h('h3', null, 'الحركة'), h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: motionUI.enabled(), onchange: (e) => motionUI.set(e.target.checked)}), 'تفعيل الحركات والانتقالات'),
    h('div', {className: 'muted small'}, 'يطبق فوراً على هذا الجهاز. وتتوقف تلقائياً إذا عطل النظام الرسوم المتحركة.'),
    h('div', {className: 'row'}, saveBtn, h('button', {type: 'button', onclick: () => { v.colors = ''; v.theme = 'blue'; apply(); draw(); }}, 'استعادة الألوان الأصلية'))];
}
function identityPanel(v, saveBtn, field_) {
  const value = h('b', null, v.login_opacity + '%');
  return [field_('institution_name', 'اسم المؤسسة'), field_('manager_title', 'مسمى المدير'),
    h('div', {className: 'muted small'}, 'يظهر في الواجهات والتقارير وملف Excel على هذا الجهاز.'),
    h('h3', null, 'شعار المؤسسة أو صورتها في شاشة الدخول'),
    h('div', {className: 'muted small'}, v.has_image ? 'توجد صورة محفوظة. تظهر خلف شاشة الدخول محتواة كاملة.' : 'لا توجد صورة.'),
    h('div', {className: 'row'},
      h('button', {type: 'button', onclick: async () => { if (await call('pick_image') === true) { v.has_image = true; toast('حُفظت الصورة'); render(); } }}, icon('image'), 'اختيار صورة'),
      v.has_image ? h('button', {type: 'button', onclick: async () => { if (await call('clear_image')) { v.has_image = false; render(); } }}, 'إزالة الصورة') : null),
    h('label', null, 'وضوح صورة الخلفية', h('input', {type: 'range', min: 3, max: 100, value: v.login_opacity, 'aria-label': 'وضوح صورة الخلفية', oninput: (e) => { v.login_opacity = e.target.value; value.textContent = e.target.value + '%'; }})),
    value, saveBtn];
}
/* شعارا الترويسة في الصفوف الثلاثة قبل العنوان؛ يحفظان فور اختيارهما */
const letterRows = (v) => h('div', {className: 'letterhead'}, h('b', null, 'ترويسة ملف Excel'),
  [['center', 'شعار الوسط'], ['right', 'شعار الجهة اليمنى']].map(([slot, name]) => h('div', {className: 'row'},
    h('span', {className: 'grow'}, name + ': ' + (v['letter_' + slot] ? 'محفوظ' : 'لا يوجد')),
    h('button', {type: 'button', 'aria-label': 'اختيار ' + name, onclick: async () => { if (await call('pick_letter', slot) === true) { v['letter_' + slot] = true; toast('حُفظ الشعار'); render(); } }}, icon('image'), 'اختيار'),
    v['letter_' + slot] ? h('button', {type: 'button', 'aria-label': 'إزالة ' + name, onclick: async () => { if (await call('clear_letter', slot)) { v['letter_' + slot] = false; render(); } }}, 'إزالة') : null)),
  h('div', {className: 'muted small'}, 'صورة png أو jpg، ويفضل بخلفية شفافة.'));
function colorRow(v, key, label) {
  const note = h('span', {className: 'muted small'}, v[key] ? '' : 'بلا لون');
  const pick = h('input', {type: 'color', value: v[key] || '#d9e2f3', 'aria-label': label, oninput: (e) => { v[key] = e.target.value; note.textContent = ''; }});
  return h('div', {className: 'row'}, h('span', {className: 'grow'}, label), note, pick,
    h('button', {type: 'button', className: 'mini', 'aria-label': 'بلا لون: ' + label, onclick: () => { v[key] = ''; pick.value = '#d9e2f3'; note.textContent = 'بلا لون'; }}, 'بلا لون'));
}
const xlsxStyle = (v) => h('div', {className: 'letterhead'}, h('b', null, 'ألوان الملف واتجاه العناوين'),
  colorRow(v, 'xlsx_head_color', 'لون صف العناوين'), colorRow(v, 'xlsx_first_color', 'لون العمود الأول'),
  h('label', null, 'اتجاه نص العناوين', h('select', {value: v.xlsx_head_dir || '', 'aria-label': 'اتجاه نص العناوين', onchange: (e) => { v.xlsx_head_dir = e.target.value; }},
    [['', 'أفقي'], ['up', 'رأسي من الأسفل إلى الأعلى'], ['down', 'رأسي من الأعلى إلى الأسفل']].map(([id, name]) => h('option', {value: id}, name)))));
function exportPanel(v, saveBtn, field_) {
  const base = v.xlsx_defaults || [];
  const order = v.xlsx_order || base.map((t, c) => c);
  const plain = () => order.map((c) => ({c, on: true, title: ''}));
  const items = parseJson(v.xlsx_columns, plain());
  order.forEach((c, at) => {                                   /* إعداد محفوظ قبل إضافة أعمدة: تظهر في موضعها */
    if (!items.some((x) => x.c === c)) items.splice(items.findIndex((x) => x.c === order[at - 1]) + 1, 0, {c, on: true, title: ''}); });
  const list = h('div', {className: 'xlsxcols'});
  const keep = () => { v.xlsx_columns = JSON.stringify(items); };
  const move = (i, step) => { const j = i + step; if (j < 0 || j >= items.length) return; [items[i], items[j]] = [items[j], items[i]]; keep(); draw(); };
  const draw = () => list.replaceChildren(...items.map((x, i) => h('div', {className: 'xcol' + (x.on ? '' : ' off')},
    h('input', {type: 'checkbox', checked: x.on, 'aria-label': 'تصدير ' + base[x.c], onchange: (e) => { x.on = e.target.checked; keep(); draw(); }}),
    h('span', {className: 'xname'}, base[x.c]),
    h('input', {value: x.title, placeholder: base[x.c], 'aria-label': 'اسم العمود ' + base[x.c], oninput: (e) => { x.title = e.target.value; keep(); }}),
    h('button', {type: 'button', className: 'mini', title: 'أعلى', 'aria-label': 'تقديم ' + base[x.c], disabled: i === 0, onclick: () => move(i, -1)}, icon('arrow-up')),
    h('button', {type: 'button', className: 'mini', title: 'أسفل', 'aria-label': 'تأخير ' + base[x.c], disabled: i === items.length - 1, onclick: () => move(i, 1)}, icon('arrow-down')))));
  draw();
  return [h('label', {className: 'inline'}, h('input', {type: 'checkbox', checked: v.xlsx_attach !== '0', onchange: (e) => { v.xlsx_attach = e.target.checked ? '1' : '0'; }}),
      'إخراج مرفقات السجلات المصدرة مع الملف في مجلد واحد'), field_('xlsx_title', 'عنوان الملف'), letterRows(v), xlsxStyle(v), h('div', {className: 'muted small'}, 'أشّر على ما يصدر، ورتبه، واكتب اسماً بديلاً إن شئت. الأعلى يظهر أولاً من اليمين.'), list,
    h('div', {className: 'row'}, saveBtn, h('button', {type: 'button', onclick: () => { v.xlsx_columns = ''; items.splice(0, items.length, ...plain()); v.xlsx_title = 'سجل المتابعة العام'; render(); }}, 'استعادة النموذج الأصلي'))];
}

/* ---------- شاشة الدخول ---------- */
async function loginScreen() {
  me = null; work = null;
  const s = await window.pywebview.api.state();
  if (!s.ok) return toast(s.error, true);
  const users = s.data.users || [], brand = s.data.brand || {};
  paint(parseJson(brand.colors, {}), brand.theme);
  await loadFont(brand.font_family);
  document.body.style.fontFamily = fontStack(brand.font_family);
  const last = store.get('gm-last-user', '');
  const who = h('select', {id: 'un', 'aria-label': 'اسم المستخدم', onchange: () => $('pw').focus()}, users.map((u) => h('option', {value: u.username}, u.name)));
  if (users.some((u) => u.username === last)) who.value = last;
  const enter_ = async (e) => {
    e.preventDefault();
    const u = await call('login', who.value, val('pw'));
    if (u) { store.set('gm-last-user', u.username); enter(u); } else { const p = $('pw'); if (p) p.select(); }
  };
  $('app').replaceChildren(h('div', {className: 'login'},
    brand.image ? h('div', {className: 'loginbg', style: `background-image:url(${brand.image});opacity:${(+brand.login_opacity || 15) / 100}`}) : null,
    h('form', {className: 'card logincard', onsubmit: enter_},
      h('div', {className: 'loginmark'}, icon('check')),
      h('h1', null, brand.institution_name || 'متابعة التوجيهات'),
      h('div', {className: 'muted'}, 'متابعة توجيهات وردود المدير العام'),
      h('label', null, 'المستخدم', who),
      h('label', null, 'كلمة المرور', h('input', {id: 'pw', type: 'password', autocomplete: 'off'})),
      h('button', {type: 'submit', className: 'pri big'}, 'دخول'))));
  $('pw').focus();
}
