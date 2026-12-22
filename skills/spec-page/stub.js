/* spec-page check stub: a local stand-in for the host calls the parts make (window.claude.use('db') / use('user')).
   For checks only: load it before the parts in a check copy of the page, never in the page you hand over.
   Plain script, no modules. Rows live in memory; set() fires the listeners again. */
(() => {
  window.claude = window.claude || {};
  if (window.claude.use) return;
  const NOW = new Date().toISOString();
  const data = {
    decisions: {
      d1: { choice: 'approve', note: 'Fine as drawn. Start with the rye.', by: 'stub-baker', at: NOW },
      q1: { choice: 'approve', note: 'Fine as drawn. Start with the rye.', by: 'stub-baker', at: NOW },
    },
    results: { t1: { r: 'pass', note: 'Opened and loaded', by: 'stub-baker', at: NOW } },
  };
  const listeners = {};
  const change = (type, col, id) => ({ type, doc: { id, data: () => Object.assign({}, data[col][id]) } });
  const fire = (col, type, id) => (listeners[col] || []).slice().forEach(cb => cb({ docChanges: () => [change(type, col, id)] }));
  const db = {
    collection: col => ({
      onSnapshot(cb) {
        (listeners[col] = listeners[col] || []).push(cb);
        setTimeout(() => cb({ docChanges: () => Object.keys(data[col] || {}).map(id => change('added', col, id)) }), 0);
        return () => { listeners[col] = (listeners[col] || []).filter(f => f !== cb); };
      },
    }),
    doc: path => {
      const [col, id] = path.split('/');
      return {
        async set(body) { const had = !!(data[col] && data[col][id]); (data[col] = data[col] || {})[id] = Object.assign({}, body); setTimeout(() => fire(col, had ? 'modified' : 'added', id), 0); },
        async get() { const row = data[col] && data[col][id]; return { exists: !!row, id, data: () => (row ? Object.assign({}, row) : undefined) }; },
      };
    },
  };
  const NAMES = { 'stub-user': 'Stub Tester', 'stub-baker': 'Rosa Baker' };
  const user = {
    id: async () => 'stub-user',
    profiles: async ids => { const out = {}; (ids || []).forEach(i => { if (NAMES[i]) out[i] = { name: NAMES[i] }; }); return out; },
  };
  window.claude.use = async name => (name === 'db' ? db : name === 'user' ? user : null);
})();
