<script>
/* decisions answered on the page; one db document per decision: decisions/<id> = {choice, note, by, at}
   needs: .sp-dec[data-id] (.is-res) > .sp-dec-n, .sp-dec-status; #sp-dec-prog, #sp-dec-bar, #sp-dec-msg, #sp-k-pend, #sp-k-block; [data-sp-glance="<id>"] */
(async () => {
  const cards = [...document.querySelectorAll('.sp-dec[data-id]')];
  if (!cards.length) return;
  const LABEL = { approve: ['Approved', 'sp-pill sp-dec-status is-ok'], change: ['Changed', 'sp-pill sp-dec-status is-info'], hold: ['On hold', 'sp-pill sp-dec-status is-hold'], reject: ['Rejected', 'sp-pill sp-dec-status is-bad'] };
  const state = {}, names = {}, busy = {}, pending = {}, timers = {};
  const prog = document.getElementById('sp-dec-prog'), bar = document.getElementById('sp-dec-bar'), msg = document.getElementById('sp-dec-msg');
  const say = t => { msg.textContent = t || ''; msg.hidden = !t; };
  const when = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

  cards.forEach(card => {
    const id = card.dataset.id, n = card.querySelector('.sp-dec-n').textContent;
    const ans = document.createElement('div'); ans.className = 'sp-dec-ans';
    ans.innerHTML = `<div class="sp-choices" role="group" aria-label="Answer for decision ${n}">
      <button type="button" class="sp-choice" id="${id}-a" data-choice="approve" aria-pressed="false" disabled><b>A</b> Approve</button>
      <button type="button" class="sp-choice" id="${id}-b" data-choice="change" aria-pressed="false" disabled><b>B</b> Change</button>
      <button type="button" class="sp-choice" id="${id}-c" data-choice="hold" aria-pressed="false" disabled><b>C</b> On hold</button>
      <button type="button" class="sp-choice" id="${id}-d" data-choice="reject" aria-pressed="false" disabled><b>D</b> Reject</button></div>
      <label class="sp-sr" for="note-${id}">Note for decision ${n}</label>
      <textarea class="sp-note" id="note-${id}" rows="2" placeholder="Note, or what should change" disabled></textarea>
      <span class="sp-dec-by"></span>`;
    card.appendChild(ans);
  });

  const render = id => {
    const card = cards.find(c => c.dataset.id === id), d = state[id] || {};
    const [txt, cls] = LABEL[d.choice] || ['Proposed', 'sp-pill sp-dec-status is-wait'];
    const pill = card.querySelector('.sp-dec-status'); pill.textContent = txt; pill.className = cls;
    card.dataset.choice = d.choice || '';
    card.querySelectorAll('.sp-choice').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.choice === d.choice)));
    const note = card.querySelector('textarea.sp-note');
    if (document.activeElement !== note && note.value !== (d.note || '')) note.value = d.note || '';
    const who = d.byName || (d.by ? (names[d.by] || '') : '');
    card.querySelector('.sp-dec-by').textContent = d.at && (d.choice || d.note) ? (who ? `Answered by ${who} · ${when(d.at)}` : `Answered · ${when(d.at)}`) : '';
    /* the same answer, live, in "At a glance" */
    const glance = d.choice ? txt + (d.note ? ' - ' + d.note : '') : '—';
    document.querySelectorAll('[data-sp-glance]').forEach(g => { if (g.getAttribute('data-sp-glance') === id) g.textContent = glance; });
  };
  const progress = () => {
    const decs = cards.filter(c => !c.classList.contains('is-res')), done = decs.filter(c => (state[c.dataset.id] || {}).choice).length;
    if (prog) prog.textContent = `${done} of ${decs.length} answered`; if (bar) bar.style.width = (decs.length ? 100 * done / decs.length : 0) + '%';
  };
  const counters = () => {
    const res = cards.filter(c => c.classList.contains('is-res')), qs = cards.filter(c => !c.classList.contains('is-res'));
    const pend = qs.filter(c => !(state[c.dataset.id] || {}).choice).length;
    const blk = res.filter(c => (state[c.dataset.id] || {}).choice !== 'approve').length;
    const kp = document.getElementById('sp-k-pend'), kb = document.getElementById('sp-k-block');
    if (kp) { kp.textContent = pend + ' Open of ' + qs.length; kp.className = pend ? 'sp-k-num is-pend' : 'sp-k-num is-ok'; }
    if (kb) { kb.textContent = blk + (blk === 1 ? ' Blocker' : ' Blockers'); kb.className = 'sp-k-num is-blk'; (kb.closest('li') || kb).hidden = !blk; }
  };
  const all = () => { cards.forEach(c => render(c.dataset.id)); progress(); counters(); };
  all();

  const use = n => (window.claude && window.claude.use ? window.claude.use(n).catch(() => null) : Promise.resolve(null));
  say('Loading answers…');
  const slow = setTimeout(() => say('Answers did not load. Reload the page to try again.'), 10000);
  const [db, user] = await Promise.all([use('db'), use('user')]);
  if (!db) { clearTimeout(slow); say('Sign in with a Claude account that has access to this page to see and give answers.'); return; }
  let me = null; try { me = user && user.id ? await user.id() : null; } catch (e) { me = null; }

  const loadNames = async () => {
    if (!user || !user.profiles) return;
    const ids = [...new Set(Object.values(state).map(d => d.by).filter(Boolean))];
    if (!ids.length) return;
    try { const ps = await user.profiles(ids); ids.forEach(i => { names[i] = (ps[i] && ps[i].name) || ''; }); all(); } catch (e) { /* no name: the date only */ }
  };

  const save = async (id, patch) => {
    state[id] = Object.assign({}, state[id], patch, { by: me || '', at: new Date().toISOString() });
    render(id); progress();
    pending[id] = state[id];
    if (busy[id]) return; busy[id] = true;
    while (pending[id]) {
      const data = pending[id]; pending[id] = null;
      try { await db.doc('decisions/' + id).set({ choice: data.choice || '', note: data.note || '', by: data.by, at: data.at }); say(''); }
      catch (e) { say(e && e.code === 'not_granted' ? 'You can read the answers but not change them. Ask the owner for edit access.' : 'Not saved: ' + ((e && e.message) || 'unknown error')); }
    }
    busy[id] = false;
  };

  cards.forEach(card => {
    const id = card.dataset.id, note = card.querySelector('textarea.sp-note');
    card.querySelectorAll('.sp-choice').forEach(b => b.addEventListener('click', () => {
      const cur = (state[id] || {}).choice, next = cur === b.dataset.choice ? '' : b.dataset.choice;
      save(id, { choice: next, note: note.value });
      if (next === 'change' && !note.value) note.focus();
    }));
    const flush = () => { clearTimeout(timers[id]); if (note.value !== ((state[id] || {}).note || '')) save(id, { note: note.value }); };
    note.addEventListener('input', () => { clearTimeout(timers[id]); timers[id] = setTimeout(flush, 900); });
    note.addEventListener('blur', flush);
  });

  db.collection('decisions').onSnapshot(snap => {
    clearTimeout(slow); say('');
    document.querySelectorAll('.sp-dec .sp-choice, .sp-dec textarea.sp-note').forEach(el => { el.disabled = false; });
    snap.docChanges().forEach(ch => {
      if (ch.type === 'removed') delete state[ch.doc.id];
      else if (!busy[ch.doc.id]) state[ch.doc.id] = Object.assign({}, ch.doc.data());
    });
    all(); loadNames();
  }, e => { clearTimeout(slow); say('Answers did not load: ' + ((e && e.message) || 'unknown error')); });
})();
</script>
