"""The Press tab: every way for Ashley to go on the record in her field.

Journalist requests from public #journorequest timelines, open federal comment
periods, board and advisory seats, bylines and op-ed outlets, calls for
speakers, and the source networks reporters search. Each item sits in one of
two lanes: "primary" (Medicaid, payer operations, health data, quality, research
ethics, health literacy and the rest of her market) or "hobby" (medical
anthropology), which the page shows as a secondary section.

Items that touch her employer or payer practice carry an "employer-check" flag,
so she can read her employer's media and outside-activity policy first. Nothing
is hidden because of it.
"""
from __future__ import annotations

import re
import tomllib
import urllib.parse
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .model import plain, stable_id
from .net import FetchError, get_json

KINDS = {
    "press": "Journalist requests",
    "comment": "Public comment",
    "board": "Boards, panels & reviewer seats",
    "byline": "Bylines & op-eds",
    "stage": "Speaking & calls for proposals",
    "network": "Source networks & expert directories",
}
LANES = {"primary": "Her field", "hobby": "Medical anthropology"}

# Her market, as reporters and agencies write about it.
PRIMARY = re.compile(
    r"\bmedicaid\b|\bmedicare\b|\bchip\b|health (insurance|insurer|plan|coverage|care costs?|system|policy|equity|literacy|data)|"
    r"\binsur(ance|er|ers)\b|prior auth|\bdenial|claims? (denied|denial|process)|(health|insurance|medicaid) coverage|coverage (loss|gaps?)|\buninsured\b|"
    r"affordable care act|\baca\b|obamacare|marketplace plan|open enrollment|managed care|"
    r"hospital|patients?\b|health ?care|medical (bills?|debt|records)|informed consent|clinical trials?|"
    r"research ethics|human subjects|\birb\b|caregiv|older adults|disabilit|nursing homes?|long[- ]term care|"
    r"public health|social determinants|work requirements?|unwinding|patient experience|quality of care|"
    r"health literacy|medical jargon|consent forms?",
    re.I)
# Her hobby lane: medical anthropology. Checked only when the primary lane misses.
HOBBY = re.compile(
    r"anthropolog|ethnograph|medical humanities|illness narratives?|folk (medicine|remed)|traditional (medicine|healing|healers?)|"
    r"cultural (beliefs|practices|competenc|humility)|culture of (medicine|health)|rituals? (of|around) (death|dying|birth|illness)|"
    r"healing practices",
    re.I)
# Requests that are really ad sales or link schemes.
SKIP = re.compile(r"\b(paid placement|sponsored|guest post|link insertion|backlinks?|dofollow|pay to be featured)\b", re.I)
# Her employer, her staffing firm, and payer practice in general.
EMPLOYER = re.compile(
    r"unitedhealth|united ?healthcare|\buhc\b|\buhg\b|optum|change healthcare|repucare|"
    r"health insurers?|insurance compan|payers?\b|prior auth|claims? denial|\bdenials?\b|medicare advantage|managed care|"
    r"health plans?\b",
    re.I)

FR_NOISE = re.compile(r"information collection|paperwork reduction|privacy act of 1974|system of records|matching program|"
                      r"sunshine act|meeting notice|charter renewal|agency information collection", re.I)
FR_TOPIC = re.compile(r"medicaid|managed care|\bchip\b|prior authori[sz]ation|informed consent|human subjects|"
                      r"protection of human|health literacy|plain language|patient experience|beneficiar|"
                      r"health insurance|marketplace|eligibility|enrollment|interoperab|quality (rating|measure|reporting)|"
                      r"common rule|institutional review", re.I)
FR_AGENCIES = re.compile(r"Centers for Medicare|Health and Human Services|Food and Drug|Human Research Protections|"
                         r"Healthcare Research and Quality|Health Resources and Services|Civil Rights|Assistant Secretary", re.I)


