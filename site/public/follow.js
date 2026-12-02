// Following (idea from Vahtikissa's "Seuratut"): Follow buttons keep a list of counties, bodies,
// topics and people in this browser's localStorage, nothing leaves the browser. /seuratut/ lists
// them and the newest meetings, items and votes for each, read from the open data files, and
// marks what has appeared since the reader last looked.
(function () {
  var d = document.documentElement;
  var TH = window.TH || { base: '', ui: {} };
  var KEY = 'follows', SEEN = 'followSeen', MAX_NEWS = 60;

  var store = null;
  try { store = window.localStorage; store.getItem(KEY); } catch (e) { store = null; }
  if (!store) return; // Buttons stay hidden; the page shows its noscript-style note.

  function lang() { return d.dataset.lang || 'fi'; }
  function t(key) { var s = TH.ui[key]; return s ? (s[lang()] || s.fi) : key; }
  function read() { try { var a = JSON.parse(store.getItem(KEY)); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function write(a) { try { store.setItem(KEY, JSON.stringify(a)); } catch (e) {} refresh(); }
  function key(f) { return f.k + ':' + f.id; }
  function has(f) { var k = key(f); return read().some(function (x) { return key(x) === k; }); }
  function toggle(f) {
    var k = key(f), a = read();
    if (a.some(function (x) { return key(x) === k; })) a = a.filter(function (x) { return key(x) !== k; });
    else a.push(f);
    write(a);
  }

  // ---------------------------------------------------------------- buttons
  var buttons = [];
  document.querySelectorAll('[data-follow]').forEach(function (b) {
    var f;
    try { f = JSON.parse(b.getAttribute('data-follow')); } catch (e) { return; }
    buttons.push({ el: b, f: f });
    b.hidden = false;
    b.addEventListener('click', function () { toggle(f); });
  });

  function refresh() {
    buttons.forEach(function (x) { x.el.setAttribute('aria-pressed', has(x.f) ? 'true' : 'false'); });
    var n = read().length;
    document.querySelectorAll('[data-follow-count]').forEach(function (c) { c.textContent = n ? String(n) : ''; c.hidden = !n; });
    if (page) renderList();
  }
  window.addEventListener('storage', function (e) { if (e.key === KEY) refresh(); });

  // ---------------------------------------------------------------- /seuratut/
  var page = document.querySelector('[data-followed]');
  var cache = {};
  // What was listed last time, read once per visit and language (Finnish and Swedish copies of
  // a meeting have different links), so switching language does not clear the New marks.
  var priorSeen = {};
  function seenBefore(l) {
    if (!(l in priorSeen)) {
      priorSeen[l] = null;
      try { var ps = JSON.parse(store.getItem(SEEN + '-' + l)); if (Array.isArray(ps)) priorSeen[l] = ps; } catch (e) {}
    }
    return priorSeen[l];
  }
  function get(name) {
    if (!cache[name]) {
      cache[name] = fetch(TH.base + '/data/' + name + '.json').then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      });
    }
    return cache[name];
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  var regions = {};
  if (page) try { regions = JSON.parse(page.getAttribute('data-followed') || '{}'); } catch (e) {}
  function regionName(id) { var r = regions[id]; return r ? (lang() === 'sv' && r.sv) || r.fi : id; }
  function nameOf(f) { return (lang() === 'sv' && f.sv) || f.name; }
  function fmtDate(iso) { var p = iso.split('-'); return +p[2] + '.' + +p[1] + '.' + p[0]; }

  function renderList() {
    var list = page.querySelector('[data-followed-list]');
    var empty = page.querySelector('[data-followed-empty]');
    var follows = read();
    list.textContent = '';
    empty.hidden = follows.length > 0;
    page.querySelector('[data-followed-filled]').hidden = !follows.length;
    follows.forEach(function (f) {
      var li = el('li', 'row followed-row');
      var main = el('span', 'title');
      var a = el('a', null, nameOf(f)); a.href = f.href;
      main.appendChild(a);
      main.appendChild(el('span', 'sub', t('kind_' + f.k) + (f.sub ? ' · ' + f.sub : '')));
      li.appendChild(main);
      var b = el('button', 'btn small secondary', t('unfollow'));
      b.type = 'button';
      b.setAttribute('aria-label', t('unfollow') + ': ' + nameOf(f));
      b.addEventListener('click', function () { toggle(f); renderNews(); });
      li.appendChild(b);
      list.appendChild(li);
    });
  }

  function keep(r) { return r.twin !== 'dup' && (!r.twin || r.twin === (lang() === 'sv' ? 'sv' : 'fi')); }

  function renderNews() {
    var box = page.querySelector('[data-followed-news]');
    var follows = read();
    if (!follows.length) { box.textContent = ''; return; }
    var need = {};
    follows.forEach(function (f) {
      need[{ region: 'meetings', body: 'meetings', topic: 'items', person: 'ballots' }[f.k]] = true;
      if (f.k === 'person') need.votes = true; // for the titles of the items voted on
    });
    var names = Object.keys(need);
    box.textContent = '';
    box.appendChild(el('p', 'note', t('followedLoading')));
    Promise.all(names.map(function (n) { return get(n).catch(function () { return []; }); })).then(function (sets) {
      var data = {};
      names.forEach(function (n, i) { data[n] = sets[i]; });
      var rows = [], seenUrl = {}, titles = null;
      function add(r) { var k = r.url + '|' + r.text; if (!seenUrl[k]) { seenUrl[k] = 1; rows.push(r); } }
      follows.forEach(function (f) {
        if (f.k === 'region' || f.k === 'body') {
          (data.meetings || []).forEach(function (m) {
            if (!keep(m)) return;
            if (f.k === 'region' ? m.region !== f.id : m.url.indexOf(f.href) !== 0) return;
            add({ date: m.date, url: m.url, text: m.body, sub: regionName(m.region) + ' · ' + (m.stage === 'agenda' ? t('agenda') : t('minutes')) + ' · ' + m.items + ' ' + t('itemsCount') + (m.votes ? ' · ' + m.votes + ' ' + t('votesCount') : ''), from: f });
          });
        } else if (f.k === 'topic') {
          (data.items || []).forEach(function (it) {
            if (!keep(it) || (it.topics || []).indexOf(f.id) < 0) return;
            add({ date: it.date, url: it.url, text: (it.number ? '§ ' + it.number + ' ' : '') + it.title, sub: regionName(it.region) + ' · ' + it.body, from: f });
          });
        } else if (f.k === 'person') {
          if (!titles) { titles = {}; (data.votes || []).forEach(function (v) { titles[v.url] = v.title; }); }
          (data.ballots || []).forEach(function (b) {
            if (b.person !== f.id) return;
            add({ date: b.date, url: b.url, text: t('votedAs') + ' ' + t(b.side).toLowerCase() + ': ' + (b.number ? '§ ' + b.number + ' ' : '') + (titles[b.url] || b.body),
              sub: b.body, from: f });
          });
        }
      });
      rows.sort(function (a, b) { return b.date < a.date ? -1 : b.date > a.date ? 1 : 0; });
      rows = rows.slice(0, MAX_NEWS);

      // What counts as new: links not on this list the last time the reader opened it.
      var l = lang(), seen = seenBefore(l), seenSet = {};
      (seen || []).forEach(function (u) { seenSet[u] = 1; });
      try { store.setItem(SEEN + '-' + l, JSON.stringify(rows.map(function (r) { return r.url + '|' + r.text; }))); } catch (e) {}

      box.textContent = '';
      if (!rows.length) { box.appendChild(el('p', 'note', t('followedNoNews'))); return; }
      var ul = el('ul', 'list');
      rows.forEach(function (r) {
        var li = el('li');
        var a = el('a', 'row'); a.href = r.url;
        a.appendChild(el('span', 'date', fmtDate(r.date)));
        var title = el('span', 'title', r.text);
        title.appendChild(el('span', 'sub', nameOf(r.from) + ' · ' + r.sub));
        a.appendChild(title);
        var side = el('span', 'side');
        if (seen && !seenSet[r.url + '|' + r.text]) side.appendChild(el('span', 'chip vote', t('followedNew')));
        a.appendChild(side);
        li.appendChild(a);
        ul.appendChild(li);
      });
      box.appendChild(ul);
    });
  }

  if (page) {
    page.querySelector('[data-followed-nojs]').hidden = true;
    document.addEventListener('langchange', function () { renderList(); renderNews(); });
    renderNews();
  }
  refresh();
})();
