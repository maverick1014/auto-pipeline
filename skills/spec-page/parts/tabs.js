<script>
/* sticky section tabs: click scrolls the section to just under the bar; the tab of the section in view is lit */
(() => {
  const bar = document.querySelector('.bar'); if (!bar) return;
  let toc, links, secs;
  const pick = () => {
    toc = [...bar.querySelectorAll('.toc')].find(t => !t.hidden) || bar.querySelector('.toc');
    links = [...toc.querySelectorAll('a')];
    secs = links.map(a => document.getElementById(a.getAttribute('href').slice(1)));
  };
  pick();
  const gap = () => Math.ceil(bar.getBoundingClientRect().height) + 12;
  let lockUntil = 0;
  const light = i => {
    links.forEach((a, j) => a.classList.toggle('on', j === i));
    const a = links[i]; if (!a) return;
    const l = a.offsetLeft - toc.offsetLeft;
    if (l < toc.scrollLeft || l + a.offsetWidth > toc.scrollLeft + toc.clientWidth) toc.scrollLeft = Math.max(0, l - 8);
  };
  bar.querySelectorAll('.toc a').forEach(a => a.addEventListener('click', e => {
    pick(); const i = links.indexOf(a), sec = secs[i]; if (!sec) return;
    e.preventDefault();
    sec.style.scrollMarginTop = gap() + 'px';
    lockUntil = Date.now() + 1000;
    light(i);
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    sec.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }));
  const onScroll = () => {
    if (Date.now() < lockUntil) return;
    const y = gap() + (window.innerHeight - gap()) * 0.3; let cur = 0;
    secs.forEach((s, i) => { if (s && s.getBoundingClientRect().top <= y) cur = i; });
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) cur = secs.length - 1;
    light(cur);
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);
  window.addEventListener('viewchange', () => { pick(); onScroll(); });
  onScroll();
  /* a wide flow chart on a phone starts centred, not cut at the left */
  const centre = () => document.querySelectorAll('.chart').forEach(c => { if (c.scrollWidth > c.clientWidth) c.scrollLeft = (c.scrollWidth - c.clientWidth) / 2; });
  centre(); window.addEventListener('viewchange', centre);
})();
</script>