@dataclass
class PressItem:
    kind: str
    title: str
    host: str
    url: str
    source: str
    lane: str = "primary"       # primary | hobby
    location: str = ""
    mode: str = ""              # remote | in person | hybrid | ""
    deadline: str = ""          # ISO date, or "" when rolling
    deadline_note: str = ""
    starts: str = ""
    ends: str = ""
    cost: str = ""
    pay: str = ""
    eligibility: str = ""
    summary: str = ""
    action: str = ""            # the next concrete step
    attribution: str = ""
    checked: str = ""           # date a hand-checked entry was verified
    flags: list = field(default_factory=list)
    id: str = ""
    first_seen: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _iso_date(s) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(s or "").strip())
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def lane_for(text: str) -> str | None:
    if PRIMARY.search(text):
        return "primary"
    if HOBBY.search(text):
        return "hobby"
    return None


# ------------------------------------------------------------------ journalist requests (Mastodon)

_MD = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\b", re.I)


def press_deadline(text: str, posted: str) -> tuple[str, str]:
    """A month and day near 'deadline', 'by' or 'due' in the post, else posted + 5 days."""
    m = re.search(r"(deadline|due|by|before|until|needed)\W{1,4}([^.\n]{0,40})", text, re.I)
    if m:
        d = _MD.search(m.group(2))
        if d:
            try:
                base = date.fromisoformat(posted[:10])
                cand = datetime.strptime(f"{d.group(1)[:3]} {d.group(2)} {base.year}", "%b %d %Y").date()
                if cand < base - timedelta(days=2):
                    cand = cand.replace(year=base.year + 1)
                return cand.isoformat(), f"Deadline in post: {d.group(0)}"
            except ValueError:
                pass
        if re.search(r"\b(asap|today|tonight|urgent)\b", m.group(0), re.I):
            return posted[:10], "ASAP"
    fallback = (date.fromisoformat(posted[:10]) + timedelta(days=5)).isoformat()
    return fallback, "No deadline stated; most requests close within a few days"


def request_item(text: str, url: str, who: str, posted: str, attribution: str, today: str,
                 max_age: int = 7) -> PressItem | None:
    if not posted or posted[:10] < (date.fromisoformat(today) - timedelta(days=max_age)).isoformat():
        return None
    if SKIP.search(text):
        return None
    lane = lane_for(text)
    if not lane:
        return None
    dl, note = press_deadline(text, posted)
    if dl < today:
        return None
    return PressItem(
        kind="press", title=text[:150] + ("…" if len(text) > 150 else ""), host=who, url=url, source="mastodon",
        lane=lane, location="Online", mode="remote", deadline=dl, deadline_note=note, starts=posted[:10],
        summary=text[:700], attribution=attribution,
        action="Reply quickly with two or three quotable sentences, your title and a link, and offer a short call.")


def parse_mastodon(rows: list, instance: str, today: str, max_age: int = 7) -> list[PressItem]:
    out = []
    for s in rows or []:
        if s.get("reblog"):
            continue
        acct = s.get("account") or {}
        text = plain(s.get("content"), 1200)
        who = f"{acct.get('display_name') or acct.get('username', '')} (@{acct.get('acct', '')})"
        o = request_item(text, s.get("url") or s.get("uri", ""), who, s.get("created_at", ""),
                         f"#journorequest on {instance}", today, max_age)
        if o:
            out.append(o)
    return out


def fetch_mastodon(cfg: dict) -> list[PressItem]:
    pc = cfg["press"]
    out, seen, errors, ok = [], set(), [], 0
    for inst in pc["mastodon_instances"]:
        for tag in pc["hashtags"]:
            try:
                rows = get_json(f"https://{inst}/api/v1/timelines/tag/{tag}", {"limit": 40})
                ok += 1
            except FetchError as e:
                errors.append(str(e))
                continue
            for o in parse_mastodon(rows, inst, _today()):
                if o.url not in seen:
                    seen.add(o.url)
                    out.append(o)
    if not ok and errors:
        raise FetchError(f"mastodon: every timeline failed ({errors[0]})")
    return out


# ------------------------------------------------------------------ open federal comment periods

