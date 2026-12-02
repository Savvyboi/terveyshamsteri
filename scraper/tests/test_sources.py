from pathlib import Path

from terveyshamsteri.config import load_regions
from terveyshamsteri.funding import amount, parse_disclosures, parse_donors, read_csv, region_of
from terveyshamsteri.indicators import county_regions, pick_indicators, series
from terveyshamsteri.invoices import find_datasets, summarize_rows
from terveyshamsteri.procurement import hilma_notice, ted_notice

REGIONS = load_regions(Path(__file__).resolve().parents[2] / "regions")

# Made-up people; the layout follows the VTV file (quoted with ', ASCII-folded headers).
FUNDING = (
    "'Ehdokasnumero';'Etunimet';'Sukunimi';'Arvo/ammatti/tehtava';'Vaalipiiri/Kunta';'Puolue';"
    "'Saapumispaiva';'Muokkauspaiva';'Ehdokkaan mahdollisen tukiryhman nimi';'Vaalikampanjan kulut yhteensa';"
    "'Radio';'Tietoverkot';'Ulkomainonta';'Vaalikampanjan rahoitus yhteensa';'2.1 Omat varat';"
    "'2.1 Ei sisalla yhtaan omia varoja (\"x\")';'2.3 Yksityishenkiloilta saatu tuki';"
    "'2.3 lisatietokentan teksti';'2.5 Puolueelta saatu tuki'\n"
    "'2002';'Testi';'Henkilö';'sairaanhoitaja';'Itä-Uudenmaan hyvinvointialue';'Suomen Keskusta r.p.';"
    "'2.6.2025';'';'';'3 094,00';'';'2002,28';'1091,72';'3094,00';'1 000,00';'';'1594,00';'kaksi';'500,00'\n"
    "'2008';'Toinen';'Ehdokas';'';'Birkalands välfärdsområde';'SDP';'3.6.2025';'';'';'0,00';'-';'';'';'0,00';'';'X';'';'';''\n"
)


def test_amount():
    assert amount("3 094,00") == 3094.0
    assert amount("2002,28") == 2002.28
    assert amount("-") is None and amount("") is None and amount(None) is None


def test_disclosures():
    rows = read_csv(FUNDING)
    ds = parse_disclosures(rows)
    assert len(ds) == 2
    a = ds[0]
    assert a["name"] == "Testi Henkilö" and a["number"] == "2002"
    assert a["costs_total"] == 3094.0 and a["funding_total"] == 3094.0
    assert a["costs"] == [["Tietoverkot", 2002.28], ["Ulkomainonta", 1091.72]]
    assert a["funding"] == [["2.1 Omat varat", 1000.0], ["2.3 Yksityishenkiloilta saatu tuki", 1594.0],
                            ["2.5 Puolueelta saatu tuki", 500.0]]
    assert region_of(a["area"], REGIONS) == "ita-uusimaa"
    assert region_of(ds[1]["area"], REGIONS) == "pirkanmaa"
    assert region_of("Pohjois-Pohjanmaan hyvinvointialue", REGIONS) == "pohjois-pohjanmaa"
    assert region_of("Pohjanmaan hyvinvointialue", REGIONS) == "pohjanmaa"
    assert region_of("Etelä-Pohjanmaan hyvinvointialue", REGIONS) == "etela-pohjanmaa"
    assert region_of("Österbottens välfärdsområde", REGIONS) == "pohjanmaa"
    assert ds[1]["costs"] == [] and ds[1]["funding"] == []


def test_donors():
    rows = read_csv("'Ehdokasnumero';'Etunimet';'Sukunimi';'Tukijan nimi';'Summa'\n"
                    "'2002';'Testi';'Henkilö';'Yhdistys ry';'1 594,00'\n")
    assert parse_donors(rows) == [{"number": "2002", "candidate": "Testi Henkilö", "donor": "Yhdistys ry",
                                   "amount": 1594.0, "kind": None}]


def test_sotkanet():
    regions_api = [{"id": 1, "category": "KUNTA", "title": {"fi": "Tampere"}},
                   {"id": 900, "category": "HYVINVOINTIALUE", "title": {"fi": "Pirkanmaan hyvinvointialue"}},
                   {"id": 901, "category": "HYVINVOINTIALUE", "title": {"fi": "Kainuun hyvinvointialue"}}]
    by = county_regions(regions_api, REGIONS)
    assert by == {900: "pirkanmaa", 901: "kainuu"}
    rows = [{"region": 900, "year": 2024, "gender": "total", "value": 12.5},
            {"region": 900, "year": 2024, "gender": "male", "value": 1},
            {"region": 1, "year": 2024, "gender": "total", "value": 3}]
    assert series(rows, by) == {"pirkanmaa": {"2024": 12.5}}
    ind = [{"id": 5641, "title": {"fi": "Sairastavuusindeksi, ikävakioitu"}}, {"id": 7, "title": {"fi": "Muu"}}]
    assert pick_indicators(ind) == {"morbidity": ind[0]}


def test_invoices():
    csv_text = ("Tositepäivämäärä;Toimittajan nimi;Toimittajan Y-tunnus;Tiliryhmä;Summa\n"
                "15.1.2025;Firma Oy;1234567-8;Palvelujen ostot;1 000,50\n"
                "20.2.2025;Firma Oy;1234567-8;Palvelujen ostot;99,50\n"
                "3.3.2024;Toinen Oy;;Aineet;10\n")
    y = summarize_rows(csv_text)
    assert y["2025"]["total"] == 1100.0 and y["2025"]["rows"] == 2
    assert y["2025"]["suppliers"][0] == {"name": "Firma Oy", "ytunnus": "1234567-8", "amount": 1100.0, "invoices": 2}
    assert y["2024"]["accounts"] == [{"name": "Aineet", "amount": 10.0}]
    pk = [{"id": "a", "name": "pohjois-savon-hyvinvointialueen-ostolaskudata-2025",
           "title": "Pohjois-Savon hyvinvointialueen ostolaskudata 2025"},
          {"id": "b", "name": "x", "title": "Merikarvian kunnan avoin ostolaskudata"}]
    assert [p["id"] for p in find_datasets(pk, "Pohjois-Savon hyvinvointialue")] == ["a"]


def test_notices():
    t = ted_notice({"publication-number": "123-2025", "publication-date": "2025-02-03+01:00",
                    "notice-title": {"fin": "Siivouspalvelut"}, "buyer-name": {"fin": ["Kainuun hyvinvointialue"]}})
    assert t["date"] == "2025-02-03" and t["title"] == "Siivouspalvelut" and t["buyer"] == "Kainuun hyvinvointialue"
    fields = ["noticeId", "procedureId", "datePublished", "titleFi", "estimatedValue"]
    h = hilma_notice({"noticeId": 9, "procedureId": 8, "datePublished": "2025-05-01T00:00:00Z",
                      "titleFi": "Ruokapalvelut", "estimatedValue": 50000}, fields)
    assert h["url"].endswith("/procedure/8/enotice/9/") and h["value"] == 50000 and h["date"] == "2025-05-01"
