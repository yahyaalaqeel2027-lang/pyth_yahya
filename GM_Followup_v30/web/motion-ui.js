/* ---------- طبقة الحركة: تراقب الواجهة ولا تغير منطقها. كل حركة اختيارية ولا ينتظرها أي إجراء ---------- */
const motionUI = (() => {
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  let user = true;
  try { user = localStorage.getItem('gm-motion') !== 'off'; } catch (e) { /* التخزين غير متاح */ }
  const on = () => user && !still.matches && typeof Motion !== 'undefined';
  const mark = () => document.documentElement.classList.toggle('nomo', !user || still.matches);
  const set = (value) => { user = value; try { localStorage.setItem('gm-motion', value ? 'on' : 'off'); } catch (e) { /* يبقى للجلسة */ } mark(); };

  /* بعد الحركة تمسح الأنماط: أي transform باق يفسد تثبيت العناصر داخل الحاوية */
  const play = (els, frames, options) => {
    els = (Array.isArray(els) ? els : [els]).filter(Boolean);
    if (!els.length || !on()) return;
    const wipe = () => els.forEach((el) => Object.keys(frames).forEach((k) => { el.style[k] = ''; }));
    Motion.animate(els, frames, options).then(wipe, wipe);
  };
  const quick = {duration: 0.22, ease: [0.22, 1, 0.36, 1]};
  const springy = () => ({type: Motion.spring, visualDuration: 0.28, bounce: 0.12});
  const rise = (els, step = 0.035) => play(els, {opacity: [0, 1], transform: ['translateY(10px)', 'none']},
    {...quick, delay: on() ? Motion.stagger(step) : 0});

  function countUp(el) {
    const end = el.textContent, n = Number(end);
    if (!on() || !/^\d+$/.test(end) || !n) return;
    const t0 = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - t0) / 450);
      if (!el.isConnected || p === 1) { el.textContent = end; return; }
      el.textContent = String(Math.round(n * (1 - (1 - p) ** 3))); requestAnimationFrame(tick);
    };
    el.textContent = '0'; requestAnimationFrame(tick);
  }

  /* دخول الصفحة: الحاويات فقط. صفوف الجداول لا تتحرك مهما كثرت */
  function enterPage(main) {
    const dash = main.querySelector('.dashboard');
    if (dash) {
      rise([...dash.children].slice(0, 12));
      dash.querySelectorAll('.big-num').forEach(countUp);
      play([...dash.querySelectorAll('.htrack i')].slice(0, 40), {transform: ['scaleX(0)', 'scaleX(1)']}, {duration: 0.45, ease: quick.ease, delay: 0.1});
      return;
    }
    if (main.querySelector('.regwrap, .regpage')) { play(main, {opacity: [0.35, 1]}, {duration: 0.16}); return; }
    rise([...main.children].slice(0, 8));
  }

  let shown = '', tab = '', drawerOpen = false, lastToast = '';
  function scan(records) {
    const app = document.getElementById('app'), main = app && app.querySelector('main');
    const key = main && typeof page !== 'undefined' ? page : app && app.querySelector('.center') ? 'login' : '';
    if (key !== shown) {
      shown = key; tab = '';
      if (main) enterPage(main);
      else if (key === 'login') play(app.querySelector('.center .card'), {opacity: [0, 1], transform: ['translateY(14px) scale(.98)', 'none']}, springy());
    }
    /* تبديل تبويب المعالجة أو قسم الإعدادات */
    const cur = main && (main.querySelector('.worktabs .on') || main.querySelector('.setmenu .on'));
    const report = main && main.querySelector('.reports');
    const reportTab = report && report.querySelector('.regtabs .on');
    const name = cur ? cur.textContent.replace(/\d+/g, '') : reportTab ? 'reports:' + reportTab.textContent : '';
    if (name && tab && name !== tab) {
      const pane = main.querySelector('.setpanel') || (reportTab ? report : [...main.querySelector('.worktabs').parentElement.children].filter((x) => !x.matches('.worktabs')).slice(-1));
      play(pane, {opacity: [0, 1], transform: ['translateY(6px)', 'none']}, quick);
    }
    if (name) tab = name;
    const drawer = document.getElementById('drawer');
    if (drawer && !drawerOpen) play(drawer, {opacity: [0, 1], transform: ['translateX(-36px)', 'none']}, springy());
    drawerOpen = !!drawer;
    for (const r of records) for (const el of r.addedNodes) {
      if (el.nodeType !== 1 || !el.matches('.viewer')) continue;
      play(el, {opacity: [0, 1]}, {duration: 0.14});
      play(el.firstElementChild, {transform: ['translateY(12px) scale(.97)', 'none']}, springy());
    }
    const toastBox = document.getElementById('toast'), text = toastBox ? toastBox.textContent : '';
    if (text && text !== lastToast) play(toastBox, {opacity: [0, 1], transform: ['translateY(16px)', 'none']}, springy());
    lastToast = text;
  }
  function start() {
    mark(); still.addEventListener('change', mark);
    new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
    /* فتح الأقسام المطوية: محتواها يظهر بهدوء */
    addEventListener('toggle', (e) => { const d = e.target; if (d.tagName === 'DETAILS' && d.open) play([...d.children].filter((x) => x.tagName !== 'SUMMARY').slice(0, 10), {opacity: [0, 1]}, {duration: 0.2}); }, true);
  }
  start();
  return {set, enabled: () => user};
})();
