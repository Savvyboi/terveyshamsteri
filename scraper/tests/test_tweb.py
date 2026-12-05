"""Tweb (Triplan) meeting sites, from pages saved byte-for-byte from the live sites (fixtures/tweb)."""

from pathlib import Path

import pytest
import requests

from terveyshamsteri.adapters import tweb
from terveyshamsteri.models import Body, MeetingRef
from terveyshamsteri.text import excluded

FIX = Path(__file__).parent / "fixtures" / "tweb"
PH = "https://phhyky-julkaisu.tweb.fi/ktwebscr"
ROUTES = {
    f"{PH}/pk_tek_tweb.htm": "paijat-hame/pk-01-entry.html",
    ("POST", f"{PH}/pk_kokl_tweb.htm", "3330"): "paijat-hame/pk-02-meetings-paijat-hameen-aluevaltuusto.html",
    ("POST", f"{PH}/pk_kokl_tweb.htm", "3337"): "paijat-hame/pk-02-meetings-paijat-hameen-aluehallitus.html",
    ("POST", f"{PH}/epj_kokl_tweb.htm", "3337"): "paijat-hame/epj-02-meetings-paijat-hameen-aluehallitus.html",
    f"{PH}/pk_asil_tweb.htm?bid=7310": "paijat-hame/pk-03-items-paijat-hameen-alueva-28-9-2026-09-30.html",
    f"{PH}/fileshow?doctype=7&docid=1158443": "paijat-hame/pk-04-item2-kansilehti-aluevaltuusto-e438fc.html",
    f"{PH}/fileshow?doctype=7&docid=1158447": "paijat-hame/pk-04-item1-hyvinvointialueen-ajankohtaiskatsau-c47dab.html",
    f"{PH}/fileshow?doctype=7&docid=1158449": "paijat-hame/pk-04-item2-hyvinvointialueen-asiakasmaksujen-p-484791.html",
    f"{PH}/fileshow?doctype=7&docid=1158451": "paijat-hame/pk-04-item3-hakemus-alijaamien-kattamisen-maara-a5cfdb.html",
}
EMPTY = b"<html><body><table></table></body></html>"


class Resp:
    def __init__(self, content):
        self.content = content


class FakeFetcher:
    def __init__(self):
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        name = ROUTES.get(url)
        if not name:
            raise requests.HTTPError(f"404 {url}")
        return Resp((FIX / name).read_bytes())

    def post(self, url, data):
        self.urls.append(("POST", url, data["kirjaamo"]))
        name = ROUTES.get(("POST", url, data["kirjaamo"]))
        return Resp((FIX / name).read_bytes() if name else EMPTY)


@pytest.fixture
def adapter():
    region = {"id": "paijat-hame", "language": "fi"}
    return tweb.TwebAdapter(region, {"platform": "tweb", "base_url": "https://phhyky-julkaisu.tweb.fi"}, FakeFetcher())


def test_bodies_come_from_the_search_form(adapter):
    bodies = {b.name: b for b in adapter.list_bodies()}
    council = bodies["Päijät-Hämeen aluevaltuusto"]
    assert council.url.endswith("#kirjaamo=3330") and council.type == "council"
    # the period in brackets is not part of the name
    assert "Päijät-Hämeen hyvinvointialueen tulevaisuuslautakunta" in bodies
    assert excluded("Päijät-Hämeen aluehallitus SALAINEN")
    assert excluded("Päijät-Hämeen hyvinvointialueen yksilöasioiden jaosto")


def test_meeting_list_merges_minutes_and_agendas(adapter):
    board = Body(id="paijat-hameen-aluehallitus", name="Päijät-Hämeen aluehallitus",
                 url=f"{PH}/pk_tek_tweb.htm#kirjaamo=3337", type="board")
    refs = adapter.list_meetings(board)
    by_url = {r.url: r for r in refs}
    assert len(by_url) == len(refs)                         # one ref per meeting
    assert by_url[f"{PH}/pk_asil_tweb.htm?bid=7553"].stage == "minutes"
    assert by_url[f"{PH}/pk_asil_tweb.htm?bid=7553"].date == "2026-11-23"
    assert all(r.url.startswith(f"{PH}/pk_asil_tweb.htm?bid=") for r in refs)


