<script>
/* page tabs: Discussion | Spec. The tab is kept in the link (#spec) so a link can be shared */
(() => {
  const btns = [...document.querySelectorAll('.views button')];
  if (!btns.length) return;
  const show = name => {
    btns.forEach(b => b.setAttribute('aria-selected', String(b.dataset.view === name)));
    document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== 'v-' + name; });
    document.querySelectorAll('.toc[data-view]').forEach(t => { t.hidden = t.dataset.view !== name; });
    window.dispatchEvent(new Event('viewchange'));
  };
  document.querySelectorAll('[data-open-view]').forEach(b => b.addEventListener('click', () => { const t = btns.find(x => x.dataset.view === b.dataset.openView); if (t) t.click(); }));
  btns.forEach(b => b.addEventListener('click', () => {
    show(b.dataset.view);
    try { history.replaceState(null, '', '#' + b.dataset.view); } catch (e) {}
    const top = document.querySelector('.bar'); if (top) window.scrollTo({ top: Math.max(0, top.offsetTop - 8) });
  }));
  const names = btns.map(b => b.dataset.view);
  const fromHash = () => { const h = location.hash.slice(1); if (!h || names.includes(h)) show(names.includes(h) ? h : names[0]); };
  document.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#"]'); if (!a || a.closest('.toc')) return;
    const el = document.getElementById(a.getAttribute('href').slice(1)); if (!el) return;
    e.preventDefault();
    const vw = el.closest('.view'); if (vw && vw.hidden) { const t = btns.find(x => 'v-' + x.dataset.view === vw.id); if (t) t.click(); }
    const bar = document.querySelector('.bar');
    el.style.scrollMarginTop = ((bar ? bar.getBoundingClientRect().height : 0) + 12) + 'px';
    el.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  });
  window.addEventListener('hashchange', fromHash);
  fromHash();
})();
</script>
