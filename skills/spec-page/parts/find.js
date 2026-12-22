<script>
/* reference list find bar: search + group chips + New toggle + show/hide removed rows + "only in removed rows" hint + moved-to links.
   needs: .sp-find > input.sp-search, .sp-fchip[data-group] (b = count), .sp-fchip.is-toggle[data-toggle="new"|"removed"] (optional), .sp-found; table.sp-ref tr[data-group] (tr.is-new, tr.is-removed, .sp-moved a[href^="#"]); .sp-fhint is made here when missing */
(() => {
  const find = document.querySelector('.sp-find'); if (!find) return;
  const rows = [...document.querySelectorAll('table.sp-ref tr[data-group]')];
  const search = find.querySelector('input.sp-search'), found = find.querySelector('.sp-found');
  const chips = [...find.querySelectorAll('.sp-fchip[data-group]')];
  const toggle = find.querySelector('.sp-fchip.is-toggle[data-toggle="removed"]');
  const newT = find.querySelector('.sp-fchip.is-toggle[data-toggle="new"]');
  const gone = tr => tr.classList.contains('is-removed');
  const fresh = tr => tr.classList.contains('is-new');
  let group = 'all', showRemoved = false, onlyNew = false;
  /* a row's search text: its text plus every data-search value on the row or inside it (words that are not on screen, like an old name) */
  const text = rows.map(tr => [tr.textContent].concat(tr.hasAttribute('data-search') ? [tr.getAttribute('data-search')] : [], [...tr.querySelectorAll('[data-search]')].map(e => e.getAttribute('data-search'))).join(' ').toLowerCase());
  const setCount = (chip, n) => { const b = chip.querySelector('b'); if (b) b.textContent = String(n); };
  /* a group chip counts the rows it can show; the toggles count the removed / new rows */
  chips.forEach(c => setCount(c, rows.filter(tr => !gone(tr) && (c.dataset.group === 'all' || tr.dataset.group === c.dataset.group)).length));
  if (toggle) setCount(toggle, rows.filter(gone).length);
  if (newT) setCount(newT, rows.filter(fresh).length);
  /* the hint: the search matches only removed rows, which are hidden */
  let hint = find.querySelector('.sp-fhint');
  if (!hint) {
    hint = document.createElement('span'); hint.className = 'sp-fhint'; hint.hidden = true; hint.setAttribute('role', 'status');
    hint.append('Matches only in removed rows ');
    const hb = document.createElement('button'); hb.type = 'button'; hb.textContent = 'Show them'; hint.append(hb);
    if (found && found.after) found.after(hint); else find.appendChild(hint);
  }
  const hintBtn = hint.querySelector('button');
  if (hintBtn) hintBtn.addEventListener('click', () => { showRemoved = true; render(); });
  const render = () => {
    const q = search ? search.value.trim().toLowerCase() : '';
    let shown = 0, pool = 0, goneHits = 0;
    rows.forEach((tr, i) => {
      const inPool = (showRemoved || !gone(tr)) && (!onlyNew || fresh(tr));
      if (inPool) pool++;
      const ok = inPool && (group === 'all' || tr.dataset.group === group) && (!q || text[i].includes(q));
      tr.hidden = !ok;
      if (ok) shown++;
      else if (!showRemoved && gone(tr) && (!onlyNew || fresh(tr)) && (group === 'all' || tr.dataset.group === group) && q && text[i].includes(q)) goneHits++;
    });
    chips.forEach(c => c.setAttribute('aria-pressed', String(c.dataset.group === group)));
    if (toggle) toggle.setAttribute('aria-pressed', String(showRemoved));
    if (newT) newT.setAttribute('aria-pressed', String(onlyNew));
    if (found) found.textContent = shown === pool ? shown + ' shown' : shown + ' of ' + pool;
    hint.hidden = !(shown === 0 && goneHits > 0);
  };
  chips.forEach(c => c.addEventListener('click', () => { group = c.dataset.group; render(); }));
  if (toggle) toggle.addEventListener('click', () => { showRemoved = !showRemoved; render(); });
  if (newT) newT.addEventListener('click', () => { onlyNew = !onlyNew; render(); });
  if (search) search.addEventListener('input', render);
  /* a moved-to link: clear whatever hides the target row, then scroll to it */
  document.querySelectorAll('.sp-moved a').forEach(a => (a.getAttribute('href') || '').charAt(0) === '#' && a.addEventListener('click', e => {
    const tr = document.getElementById(a.getAttribute('href').slice(1)); if (!tr || rows.indexOf(tr) < 0) return;
    e.preventDefault(); e.stopPropagation();
    if (tr.hidden) {
      if (search) search.value = '';
      group = 'all'; onlyNew = false;
      if (gone(tr)) showRemoved = true;
      render();
    }
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    tr.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
  }));
  render();
})();
</script>
