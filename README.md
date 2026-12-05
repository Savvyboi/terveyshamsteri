# Terveyshamsteri

Finnish wellbeing services counties (hyvinvointialueet) publish their agendas and minutes in
several different vendor systems. Terveyshamsteri scrapes them once a week and publishes a
searchable, bilingual (Finnish and Swedish) static site on GitHub Pages, so that citizens,
researchers and journalists can see what was decided, who voted how, and where every claim
came from.

## How it works

```
regions/*.yaml            one config per region: platform, URLs, source epochs, language
scraper/                  Python: adapters per platform -> normalized JSON
  terveyshamsteri/adapters/{dynasty,cloudnc,mfiles,sttinfo,tweb}.py
.github/workflows/
  scrape.yml              Sunday night: scrape each enabled region, push to the `data` branch, deploy
  deploy.yml              build the Astro site + Pagefind index and publish to GitHub Pages
  ci.yml                  tests, a site build with sample data, and a live probe of the pilot regions
site/                     Astro static site, Pagefind full-text search in the browser
```

Data lives on the `data` branch, not on `main`:

```
regions.json  status.json
{region}/bodies.json  {region}/status.json  {region}/state.json
{region}/meetings/{body}/{yyyy-mm-dd}.json
```

Each meeting file holds the meeting, its agenda items (title, diary number, preparer,
proposal, decision, full text split into sections, attachments, votes) and participants,
plus provenance: source URL, fetch time, content hash and parser version. The `data` branch is
force-pushed as a single commit each week, so personal data that a region removes after the
appeal period (Hyvinvointialuelaki 145 §) also disappears from our git history.

Each run re-checks the last 60 days, so agendas turn into minutes and redactions are mirrored.
A first run backfills from `since` (default 1.6.2025, the start of the current council term)
within a time budget; anything left over continues the next week.

## Coverage

| Region | Platform | Status |
|---|---|---|
| Keski-Suomi, Kanta-Häme, Etelä-Savo, Pohjois-Savo, Pohjois-Karjala, Keski-Pohjanmaa, Pohjanmaa, Länsi-Uusimaa | Dynasty | enabled |
| Pirkanmaa, Itä-Uusimaa, Keski-Uusimaa, Vantaa–Kerava, Kainuu, Pohjois-Pohjanmaa, Satakunta | CloudNC | enabled |
| Etelä-Karjala | M-Files | enabled, fetched gently (robots.txt disallows crawlers) |
| Päijät-Häme, Lappi, Etelä-Pohjanmaa, Kymenlaakso, Varsinais-Suomi | Tweb | scraped weekly from a computer in Finland (see below), fetched gently |

The Tweb hosts time out or are turned away by a firewall when contacted from GitHub Actions,
whatever the User-Agent, and their robots.txt disallows all crawlers, so they are fetched gently
from a computer in Finland. The Tweb adapter was written from pages saved from all five sites
(`scraper/tests/fixtures/tweb/`): the meeting lists are a form POST per body, item documents are
UTF-16 HTML, and each item's attachment list is linked rather than fetched to save requests.
Varsinais-Suomi used STT Info press releases (board minutes only) until December 2026.

## Other open sources

Besides the minutes, the weekly run (`context` job) fetches:

| Data | Source | Where on the site |
|---|---|---|
| Campaign funding of elected councillors and deputies, aluevaalit 2025 | VTV, vaalirahoitusvalvonta.fi (CSV) | councillor pages, `/vaalirahoitus` |
| Health and welfare indicators per county | THL Sotkanet REST API (CC BY 4.0) | county page, `/palvelut` |
| Procurement notices, matched to procurement decisions in the minutes | Hilma AVP-Read API (CC BY 4.0, Hansel; needs a key), TED Search API as a stand-in | `/{county}/hankinnat`, `/{county}/hankinnat/ilmoitukset.json`, item pages |
| Purchase invoice summaries (top suppliers, account groups) | counties' datasets on avoindata.fi, fetched by the computer in Finland because avoindata.fi blocks GitHub | `/{county}/hankinnat` |

Links to each county's declarations of interests and monthly waiting-time page come from
`links:` in `regions/*.yaml`; add the missing ones there.

