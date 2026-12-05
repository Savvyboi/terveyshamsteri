"""Triplan Tweb (KTweb), e.g. https://phhyky-julkaisu.tweb.fi/ktwebscr/pk_tek_tweb.htm

  ktwebscr/pk_tek_tweb.htm                 search page; bodies are <option value="{id}"> in
                                           <select name="kirjaamo"> (no meeting links)
  POST ktwebscr/pk_kokl_tweb.htm           meetings of a body: oper=where&kirjaamo={id}&pvm1=&pvm2=
                                           -> links pk_asil_tweb.htm?bid={meeting}, 'd.m.yyyy hh:mm'
  ktwebscr/pk_asil_tweb.htm?bid={meeting}  items: § number, fileshow?doctype=7&docid= (item as HTML),
                                           fileshow?doctype=3&docid= (PDF), pk_attn_tweb.htm?id= (attachments);
                                           a 'Kooste (PDF)' row links the whole minutes
  ktwebscr/fileshow?doctype=7&docid={id}   one item: h1 '§ 30 Title', h2 section headings

`pk_` pages are minutes (pöytäkirjat), `epj_` pages agendas (esityslistat); a meeting has the
same bid in both. Tweb pages are windows-1252; item documents are UTF-16 LE without a BOM.

The Tweb hosts disallow crawlers in robots.txt and do not answer GitHub's servers, so the
regions are fetched gently from a computer in Finland (scrape-local.yml). To keep requests
down, an item's attachment list is linked, not fetched.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import requests

from ..models import Attachment, Body, Item, Meeting, MeetingRef, Participant
from ..text import body_type, html_text, parse_fi_date, slugify, soup
from .base import _STAFF_ROLE, Adapter, fill_item_from_text
from .cloudnc import _status
from .sttinfo import pdf_text

log = logging.getLogger(__name__)

# Items that hold the attendance list rather than a decision.
_ATTENDANCE = re.compile(r"läsnäolijat|osallistuja|kansilehti|närvarande|deltagare", re.IGNORECASE)
_APPEAL = re.compile(r"oikaisuvaatimus(?:ohje)?|muutoksenhaku|besvärsanvisning|rättelseyrkande", re.IGNORECASE)


def decode_page(content: bytes) -> str:
    """Tweb's own pages: windows-1252, declared only in a meta tag."""
    m = re.search(rb'charset="?([\w-]+)', content[:2000])
    enc = m.group(1).decode() if m else "windows-1252"
    try:
        return content.decode(enc, errors="replace")
    except LookupError:
        return content.decode("windows-1252", errors="replace")


