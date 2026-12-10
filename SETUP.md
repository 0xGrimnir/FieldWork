# Setup

One-time steps to take Fieldwork from specimen data to a live daily edition.

## 1. Turn on GitHub Pages

Repository → **Settings** → **Pages** → *Build and deployment* → **Source: GitHub Actions**.
The site then publishes at `https://0xgrimnir.github.io/FieldWork/` after each run.

## 2. Get the keys

### USAJOBS (federal jobs)

1. Open <https://developer.usajobs.gov/apirequest/> and complete the request form.
2. Use an email address you will keep: USAJOBS ties the key to it, and every request
   sends that same address as its `User-Agent`.
3. The key arrives by email. Keep that message.

### Adzuna (broad private-sector coverage)

1. Register at <https://developer.adzuna.com/signup> and confirm your email.
2. Sign in. Your dashboard lists an **Application ID** (`app_id`) and an
   **Application Key** (`app_key`).
3. Optional check: <https://developer.adzuna.com/activedocs> runs a test search with them.

### Optional

- **Jooble:** request a key at <https://jooble.org/api/about>. Small quota; off without one.
- **The Muse:** works without a key; one raises its rate limit.

## 3. Store them as repository secrets

Repository → **Settings** → **Secrets and variables** → **Actions** → **New repository
secret**. Add each name exactly as written:

| Name | Value |
|---|---|
| `FIELDWORK_CONTACT` | An email address for the User-Agent so sources can reach you |
| `USAJOBS_EMAIL` | The exact address the USAJOBS key was issued to |
| `USAJOBS_API_KEY` | The key from the USAJOBS email |
| `ADZUNA_APP_ID` | Application ID from the Adzuna dashboard |
| `ADZUNA_APP_KEY` | Application Key from the Adzuna dashboard |
| `JOOBLE_API_KEY` | Optional |

Secrets are write-only: GitHub never shows them again, and they never reach the page.

## 4. First live run

Repository → **Actions** → **refresh** → **Run workflow**. When it finishes, the Sources
view on the site lists what each source returned or why it was skipped. After that it
runs every morning at 05:41 Eastern on its own.

Sources without keys (Himalayas, Remotive, Remote OK, Jobicy, The Muse, employer boards)
run from the first run, so the site goes live before the keys arrive.