def test_meeting_with_items_votes_and_attendance(adapter):
    council = Body(id="paijat-hameen-aluevaltuusto", name="Päijät-Hämeen aluevaltuusto",
                   url=f"{PH}/pk_tek_tweb.htm#kirjaamo=3330", type="council")
    m = adapter.fetch_meeting(MeetingRef(body=council, date="2026-09-28",
                                         url=f"{PH}/pk_asil_tweb.htm?bid=7310", stage="minutes"))
    assert m.date == "2026-09-28"     # from the list, never from the caption's body name
    assert m.pdf_url == f"{PH}/fileshow?doctype=3&docid=1161197"
    titles = [i.title for i in m.items]
    assert "Kansilehti_aluevaltuusto" not in titles                       # attendance, not a decision
    assert not any("Oikaisuvaatimusohje" in t for t in titles)            # appeal instructions dropped
    assert [i.number for i in m.items if i.number][:3] == ["29", "30", "31"]

    fees = next(i for i in m.items if i.number == "30")
    assert fees.diary_number == "HA/2036/02.05.00.02/2026"
    assert fees.decision.startswith("Puheenjohtaja päätti keskustelun")
    assert fees.proposal.startswith("Aluevaltuusto päättää hyväksyä")
    assert fees.pdf_url == f"{PH}/fileshow?doctype=3&docid=1158449"
    assert fees.attachments[0].url == f"{PH}/pk_attn_tweb.htm?id=1158449"
    assert [v.counts.get("jaa") for v in fees.votes][:2] == [53, 60]

    review = next(i for i in m.items if i.number == "29")
    assert review.decision and "Sari Lahti" not in review.decision
    assert "Sari Lahti" not in (review.proposal or "")            # contact block is not the proposal
    assert review.preparer and "Sari Lahti" in review.preparer

    # an item without a saved document keeps its title
    assert any(i.number == "32" and not i.sections for i in m.items)

    assert m.time == "9:30" and m.place.startswith("Fellmannia")
    people = {p.name: p for p in m.participants}
    assert people["Arvaja Pertti"].group == "member"
    assert people["Rive Sami"].group == "absent"
    assert people["Virolainen Petri"].group == "other"


@pytest.mark.parametrize("site", ["paijat-hame", "lappi", "varsinais-suomi", "etela-pohjanmaa", "kymenlaakso"])
def test_every_site_parses(site):
    lists = sorted((FIX / site).glob("pk-02-*.html"))
    assert lists, site
    for f in lists:
        meetings = tweb.parse_meeting_list(tweb.decode_page(f.read_bytes()))
        assert meetings and all(d.startswith("20") for d in meetings.values())
    for f in sorted((FIX / site).glob("pk-03-*.html")):
        items, pdf = tweb.parse_item_list(tweb.soup(tweb.decode_page(f.read_bytes())), "https://x/ktwebscr/a")
        assert len(items) >= 3
        assert all("doctype=" in i.source_url for i in items)
    texts = [tweb.item_text(tweb.decode_doc(f.read_bytes())) for f in sorted((FIX / site).glob("*-04-*.html"))]
    assert all("Palaa edelliselle" not in t for t in texts)
    assert any(len(t) > 300 for t in texts)


def test_attendance_on_other_sites():
    f = next((FIX / "lappi").glob("pk-04-item2-kokous-ja-osallistujatiedot-*.html"))
    people, time, place = tweb.parse_attendance(tweb.item_text(tweb.decode_doc(f.read_bytes())))
    groups = {p.name: p.group for p in people}
    assert time == "13:01 - 14:54" and place.startswith("Lapin yliopisto")
    assert groups["Aalto Merja"] == "member" and groups["Huusko Kalle"] == "member"
    assert sum(g == "absent" for g in groups.values()) == 2
    assert groups["Jokela Jari"] == "other"

    f = next((FIX / "kymenlaakso").glob("pk-04-item1-lasnaolijat-6cba51.html"))
    people, time, _ = tweb.parse_attendance(tweb.item_text(tweb.decode_doc(f.read_bytes())))
    groups = {p.name: p.group for p in people}
    assert groups["Anne Heikkilä"] == "member" and groups["Jenni Aikio"] == "absent"
    assert groups["Ismo Korhonen"] == "other"                 # 'Toimialajohtaja Ismo Korhonen'
    assert "Pöytäkirja" not in " ".join(groups)


def test_item_with_only_a_pdf_is_read_as_text():
    raw = (FIX / "paijat-hame" / "pk-04-item3-pdf-2a7305.pdf").read_bytes()
    text = tweb.document_text(raw)
    assert "%PDF" not in text and "endobj" not in text
    assert "Osallistujat" in text and len(text) > 300
    assert tweb.document_text(b"%PDF-1.4 broken") == ""
