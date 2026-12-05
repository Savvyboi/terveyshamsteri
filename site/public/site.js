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
    applyTheme();
  }
  document.querySelectorAll('[data-lang-select]').forEach(function (s) {
    s.addEventListener('change', function () {
      d.dataset.lang = s.value; d.lang = s.value; save('lang', s.value);
      document.dispatchEvent(new CustomEvent('langchange', { detail: s.value }));
    });
  });
  document.addEventListener('langchange', applyLang);

  // --------------------------------------------------------- display menu
  // Theme and easy view (both ideas from Vahtikissa), in one small menu in the header.
  var THEMES = ['light', 'dark', 'forest', 'dusk', 'contrast'];
  function buildPanel(panel) {
    var fs = document.createElement('fieldset');
    var lg = document.createElement('legend'); lg.setAttribute('data-ui', 'theme'); fs.appendChild(lg);
    THEMES.forEach(function (th) {
      var l = document.createElement('label'); l.className = 'theme-choice';
      var r = document.createElement('input'); r.type = 'radio'; r.name = 'theme'; r.value = th; r.setAttribute('data-theme-choice', '');
      var sw = document.createElement('i'); sw.className = 'swatch'; sw.setAttribute('data-swatch', th);
      var tx = document.createElement('span'); tx.setAttribute('data-ui', 'theme_' + th);
      l.appendChild(r); l.appendChild(sw); l.appendChild(tx); fs.appendChild(l);
    });
    panel.appendChild(fs);
    var e = document.createElement('label'); e.className = 'easy-choice';
    var c = document.createElement('input'); c.type = 'checkbox'; c.setAttribute('data-easy-toggle', '');
    var w = document.createElement('span');
    var b = document.createElement('b'); b.setAttribute('data-ui', 'easyView');
    var h = document.createElement('span'); h.className = 'sub'; h.setAttribute('data-ui', 'easyViewHint');
    w.appendChild(b); w.appendChild(h); e.appendChild(c); e.appendChild(w); panel.appendChild(e);
  }
  document.querySelectorAll('[data-display-panel]').forEach(buildPanel);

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
    document.querySelectorAll('[data-display-panel] [data-ui], [data-js-ui] [data-ui], [data-js-ui][data-ui]').forEach(function (el) { el.textContent = t(el.getAttribute('data-ui')); });
  }
  panelText();
  document.addEventListener('langchange', panelText);

  function applyTheme() {
    var cur = d.dataset.theme || 'light';
    document.querySelectorAll('[data-theme-choice]').forEach(function (r) { r.checked = r.value === cur; });
    document.querySelectorAll('[data-easy-toggle]').forEach(function (c) { c.checked = d.dataset.easy === '1'; });
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', getComputedStyle(d).getPropertyValue('--paper').trim() || '#f6f3ec');
  }
  document.querySelectorAll('[data-theme-choice]').forEach(function (r) {
    r.addEventListener('change', function () { d.dataset.theme = r.value; save('theme', r.value); applyTheme(); });
  });
  document.querySelectorAll('[data-easy-toggle]').forEach(function (c) {
    c.addEventListener('change', function () {
      if (c.checked) d.dataset.easy = '1'; else delete d.dataset.easy;
      save('easy', c.checked ? '1' : '0'); applyTheme();
    });
  });
  var displayMenu = document.querySelector('[data-display-menu]');
  if (displayMenu) {
    document.addEventListener('click', function (e) { if (displayMenu.open && !displayMenu.contains(e.target)) displayMenu.open = false; });
    displayMenu.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && displayMenu.open) { displayMenu.open = false; displayMenu.querySelector('summary').focus(); }
    });
  }

  // -------------------------------------------------------------------- menu
  var menuBtn = document.querySelector('.menu-button');
  var panel = document.getElementById('menu-panel');
  if (menuBtn && panel) {
    menuBtn.addEventListener('click', function () {
      var list = panel.querySelector('ul');
      if (list && !list.children.length) {
        document.querySelectorAll('.nav a').forEach(function (a) {
          var li = document.createElement('li');
          li.appendChild(a.cloneNode(true));
          list.appendChild(li);
        });
      }
      var open = panel.classList.toggle('open');
      menuBtn.setAttribute('aria-expanded', String(open));
    });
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
