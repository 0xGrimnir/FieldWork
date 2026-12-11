"""Research opportunities in the anthropology lane: field schools and methods
trainings, grants and fellowships open to individuals, calls for papers, and
volunteer research projects.

Degree and certificate programs are excluded by rule. Field schools are limited
to ethnographic and medical-anthropology programs in the United States (or
online); the other kinds may be anywhere in the US or remote.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .model import iso, plain, stable_id
from .net import get_json

KINDS = {
    "training": "Field schools & methods training",
    "grant": "Grants & fellowships",
    "call": "Calls for papers & panels",
    "volunteer": "Volunteer research",
}

# No full degrees and no certificate programs. A field school that awards credit
# or a certificate of completion is still a field school, so those phrases stay.
EXCLUDE = re.compile(
    r"\b(bachelor'?s|master'?s|m\.?a\.? program|m\.?s\.? program|ph\.?d\.? program|doctoral program|"
    r"degree program|graduate admissions?|program admissions?|graduate certificate|certificate program|"
    r"professional certificate|certification program|undergraduate research program)\b",
    re.I)
STUDENTS_ONLY = re.compile(r"\b(students only|students enrolled|must be (currently )?enrolled|current(ly enrolled)? (graduate |doctoral )?students?|"
                           r"doctoral candidates?|ph\.?d\.? candidates?)\b", re.I)
RELEVANT = re.compile(
    r"anthropolog|ethnograph|qualitative|oral histor|medical humanit|health literacy|informed consent|"
    r"bioethic|social science|cultural|community health|health equity|public health|humanities|archiv|"
    r"museum|folklore|human subjects", re.I)
CALL_WORDS = re.compile(r"call for|submissions?|abstracts?|proposals?|papers?|panels?|applications?|apply", re.I)
TRAINING_WORDS = re.compile(r"field school|workshop|summer school|summer institute|training|methods course", re.I)
# Volunteer projects: the title names health, care or social life, or the description
# is plainly about patients, hospitals or social research; nature, lab science and spam are out.
VOLUNTEER_TITLE = re.compile(r"anthropolog|ethnograph|oral histor|hospital|patient|public health|\bhealth\b|medical|"
                             r"medicine|disabilit|sociolog|asylum|nursing|diar(y|ies)|immigra|emigra|migra|women|gender", re.I)
VOLUNTEER_DESC = re.compile(r"anthropolog|ethnograph|oral histor|hospital|patients?\b|public health|medical records|"
                            r"asylum|diaries|social scien|sociolog", re.I)
VOLUNTEER_OUT = re.compile(r"\bcells?\b|species|galax|planet|bird|plant|flower|insect|beetle|butterfl|fossil|whale|penguin|"
                           r"marathon|robot|wildlife|weather|climate|animal|elephant|\bcows?\b|\bcats?\b|\bdogs?\b|synapse|"
                           r"placenta|plastic|underwater|\bAI\b|neur|emoji|avatar|terbaik|jakarta|\bjual\b", re.I)
# Federal grants: humanities and social-science funders, or a title in the lane. Embassy programs abroad are out.
GRANT_AGENCIES = re.compile(r"National Endowment for the Humanities|Institute of Museum and Library Services|"
                            r"National Endowment for the Arts|National Historical Publications", re.I)
GRANT_OUT = re.compile(r"^U\.S\. (Mission|Embassy)|Embassy", re.I)
US_MARK = re.compile(r"\b(USA|U\.S\.|United States|online|virtual|zoom|Alabama|Alaska|Arizona|Arkansas|California|Colorado|"
                     r"Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|"
                     r"Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|"
                     r"New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|"
                     r"South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|"
                     r"Wyoming|District of Columbia)\b|,\s*(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|"
                     r"O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b", re.I)
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})\b")
_DEADLINE_SENTENCE = re.compile(r"[^.;\n]*(deadline|due|close[sd]?|submit|submissions?|proposals?|abstracts?|applications?)[^.;\n]*", re.I)
NON_US = re.compile(r"\b(Canada|Mexico|United Kingdom|UK|England|Scotland|Ireland|France|Germany|Spain|Portugal|Italy|"
                    r"Netherlands|Belgium|Denmark|Sweden|Norway|Finland|Austria|Switzerland|Poland|Czech|Greece|"
                    r"Turkey|Israel|India|China|Japan|Korea|Australia|New Zealand|Brazil|Argentina|Chile|Peru|"
                    r"Colombia|South Africa|Kenya|Tanzania|Ghana|Nigeria|Egypt|Morocco|Belize|Guatemala|Costa Rica)\b")


@dataclass
class Opportunity:
    kind: str
    title: str
    host: str
    url: str
    source: str
    location: str = ""
    mode: str = ""              # "in person" | "online" | "in person or online" | ""
    deadline: str = ""          # ISO date, or "" when ongoing / not stated
    deadline_note: str = ""     # what the date is for, or why there isn't one
    starts: str = ""
    ends: str = ""
    cost: str = ""
    eligibility: str = ""
    summary: str = ""
    attribution: str = ""
    id: str = ""
    flags: list = field(default_factory=list)
    first_seen: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _date_iso(month: str, day: str, year: str) -> str:
    try:
        return datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date().isoformat()
    except ValueError:
        return ""


def find_deadline(text: str, today: str) -> tuple[str, str]:
    """Earliest future date that sits in a sentence about submitting or applying."""
    best = ("", "")
    for m in _DEADLINE_SENTENCE.finditer(text or ""):
        sentence = m.group(0).strip()
        for d in _DATE.finditer(sentence):
            # Judge each date by the words just before it: "registration ends", "$350 by",
            # and "submissions open" are not deadlines; "submissions close" is.
            ctx = sentence[max(0, d.start() - 70):d.start()]
            near = ctx[-28:]
            if re.search(r"registration|hotel|room block|\brate\b|\$|decision|notif|accept|announce|result", near, re.I):
                continue
            if re.search(r"\bopen(s|ing)?\b", near, re.I) and not re.search(r"\b(due|clos|deadline)", near, re.I):
                continue
            when = _date_iso(*d.groups())
            if when and when >= today and (not best[0] or when < best[0]):
                # Show the words that introduce the date, so the reader can judge it.
                lead = re.sub(r"^\S*\s", "", ctx[-64:]) if len(ctx) > 64 else ctx
                best = (when, ("…" if len(ctx) > 64 else "") + lead.strip() + " " + d.group(0))
    return best


# ------------------------------------------------------------------ Grants.gov
# search2 is public: POST, no key. Eligibility 21 = Individuals.

def parse_grants_gov(payload: dict) -> list[Opportunity]:
    out = []
    data = payload.get("data") or payload
    for r in data.get("oppHits") or []:
        close = r.get("closeDate") or ""
        try:
            close = datetime.strptime(close, "%m/%d/%Y").date().isoformat() if close else ""
        except ValueError:
            close = ""
        out.append(Opportunity(
            kind="grant", title=plain(r.get("title")), host=r.get("agency") or r.get("agencyName") or r.get("agencyCode", ""),
            url=f"https://www.grants.gov/search-results-detail/{r.get('id')}", source="grantsgov",
            location="United States", mode="", deadline=close,
            deadline_note="Application closes" if close else "Forecast; closing date not yet set",
            eligibility="Open to individuals", summary=f"Opportunity {r.get('number', '')}".strip(),
            attribution="Grants.gov"))
    return out


def fetch_grants_gov(cfg: dict) -> list[Opportunity]:
    out: list[Opportunity] = []
    for term in cfg["opportunities"]["grant_terms"]:
        payload = get_json("https://api.grants.gov/v1/api/search2",
                           body={"keyword": term, "oppStatuses": "forecasted|posted", "eligibilities": "21", "rows": 50})
        out += parse_grants_gov(payload)
    return out


# ------------------------------------------------------------------ AAA events calendar (iCalendar)

def parse_ics(text: str) -> list[dict]:
    lines: list[str] = []
    for raw in (text or "").splitlines():
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    events, cur = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT" and cur is not None:
            events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            key, val = line.split(":", 1)
            name = key.split(";")[0].upper()
            val = val.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
            cur[name] = val
    return events


def _ics_date(v: str) -> str:
    v = (v or "").strip()
    m = re.match(r"(\d{4})(\d{2})(\d{2})", v)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def parse_aaa_calendar(text: str, today: str) -> list[Opportunity]:
    out = []
    for e in parse_ics(text):
        title = plain(e.get("SUMMARY", ""))
        desc = plain(e.get("DESCRIPTION", ""), 3000)
        if not CALL_WORDS.search(f"{title} {desc}"):
            continue
        deadline, note = find_deadline(desc, today)
        kind = "training" if TRAINING_WORDS.search(title) else "call"
        out.append(Opportunity(
            kind=kind, title=title, host="", url=e.get("URL", "") or "https://americananthro.org/calendar/",
            source="aaa", location=plain(e.get("LOCATION", "")), mode="",
            deadline=deadline, deadline_note=note or "Submission deadline not stated in the listing",
            starts=_ics_date(e.get("DTSTART", "")), ends=_ics_date(e.get("DTEND", "")),
            summary=desc[:400], attribution="American Anthropological Association events calendar"))
    return out


def fetch_aaa_calendar(cfg: dict) -> list[Opportunity]:
    import urllib.request
    from .net import USER_AGENT
    req = urllib.request.Request("https://americananthro.org/calendar/list/?ical=1",
                                 headers={"User-Agent": USER_AGENT, "Accept": "text/calendar"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8", "replace")
    return parse_aaa_calendar(text, datetime.now(timezone.utc).date().isoformat())


# ------------------------------------------------------------------ Zooniverse (volunteer research)

def parse_zooniverse(payload: dict) -> list[Opportunity]:
    out = []
    for p in payload.get("projects") or []:
        if p.get("private") or not p.get("live", True):
            continue
        text = f"{p.get('display_name', '')} {p.get('description', '')} {' '.join(p.get('tags') or [])}"
        title = p.get("display_name", "")
        if not (VOLUNTEER_TITLE.search(title) or VOLUNTEER_DESC.search(p.get("description", ""))) or VOLUNTEER_OUT.search(text):
            continue
        slug = p.get("slug") or ""
        out.append(Opportunity(
            kind="volunteer", title=plain(p.get("display_name")), host="Zooniverse",
            url=f"https://www.zooniverse.org/projects/{slug}" if slug else "https://www.zooniverse.org/projects",
            source="zooniverse", location="Online", mode="online",
            deadline_note="Ongoing; join any time", summary=plain(p.get("description"), 400),
            eligibility="Open to anyone; no application", attribution="Zooniverse"))
    return out


def fetch_zooniverse(cfg: dict) -> list[Opportunity]:
    out: list[Opportunity] = []
    headers = {"Accept": "application/vnd.api+json; version=1", "Content-Type": "application/json"}
    for page in range(1, 6):
        payload = get_json("https://www.zooniverse.org/api/projects",
                           {"live": "true", "approved": "true", "page_size": 100, "page": page}, headers)
        out += parse_zooniverse(payload)
        meta = ((payload.get("meta") or {}).get("projects") or {})
        if not meta.get("next_page"):
            break
    return out


# ------------------------------------------------------------------ hand-checked list

def load_curated(path: Path) -> list[Opportunity]:
    if not path.exists():
        return []
    with open(path, "rb") as fh:
        rows = tomllib.load(fh).get("opportunity", [])
    keys = Opportunity.__dataclass_fields__
    return [Opportunity(**{k: v for k, v in r.items() if k in keys}) for r in rows]


# ------------------------------------------------------------------ run

SOURCES = {"grantsgov": fetch_grants_gov, "aaa": fetch_aaa_calendar, "zooniverse": fetch_zooniverse}


def screen(o: Opportunity, today: str) -> Opportunity | None:
    text = f"{o.title} {o.summary} {o.eligibility}"
    if EXCLUDE.search(text):
        return None
    if o.deadline and o.deadline < today:
        return None
    if o.ends and o.ends < today and not o.deadline:
        return None
    if o.kind == "training" and NON_US.search(o.location or ""):
        return None
    if o.source == "grantsgov" and (GRANT_OUT.search(o.host) or not (GRANT_AGENCIES.search(o.host) or RELEVANT.search(o.title))):
        return None
    if o.source == "aaa" and not o.deadline:
        return None                                  # no open submission date in the listing: the call has closed
    if o.kind in ("call", "training") and o.location and not US_MARK.search(o.location):
        return None
    if o.kind in ("call", "grant") and NON_US.search(o.location or "") and "online" not in (o.location or "").lower():
        return None
    if STUDENTS_ONLY.search(text):
        o.flags.append("students-only")
    if not o.deadline and o.kind != "volunteer":
        o.flags.append("no-deadline")
    o.id = stable_id(o.source, o.url, o.title)
    return o


def collect(cfg: dict, root: Path, seen: dict) -> tuple[list[Opportunity], dict]:
    today = datetime.now(timezone.utc).date().isoformat()
    status: dict[str, str] = {}
    raw: list[Opportunity] = []
    for name in cfg["opportunities"]["enabled"]:
        try:
            batch = SOURCES[name](cfg)
            raw += batch
            status[name] = f"ok {len(batch)}"
        except Exception as e:                       # a failing source never sinks the run
            status[name] = f"error: {type(e).__name__}: {e}"
    curated = load_curated(root / cfg["opportunities"]["curated_file"])
    raw += curated
    status["curated"] = f"ok {len(curated)}"
    kept: dict[str, Opportunity] = {}
    for o in raw:
        o = screen(o, today)
        if o and o.id not in kept:
            kept[o.id] = o
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for o in kept.values():
        o.first_seen = seen.setdefault(o.id, stamp)
    items = sorted(kept.values(), key=lambda o: (o.deadline or "9999", o.starts or "9999", o.title))
    return items, status
