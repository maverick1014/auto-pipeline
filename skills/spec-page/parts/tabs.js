<script>
/* sticky section tabs: click scrolls the section to just under the bar; the tab of the section in view is lit.
   needs: .sp-bar > .sp-toc > a (lit: is-on + aria-current); sets --sp-bar-h on <html>; centres a wide .sp-figure / .sp-diagram (on svg[data-sp-main-x] when it has one) */
(() => {
  const bar = document.querySelector('.sp-bar'); if (!bar) return;
  let toc, links, secs;
  const pick = () => {
    toc = [...bar.querySelectorAll('.sp-toc')].find(t => !t.hidden) || bar.querySelector('.sp-toc');
    links = [...toc.querySelectorAll('a')];
    secs = links.map(a => document.getElementById(a.getAttribute('href').slice(1)));
  };
  pick();
  /* the bar height, for anything that sticks flush under it (the find bar) */
  const setH = () => document.documentElement.style.setProperty('--sp-bar-h', Math.round(bar.getBoundingClientRect().height) + 'px');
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
  if (document.addEventListener) document.addEventListener('DOMContentLoaded', centre);
})();
</script>
