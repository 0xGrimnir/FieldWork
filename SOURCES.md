# Sources

Checked December 2026. Terms change; re-read a source's terms before widening its use.
Fieldwork is a private, personal job search: it shows listings to its own users, links
back to every source, and never resubmits listings to other job boards or search engines.

## In use

| Source | Access | What its terms ask | Coverage for this brief |
|---|---|---|---|
| USAJOBS | API key + issuing email in headers | Keep the key private | Federal roles by occupational series: 0101, 0184, 0190, 0193, 0601, 0669, 0670, 0671, 0675, 0685, 1015, 1016 (plus keyword searches) |
| Adzuna | Free app id + key | Personal job search is a permitted use; credit "Jobs by Adzuna" with a link; no contacting the original advertisers through Adzuna's data | Broad US private-sector coverage, keyword search, Indianapolis radius search |
| Himalayas | Open, no key | Show only on your own site; use the API's `applicationLink` for Apply; visible credit linking to himalayas.app; never pass listings on to other boards, aggregators, Google Jobs or LinkedIn Jobs; drop expired jobs | Remote roles |
| Remotive | Open, no key | Link to the Remotive URL and name Remotive; never gate a listing behind a signup; listings arrive 24 h late by design | Remote roles |
| Remote OK | Open, no key | Name Remote OK and link to its job page with a normal (followed) link | Remote roles; mostly technical, little overlap |
| Jobicy | Open, no key (`/api/jobs`) | Credit Jobicy and link back; mark closed jobs unavailable | Remote roles from the last 7 days |
| The Muse | Off | — | Its public jobs API returned HTTP 404 on 10 Dec 2026; the adapter stays in the code in case it returns |
| Jooble | Free key on request, small quota | Optional; off without a key | Broad aggregator |
| Employer boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workable) | Public read-only postings endpoints the platforms publish for career sites | Read only; never touch the apply endpoints | Whichever employers are listed in `config.toml` |

## Deliberately not used

| Source | Why |
|---|---|
| Indeed | API access is for employers and integration partners, granted case by case; the site terms bind any access, including automated access |
| LinkedIn, Glassdoor, ZipRecruiter, Monster | No public job-search API; their terms prohibit scraping |
| AAA Anthropology Careers & Employment, AHIMA Career Assist, ASA Job Bank | No public feed confirmed. AHIMA is linked from the Sources tab; AAA and ASA are linked from the Research tab, since anthropology and sociology roles are kept off the job board |

## Press (Press tab)

| Source | Access | What it adds |
|---|---|---|
| Mastodon public hashtag timelines (journa.host, mastodon.social, newsie.social, med-mastodon.com) | Public API, no key | #journorequest, #sourcerequest and #prrequest posts from the last seven days, kept when they are on her topics or on medical anthropology |
| [FederalRegister.gov API](https://www.federalregister.gov/developers/documentation/api/v1) | Public, no key | Open comment periods from HHS agencies on Medicaid, managed care, prior authorization, consent, human subjects and health literacy |
| `press.toml` | Hand-checked | Boards, review panels, bylines, speaking calls and source networks; each entry carries the date it was checked |

Bluesky is not used. Its search API needs a signed-in account, and no credentials are
stored for this project.

## Partners (Partners tab)

| Source | Access | What it adds |
|---|---|---|
| [ProPublica Nonprofit Explorer API](https://projects.propublica.org/nonprofits/api) | Public, no key | Indiana nonprofits on her topics, with revenue from IRS filings; credited on the page |
| `partners.toml` | Hand-checked | Organizations researched by hand, with problems, contacts and conflict notes; each entry carries the date it was checked |

## Research opportunities (Research tab)

| Source | Access | What it adds |
|---|---|---|
| [Grants.gov](https://grants.gov/api/api-guide) `search2` | Public POST, no key | Federal grants and fellowships open to individuals (eligibility code 21), by keyword |
| [AAA events calendar](https://americananthro.org/calendar/) | Public iCalendar export | Anthropology conferences and workshops whose listings carry a call or application; deadlines are read from the listing text |
| [Zooniverse](https://www.zooniverse.org/) projects API | Public, no key | Live volunteer research projects in history, archives, health and the social sciences |
| `opportunities.toml` | Hand-checked | Field schools and methods training, and grants with no feed; each entry carries the date it was checked |

Degree and certificate programs are excluded by rule. Field schools are limited to
ethnographic and medical-anthropology programs in the United States or online.
