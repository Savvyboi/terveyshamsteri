import { strings } from '../lib/i18n';

// Runs in <head> before the page paints: picks language and theme, and hands site.js its
// UI strings. A shared file instead of inline code keeps it out of every page's HTML.
const base = import.meta.env.BASE_URL.replace(/\/$/, '');
const ui = strings(['search', 'searchHint', 'backToTop', 'searchPlaceholder', 'menu', 'close', 'theme', 'theme_light', 'theme_dark', 'theme_forest', 'theme_dusk', 'theme_contrast', 'easyView', 'easyViewHint',
  'unfollow', 'kind_region', 'kind_body', 'kind_topic', 'kind_person', 'followedNew', 'followedNoNews', 'followedLoading',
  'votedAs', 'jaa', 'ei', 'tyhja', 'poissa', 'agenda', 'minutes', 'itemsCount', 'votesCount']);

const code = `window.TH = ${JSON.stringify({ base, ui })};
// Language: ?lang= > saved choice > browser language. Theme: saved choice > system setting.
(function () {
  var d = document.documentElement, saved = {};
  try { saved = { lang: localStorage.getItem('lang'), theme: localStorage.getItem('theme'), easy: localStorage.getItem('easy') }; } catch (e) {}
  var nav = (navigator.language || '').slice(0, 2);
  var lang = new URLSearchParams(location.search).get('lang') || saved.lang || (nav === 'sv' || nav === 'en' ? nav : 'fi');
  if (['fi', 'sv', 'en'].indexOf(lang) < 0) lang = 'fi';
  d.dataset.lang = lang; d.lang = lang;
  var theme = saved.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark'
    : matchMedia('(prefers-contrast: more)').matches ? 'contrast' : 'light');
  if (['light', 'dark', 'forest', 'dusk', 'contrast'].indexOf(theme) < 0) theme = 'light';
  d.dataset.theme = theme;
  if (saved.easy === '1') d.dataset.easy = '1';
})();
`;

export function GET() {
  return new Response(code, { headers: { 'Content-Type': 'text/javascript' } });
}
