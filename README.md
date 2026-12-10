# Fieldwork

A job search engine with a narrow brief: anthropology, sociology, and the health-system
work around them — Medicaid and managed care, payer operations, healthcare data
administration, quality and patient experience, research coordination, public health.
Remote, hybrid and on-site roles, with the Indianapolis metro as home.

Fieldwork only reads sources that publish an API or open feed and permit this use.
Every listing links back to where it came from and carries the credit line that source
asks for. See [SOURCES.md](SOURCES.md).

## What a run does

1. **Fetch** from each enabled source and every employer board in `config.toml`.
2. **Normalize** into one record: title, employer, place, work mode, employment type,
   seniority, pay, dates, plain-text description.
3. **Classify** into nine lanes (`fieldwork/taxonomy.py`). A job needs a title hit or a
   matching federal occupational series to get in; description hits only add lanes.
   Clinical-licence roles, engineering, sales and similar are excluded by title.
4. **De-duplicate** across sources, preferring the employer's own board, then USAJOBS,
   then aggregators; the others are kept in `also_on`.
5. **Flag**: staffing intermediaries, reposts, stale (45+ days), closing soon, no salary,
   estimated salary, below the salary floor, licence required.
6. **Score** fit 0–100 with written reasons: lane, profile terms, a step past coordinator
   level, remote or near home, permanent over contract, disclosed pay.
7. **Write** `data/jobs.json`, `data/market.json` (per-lane volume, work-mode mix, pay
   medians, top employers), `data/history.jsonl` (one line a day) and `data/run.json`
   (what each source returned or why it was skipped).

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

## Scheduled runs

`.github/workflows/refresh.yml` runs the pipeline once a day and commits `data/`. Add
the keys above as repository secrets.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
