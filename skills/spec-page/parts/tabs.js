<script>
/* sticky section tabs: click scrolls the section to just under the bar; the tab of the section in view is lit.
   needs: .sp-bar > .sp-toc > a (lit: is-on + aria-current); sets --sp-bar-h on <html>; centres a wide .sp-figure / .sp-diagram (on svg[data-sp-main-x] when it has one).
   Also, with no bar needed: fills td[data-label] from the column's th in table.sp-table.is-stack and table.sp-ref; starts a wide .sp-tablewrap scrolled to its tinted columns (th.is-diff / th.is-clear) */
(() => {
  /* a card on a phone shows each cell's column name: copy it from the th (a hand-written data-label stays; no label for a spanning cell or an empty th) */
  document.querySelectorAll('table.sp-table.is-stack, table.sp-ref').forEach(t => {
    const rows = [...t.querySelectorAll('tr')];
    const head = rows.find(r => [...r.cells].some(c => c.tagName === 'TH')); if (!head) return;
    const names = [];
    [...head.cells].forEach(c => { const n = (c.textContent || '').trim(); for (let k = 0; k < (c.colSpan || 1); k++) names.push((c.colSpan || 1) > 1 ? '' : n); });
    rows.forEach(r => {
      if (r === head) return;
      let col = 0;
      [...r.cells].forEach(c => {
        const span = c.colSpan || 1;
        if (c.tagName === 'TD' && span === 1 && names[col] && !c.hasAttribute('data-label')) c.setAttribute('data-label', names[col]);
        col += span;
      });
    });
  });
  /* a wide table with tinted columns starts with them in view (right edge of the last tinted th + 8 at the box's right, never past the first tinted th's left edge - 8) */
  const startTables = () => document.querySelectorAll('.sp-tablewrap').forEach(w => {
    if (!(w.scrollWidth > w.clientWidth)) return;
    const ths = [...w.querySelectorAll('th.is-diff, th.is-clear')]; if (!ths.length) return;
    const first = Math.min(...ths.map(h => h.offsetLeft)), last = Math.max(...ths.map(h => h.offsetLeft + h.offsetWidth));
    const max = w.scrollWidth - w.clientWidth;
    w.scrollLeft = Math.max(0, Math.min(max, Math.min(last + 8 - w.clientWidth, first - 8)));
  });
  startTables(); window.addEventListener('viewchange', startTables); window.addEventListener('load', startTables);
  const bar = document.querySelector('.sp-bar'); if (!bar) return;
  let toc, links, secs;
  const pick = () => {
    toc = [...bar.querySelectorAll('.sp-toc')].find(t => !t.hidden) || bar.querySelector('.sp-toc');
    links = [...toc.querySelectorAll('a')];
    secs = links.map(a => document.getElementById(a.getAttribute('href').slice(1)));
  };
  pick();
  /* the bar height, for anything that sticks flush under it (the find bar) */
  const setH = () => { const st = document.documentElement.style; if (st.setProperty) st.setProperty('--sp-bar-h', Math.round(bar.getBoundingClientRect().height) + 'px'); };
  setH();
  const gap = () => Math.ceil(bar.getBoundingClientRect().height) + 12;
  /* a click locks the light until its own scroll ends (scrollend, else 150 ms after the last scroll event; the 1.5 s cap only applies when no scroll starts) */
  let locked = false, tEnd = 0, tCap = 0;
  const unlock = () => { locked = false; clearTimeout(tEnd); clearTimeout(tCap); };
  const light = i => {
    links.forEach((a, j) => {
      a.classList.toggle('is-on', j === i);
      if (a.setAttribute) { if (j === i) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); }
    });
    const a = links[i]; if (!a) return;
    const l = a.offsetLeft - toc.offsetLeft;
    if (l < toc.scrollLeft || l + a.offsetWidth > toc.scrollLeft + toc.clientWidth) toc.scrollLeft = Math.max(0, l - 8);
  };
  bar.querySelectorAll('.sp-toc a').forEach(a => a.addEventListener('click', e => {
    pick(); const i = links.indexOf(a), sec = secs[i]; if (!sec) return;
    e.preventDefault();
    sec.style.scrollMarginTop = gap() + 'px';
    unlock(); locked = true; tCap = setTimeout(unlock, 1500);
    light(i);
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    sec.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }));
  const onScroll = () => {
    if (locked) { clearTimeout(tCap); clearTimeout(tEnd); tEnd = setTimeout(unlock, 150); return; }
    const y = gap() + (window.innerHeight - gap()) * 0.3; let cur = 0;
    secs.forEach((s, i) => { if (s && s.getBoundingClientRect().top <= y) cur = i; });
    const se = document.scrollingElement || document.documentElement;
    if (window.innerHeight + window.scrollY >= se.scrollHeight - 4) cur = secs.length - 1;
    light(cur);
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('scrollend', () => { if (locked) unlock(); });
  window.addEventListener('resize', () => { setH(); onScroll(); });
  window.addEventListener('viewchange', () => { setH(); pick(); onScroll(); });
  onScroll();
  /* a wide flow chart on a phone starts centred, not cut at the left */
  const centre = () => document.querySelectorAll('.sp-figure, .sp-diagram').forEach(c => {
    if (!(c.scrollWidth > c.clientWidth)) return;
    const max = c.scrollWidth - c.clientWidth, svg = c.querySelector('svg[data-sp-main-x]'), mx = svg ? parseFloat(svg.getAttribute('data-sp-main-x')) : NaN;
    if (isNaN(mx)) { c.scrollLeft = max / 2; return; }
    /* the main column of a flow chart (data-sp-main-x, px from the svg's left edge) goes to the middle of the box */
    const left = svg.getBoundingClientRect().left - c.getBoundingClientRect().left + c.scrollLeft;
    c.scrollLeft = Math.min(max, Math.max(0, left + mx - c.clientWidth / 2));
  });
  centre(); window.addEventListener('viewchange', centre);
  /* SpecUI.flow draws on DOMContentLoaded, after this runs: centre again once drawn */
  window.addEventListener('load', centre);
})();
</script>
