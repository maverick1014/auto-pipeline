<script>
/* @ds-bundle: {"format":4,"namespace":"SpecUI","components":[{"name":"SectionTabs"},{"name":"PageHeader"},{"name":"FactsRow"},{"name":"AskPanel"},{"name":"SectionHead"},{"name":"Badges"},{"name":"StatTiles"},{"name":"BarChart"},{"name":"ColumnChart"},{"name":"LineChart"},{"name":"DataTable"},{"name":"StatusMatrix"},{"name":"FlowDiagram"},{"name":"SequenceDiagram"},{"name":"StepTiles"},{"name":"StateCards"},{"name":"OptionCards"},{"name":"ResourceCard"},{"name":"DecisionCard"},{"name":"OptionTable"},{"name":"TestRows"},{"name":"FindBar"},{"name":"MockFrame"}]} */
/* SpecUI: plain-script drawing helpers for spec pages. No framework, no network.
   Every colour is a CSS variable from tokens.css, so the light and dark themes both work. */
(function () {
  var NS = 'http://www.w3.org/2000/svg';
  var SERIES = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)'];
  var ROLE = { blue: 'role-blue', teal: 'role-teal', purple: 'role-purple', amber: 'role-amber', green: 'role-green', rose: 'role-rose', olive: 'role-olive', slate: 'role-slate', ink: 'ink' };

  function el(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function h(tag, cls, text, parent) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  function txt(parent, x, y, s, cls, anchor) {
    var t = el('text', { x: x, y: y, 'class': cls, 'text-anchor': anchor || 'start', 'dominant-baseline': 'middle' }, parent);
    t.textContent = s;
    return t;
  }
  function fmt(v, f) { return typeof f === 'function' ? f(v) : Number(v).toLocaleString('en-US'); }
  /* round axis: a 1-2-5 step and a top that is a whole number of steps */
  function scale(v) {
    if (v <= 0) return { max: 1, step: 0.25 };
    var raw = v / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
    var step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
    return { max: Math.ceil(v / step) * step, step: step };
  }
  function seriesColor(s, i) { return s.color ? 'var(--' + s.color + ')' : SERIES[i % SERIES.length]; }

  /* tooltip that stays inside the chart box */
  function tooltip(host) {
    host.style.position = host.style.position || 'relative';
    var tip = h('div', 'sp-tip', null, host);
    tip.hidden = true;
    return {
      show: function (ev, lines) {
        tip.replaceChildren();
        lines.forEach(function (l, i) { var d = h('div', null, null, tip); if (i === 0) h('b', null, l, d); else d.textContent = l; });
        tip.hidden = false;
        var b = host.getBoundingClientRect(), w = tip.offsetWidth;
        var x = ev.clientX - b.left + 14; if (x + w > b.width) x = Math.max(0, ev.clientX - b.left - w - 14);
        tip.style.left = x + 'px'; tip.style.top = Math.max(0, ev.clientY - b.top - 40) + 'px';
      },
      hide: function () { tip.hidden = true; }
    };
  }
  function legend(host, series, line) {
    var lg = h('div', 'sp-legend', null, host);
    series.forEach(function (s, i) { var sp = h('span', null, null, lg); var k = h('i', line ? 'is-line' : null, null, sp); k.style.background = seriesColor(s, i); sp.appendChild(document.createTextNode(s.name)); });
    return lg;
  }
  /* a "Show as a table" view under every chart: values readable without colour or a pointer */
  function tableView(host, head, rows) {
    var d = h('details', 'sp-tview', null, host); h('summary', null, 'Show as a table', d);
    var w = h('div', 'sp-tablewrap', null, d); w.style.marginTop = '8px';
    var t = h('table', 'sp-table', null, w), tr = h('tr', null, null, h('thead', null, null, t));
    head.forEach(function (c, i) { h('th', i ? 'is-num' : null, c, tr); });
    var tb = h('tbody', null, null, t);
    rows.forEach(function (r) { var row = h('tr', null, null, tb); r.forEach(function (c, i) { h('td', i ? 'is-num' : null, c, row); }); });
  }

  /* Horizontal bars, one row per item, stacked parts, totals printed.
     opts: {series:[{name,color?}], rows:[{label, note?, values:[...]}], format?} */
  function barChart(host, o) {
    host.replaceChildren(); host.classList.add('sp-chart');
    if (o.series.length > 1) legend(host, o.series);
    var list = h('div', 'sp-hbars', null, host); list.setAttribute('role', 'list');
    var max = Math.max.apply(null, o.rows.map(function (r) { return r.values.reduce(function (a, b) { return a + b; }, 0); })) || 1;
    var tip = tooltip(host);
    o.rows.forEach(function (r) {
      var row = h('div', 'sp-hbar', null, list); row.setAttribute('role', 'listitem');
      var nm = h('div', 'sp-hbar-name', r.label, row); if (r.note) h('small', null, r.note, nm);
      var tr = h('div', 'sp-track', null, row);
      r.values.forEach(function (v, i) {
        if (!v) return;
        var s = h('div', 'sp-hbar-seg', null, tr); s.style.width = (100 * v / max) + '%'; s.style.background = seriesColor(o.series[i], i);
        s.addEventListener('pointermove', function (ev) { tip.show(ev, [r.label, o.series[i].name + ': ' + fmt(v, o.format)]); });
        s.addEventListener('pointerleave', tip.hide);
      });
      var nums = h('div', 'sp-hbar-nums', null, row);
      nums.textContent = r.values.map(function (v, i) { return fmt(v, o.format) + (o.series.length > 1 ? ' ' + o.series[i].name.toLowerCase() : ''); }).join(' · ');
    });
    tableView(host, [''].concat(o.series.map(function (s) { return s.name; })), o.rows.map(function (r) { return [r.label].concat(r.values.map(function (v) { return fmt(v, o.format); })); }));
  }

  /* Vertical columns, grouped by category. opts: {categories:[...], series:[{name,values,color?}], format?, height?} */
  function columnChart(host, o) {
    host.replaceChildren(); host.classList.add('sp-chart');
    if (o.series.length > 1) legend(host, o.series);
    var W = Math.max(320, host.clientWidth || 640), H = o.height || 240, m = { t: 18, r: 8, b: 30, l: 44 };
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': o.label || 'Column chart' }, host);
    var sc = scale(Math.max.apply(null, o.series.reduce(function (a, s) { return a.concat(s.values); }, []))), max = sc.max;
    var iw = W - m.l - m.r, ih = H - m.t - m.b, band = iw / o.categories.length, gw = Math.min(band * 0.72, 28 * o.series.length + 6), bw = (gw - 2 * (o.series.length - 1)) / o.series.length;
    var y = function (v) { return m.t + ih - ih * v / max; };
    for (var v = 0; v <= max + 1e-9; v += sc.step) { el('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), 'class': v ? 'sp-gridline' : 'sp-baseline' }, svg); txt(svg, m.l - 8, y(v), v ? fmt(v, o.format) : '0', 'sp-tick', 'end'); }
    var tip = tooltip(host);
    o.categories.forEach(function (c, ci) {
      var x0 = m.l + band * ci + (band - gw) / 2;
      txt(svg, m.l + band * ci + band / 2, H - 12, c, 'sp-tick', 'middle');
      o.series.forEach(function (s, si) {
        var v = s.values[ci], x = x0 + si * (bw + 2), top = y(v), hgt = Math.max(0, m.t + ih - top), r = Math.min(4, bw / 2, hgt);
        var p = el('path', { d: 'M' + x + ',' + (m.t + ih) + 'V' + (top + r) + 'q0,-' + r + ' ' + r + ',-' + r + 'H' + (x + bw - r) + 'q' + r + ',0 ' + r + ',' + r + 'V' + (m.t + ih) + 'Z' }, svg);
        p.style.fill = seriesColor(s, si);
        var hit = el('rect', { x: x - 2, y: m.t, width: bw + 4, height: ih, fill: 'transparent' }, svg);
        hit.addEventListener('pointermove', function (ev) { tip.show(ev, [c, s.name + ': ' + fmt(v, o.format)]); });
        hit.addEventListener('pointerleave', tip.hide);
      });
    });
    tableView(host, [''].concat(o.series.map(function (s) { return s.name; })), o.categories.map(function (c, ci) { return [c].concat(o.series.map(function (s) { return fmt(s.values[ci], o.format); })); }));
  }

  /* Lines over time. opts: {x:[labels], series:[{name,values,color?}], format?, height?} */
  function lineChart(host, o) {
    host.replaceChildren(); host.classList.add('sp-chart');
    legend(host, o.series, true);
    var W = Math.max(320, host.clientWidth || 640), H = o.height || 240, m = { t: 14, r: 80, b: 30, l: 48 };
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': o.label || 'Line chart' }, host);
    var all = o.series.reduce(function (a, s) { return a.concat(s.values); }, []);
    var sc = scale(Math.max.apply(null, all)), max = sc.max, iw = W - m.l - m.r, ih = H - m.t - m.b;
    var x = function (i) { return m.l + (o.x.length === 1 ? iw / 2 : iw * i / (o.x.length - 1)); };
    var y = function (v) { return m.t + ih - ih * v / max; };
    for (var v = 0; v <= max + 1e-9; v += sc.step) { el('line', { x1: m.l, x2: m.l + iw, y1: y(v), y2: y(v), 'class': v ? 'sp-gridline' : 'sp-baseline' }, svg); txt(svg, m.l - 8, y(v), v ? fmt(v, o.format) : '0', 'sp-tick', 'end'); }
    var step = Math.ceil(o.x.length / Math.max(2, Math.floor(iw / 70)));
    o.x.forEach(function (lab, i) { if (i % step === 0 || i === o.x.length - 1) txt(svg, x(i), H - 12, lab, 'sp-tick', 'middle'); });
    o.series.forEach(function (s, si) {
      var col = seriesColor(s, si), d = s.values.map(function (v, i) { return (i ? 'L' : 'M') + x(i) + ',' + y(v); }).join('');
      var p = el('path', { d: d, fill: 'none', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg); p.style.stroke = col;
      var li = s.values.length - 1, end = el('circle', { cx: x(li), cy: y(s.values[li]), r: 4, 'stroke-width': 2 }, svg); end.style.fill = col; end.style.stroke = 'var(--surface)';
      var lab = txt(svg, x(li) + 10, y(s.values[li]), fmt(s.values[li], o.format), 'sp-endlabel'); lab.style.fill = col;
    });
    var cross = el('line', { y1: m.t, y2: m.t + ih, 'class': 'sp-baseline', visibility: 'hidden' }, svg);
    var tip = tooltip(host), hit = el('rect', { x: m.l, y: m.t, width: iw, height: ih, fill: 'transparent' }, svg);
    hit.addEventListener('pointermove', function (ev) {
      var b = svg.getBoundingClientRect(), px = (ev.clientX - b.left) * W / b.width, i = Math.round((px - m.l) / (iw / Math.max(1, o.x.length - 1)));
      i = Math.max(0, Math.min(o.x.length - 1, i)); cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      tip.show(ev, [o.x[i]].concat(o.series.map(function (s) { return s.name + ': ' + fmt(s.values[i], o.format); })));
    });
    hit.addEventListener('pointerleave', function () { tip.hide(); cross.setAttribute('visibility', 'hidden'); });
    tableView(host, [''].concat(o.series.map(function (s) { return s.name; })), o.x.map(function (lab, i) { return [lab].concat(o.series.map(function (s) { return fmt(s.values[i], o.format); })); }));
  }

  /* Flow diagram on a grid. opts: {cols, nodes:[{id,col,row,title,sub?,role?,kind?:'box'|'decision'|'end'|'wait',no?}], edges:[{from,to,label?,back?,wait?}]}
     kind 'wait' = a dashed box (waiting on something); wait: true = a dashed arrow. The svg keeps its drawn width (the .sp-diagram box scrolls, text never shrinks); labels stay inside the viewBox. */
  function flow(host, o) {
    host.replaceChildren(); host.classList.add('sp-diagram');
    /* boxes size to their longest line, so text never runs out of a box */
    var probe = el('svg', { width: 0, height: 0, style: 'position:absolute;visibility:hidden' }, host), need = 0;
    o.nodes.forEach(function (n) { if (n.kind === 'decision') return; [[n.title, 'sp-dg-title'], [n.sub, 'sp-dg-sub']].forEach(function (t) { if (!t[0]) return; var m = txt(probe, 0, 0, t[0], t[1]); need = Math.max(need, m.getComputedTextLength() + (n.no ? 26 : 0)); }); });
    host.removeChild(probe);
    var BW = o.boxWidth || Math.max(150, Math.ceil(need) + 30), CW = o.colWidth || BW + 52, RH = o.rowHeight || 112, BH = 62;
    var cols = Math.max.apply(null, o.nodes.map(function (n) { return n.col; })) + 1, rows = Math.max.apply(null, o.nodes.map(function (n) { return n.row; })) + 1;
    var W = cols * CW, H = rows * RH;
    var svg = el('svg', { viewBox: '-20 -10 ' + (W + 40) + ' ' + (H + 10), width: W + 40, role: 'img', 'aria-label': o.label || 'Flow diagram' }, host);
    var minX = -20, maxX = W + 20;
    /* a label's rough width (13px text); keeps the viewBox wide enough that nothing is clipped */
    var reach = function (x, label, anchor) { var w = label.length * 7.5 + 8; if (anchor === 'middle') { minX = Math.min(minX, x - w / 2); maxX = Math.max(maxX, x + w / 2); } else { maxX = Math.max(maxX, x + w); } };
    var defs = el('defs', {}, svg);
    [['a', 'var(--line-strong)'], ['b', 'var(--danger-mark)']].forEach(function (d) { var mk = el('marker', { id: 'sp-ar-' + d[0], viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' }, defs); el('path', { d: 'M0,0L10,5L0,10z' }, mk).style.fill = d[1]; });
    var at = {}; o.nodes.forEach(function (n) { at[n.id] = { x: n.col * CW + CW / 2, y: n.row * RH + RH / 2, n: n }; });
    var ge = el('g', {}, svg), gn = el('g', {}, svg);
    o.edges.forEach(function (e) {
      var a = at[e.from], b = at[e.to], hw = function (p) { return p.n.kind === 'decision' ? 46 : BW / 2; }, hh = function (p) { return p.n.kind === 'decision' ? 36 : BH / 2; }, d, lx, ly;
      if (e.back) { var side = Math.max(a.x, b.x) + Math.max(hw(a), hw(b)) + 34; d = 'M' + (a.x + hw(a)) + ',' + a.y + 'H' + side + 'V' + b.y + 'H' + (b.x + hw(b) + 4); lx = side + 6; ly = (a.y + b.y) / 2; maxX = Math.max(maxX, side + 12); }
      else if (a.y === b.y) { var dir = b.x > a.x ? 1 : -1; d = 'M' + (a.x + dir * hw(a)) + ',' + a.y + 'H' + (b.x - dir * (hw(b) + 4)); lx = (a.x + b.x) / 2; ly = a.y - 12; }
      else { var y1 = a.y + hh(a), y2 = b.y - hh(b) - 4, my = (y1 + y2) / 2; d = 'M' + a.x + ',' + y1 + 'V' + my + 'H' + b.x + 'V' + y2; lx = (a.x === b.x ? a.x + 8 : b.x + 8); ly = my + (a.x === b.x ? 0 : 12); }
      var ecls = e.back ? (e.wait ? 'sp-dg-edge is-back is-wait' : 'sp-dg-edge is-back') : (e.wait ? 'sp-dg-edge is-wait' : 'sp-dg-edge');
      el('path', { d: d, 'class': ecls, 'marker-end': 'url(#sp-ar-' + (e.back ? 'b' : 'a') + ')' }, ge);
      if (e.label) { var anc = e.back ? 'start' : (a.y === b.y ? 'middle' : 'start'); txt(ge, lx, ly, e.label, 'sp-dg-elabel' + (e.back ? ' is-back' : ''), anc); reach(lx, e.label, anc); }
    });
    o.nodes.forEach(function (n) {
      var p = at[n.id], role = ROLE[n.role] || 'role-blue', g = el('g', {}, gn);
      if (n.kind === 'decision') {
        var dm = el('path', { d: 'M' + p.x + ',' + (p.y - 36) + 'L' + (p.x + 46) + ',' + p.y + 'L' + p.x + ',' + (p.y + 36) + 'L' + (p.x - 46) + ',' + p.y + 'Z', 'class': 'sp-dg-box' }, g);
        dm.style.fill = 'var(--surface)'; dm.style.stroke = 'var(--ink-muted)'; txt(g, p.x, p.y, n.title, 'sp-dg-title', 'middle'); return;
      }
      var r = n.kind === 'end' ? BH / 2 : 10;
      var bx = el('rect', { x: p.x - BW / 2, y: p.y - BH / 2, width: BW, height: BH, rx: r, 'class': n.kind === 'wait' ? 'sp-dg-box is-wait' : 'sp-dg-box' }, g);
      bx.style.fill = 'var(--' + role + '-tint)'; bx.style.stroke = 'var(--' + role + ')';
      var tx = p.x - BW / 2 + 14;
      if (n.no) { var c = el('circle', { cx: tx + 9, cy: p.y - (n.sub ? 9 : 0), r: 10 }, g); c.style.fill = 'var(--' + role + ')'; txt(g, tx + 9, p.y - (n.sub ? 9 : 0) + 0.5, n.no, 'sp-dg-num', 'middle'); tx += 26; }
      txt(g, tx, p.y - (n.sub ? 9 : 0), n.title, 'sp-dg-title');
      if (n.sub) txt(g, tx, p.y + 12, n.sub, 'sp-dg-sub');
    });
    /* the drawn size is kept as a px width: the box scrolls instead of the text shrinking */
    var vw = Math.ceil(maxX - minX + 8);
    svg.setAttribute('viewBox', (minX - 4) + ' -10 ' + vw + ' ' + (H + 10));
    svg.setAttribute('width', vw); svg.style.width = vw + 'px'; svg.style.minWidth = vw + 'px'; svg.style.maxWidth = 'none';
    /* the main column = the column with most numbered boxes (else most boxes): its centre in px from the svg's left edge, for tabs.js to centre on */
    var cnt = {}; o.nodes.forEach(function (n) { var k = n.no ? 'n' + n.col : 'b' + n.col; cnt[k] = (cnt[k] || 0) + 1; });
    var best = -1, bestN = 0, pre = Object.keys(cnt).some(function (k) { return k[0] === 'n'; }) ? 'n' : 'b';
    Object.keys(cnt).forEach(function (k) { var c = +k.slice(1); if (k[0] === pre && (cnt[k] > bestN || (cnt[k] === bestN && c < best))) { best = c; bestN = cnt[k]; } });
    svg.setAttribute('data-sp-main-x', String(Math.round(best * CW + CW / 2 - (minX - 4))));
  }

  /* Sequence diagram. opts: {actors:[{id,label,role}], steps:[{from,to,label,reply?,note?}]} */
  function sequence(host, o) {
    host.replaceChildren(); host.classList.add('sp-diagram');
    var GAP = o.gap || 190, TOP = 56, ROW = 48, BW = 140;
    var W = (o.actors.length - 1) * GAP + BW, H = TOP + o.steps.length * ROW + 40;
    var svg = el('svg', { viewBox: '-10 0 ' + (W + 20) + ' ' + H, width: W + 20, role: 'img', 'aria-label': o.label || 'Sequence diagram' }, host);
    var defs = el('defs', {}, svg), mk = el('marker', { id: 'sp-sq-a', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' }, defs);
    el('path', { d: 'M0,0L10,5L0,10z' }, mk).style.fill = 'var(--ink)';
    var mk2 = el('marker', { id: 'sp-sq-r', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' }, defs);
    el('path', { d: 'M0,0L10,5L0,10z' }, mk2).style.fill = 'var(--ink-muted)';
    var X = {};
    o.actors.forEach(function (a, i) {
      var cx = BW / 2 + i * GAP, role = ROLE[a.role] || 'role-blue'; X[a.id] = cx;
      el('line', { x1: cx, x2: cx, y1: 40, y2: H - 6, 'class': 'sp-dg-life' }, svg);
      var b = el('rect', { x: cx - BW / 2, y: 2, width: BW, height: 38, rx: 10, 'class': 'sp-dg-box' }, svg);
      b.style.fill = 'var(--' + role + '-tint)'; b.style.stroke = 'var(--' + role + ')';
      txt(svg, cx, 21, a.label, 'sp-dg-title', 'middle');
    });
    var no = 0;
    o.steps.forEach(function (s, i) {
      var y = TOP + i * ROW + 22;
      if (!s.note) no++;
      if (s.note) {
        var nx = X[s.from], w = Math.max(120, s.note.length * 7 + 20);
        el('rect', { x: nx + 10, y: y - 14, width: w, height: 28, rx: 6, 'class': 'sp-dg-note' }, svg);
        txt(svg, nx + 20, y, s.note, 'sp-dg-notetext'); return;
      }
      var x1 = X[s.from], x2 = X[s.to], dir = x2 > x1 ? 1 : -1;
      if (s.from === s.to) { el('path', { d: 'M' + x1 + ',' + (y - 8) + 'h34v16h-30', 'class': 'sp-dg-msg', 'marker-end': 'url(#sp-sq-a)' }, svg); txt(svg, x1 + 42, y, s.label, 'sp-dg-mlabel'); return; }
      el('line', { x1: x1 + dir * 2, x2: x2 - dir * 4, y1: y, y2: y, 'class': 'sp-dg-msg' + (s.reply ? ' is-reply' : ''), 'marker-end': 'url(#sp-sq-' + (s.reply ? 'r' : 'a') + ')' }, svg);
      var c = el('circle', { cx: x1 + dir * 14, cy: y - 12, r: 9 }, svg); c.style.fill = s.reply ? 'var(--ink-muted)' : 'var(--ink)';
      txt(svg, x1 + dir * 14, y - 11.5, String(no), 'sp-dg-num', 'middle');
      txt(svg, (x1 + x2) / 2 + dir * 10, y - 12, s.label, 'sp-dg-mlabel' + (s.reply ? ' is-reply' : ''), 'middle');
    });
  }

  /* Press-to-pick groups (decision choices, test results, view toggles): one pressed at a time, press again to clear. */
  function pickGroup(root, onPick) {
    root.querySelectorAll('[aria-pressed]').forEach(function (b) {
      b.addEventListener('click', function () {
        var was = b.getAttribute('aria-pressed') === 'true';
        root.querySelectorAll('[aria-pressed]').forEach(function (x) { x.setAttribute('aria-pressed', 'false'); });
        if (!was) b.setAttribute('aria-pressed', 'true');
        if (onPick) onPick(was ? '' : (b.dataset.choice || b.textContent));
      });
    });
  }

  window.SpecUI = { barChart: barChart, columnChart: columnChart, lineChart: lineChart, flow: flow, sequence: sequence, pickGroup: pickGroup, tooltip: tooltip };
})();

</script>
