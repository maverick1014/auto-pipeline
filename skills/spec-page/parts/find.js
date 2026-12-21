<script>
/* reference list find bar: search + group chips + show/hide removed rows.
   needs: .sp-find > input.sp-search, .sp-fchip[data-group] (b = count), .sp-fchip.is-toggle[data-toggle="removed"], .sp-found; table.sp-ref tr[data-group] (tr.is-removed) */
(() => {
  const find = document.querySelector('.sp-find'); if (!find) return;
  const rows = [...document.querySelectorAll('table.sp-ref tr[data-group]')];
  const search = find.querySelector('input.sp-search'), found = find.querySelector('.sp-found');
  const chips = [...find.querySelectorAll('.sp-fchip[data-group]')];
  const toggle = find.querySelector('.sp-fchip.is-toggle[data-toggle="removed"]');
  const gone = tr => tr.classList.contains('is-removed');
  let group = 'all', showRemoved = false;
  const text = rows.map(tr => tr.textContent.toLowerCase());
  const setCount = (chip, n) => { const b = chip.querySelector('b'); if (b) b.textContent = String(n); };
  /* a group chip counts the rows it can show; the toggle counts the removed rows */
  chips.forEach(c => setCount(c, rows.filter(tr => !gone(tr) && (c.dataset.group === 'all' || tr.dataset.group === c.dataset.group)).length));
  if (toggle) setCount(toggle, rows.filter(gone).length);
  const render = () => {
    const q = search ? search.value.trim().toLowerCase() : '';
    let shown = 0, pool = 0;
    rows.forEach((tr, i) => {
      const inPool = showRemoved || !gone(tr);
      if (inPool) pool++;
      const ok = inPool && (group === 'all' || tr.dataset.group === group) && (!q || text[i].includes(q));
      tr.hidden = !ok;
      if (ok) shown++;
    });
    chips.forEach(c => c.setAttribute('aria-pressed', String(c.dataset.group === group)));
    if (toggle) toggle.setAttribute('aria-pressed', String(showRemoved));
    if (found) found.textContent = shown === pool ? shown + ' shown' : shown + ' of ' + pool;
  };
  chips.forEach(c => c.addEventListener('click', () => { group = c.dataset.group; render(); }));
  if (toggle) toggle.addEventListener('click', () => { showRemoved = !showRemoved; render(); });
  if (search) search.addEventListener('input', render);
  render();
})();
</script>