def parse_federal_register(payload: dict, today: str) -> list[PressItem]:
    out = []
    for d in payload.get("results") or []:
        close = _iso_date(d.get("comments_close_on"))
        title = plain(d.get("title"))
        if not close or close < today or FR_NOISE.search(title):
            continue
        agencies = ", ".join(a.get("name", "") for a in d.get("agencies") or [] if a.get("name"))
        if not FR_AGENCIES.search(agencies):
            continue
        abstract = d.get("abstract") or ""
        if not FR_TOPIC.search(title) and len(FR_TOPIC.findall(abstract)) < 2:
            continue
        out.append(PressItem(
            kind="comment", title=title, host=agencies, url=d.get("html_url", ""), source="federalregister",
            location="United States", mode="remote", deadline=close,
            deadline_note=f"Comments close ({d.get('type', '')})".replace(" ()", ""),
            summary=plain(abstract, 420), attribution="FederalRegister.gov",
            action=("File a comment on Regulations.gov" if d.get("regulations_dot_gov_url") else "File a comment as the notice directs")
                   + "; signed comments are public and can be cited."))
    return out


def fetch_federal_register(cfg: dict) -> list[PressItem]:
    fields = ["title", "abstract", "comments_close_on", "html_url", "agencies", "type", "regulations_dot_gov_url"]
    out, seen = [], set()
    for term in cfg["press"]["comment_terms"]:
        params = [("conditions[term]", term), ("conditions[comment_date][gte]", _today()), ("per_page", 100),
                  ("order", "newest")] + [("fields[]", f) for f in fields]
        payload = get_json("https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode(params))
        for o in parse_federal_register(payload, _today()):
            if o.url not in seen:
                seen.add(o.url)
                out.append(o)
    return out


SOURCES = {"mastodon": fetch_mastodon, "federalregister": fetch_federal_register}


# ------------------------------------------------------------------ hand-checked list

def load_curated(path: Path) -> tuple[list[PressItem], list[str]]:
    if not path.exists():
        return [], []
    with open(path, "rb") as fh:
        rows = tomllib.load(fh).get("item", [])
    keys = set(PressItem.__dataclass_fields__) - {"id", "flags", "first_seen", "source"}
    items, problems = [], []
    for i, r in enumerate(rows):
        bad = set(r) - keys
        if bad or r.get("kind") not in KINDS or r.get("lane", "primary") not in LANES:
            problems.append(f"{path.name} #{i + 1}: " + (f"unknown keys {', '.join(sorted(bad))}" if bad else "bad kind or lane"))
            continue
        items.append(PressItem(source="curated", **r))
    return items, problems


# ------------------------------------------------------------------ run

def screen(o: PressItem, today: str) -> PressItem | None:
    if o.deadline and o.deadline < today:
        return None
    if o.ends and o.ends < today and not (o.deadline and o.deadline >= today):
        return None
    if EMPLOYER.search(f"{o.title} {o.summary} {o.host}"):
        o.flags.append("employer-check")
    if o.deadline and o.deadline <= (date.fromisoformat(today) + timedelta(days=10)).isoformat():
        o.flags.append("closing-soon")
    if not o.deadline:
        o.flags.append("rolling")
    if o.cost and not o.cost.lower().startswith(("free", "no cost", "none", "$0")):
        o.flags.append("costs-money")
    o.id = stable_id("press", o.kind, o.url or o.title, o.title)
    return o


def collect(cfg: dict, root: Path, seen: dict) -> tuple[list[PressItem], dict]:
    today = _today()
    status: dict[str, str] = {}
    raw: list[PressItem] = []
    for name in cfg["press"]["enabled"]:
        try:
            batch = SOURCES[name](cfg)
            raw += batch
            status[name] = f"ok {len(batch)}"
        except Exception as e:                       # a failing feed never sinks the run
            status[name] = f"skipped: {type(e).__name__}: {e}"
    curated, problems = load_curated(root / cfg["press"]["curated_file"])
    raw += curated
    status["curated"] = f"ok {len(curated)}" + (f"; rejected {'; '.join(problems)}" if problems else "")
    kept: dict[str, PressItem] = {}
    for o in raw:
        o = screen(o, today)
        if o and o.id not in kept:
            kept[o.id] = o
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for o in kept.values():
        o.first_seen = seen.setdefault(o.id, stamp)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
    for k in [k for k, v in seen.items() if v < cutoff]:
        del seen[k]
    order = list(KINDS)
    items = sorted(kept.values(), key=lambda o: (0 if o.lane == "primary" else 1, order.index(o.kind),
                                                 o.deadline or "9999", o.title))
    return items, status
