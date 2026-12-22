<script>
/* page tabs: Discussion | Mock. The tab is kept in the link (#mock) so a link can be shared; also the Show changes switch.
   needs: .sp-views button[data-view], .sp-view#v-<name>, .sp-toc[data-view], [data-open-view], .sp-bar, input[data-sp-show-changes] */
(() => {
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