def decode_doc(content: bytes) -> str:
    """Item documents: UTF-16 LE without a BOM (the header just says utf-16)."""
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16", errors="replace")
    if len(content) > 1 and content[1:2] == b"\x00":
        return content[: len(content) // 2 * 2].decode("utf-16-le", errors="replace")
    return decode_page(content)


class TwebAdapter(Adapter):
    platform = "tweb"

    def _url(self, kind: str, page: str) -> str:
        return f"{self.base}/ktwebscr/{kind}_{page}"

    # ------------------------------------------------------------ bodies
    def list_bodies(self) -> list[Body]:
        entry = self._url("pk", "tek_tweb.htm")
        doc = soup(decode_page(self.fetcher.get(entry).content))
        select = doc.find("select", attrs={"name": "kirjaamo"})
        bodies: dict[str, Body] = {}
        for opt in (select.find_all("option") if select else []):
            kid, name = (opt.get("value") or "").strip(), opt.get_text(" ", strip=True)
            if not kid or not name:
                continue  # 'Kaikki toimielimet'
            name = _clean_body_name(name)
            # The kirjaamo id rides along in the fragment: the meeting list is a POST.
            bodies.setdefault(kid, Body(id=slugify(name), name=name, url=f"{entry}#kirjaamo={kid}",
                                        type=body_type(name)))
        if not bodies:
            log.warning("no bodies found on %s", entry)
        return list(bodies.values())

    # ------------------------------------------------------------ meetings
    def list_meetings(self, body: Body) -> list[MeetingRef]:
        kid = body.url.rsplit("#kirjaamo=", 1)[-1]
        minutes = self._meetings("pk", kid)
        agendas = self._meetings("epj", kid)
        refs = [MeetingRef(body=body, date=d, url=self._url("pk", f"asil_tweb.htm?bid={bid}"), stage="minutes")
                for bid, d in minutes.items()]
        # An agenda whose minutes are not out yet. It is stored under the minutes URL, so the
        # meeting keeps its id when the minutes replace the agenda.
        refs += [MeetingRef(body=body, date=d, url=self._url("pk", f"asil_tweb.htm?bid={bid}"), stage="agenda")
                 for bid, d in agendas.items() if bid not in minutes]
        return refs

    def _meetings(self, kind: str, kid: str) -> dict[str, str]:
        r = self.fetcher.post(self._url(kind, "kokl_tweb.htm"), {"oper": "where", "kirjaamo": kid, "pvm1": "", "pvm2": ""})
        return parse_meeting_list(decode_page(r.content))

    def fetch_meeting(self, ref: MeetingRef) -> Meeting:
        bid = parse_qs(urlsplit(ref.url).query).get("bid", [""])[0]
        kind = "epj" if ref.stage == "agenda" else "pk"
        page = self._url(kind, f"asil_tweb.htm?bid={bid}")
        doc = soup(decode_page(self.fetcher.get(page).content))
        meeting = Meeting(id="", region=self.region["id"], body_id=ref.body.id, body_name=ref.body.name,
                          date=ref.date, stage=ref.stage, source_url=page, language=self.language)
        # The date comes from the meeting list. The caption is no help: it starts with the body
        # name, which can carry a date of its own ('tulevaisuuslautakunta (alkaen 1.6.2025)').
        items, meeting.pdf_url = parse_item_list(doc, page)
        attendance = [it for it in items if not it.number and _ATTENDANCE.search(it.title)]
        meeting.items = [it for it in items if it not in attendance and not _APPEAL.search(it.title)]

        # The attendance document of minutes says who was there; an agenda's lists the invited.
        if attendance and ref.stage != "agenda":
            text = document_text(self.fetcher.get(attendance[0].source_url).content)
            meeting.participants, meeting.time, meeting.place = parse_attendance(text)

        for item in meeting.items:
            try:
                raw = self.fetcher.get(item.source_url).content
            except requests.HTTPError as e:
                # A withdrawn item document must not cost us the whole meeting.
                if _status(e) not in (404, 410):
                    raise
                log.warning("item document gone, keeping title only: %s (%s)", item.source_url, e)
                continue
            text = document_text(raw, item)
            if not text.strip():
                item.redacted = True
                continue
            fill_item_from_text(item, text, self.epoch.get("newest_first", False))
        return meeting


def _clean_body_name(name: str) -> str:
    """'Päijät-Hämeen hyvinvointialueen tarkastuslautakunta (alkaen 1.6.2025)' -> without the period."""
    return re.sub(r"\s*\((?:alkaen|päättyen|från|till)[^)]*\)\s*$", "", name).strip()


def parse_meeting_list(html: str) -> dict[str, str]:
    """{bid: ISO date} from a meeting list page, newest first as listed."""
    out: dict[str, str] = {}
    for a in soup(html).find_all("a", href=True):
        m = re.search(r"_asil_tweb\.htm\?\+?bid=(\d+)", a["href"])
        date = parse_fi_date(a.get_text(" ", strip=True)) if m else None
        if m and date:
            out.setdefault(m.group(1), date)
    return out


def parse_item_list(doc, page: str) -> tuple[list[Item], str | None]:
    items: list[Item] = []
    pdf_url = None
    for tr in doc.find_all("tr"):
        cells = tr.find_all("td")
        links = [a for c in cells for a in c.find_all("a", href=True)]
        if len(cells) == 1 and links and "doctype=3" in links[0]["href"]:
            pdf_url = pdf_url or urljoin(page, links[0]["href"])   # 'Kooste (PDF)'
            continue
        if len(cells) < 2:
            continue
        html_link = next((a for a in cells[1].find_all("a", href=True) if "doctype=7" in a["href"]), None)
        pdf_link = next((a for a in cells[1].find_all("a", href=True) if "doctype=3" in a["href"]), None)
        if not html_link and not pdf_link:
            continue
        title = (html_link or pdf_link).get_text(" ", strip=True)
        number = re.sub(r"[^\dA-Za-z]", "", cells[0].get_text(" ", strip=True))
        item = Item(number=number, title=title, source_url=urljoin(page, (html_link or pdf_link)["href"]),
                    pdf_url=urljoin(page, pdf_link["href"]) if pdf_link else None)
        if len(cells) > 2:
            att = cells[2].find("a", href=True)
            if att:
                count = att.get_text(" ", strip=True)
                item.attachments.append(Attachment(title=f"Liitteet ({count})", url=urljoin(page, att["href"])))
        items.append(item)
    return items, pdf_url


def document_text(raw: bytes, item: Item | None = None) -> str:
    """Text of an item document. Most items have an HTML version (doctype=7); some, e.g. older
    Päijät-Häme committee minutes, only a PDF (doctype=3), which is read in memory."""
    if raw[:5] == b"%PDF-":
        try:
            text = pdf_text(raw)
        except Exception as e:  # noqa: BLE001 - a broken PDF keeps the item's title
            log.warning("item PDF unreadable: %s", e)
            return ""
        text = re.sub(r"[ \t]+\n", "\n", text)
        if item is not None and not item.diary_number:
            m = re.search(r"\b([A-ZÅÄÖ]{2,}[\w-]*/\d+/(?:[\d.]+/)?\d{4})\b", text[:1500])
            if m:
                item.diary_number = m.group(1)
        if item is not None and item.title:
            # Drop the page header and the heading up to the item title.
            words = item.title.split()[:6]
            m = re.search(r"\s+".join(map(re.escape, words)), text) if words else None
            if m and m.start() < 1500:
                text = text[m.end():]
        return re.sub(r"\n{3,}", "\n\n", text).strip()
    return item_text(decode_doc(raw), item)


def item_text(html: str, item: Item | None = None) -> str:
    """Item text after its h1 ('§ 30 Title'), with the diary number taken from the header."""
    doc = soup(html)
    for a in doc.find_all("a", href=re.compile(r"^javascript:", re.IGNORECASE)):
        a.decompose()   # '« Palaa edelliselle sivulle'
    root = doc.body or doc
    full = html_text(root)
    h1 = doc.find("h1")
    head = h1.get_text(" ", strip=True) if h1 else ""
    if item is not None and not item.diary_number:
        header = full[: full.find(head)] if head and head in full else full[:600]
        m = re.search(r"(?:Asianumero|Diaarinumero|Dnro)\s*:?\s*([A-ZÅÄÖ][\w-]*/[\d.]+/[\d./]+\d)", full[:1500]) \
            or re.search(r"^([A-ZÅÄÖ]{2,}[\w-]*/\d+/(?:[\d.]+/)?\d{4})\s*$", header, re.MULTILINE)
        if m:
            item.diary_number = m.group(1)
    if head and head in full:
        full = full[full.find(head) + len(head):]
    full = re.sub(r"^Päätös-\s*ehdotus\s*$", "Päätösehdotus", full, flags=re.MULTILINE)
    full = re.sub(r"^-{5,}\s*$", "", full, flags=re.MULTILINE)
    # Päijät-Häme prints the current handling first and the earlier bodies' handlings after a
    # 'Päätöshistoria' line. Put the history first, as the other sites do, so the last
    # proposal and decision are the current ones.
    hist = re.search(r"^(?:Päätöshistoria|Beslutshistorik)\s*$", full, flags=re.MULTILINE)
    if hist:
        full = full[hist.end():] + "\n\n" + full[:hist.start()]
    return re.sub(r"\n{3,}", "\n\n", full).strip()


_MEMBERS = re.compile(r"(?:saapuvilla|paikalla) olleet (?:jäsenet|varavaltuutetut|varajäsenet)|jäsenet|"
                      r"osallistujat|valtuutetut|varavaltuutetut|läsnä|närvarande ledamöter|ledamöter", re.IGNORECASE)
_OTHERS = re.compile(r"muut (?:läsnäolijat|osallistujat|saapuvilla olleet|paikalla olleet)|kutsuttuna|"
                     r"asiantuntijat|övriga närvarande|övriga deltagare", re.IGNORECASE)
_ABSENT = re.compile(r"poissa(?: olleet(?: jäsenet)?)?|frånvarande(?: ledamöter)?", re.IGNORECASE)
_END = re.compile(r"asiat|allekirjoitukset|allekirjoitus|pöytäkirjan (?:tarkastus|varmennus|allekirjoitus(?: ja varmennus)?)|"
                  r"pöytäkirjanpitäjä|pöytäkirja nähtävänä|"
                  r"puheenjohtaja|underskrifter|protokolljustering|ärenden", re.IGNORECASE)
_SKIP = re.compile(r"jäsen\s+varajäsen|ledamot\s+ersättare", re.IGNORECASE)
_LABELS = re.compile(r"(kokousaika|aika|tid|mötestid)|(kokouspaikka|paikka|plats|mötesplats)|kokoustauko|paus",
                     re.IGNORECASE)
_ROLE_WORD = re.compile(r"\w*(?:johtaja|päällikkö|sihteeri|lakimies|asiantuntija)", re.IGNORECASE)


def parse_attendance(text: str) -> tuple[list[Participant], str | None, str | None]:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    time = place = None
    out: list[Participant] = []
    group: str | None = None
    for i, line in enumerate(lines):
        lab = _LABELS.fullmatch(line)
        if lab and group is None:
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt and not _LABELS.fullmatch(nxt) and not _header(nxt):
                if lab.group(1):
                    bare = re.sub(r"\d{1,2}\.\d{1,2}\.\d{4}", "", nxt)
                    m = re.search(r"(\d{1,2}[.:]\d{2}(?:\s*[-–]\s*\d{1,2}[.:]\d{2})?)", bare)
                    time = re.sub(r"\s*[-–]\s*", " - ", m.group(1).replace(".", ":")) if m else time
                elif lab.group(2):
                    place = nxt[:150]
            continue
        h = _header(line)
        if h == "end":
            if group is not None:
                break
            continue
        if h:
            group = h
            continue
        if group is None or _SKIP.fullmatch(line):
            continue
        person = _person(line, group)
        if person:
            out.append(person)
    return out, time, place


def _header(line: str) -> str | None:
    t = line.rstrip(":").strip()
    if _OTHERS.fullmatch(t):
        return "other"
    if _ABSENT.fullmatch(t):
        return "absent"
    if _MEMBERS.fullmatch(t):
        return "member"
    if _END.fullmatch(t):
        return "end"
    return None


def _person(line: str, group: str) -> Participant | None:
    """'Carpelan Christa puheenjohtaja', 'Aalto Merja (VAS), Teams', 'Niina Alho, pj Heli Laurén',
    'Anne Ahonen jäsen, poissa esteellisenä § 296'. Names are the leading capitalised words;
    the site matches names in either order."""
    cut = re.search(r"[,(]", line)
    head, rest = (line[:cut.start()], line[cut.start():]) if cut else (line, "")
    tokens = head.split()
    lead = ""
    if len(tokens) >= 3 and _ROLE_WORD.fullmatch(tokens[0]):
        lead, tokens = tokens[0].lower(), tokens[1:]   # 'Toimialajohtaja Ismo Korhonen'
    name_tokens: list[str] = []
    for tok in tokens:
        if re.match(r"^[A-ZÅÄÖÜÉ][\wåäöüéÅÄÖ'’.-]*$", tok) and not re.search(r"\d", tok):
            name_tokens.append(tok)
        else:
            break
    if len(name_tokens) >= 4:
        name_tokens = name_tokens[:2]   # 'Esa Niemistö Sari Palmun henkilökohtainen varajäsen'
    if len(name_tokens) < 2:
        return None
    name = " ".join(name_tokens)
    role = " ".join([lead, " ".join(tokens[len(name_tokens):]), rest.replace("(", "").replace(")", "")])
    role = re.sub(r"\s+,", ",", re.sub(r"\s+", " ", role)).strip(" ,")
    if re.search(r"(?:^|,\s*)poissa\s*$", line, re.IGNORECASE):
        group = "absent"
    if group == "member" and _STAFF_ROLE.search(role) and not re.search(
            r"valtuutettu|varajäsen|jäsen|puheenjohtaja|\bpj\b|vpj", role, re.IGNORECASE):
        group = "other"   # 'Hyvinvointialuejohtaja Tarmo Martikainen' among the participants
    return Participant(name=name, role=role[:200], group=group)
