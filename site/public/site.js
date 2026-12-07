// Shared page behaviour: language and theme switches, the menu, Ctrl+K search and copy buttons.
(function () {
  var d = document.documentElement;
  var TH = window.TH || { base: '', ui: {} };

  function lang() { return d.dataset.lang || 'fi'; }
  function t(key) { var s = TH.ui[key]; return s ? (s[lang()] || s.fi) : key; }
  function save(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  // ---------------------------------------------------------------- language
  // Attributes cannot hold several languages, so swap them in place.
  function applyLang() {
    var l = lang();
    document.querySelectorAll('[data-fi-placeholder]').forEach(function (el) {
      el.setAttribute('placeholder', el.getAttribute('data-' + l + '-placeholder') || el.getAttribute('data-fi-placeholder'));
    });
    document.querySelectorAll('[data-lang-select]').forEach(function (s) { s.value = l; });
    panelText(); themeText(); applyTheme();
  }
  document.querySelectorAll('[data-lang-select]').forEach(function (s) {
    s.addEventListener('change', function () {
      d.dataset.lang = s.value; d.lang = s.value; save('lang', s.value);
      document.dispatchEvent(new CustomEvent('langchange', { detail: s.value }));
    });
  });
  document.addEventListener('langchange', applyLang);

  // The search dialog and the back-to-top button only work with scripts, so they are built
  // here rather than repeated in the HTML of every page (the site is near the Pages size limit).
  var tpl = document.createElement('template');
  tpl.innerHTML = '<button type="button" class="to-top" data-to-top data-js-ui hidden>'
    + '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>'
    + '<span class="sr-only" data-ui="backToTop"></span></button>'
    + '<dialog class="search-dialog" data-js-ui><div class="dialog-head"><p data-ui="searchHint"></p>'
    + '<button type="button" class="tool" data-search-close data-ui="close"></button></div>'
    + '<div class="dialog-body"><div id="search-modal" class="pf"></div></div></dialog>';
  document.body.appendChild(tpl.content);
  function panelText() {
    var sd = document.querySelector('.search-dialog');
    if (sd) sd.setAttribute('aria-label', t('search'));
    document.querySelectorAll('[data-js-ui] [data-ui], [data-js-ui][data-ui]').forEach(function (el) { el.textContent = t(el.getAttribute('data-ui')); });
  }

  // ------------------------------------------------- theme and easy view
  // The Novus look follows Vahtikissa's: a theme picker behind a small square icon and an
  // "easy view" switch in the header. "system" means no saved choice: Novus, light or dark.
  var THEMES = ['system', 'novus', 'novus-dark', 'light', 'dark', 'forest', 'dusk', 'contrast'];
  var themeSelect = null;
  var themeControl = document.querySelector('[data-theme-control]');
  if (themeControl) {
    themeSelect = document.createElement('select');
    themeSelect.className = 'theme-select';
    THEMES.forEach(function (th) { var o = document.createElement('option'); o.value = th; themeSelect.appendChild(o); });
    themeControl.appendChild(themeSelect);
    themeControl.hidden = false;
    themeSelect.addEventListener('change', function () {
      var v = themeSelect.value;
      if (v === 'system') {
        try { localStorage.removeItem('theme'); } catch (e) {}
        v = matchMedia('(prefers-color-scheme: dark)').matches ? 'novus-dark' : 'novus';
      } else save('theme', v);
      d.dataset.theme = v; applyTheme();
    });
  }
  function themeText() {
    if (!themeSelect) return;
    themeSelect.setAttribute('aria-label', t('colourTheme'));
    themeSelect.title = t('colourTheme');
    Array.prototype.forEach.call(themeSelect.options, function (o) { o.textContent = t('theme_' + o.value); });
  }
  function applyTheme() {
    var saved = null;
    try { saved = localStorage.getItem('theme'); } catch (e) {}
    if (themeSelect) themeSelect.value = saved && THEMES.indexOf(saved) > 0 ? saved : 'system';
    document.querySelectorAll('[data-easy-toggle]').forEach(function (b) { b.setAttribute('aria-checked', String(d.dataset.easy === '1')); });
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', getComputedStyle(d).getPropertyValue('--surface').trim() || '#f9fbf8');
  }
  document.querySelectorAll('[data-easy-toggle]').forEach(function (b) {
    b.addEventListener('click', function () {
      var on = d.dataset.easy !== '1';
      if (on) d.dataset.easy = '1'; else delete d.dataset.easy;
      save('easy', on ? '1' : '0'); applyTheme();
    });
  });

  // -------------------------------------------------------------------- menu
  // A flyout under the header, grouped like Vahtikissa's: each link has an icon and a line of
  // explanation, and the group holding the current page starts open.
  var ICON = {
    home: 'M3 11l9-7 9 7M5 10v10h5v-6h4v6h5V10',
    star: 'M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z',
    gavel: 'M4 21h10M14 4l6 6M11 7l6 6M8.5 9.5l6 6M12.5 5.5l-6 6',
    calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
    ballot: 'M4 12h16v8H4zM7 12V4h10v8M10 8l1.5 1.5L14 7',
    tag: 'M3 12V4h8l9 9-8 8zM7.5 7.5h.01',
    bulb: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z',
    people: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.5-3.5 3.2-6 6.5-6s6 2.5 6.5 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14c2 .7 3.3 3 3.5 6',
    pin: 'M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
    map: 'M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14',
    card: 'M3 5h18v14H3zM7 10h4M7 14h6M15 9h2v4h-2z',
    flag: 'M5 21V4M5 4h11l-2 4 2 4H5',
    chart: 'M4 20h16M7 16v-5M12 16V7M17 16v-8',
    coins: 'M3 7h18v10H3zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
    pie: 'M12 3v9h9A9 9 0 1 1 12 3zM15 3.5A8 8 0 0 1 20.5 9H15z',
    wallet: 'M4 7h15v12H4zM4 7l11-3v3M15 13h2',
    heart: 'M12 20s-7.5-4.6-9-9.2C2 7.2 4.3 4.5 7.3 4.5c2 0 3.6 1.2 4.7 2.8 1.1-1.6 2.7-2.8 4.7-2.8 3 0 5.3 2.7 4.3 6.3C19.5 15.4 12 20 12 20z',
    scale: 'M12 4v16M6 20h12M4 8h16M7 8l-3 7h6zM17 8l-3 7h6z',
    info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5h.01',
    data: 'M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3'
  };
  var MENU = [
    ['', 'overview', 'nav_overview', 'home'],
    ['seuratut', 'followed', 'nav_followed', 'star'],
    { g: 'nav_g_decisions', hint: 'nav_g_decisionsHint', icon: 'gavel', items: [
      ['kokoukset', 'meetings', 'nav_meetings', 'calendar'],
      ['aanestykset', 'votes', 'nav_votes', 'ballot'],
      ['aiheet', 'topics', 'nav_topics', 'tag'],
      ['aloitteet', 'initiatives', 'nav_initiatives', 'bulb']] },
    { g: 'nav_g_people', hint: 'nav_g_peopleHint', icon: 'people', items: [
      ['alueet', 'regions', 'nav_regions', 'pin'],
      ['kartta', 'map', 'nav_map', 'map'],
      ['valtuutetut', 'councillors', 'nav_councillors', 'card'],
      ['puolueet', 'parties', 'nav_parties', 'flag'],
      ['aluevaalit-2025', 'election', 'nav_election', 'chart'],
      ['vaalirahoitus', 'campaignFunding', 'nav_funding', 'coins']] },
    { g: 'nav_g_money', hint: 'nav_g_moneyHint', icon: 'pie', items: [
      ['talous', 'finances', 'nav_finances', 'wallet'],
      ['palvelut', 'indicatorsTitle', 'nav_indicators', 'heart'],
      ['vertailu', 'compare', 'nav_compare', 'scale']] },
    ['tietoa', 'about', 'nav_about', 'info'],
    ['avoin-data', 'openData', 'nav_openData', 'data']
  ];
  function icon(name) {
    return '<svg class="nav-icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + ICON[name] + '"/></svg>';
  }
  function copy(label, hint, tag) {
    return '<span class="nav-copy"><' + tag + ' data-ui="' + label + '"></' + tag + '><small data-ui="' + hint + '"></small></span>';
  }
  var here = location.pathname.replace(/index\.html$/, '');
  function hrefOf(slug) { return TH.base + '/' + (slug ? slug + '/' : ''); }
  function isHere(slug) { var h = hrefOf(slug); return slug ? here.indexOf(h) === 0 : here === h; }
  function link(it) {
    var cur = isHere(it[0]);
    return '<a href="' + hrefOf(it[0]) + '"' + (cur ? ' aria-current="page"' : '') + '>' + icon(it[3]) + copy(it[1], it[2], 'span')
      + (it[0] === 'seuratut' ? '<span class="follow-count" data-follow-count hidden></span>' : '') + '</a>';
  }
  var menuBtn = document.querySelector('.menu-button');
  var panel = document.getElementById('menu-panel');
  if (menuBtn && panel) {
    var html = '';
    MENU.forEach(function (m) {
      if (Array.isArray(m)) { html += link(m); return; }
      var open = m.items.some(function (it) { return isHere(it[0]); });
      html += '<details data-nav-group' + (open ? ' open' : '') + '><summary>' + icon(m.icon) + copy(m.g, m.hint, 'span')
        + '</summary><ul>' + m.items.map(function (it) { return '<li>' + link(it) + '</li>'; }).join('') + '</ul></details>';
    });
    var nav = panel.querySelector('nav');
    nav.innerHTML = html;
    nav.setAttribute('data-js-ui', '');
    panel.classList.add('built');
    function setMenu(open) {
      panel.classList.toggle('open', open);
      menuBtn.setAttribute('aria-expanded', String(open));
      menuBtn.setAttribute('aria-label', t(open ? 'closeMenu' : 'openMenu'));
    }
    menuBtn.addEventListener('click', function () { setMenu(!panel.classList.contains('open')); });
    document.addEventListener('click', function (e) {
      if (panel.classList.contains('open') && !panel.contains(e.target) && !menuBtn.contains(e.target)) setMenu(false);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && panel.classList.contains('open')) { setMenu(false); menuBtn.focus(); }
    });
    document.addEventListener('langchange', function () { setMenu(panel.classList.contains('open')); });
    setMenu(false);
  }

  // ------------------------------------------------------------------ search
  var PF = {
    fi: {
      placeholder: 'Hae päätöksistä', clear_search: 'Tyhjennä', load_more: 'Näytä lisää tuloksia',
      search_label: 'Hae sivustolta', filters_label: 'Rajaa', zero_results: 'Ei tuloksia haulle [SEARCH_TERM]',
      many_results: '[COUNT] tulosta haulle [SEARCH_TERM]', one_result: '[COUNT] tulos haulle [SEARCH_TERM]',
      alt_search: 'Ei tuloksia haulle [SEARCH_TERM]. Näytetään tulokset haulle [DIFFERENT_TERM]',
      search_suggestion: 'Ei tuloksia haulle [SEARCH_TERM]. Kokeile jotakin näistä:', searching: 'Haetaan [SEARCH_TERM]...',
    },
    sv: {
      placeholder: 'Sök bland beslut', clear_search: 'Rensa', load_more: 'Visa fler resultat',
      search_label: 'Sök på webbplatsen', filters_label: 'Filter', zero_results: 'Inga resultat för [SEARCH_TERM]',
      many_results: '[COUNT] resultat för [SEARCH_TERM]', one_result: '[COUNT] resultat för [SEARCH_TERM]',
      alt_search: 'Inga resultat för [SEARCH_TERM]. Visar resultat för [DIFFERENT_TERM] i stället',
      search_suggestion: 'Inga resultat för [SEARCH_TERM]. Pröva någon av följande sökningar:', searching: 'Söker efter [SEARCH_TERM]...',
    },
    en: { placeholder: 'Search decisions (in Finnish or Swedish)' },
  };
  var loading = null;
  function loadPagefind() {
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var css = document.createElement('link');
      css.rel = 'stylesheet'; css.href = TH.base + '/pagefind/pagefind-ui.css';
      document.head.appendChild(css);
      var s = document.createElement('script');
      s.src = TH.base + '/pagefind/pagefind-ui.js';
      s.onload = function () { resolve(window.PagefindUI); };
      s.onerror = reject;
      document.head.appendChild(s);
    });
    return loading;
  }
  function processResult(r) {
    if (r.meta && r.meta.date && r.meta.body) r.meta.title = r.meta.title + ' (' + r.meta.body + ', ' + r.meta.date + ')';
    if (r.meta) { delete r.meta.body; delete r.meta.date; }
    return r;
  }
  /** Mounts Pagefind UI into `selector`; returns the instance. Used by the dialog and /haku/. */
  window.THsearch = function (selector, opts) {
    return loadPagefind().then(function (PagefindUI) {
      var el = document.querySelector(selector);
      el.innerHTML = '';
      return new PagefindUI(Object.assign({
        element: selector, showSubResults: true, showImages: false, resetStyles: false,
        translations: PF[lang()], processResult: processResult,
      }, opts || {}));
    });
  };
  var dialog = document.querySelector('.search-dialog');
  var modal = null, modalLang = null;
  function openSearch() {
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
    if (!modal || modalLang !== lang()) {
      modalLang = lang();
      modal = window.THsearch('#search-modal', { autofocus: true });
    }
    modal.then(function () {
      var input = dialog.querySelector('input');
      if (input) input.focus();
    });
  }
  document.querySelectorAll('[data-search-open]').forEach(function (b) { b.addEventListener('click', openSearch); });
  document.querySelectorAll('[data-search-close]').forEach(function (b) { b.addEventListener('click', function () { dialog.close(); }); });
  if (dialog) dialog.addEventListener('click', function (e) { if (e.target === dialog) dialog.close(); });
  document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); openSearch(); }
    else if (e.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || '')) { e.preventDefault(); openSearch(); }
  });

  // ------------------------------------------------------------ table labels
  // Phones show table rows as cards; number and date cells then carry their column name.
  // A <T> label's Swedish or English text lives in ui.css as ::before content.
  function label(el, l) {
    var u = el.querySelector('u-i[k]');
    if (u && l !== 'fi') {
      var c = getComputedStyle(u, '::before').content;
      if (c && c !== 'none' && c !== 'normal') { try { return JSON.parse(c); } catch (e) { return c.slice(1, -1); } }
    }
    var h = u || el.querySelector('.' + l) || el.querySelector('.fi') || el;
    return h.textContent.trim();
  }
  function labelTables() {
    var l = lang();
    document.querySelectorAll('table.data.stack').forEach(function (table) {
      var heads = table.querySelectorAll('thead th');
      if (!heads.length) return;
      table.querySelectorAll('tbody tr').forEach(function (tr) {
        Array.prototype.forEach.call(tr.children, function (td, i) {
          if (i === 0 || !heads[i] || !td.matches('.num, .date') || td.hasAttribute('data-nolabel')) return;
          td.setAttribute('data-label', label(heads[i], l));
        });
      });
    });
  }
  labelTables();
  document.addEventListener('langchange', labelTables);

  // ------------------------------------------------------------ copy buttons
  document.querySelectorAll('[data-copy]').forEach(function (b) {
    b.addEventListener('click', function () {
      var el = document.getElementById(b.getAttribute('data-copy'));
      if (!el || !navigator.clipboard) return;
      navigator.clipboard.writeText(el.textContent.trim()).then(function () {
        b.classList.add('done');
        setTimeout(function () { b.classList.remove('done'); }, 1600);
      });
    });
  });

  // ------------------------------------------------------------ back to top
  // Shown once the reader has scrolled a screen down (ported from Vahtikissa). The header is
  // sticky, so a marker a screen below the top of the page is watched instead.
  var toTop = document.querySelector('[data-to-top]');
  if (toTop && 'IntersectionObserver' in window) {
    var marker = document.createElement('span');
    marker.setAttribute('aria-hidden', 'true');
    marker.style.cssText = 'position:absolute;top:0;left:0;width:1px;height:100vh;pointer-events:none';
    document.body.prepend(marker);
    new IntersectionObserver(function (entries) {
      var e = entries[0];
      toTop.hidden = e.isIntersecting || e.boundingClientRect.top >= 0;
    }).observe(marker);
    toTop.addEventListener('click', function () {
      var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
      var main = document.getElementById('main');
      if (main) { main.setAttribute('tabindex', '-1'); main.focus({ preventScroll: true }); }
    });
  }

  applyLang();
})();
