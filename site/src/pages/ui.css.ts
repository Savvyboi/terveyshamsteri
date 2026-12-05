import { S } from '../lib/i18n';

// Swedish and English text for every <T> label. Pages carry only the Finnish text, inside
// <u-i k="key"><t-l>…</t-l></u-i>; in another language the Finnish is hidden and this text is
// shown in its place. Screen readers read generated content, and without CSS Finnish remains.
const q = (s: string) => JSON.stringify(s.replace(/\s+/g, " "));
const rules = ['html:not([data-lang="fi"]) u-i[k] > t-l { display: none; }'];
for (const [k, v] of Object.entries(S) as [string, { fi: string; sv?: string; en?: string }][]) {
  rules.push(`[data-lang="sv"] u-i[k="${k}"]::before { content: ${q(v.sv ?? v.fi)}; }`);
  rules.push(`[data-lang="en"] u-i[k="${k}"]::before { content: ${q(v.en ?? v.fi)}; }`);
}

export function GET() {
  return new Response(rules.join('\n') + '\n', { headers: { 'Content-Type': 'text/css; charset=utf-8' } });
}
