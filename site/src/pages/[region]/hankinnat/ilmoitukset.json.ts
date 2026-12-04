// A county's procurement notices in short keys, for the filterable table on its procurement
// page (public/notices.js) and for download. The page renders only the newest rows itself.
import type { APIContext } from 'astro';
import { load, noticeRows, type Region } from '../../../lib/data';

export function getStaticPaths() {
  return load().regions.map((r) => ({ params: { region: r.id }, props: { r } }));
}

export function GET({ props }: APIContext) {
  const r = (props as { r: Region }).r;
  return new Response(JSON.stringify(noticeRows(r.id)), { headers: { 'content-type': 'application/json' } });
}
