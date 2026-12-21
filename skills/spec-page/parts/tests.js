<script>
/* test results saved on the page: results/<t#> = {r: pass|fail|blk|'', note, by, at}
   needs: table.sp-tests tr[data-t] td.is-n td.is-rcell td.is-when, .sp-area .sp-area-bar .sp-area-n, .sp-tfilter button[data-f], #sp-c-pass #sp-c-fail #sp-c-blk #sp-c-not #sp-t-msg */
(async () => {
  const rows = [...document.querySelectorAll('table.sp-tests tr[data-t]')];
  const state = {}, names = {}, timers = {};
  const msg = document.getElementById('sp-t-msg');
  const say = t => { msg.textContent = t || ''; msg.hidden = !t; };
  const LBL = { pass: 'Pass', fail: 'Fail', blk: 'Blocked' };
  const ROW = { pass: 'is-pass', fail: 'is-fail', blk: 'is-blk' };
  const COUNT = { pass: 'sp-c-pass', fail: 'sp-c-fail', blk: 'sp-c-blk', not: 'sp-c-not' };
  const day = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }); };
  const when = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };
  rows.forEach(tr => {
    const td = tr.querySelector('td.is-rcell'), id = tr.dataset.t;
    const g = document.createElement('div'); g.className = 'sp-rbtns'; g.setAttribute('role', 'group'); g.setAttribute('aria-label', 'Result of test ' + tr.querySelector('td.is-n').textContent);
    Object.keys(LBL).forEach(k => { const b = document.createElement('button'); b.type = 'button'; b.className = 'sp-choice sp-rbtn'; b.dataset.choice = k; b.textContent = LBL[k]; b.setAttribute('aria-pressed', 'false'); b.disabled = true; g.append(b); });
    const note = document.createElement('input'); note.type = 'text'; note.className = 'sp-rnote'; note.id = 'note-' + id; note.placeholder = 'Note'; note.disabled = true; note.setAttribute('aria-label', 'Note for test ' + tr.querySelector('td.is-n').textContent);
    td.append(g, note);
  });
  const areas = [...document.querySelectorAll('.sp-area')];
  let filter = 'all';
  const render = () => {
    const c = { pass: 0, fail: 0, blk: 0, not: 0 }; let last = '';
    rows.forEach(tr => {
      const d = state[tr.dataset.t] || {}, r = d.r || '';
      c[r || 'not']++;
      tr.className = ROW[r] || '';
      tr.querySelectorAll('.sp-rbtn').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.choice === r)));
      const note = tr.querySelector('input.sp-rnote'); if (document.activeElement !== note && note.value !== (d.note || '')) note.value = d.note || '';
      const w = tr.querySelector('td.is-when'); if (d.at && r) { const b = document.createElement('b'), s = document.createElement('span'); b.textContent = day(d.at); s.textContent = names[d.by] || ''; w.replaceChildren(...(s.textContent ? [b, s] : [b])); if (!last || d.at > last) last = d.at; } else { const b = document.createElement('b'); b.textContent = '—'; b.className = 'sp-none'; w.replaceChildren(b); }
      tr.hidden = !(filter === 'all' || (filter === 'not' && !r) || (filter === 'fail' && r === 'fail') || (filter === 'noneed' && !tr.dataset.need));
    });
    ['pass', 'fail', 'blk', 'not'].forEach(k => { document.getElementById(COUNT[k]).textContent = c[k]; });
    areas.forEach(a => {
      const trs = [...a.querySelectorAll('tr[data-t]')], n = trs.length, k = { pass: 0, fail: 0, blk: 0 };
      trs.forEach(tr => { const r = (state[tr.dataset.t] || {}).r; if (r) k[r]++; });
      const bar = a.querySelector('.sp-area-bar'); bar.replaceChildren(...['pass', 'fail', 'blk'].filter(x => k[x]).map(x => { const i = document.createElement('i'); i.className = ROW[x]; i.style.width = (100 * k[x] / n) + '%'; i.title = LBL[x] + ': ' + k[x]; return i; }));
      bar.setAttribute('role', 'img'); bar.setAttribute('aria-label', `${k.pass} pass, ${k.fail} fail, ${k.blk} blocked of ${n}`);
      a.querySelector('.sp-area-n').textContent = `${k.pass + k.fail + k.blk} of ${n} run`;
      a.hidden = trs.every(tr => tr.hidden);
    });
  };
  document.querySelectorAll('.sp-tfilter button').forEach(b => b.addEventListener('click', () => {
    filter = b.dataset.f; document.querySelectorAll('.sp-tfilter button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); render();
  }));
  render();
  const use = n => (window.claude && window.claude.use ? window.claude.use(n).catch(() => null) : Promise.resolve(null));
  say('Loading results…');
  const slow = setTimeout(() => say('Results did not load. Reload the page to try again.'), 10000);
  const [db, user] = await Promise.all([use('db'), use('user')]);
  if (!db) { clearTimeout(slow); say('Sign in with a Claude account that has access to this page to see and save results.'); return; }
  let me = ''; try { me = user && user.id ? await user.id() : ''; } catch (e) { me = ''; }
  const loadNames = async () => {
    if (!user || !user.profiles) return;
    const ids = [...new Set(Object.values(state).map(d => d.by).filter(b => b && !(b in names)))];
    if (!ids.length) return;
    try { const ps = await user.profiles(ids); ids.forEach(i => { names[i] = (ps[i] && ps[i].name) || ''; }); render(); } catch (e) { /* no name: the date only */ }
  };
  const save = async (id, patch) => {
    state[id] = Object.assign({ r: '', note: '' }, state[id], patch, { by: me, at: new Date().toISOString() });
    render();
    try { await db.doc('results/' + id).set({ r: state[id].r || '', note: state[id].note || '', by: me, at: state[id].at }); say(''); }
    catch (e) { say(e && e.code === 'not_granted' ? 'You can read the results but not save them. Ask the owner for edit access.' : 'Not saved: ' + ((e && e.message) || 'unknown error')); }
  };
  rows.forEach(tr => {
    const id = tr.dataset.t, note = tr.querySelector('input.sp-rnote');
    tr.querySelectorAll('.sp-rbtn').forEach(b => b.addEventListener('click', () => {
      const cur = (state[id] || {}).r, next = cur === b.dataset.choice ? '' : b.dataset.choice;
      save(id, { r: next, note: note.value });
      if (next === 'fail' && !note.value) note.focus();
    }));
    const flush = () => { clearTimeout(timers[id]); if (note.value !== ((state[id] || {}).note || '')) save(id, { note: note.value }); };
    note.addEventListener('input', () => { clearTimeout(timers[id]); timers[id] = setTimeout(flush, 900); });
    note.addEventListener('blur', flush);
  });
  db.collection('results').onSnapshot(snap => {
    clearTimeout(slow); say('');
    document.querySelectorAll('.sp-rbtn, input.sp-rnote').forEach(el => { el.disabled = false; });
    snap.docChanges().forEach(ch => { if (ch.type === 'removed') delete state[ch.doc.id]; else state[ch.doc.id] = Object.assign({}, ch.doc.data()); });
    render(); loadNames();
  }, e => { clearTimeout(slow); say('Results did not load: ' + ((e && e.message) || 'unknown error')); });
})();
</script>
