# Data sources

**Decision (27 November 2026): Otodom and OLX, about 50 Kraków flats for sale from each.** This page records the candidates that were checked, the reasoning behind the choice, and the conditions under which the data is used.

## What a source must provide

1. **About 100 current residential offers** for the listing page and the Kraków 40–80 m² scenario from the brief.
2. **The fields the search filters on:** city, price, and floor area.
3. **Real, messy content** that shows how the platform handles inconsistent offers. Free-text descriptions matter most, because they are where AI adds value.
4. **Permission to reuse**, or a clear statement of the risk when it is missing.

## Candidates

| Source | Reuse terms | Current offers | Floor area | Free-text description | Assessment |
| --- | --- | --- | --- | --- | --- |
| [Otodom](https://www.otodom.pl/regulamin/) (OLX Group) | Terms prohibit using listing content without written consent and aggregating it for third parties. robots.txt allows offer pages and blocks only `/api/query`. | 14,457 flats for sale in Kraków | Yes | Yes | **Chosen** |
| OLX (OLX Group) | Same group and the same restriction. robots.txt allows offer and search pages and blocks `/api/` apart from `/api/v1/offers/`. | About 1,000 flats for sale in Kraków in search | Yes | Yes | **Chosen** |
| [ATAL developer prices, dane.gov.pl](https://api.dane.gov.pl/1.4/datasets/9884) | CC0 1.0 | 5,825 units in 9+ cities, 697 in Kraków | Derived from total price ÷ price per m² | None | Fallback with an open licence |
| [GH Development 7 developer prices, dane.gov.pl](https://api.dane.gov.pl/1.4/datasets/39940) | CC0 1.0 | 111 units in Warsaw | Derived | None | Fallback with an open licence |
| [Wrocław municipal BIP, XML export](https://bip.um.wroc.pl/artykuly/nieruchomosci-do-sprzedazy-najmu/xml) | BIP reuse terms with attribution requirements | 495 pages of 10, mostly past auctions | Only in PDFs that robots.txt disallows | Legal boilerplate | Rejected |
| KOWR auction schedules, gov.pl (PDF) | gov.pl reuse terms | A few auctions per file | Yes | None | Rejected: mostly agricultural land |
| Sprzedajemy, Okolica | Terms prohibit reuse without written permission | — | — | — | Rejected: no advantage over Otodom and OLX |

## Why Otodom and OLX

- **The brief names Otodom** and asks for a platform inspired by it. Two portals from the same market give the realistic case the brief describes: the same kind of offer from two systems with different field codes and formats.
- **The data is rich and genuinely messy.** Both portals provide price, price per m², area, rooms, floor, market, district, coordinates, and the advertiser's own description. The descriptions repeat, contradict, or extend the structured fields. In one sampled OLX offer the title says 48.89 m² while the area field says 44.47 m².
- **They overlap.** Otodom republishes some OLX offers and names the OLX offer it came from. The importer keeps that reference (`cross_listing_ref`), so duplicate offers across sources can be detected exactly rather than guessed.
- **Reading them is simple and stable.** Both are server-rendered pages that embed the offer data as JSON for the browser (`__NEXT_DATA__` on Otodom, `__PRERENDERED_STATE__` on OLX). The adapters read that JSON instead of scraping HTML layout.
- **The open-licence files lack descriptions.** The developer price files would make the AI part of the brief artificial, and they contain only new builds.

## Conditions of use

The Otodom and OLX terms do not permit reuse of listing content without the operator's written consent. The prototype therefore treats the data as a private, local sample for an interview exercise:

- The importer requests only pages that robots.txt allows, one request at a time per source, with a 1.5-second pause between requests. One import reads at most 3 search pages and 50 offers per source, plus up to 10 photos per offer from the CDN with a 0.25-second pause.
- Imported offers stay in the local MySQL volume. They are not committed to Git and the prototype is not published. Tests and CI use small synthetic fixtures in the same JSON shape.
- The adapters skip dedicated contact and seller fields. The retained descriptions may still contain details entered by advertisers. Photos are downloaded to a local Docker volume for the private demo and are excluded from Git like the rest of the data. Each listing links back to the original offer.
- A production version would need an agreement or a partner feed from the operator. The open-licence dane.gov.pl developer files are an alternative source. They would need their own adapter and do not supply advertiser descriptions.

## Sampling

Each source draws its sample from the first search pages for flats for sale in Kraków (three on Otodom, two on OLX), using a fixed seed (`SAMPLE_SEED` in `worker/sources.py`), so repeated imports pick the same offers while the search results stay the same. Otodom developer projects (`INVESTMENT` entries) are skipped because they group many units without a single price or area.
