# Tweb (Triplan) sample pages

Raw responses saved byte-for-byte from five wellbeing services county Tweb sites on 2026-12-04,
for writing and testing the Tweb parser. The hosts' robots.txt disallows all crawlers; they were
fetched once, slowly (one request at a time, >= 5.5 s apart, honest User-Agent), per the README
section "Hosts that disallow crawlers". Each site folder has an `index.txt`:
file, URL, HTTP status, Content-Type, note. PDFs over 2 MB were not saved (listed with `-`).

File names: `pk-*` minutes (pöytäkirjat), `epj-*` agendas (esityslistat);
`01` entry page, `02` meeting list for one body, `03` item list of the latest meeting,
`04` item pages, `05` whole-meeting document, `06` attachment list of one item.

Flow seen on all five sites:

- `ktwebscr/pk_tek_tweb.htm` / `epj_tek_tweb.htm`: search page, no meeting links. Bodies are
  `<option value="<id>">` in `<select name="kirjaamo">`. Meeting list = `POST ktwebscr/pk_kokl_tweb.htm`
  (or `epj_kokl_tweb.htm`) with `oper=where&kirjaamo=<id>&pvm1=&pvm2=` (dates `pp.kk.vvvv`, optional).
  The second form posts to `pk_asil2_tweb.htm` (item search by text / diary number).
- Meeting list: links `pk_asil_tweb.htm?bid=<meeting id>` labelled `d.m.yyyy hh:mm`, newest first.
- Item list: `fileshow?doctype=7&docid=<id>` = item as HTML, `fileshow?doctype=3&docid=<id>` = same
  item as PDF; the first doctype=3 link is the whole minutes/agenda PDF; `pk_attn_tweb.htm?id=<docid>`
  (`epj_attn_tweb.htm`) = the item's attachment list, whose links are `fileshow?doctype=3&docid=..&version=1`.
- Encoding: Tweb pages are windows-1252 (`<meta charset="windows-1252">`; Content-Type has no charset).
  `fileshow?doctype=7` item documents are UTF-16 little-endian **without a BOM**
  (`Content-Type: text/html; charset=utf-16`), with no meta charset: decode as `utf-16-le`.
