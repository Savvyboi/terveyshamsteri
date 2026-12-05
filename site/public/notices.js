// Filterable table of a county's procurement notices. The page renders the newest rows;
// this loads every row from ilmoitukset.json and filters by text, stage, year and source.
(function () {
  var box = document.querySelector('.notices');
  if (!box) return;
  var UI = JSON.parse(document.querySelector('.notice-ui').textContent);
  var form = box.querySelector('form'), tbody = box.querySelector('tbody'), count = box.querySelector('.notice-count');
  var more = box.querySelector('.notice-more');
  var rows = null, shown = 30, STEP = 100;
  function lang() { return document.documentElement.dataset.lang || 'fi'; }
  function t(k) { var s = UI[k]; return s ? (s[lang()] || s.fi) : k; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function date(iso) { if (!iso) return '–'; var p = iso.split('-'); return +p[2] + '.' + +p[1] + '.' + p[0]; }
  function eur(n) { return Math.round(n).toLocaleString('fi-FI') + ' €'; }
  function norm(s) { return String(s || '').toLowerCase(); }
  function chip(s) { return '<span class="chip ' + (s === 'open' ? 'vote' : s === 'cancelled' ? 'warn' : 'muted') + '">' + esc(t('ns_' + s)) + '</span>'; }

  function row(n) {
    var title = lang() === 'sv' && n.ts ? n.ts : n.t;
    var sub = [n.src === 'ted' ? 'TED' : 'Hilma'];
    if (n.b) sub.push(esc(n.b));
    if (n.w) sub.push(esc(t('winners')) + ': ' + esc(n.w));
    if (n.dl && n.s === 'open') sub.push(esc(t('deadline')) + ' ' + date(n.dl));
    if (n.bd === 1) sub.push(esc(t('bidsOne')));
    if (n.c && n.c.length) sub.push('CPV ' + esc(n.c.slice(0, 3).join(', ')));
    var dec = (n.k || []).map(function (x) {
      return '<span class="sub">↳ ' + esc(t('relatedDecisions')) + ': <a href="' + esc(x.u) + '">' + esc(x.l) + '</a></span>';
    }).join('');
    var money = n.a != null ? '<span title="' + esc(t('awardedValue')) + '">' + eur(n.a) + '</span>'
      : n.v != null ? '<span title="' + esc(t('estimatedValue')) + '">' + eur(n.v) + '</span>' : '';
    return '<tr><td>' + date(n.d) + '</td><td><a href="' + esc(n.u) + '">' + esc(title) + '</a><span class="sub">' +
      sub.join(' · ') + '</span>' + dec + '</td><td>' + chip(n.s) + '</td><td class="num">' + money + '</td></tr>';
  }

  function filtered() {
    var q = norm(form.q.value).trim(), s = form.s.value, y = form.y.value, src = form.src.value, k = form.k && form.k.checked;
    var words = q ? q.split(/\s+/) : [];
    return rows.filter(function (n) {
      if (s && n.s !== s) return false;
      if (y && (n.d || '').slice(0, 4) !== y) return false;
      if (src && n.src !== src) return false;
      if (k && !n.k) return false;
      if (!words.length) return true;
      var hay = norm([n.t, n.ts, n.w, n.b, (n.c || []).join(' ')].join(' '));
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
  }

  function render() {
    if (!rows) return;
    var list = filtered();
    tbody.innerHTML = list.length ? list.slice(0, shown).map(row).join('')
      : '<tr><td colspan="4">' + esc(t('noResults')) + '</td></tr>';
    count.textContent = Math.min(shown, list.length) + ' ' + t('outOf') + ' ' + list.length + ' ' + t('shown');
    if (more) more.hidden = list.length <= shown;
  }

  function labels() {
    box.querySelectorAll('option[data-ui]').forEach(function (o) { o.textContent = t(o.dataset.ui); });
  }

  var loading = null;
  function ensure() {
    if (rows) return Promise.resolve();
    count.textContent = t('loading');
    loading = loading || fetch(box.dataset.src).then(function (r) { return r.json(); }).then(function (j) { rows = j; });
    return loading;
  }
  function go() { shown = 30; ensure().then(render); }
  form.addEventListener('input', go);
  form.addEventListener('change', go);
  if (more) more.addEventListener('click', function () { ensure().then(function () { shown += STEP; render(); }); });
  document.addEventListener('langchange', function () { labels(); render(); });
  labels();
  // Load straight away when the page was opened with a search, e.g. hankinnat/?q=siivous
  var q = new URLSearchParams(location.search).get('q');
  if (q) { form.q.value = q; go(); }
})();
