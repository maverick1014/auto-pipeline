<script>
/* page tabs: Discussion | Mock. The tab is kept in the link (#mock) so a link can be shared; also the Show changes switch.
   needs: (mock controls: .sp-seg / .sp-cases buttons with data-ver / data-scr / data-case) .sp-views button[data-view], .sp-view#v-<name>, .sp-toc[data-view], [data-open-view], .sp-bar, input[data-sp-show-changes] */
(() => {
  /* mock controls: every .sp-seg / .sp-cases button is pressed one at a time in its group; data-ver goes to the mock view, data-scr shows that screen; then window gets mockchange {key: ver|scr|case, value} */
  document.querySelectorAll('.sp-seg, .sp-cases').forEach(g => {
    const buttons = [...g.querySelectorAll('button')];
    buttons.forEach(b => b.addEventListener('click', () => {
      buttons.forEach(o => o.setAttribute('aria-pressed', String(o === b)));
      const toc = g.closest('.sp-toc'), name = toc && toc.getAttribute('data-view');
      const view = (name && [...document.querySelectorAll('.sp-view')].find(v => v.id === 'v-' + name)) || g.closest('.sp-view');
      const send = (key, value) => window.dispatchEvent(new CustomEvent('mockchange', { detail: { key, value } }));
      if (b.hasAttribute('data-ver')) { const v = b.getAttribute('data-ver'); if (view) view.setAttribute('data-ver', v); send('ver', v); }
      if (b.hasAttribute('data-scr')) {
        const v = b.getAttribute('data-scr');
        if (view) view.querySelectorAll('.sp-mscreen').forEach(s => { s.hidden = s.getAttribute('data-screen') !== v; });
        send('scr', v);
      }
      if (b.hasAttribute('data-case')) send('case', b.getAttribute('data-case'));
    }));
  });
  /* Show changes: unchecked = html.is-plain, which hides the change markers */
  document.querySelectorAll('input[data-sp-show-changes]').forEach(cb => {
    const sw = cb.closest('.sp-switch'); if (sw) sw.classList.add('is-change');
    const apply = () => document.documentElement.classList.toggle('is-plain', !cb.checked);
    cb.addEventListener('change', apply); apply();
  });
  const btns = [...document.querySelectorAll('.sp-views button[data-view]')];
  if (!btns.length) return;
  const show = name => {
    btns.forEach(b => b.setAttribute('aria-selected', String(b.dataset.view === name)));
    document.querySelectorAll('.sp-view').forEach(v => { v.hidden = v.id !== 'v-' + name; });
    document.querySelectorAll('.sp-toc[data-view]').forEach(t => { t.hidden = t.dataset.view !== name; });
    window.dispatchEvent(new Event('viewchange'));
  };
  document.querySelectorAll('[data-open-view]').forEach(b => b.addEventListener('click', () => { const t = btns.find(x => x.dataset.view === b.dataset.openView); if (t) t.click(); }));
  btns.forEach(b => b.addEventListener('click', () => {
    show(b.dataset.view);
    try { history.replaceState(null, '', '#' + b.dataset.view); } catch (e) {}
    const top = document.querySelector('.sp-bar'); if (top) window.scrollTo({ top: Math.max(0, top.offsetTop - 8) });
  }));
  const names = btns.map(b => b.dataset.view);
  const fromHash = () => { const h = location.hash.slice(1); if (!h || names.includes(h)) show(names.includes(h) ? h : names[0]); };
  document.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#"]'); if (!a || a.closest('.sp-toc')) return;
    const el = document.getElementById(a.getAttribute('href').slice(1)); if (!el) return;
    e.preventDefault();
    const vw = el.closest('.sp-view'); if (vw && vw.hidden) { const t = btns.find(x => 'v-' + x.dataset.view === vw.id); if (t) t.click(); }
    const bar = document.querySelector('.sp-bar');
    el.style.scrollMarginTop = ((bar ? bar.getBoundingClientRect().height : 0) + 12) + 'px';
    el.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  });
  window.addEventListener('hashchange', fromHash);
  fromHash();
})();
</script>