Hilma needs a free AVP-Read subscription key: register at
https://hns-hilma-prod-apim.developer-azure-api.net, then add it as the repository secret
`HILMA_API_KEY` (Settings → Secrets and variables → Actions). The scraper filters Hilma's
`eformnotices` index on the county's business ID (`organisationNationalRegistrationNumber`)
and saves the index definition as `procurement/_hilma-index.json`. Without a key, or for a
county Hilma gives nothing for, a TED name search is shown instead (EU-sized procurements, and
also other buyers that mention the name). Notices are matched to agenda items whose titles
share at least two distinctive words, within nine months; pages label these as possible links. Sotkanet's robots.txt turns crawlers away, so its API is
fetched the gentle way described below (about 30 requests a week).

## Hosts that disallow crawlers

Minutes are public documents that a county must publish (Hyvinvointialuelaki 145 §). Where a
host's robots.txt turns all crawlers away, the region's epoch can say `gentle: true`. Those hosts
are still fetched, but:

- at most one request every 5 seconds (or the robots.txt Crawl-delay, if longer), one at a time,
  once a week, and only new meetings or meetings from the last 60 days;
- with an honest User-Agent that links to this repository;
- honouring `Retry-After`, slowing down on 429/503, and stopping for the week after three
  failures in a row or when asked to wait more than five minutes;
- `status.json` lists the hosts fetched this way under `robots_ignored`.

## Counties scraped from a computer in Finland

The Tweb servers (Päijät-Häme, Lappi, Etelä-Pohjanmaa, Kymenlaakso, Varsinais-Suomi) do not answer GitHub's
servers at all. Their configs say `runner: local`, so the Weekly scrape skips them and
`.github/workflows/scrape-local.yml` scrapes them instead, on a self-hosted runner on a Windows
computer in Finland, every Sunday at 17:00 UTC. It pushes its results to the `data-local` branch
(one commit, force-pushed), and the Weekly scrape copies them into `data` when it publishes. If the
computer is off, the site keeps the last local results.

Setting up the runner (once):

1. Repository settings → Actions → Runners → New self-hosted runner → Windows x64. Download and
   unpack it to `C:\actions-runner`, then in an administrator PowerShell there run
   `.\config.cmd --url https://github.com/Savvyboi/terveyshamsteri --token <token from that page>
   --name savvas-pc --labels terveyshamsteri-fi --work _work --runasservice --unattended`.
   The service starts with Windows, so nobody needs to be logged in. The workflow brings its own
   Python (via uv), so nothing else needs installing.
2. Repository settings → Actions → General → "Fork pull request workflows from outside
   collaborators": choose **Require approval for all outside collaborators**, so no one else's
   pull request can run code on that computer.
3. Repository settings → Secrets and variables → Actions → Variables: set `LOCAL_RUNNER` to
   `true`, so the Sunday run is scheduled.
4. Actions → Local scrape (Finland) → Run workflow, to try it.

## Privacy rules built in

- Individual-case and personnel sections, employer/employee bodies and test bodies are never fetched
  (`DEFAULT_EXCLUDE_BODIES` in `scraper/terveyshamsteri/text.py`, extendable per region).
- E-mail addresses, phone numbers and personal identity codes are stripped before anything is written.
- PDFs and attachments are linked, never copied.
- Takedown requests go through a GitHub issue template.

## Running locally

```sh
cd scraper
pip install -r requirements.txt pytest
python -m pytest -q
python -m terveyshamsteri scrape pirkanmaa --data ../data --max-meetings 5
python -m terveyshamsteri index --data ../data

cd ../site
npm ci
npm run sample                          # or use ../data from the scrape above
DATA_DIR=./sample-data npm run build    # site in dist/, search index in dist/pagefind
npx astro preview
```

## Setting up GitHub Pages

1. Settings → Pages → Build and deployment → Source: **GitHub Actions**.
2. Actions → *Weekly scrape* → *Run workflow* for the first backfill (or wait for Sunday).

GitHub disables scheduled workflows after 60 days without repository activity; the weekly
push to the `data` branch counts as activity.

## Roadmap

Following the project plan: pilots → all 21 regions and people (election data, memberships,
interest registers) → reviewed votes → money (Tutkihallintoa, Hilma, purchase invoices) →
links into meeting recordings.
