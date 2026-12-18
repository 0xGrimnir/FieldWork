# Fieldwork

A job search engine with a narrow brief: health-system work — Medicaid and managed care,
payer operations, healthcare data administration, quality and patient experience, research
coordination, healthcare administration, public health. Anthropology, sociology and museum
roles are kept off the job board; the Research tab covers that work instead.
Remote, hybrid and on-site roles, with the Indianapolis metro as home.

Fieldwork only reads sources that publish an API or open feed and permit this use.
Every listing links back to where it came from and carries the credit line that source
asks for. See [SOURCES.md](SOURCES.md).

## What a run does

1. **Fetch** from each enabled source and every employer board in `config.toml`.
2. **Normalize** into one record: title, employer, place, work mode, employment type,
   seniority, pay, dates, plain-text description.
3. **Classify** into seven lanes (`fieldwork/taxonomy.py`). A job needs a title hit or a
   matching federal occupational series to get in; description hits only add lanes.
   Clinical-licence roles, engineering, sales, and anthropology, sociology and museum
   titles are excluded by title.
4. **De-duplicate** across sources, preferring the employer's own board, then USAJOBS,
   then aggregators; the others are kept in `also_on`.
5. **Flag**: staffing intermediaries, reposts, stale (45+ days), closing soon, no salary,
   estimated salary, below the salary floor, licence required.
6. **Score** fit 0–100 against her record in `profile.toml` (`fieldwork/fit.py`). Each job
   lists the strands of her record it asks for, with the line that backs each one up, and
   the gaps: credentials, licences, tools or years it asks for that her record doesn't show.
   A credential she is sitting shows as sitting, not as a gap. Step-ups from coordinator
   score above lateral moves, and a step-up her record already supports is marked.
7. **Roadmap** every posting (`fieldwork/roadmap.py`, knowledge in `roadmap.toml`). The
   engine finds each posting's required and preferred qualification lists, splits them into
   single requirements, and checks each against her record: met, partly met, in progress,
   missing, or a blocker. Each gap carries a concrete move with an honest effort estimate,
   and each job gets a verdict (apply now, apply and close a gap, build toward it, not your
   road), positioning for the title gap (headline, résumé lines and interview stories picked
   for that posting) and the posting's own words her record supports. Across all postings it
   writes `data/roadmap.json`: the gaps that block the most step-ups, the single moves that
   would open the most doors, job families for her next title, and a dated plan.
8. **Write** `data/jobs.json`, `data/market.json` (per-lane volume, work-mode mix, pay
   medians, top employers), `data/history.jsonl` (one line a day) and `data/run.json`
   (what each source returned or why it was skipped).
9. **Press** (`fieldwork/press.py`): collect ways to go on the record into `data/press.json`.
   Journalist requests come from public #journorequest timelines on Mastodon, open comment
   periods from the Federal Register (HHS agencies only), and boards, bylines, speaking
   calls and source networks from the hand-checked `press.toml`. Each item is either in
   her field or in the secondary medical-anthropology lane. Anything that touches her
   employer or payer practice is flagged for an employer-policy check, never hidden.
10. **Partners** (`fieldwork/partners.py`): organizations that could host her Applied
   Doctoral Project, written to `data/partners.json`. Hand-researched organizations in
   `partners.toml` carry problems she could take on there and a conflict-of-interest note;
   live Indiana nonprofits on her topics come from ProPublica's Nonprofit Explorer API.

## Run it

Python 3.11+, standard library only.

```powershell
$env:FIELDWORK_CONTACT = "you@example.com"   # goes in the User-Agent
$env:USAJOBS_EMAIL     = "you@example.com"   # the address the key was issued to
$env:USAJOBS_API_KEY   = "..."
$env:ADZUNA_APP_ID     = "..."
$env:ADZUNA_APP_KEY    = "..."
python -m fieldwork.pipeline
python -m fieldwork.pipeline --only usajobs,himalayas
python -m unittest discover -s tests -t .
```

Sources without keys (Himalayas, Remotive, Remote OK, Jobicy, The Muse, employer boards)
run as-is. A source that fails or has no key is skipped and named in `data/run.json`.

Keys: USAJOBS at developer.usajobs.gov (API Request), Adzuna at developer.adzuna.com,
Jooble (optional) at jooble.org/api/about.

## Add an employer

```powershell
python -m fieldwork.add https://jobs.lever.co/acme "Acme Health"
```

prints the line to paste under `employers` in `config.toml`. Greenhouse, Lever, Ashby,
SmartRecruiters and Workable boards are supported.

## The site

`site/index.html` is the Codebook: the seven lanes as a qualitative codebook on the left,
coded listings on the right, case attributes (work mode, near home, permanent only,
step up, staffing firms, pay floor, listing age) as filters, a code-by-attribute matrix,
and memos (status and notes per listing, kept in the browser, exportable as JSON). Current pay
and the signature used in draft emails are entered on the page and kept in the browser
only; they never enter the repository. The Partners tab ranks possible Applied Doctoral
Project hosts and drafts a first email for each. The
Press tab lists the on-the-record opportunities by kind, with medical anthropology in a
separate section below, and the Research tab covers field schools, grants and calls for
papers.

`python site/build.py data _site` bakes the day's data into one page with self-hosted
fonts (SIL Open Font License, see `site/fonts/`). Before the first live run,
`python -m tests.specimen data_specimen` makes a clearly labelled specimen set with
fictional employers.

## Hosting on GitHub

`.github/workflows/refresh.yml` runs every morning: tests, fetch and score, commit
`data/`, build the site, publish it to GitHub Pages. A push to `main` republishes the
site from the committed data without fetching. Settings needed once:

1. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
2. **Settings → Secrets and variables → Actions:** `FIELDWORK_CONTACT`, `USAJOBS_EMAIL`,
   `USAJOBS_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` (optional: `JOOBLE_API_KEY`).

The page carries `noindex` and a disallow-all `robots.txt`, and the job data is never
offered to search engines or other boards.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
