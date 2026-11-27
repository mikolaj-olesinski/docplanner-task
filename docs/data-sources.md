# Data sources

**Status: proposal, not yet decided.** This page records the candidates checked on 27 November 2026, what each one offers, and the reasoning behind the recommendation. The final choice will be recorded here once it is made.

## What a source must provide

1. **Permission to reuse.** The prototype stores and displays the offers, so the source must allow reuse, not just viewing.
2. **About 100 current residential offers** for the listing page and the Kraków 40–80 m² scenario from the brief.
3. **The fields the search filters on:** city, price, and floor area.

## Candidates

| Source | Reuse terms | Current offers | Floor area | Free-text description | Assessment |
| --- | --- | --- | --- | --- | --- |
| [ATAL developer prices, dane.gov.pl](https://api.dane.gov.pl/1.4/datasets/9884) | CC0 1.0 | 5,825 units in 9+ cities, 697 in Kraków | Derived from total price ÷ price per m² (Kraków: 29.5–126.5 m²) | None | Recommended |
| [GH Development 7 developer prices, dane.gov.pl](https://api.dane.gov.pl/1.4/datasets/39940) | CC0 1.0 | 111 units in Warsaw | Derived (25.8–73.5 m²) | None | Recommended |
| [Wrocław municipal BIP, XML export](https://bip.um.wroc.pl/artykuly/nieruchomosci-do-sprzedazy-najmu/xml) | BIP reuse terms with attribution requirements | 495 pages of 10, mostly past auctions; only a handful upcoming | Not in XML or HTML; only in PDFs that robots.txt disallows | Legal boilerplate | Rejected |
| KOWR auction schedules, gov.pl (PDF) | gov.pl reuse terms | A few auctions per file | Present | None | Rejected: mostly agricultural land |
| [Otodom](https://www.otodom.pl/regulamin/) and OLX (both OLX Group) | Terms prohibit using listing content without written consent and aggregating it for third parties. robots.txt allows listing pages and blocks only `/api/`. | Many thousands | Present | Yes, written by the advertiser | Under discussion: named in the brief, richest data, but conflicts with the terms |
| Sprzedajemy, Okolica | Terms prohibit reuse of listings without written permission | — | — | — | Rejected |

The developer files come from the Polish housing price transparency law, which requires developers to publish offer prices daily on dane.gov.pl. Both files share the statutory field set but use different formats: ATAL publishes XLSX and GH Development 7 publishes semicolon-separated CSV.

## Recommendation

Use the ATAL and GH Development 7 files: about 70 Kraków units from ATAL and 30 Warsaw units from GH Development 7, sampled with a fixed seed so the import is repeatable.

- They are the only candidates that combine an open licence, enough current offers, and a usable floor area.
- ATAL alone has 570 Kraków units between 40 and 80 m², which covers scenario A directly.
- The data is genuinely noisy: `X` marks missing values, numbers use decimal commas, city names vary in case (`Łódź` and `ŁÓDŹ`), the street field can hold a list of building numbers, and roughly half the rows describe parking spaces, storage rooms, or fees rather than flats.

## Trade-offs

- **Not a marketplace.** The brief suggests marketplaces, but none of them allow reuse. Developer price files are real, current offers with a clear licence.
- **Primary market only.** Every offer is a new-build flat from a developer. The prototype does not show resale listings.
- **No descriptions.** The files carry no free text, so AI cannot be used to parse descriptions. AI is used instead to turn a vague query into filters (scenario B).
- **Derived floor area.** Area is computed from two price fields and flagged as derived in the database.
