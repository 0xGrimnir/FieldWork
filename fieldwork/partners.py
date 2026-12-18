"""The Partners tab: organizations that could host her Applied Doctoral Project.

Two sources feed it. `partners.toml` holds hand-researched organizations, each
with the problems she could take on there and a conflict-of-interest note
measured against her current contract work. ProPublica's Nonprofit Explorer API
adds live Indiana nonprofits on her topics, sized by revenue, as a wider
prospect list.

Each organization gets a 0-100 standing: fit and feasibility raise it and a
conflict lowers it. Nothing is hidden for a conflict; it is shown and scored.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .model import stable_id
from .net import FetchError, get_json
from .taxonomy import INDY_METRO

CONFLICT_PTS = {"none": 0, "low": 5, "medium": 15, "high": 35}

# Live prospects: what the name or NTEE code says about topic fit.
TOPIC = [
    (re.compile(r"aging|senior|elder|older adult", re.I), "aging and LTSS", 30),
    (re.compile(r"disabilit|independent living|\barc\b", re.I), "disability", 26),
    (re.compile(r"literacy|reads\b|reading", re.I), "literacy", 28),
    (re.compile(r"health equity|minority health|community health|health (center|clinic)|free clinic", re.I), "community health", 26),
    (re.compile(r"medicaid|coverage|health insurance|navigator", re.I), "coverage", 30),
    (re.compile(r"caregiv|respite", re.I), "caregiving", 24),
    (re.compile(r"patient|advoca", re.I), "patient advocacy", 20),
    (re.compile(r"health|medical|wellness", re.I), "health", 12),
]
NTEE_FIT = {"P81": 28, "P8": 20, "B92": 26, "E3": 18, "E": 12, "P": 10, "R": 8, "G": 8, "F": 8}
# Names that suggest a payer or an HCBS provider her team may authorize.
CONFLICT_NAME = [
    (re.compile(r"health plan|insurance|\bhmo\b|managed care", re.I), "high",
     "Looks like a payer; any plan is a likely conflict with your contract."),
    (re.compile(r"home (health|care)|in-home|homemaker|attendant|personal care|hospice|assisted living|"
                r"nursing|adult day|home services", re.I), "medium",
     "Looks like an HCBS or care provider; your team may review its authorizations. Check before contacting."),
    (re.compile(r"senior (citizens )?services|council on aging|senior center", re.I), "medium",
     "Many county aging agencies also deliver waiver services such as attendant care or homemaker, which your plan "
     "authorizes. Ask whether it is a PathWays provider before going further."),
]


@dataclass
class Partner:
    name: str
    url: str
    source: str                 # curated | propublica
    lane: str = "primary"       # primary | hobby
    kind: str = ""
    location: str = ""
    ein: str = ""
    about: str = ""
    why: str = ""
    problems: list = field(default_factory=list)
    contact: str = ""
    conflict: str = "low"
    conflict_note: str = ""
    fit: int = 3
    feasibility: int = 3
    checked: str = ""
    revenue: float | None = None
    topic: str = ""
    standing: int = 0
    id: str = ""
    first_seen: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def standing(p: Partner) -> int:
    return max(0, min(100, p.fit * 12 + p.feasibility * 8 - CONFLICT_PTS.get(p.conflict, 10)))


def load_curated(path: Path) -> tuple[dict, list[dict], list[Partner], list[str]]:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    keys = set(Partner.__dataclass_fields__) - {"source", "standing", "id", "first_seen", "revenue", "topic"}
    orgs, problems = [], []
    for i, r in enumerate(raw.get("org", [])):
        bad = set(r) - keys
        if bad or r.get("conflict", "low") not in CONFLICT_PTS:
            problems.append(f"{path.name} org #{i + 1}: " + (f"unknown keys {', '.join(sorted(bad))}" if bad else "bad conflict"))
            continue
        orgs.append(Partner(source="curated", **r))
    return raw.get("program", {}), raw.get("channel", []), orgs, problems


# ------------------------------------------------------------------ ProPublica Nonprofit Explorer

def assess_nonprofit(name: str, ntee: str, city: str, revenue: float | None) -> tuple[int, int, str, str, str]:
    """(fit 1-5, feasibility 1-5, conflict, conflict_note, topic) for a live prospect."""
    topic_pts, topic = 0, ""
    for rx, label, pts in TOPIC:
        if rx.search(name):
            topic_pts, topic = pts, label
            break
    ntee = (ntee or "").upper()
    ntee_pts = max([v for k, v in NTEE_FIT.items() if ntee.startswith(k)] or [0])
    fit_raw = max(topic_pts, ntee_pts) + (6 if topic_pts and ntee_pts else 0)
    fit = 1 + min(3, fit_raw // 8)          # unresearched, so it tops out below the hand-checked list
    feas = 2
    if revenue is not None:
        if 500_000 <= revenue <= 60_000_000:
            feas += 2
        elif 150_000 <= revenue < 500_000 or 60_000_000 < revenue <= 250_000_000:
            feas += 1
    if (city or "").lower().strip() in INDY_METRO:
        feas += 1
    conflict, note = "low", ""
    for rx, level, why in CONFLICT_NAME:
        if rx.search(name):
            conflict, note = level, why
            break
    return fit, min(feas, 5), conflict, note, topic


def parse_search(payload: dict) -> list[dict]:
    out = []
    for o in payload.get("organizations") or []:
        if o.get("state") != "IN":
            continue
        out.append({"ein": str(o.get("ein") or "").zfill(9), "name": (o.get("name") or "").strip(),
                    "city": (o.get("city") or "").strip(), "ntee": o.get("ntee_code") or "",
                    "subsection": o.get("subseccd")})
    return out


def parse_org(payload: dict) -> float | None:
    org = payload.get("organization") or {}
    rev = org.get("revenue_amount")
    if rev:
        return float(rev)
    for f in payload.get("filings_with_data") or []:
        if f.get("totrevenue"):
            return float(f["totrevenue"])
    return None


def fetch_propublica(cfg: dict, skip_eins: set[str]) -> list[Partner]:
    pc = cfg["partners"]
    found: dict[str, dict] = {}
    errors, ok = [], 0
    for term in pc["search_terms"]:
        try:
            payload = get_json("https://projects.propublica.org/nonprofits/api/v2/search.json",
                               {"q": term, "state[id]": "IN"})
            ok += 1
        except FetchError as e:                      # the API answers 404 when a search has no results
            errors.append(f"{term}: {e}")
            continue
        for o in parse_search(payload):
            if o["ein"] not in skip_eins and o["subsection"] in (3, 4, None):
                found.setdefault(o["ein"], o)
    if not ok:
        raise FetchError("every search failed (" + errors[0] + ")")
    # Look up revenue only for the most promising names, to stay polite to the API.
    ranked = sorted(found.values(), key=lambda o: -assess_nonprofit(o["name"], o["ntee"], o["city"], None)[0])
    out = []
    for o in ranked[: pc.get("max_lookups", 40)]:
        try:
            rev = parse_org(get_json(f"https://projects.propublica.org/nonprofits/api/v2/organizations/{int(o['ein'])}.json"))
        except Exception:
            rev = None
        fit, feas, conflict, note, topic = assess_nonprofit(o["name"], o["ntee"], o["city"], rev)
        out.append(Partner(name=o["name"].title(), url=f"https://projects.propublica.org/nonprofits/organizations/{int(o['ein'])}",
                           source="propublica", kind=o["ntee"], location=f"{o['city'].title()}, IN", ein=o["ein"],
                           conflict=conflict, conflict_note=note, fit=fit, feasibility=feas, revenue=rev, topic=topic))
    return out


# ------------------------------------------------------------------ run

def collect(cfg: dict, root: Path, seen: dict) -> tuple[dict, dict]:
    status: dict[str, str] = {}
    program, channels, orgs, problems = load_curated(root / cfg["partners"]["curated_file"])
    status["curated"] = f"ok {len(orgs)}" + (f"; rejected {'; '.join(problems)}" if problems else "")
    prospects: list[Partner] = []
    if "propublica" in cfg["partners"].get("enabled", []):
        try:
            prospects = fetch_propublica(cfg, {o.ein for o in orgs if o.ein})
            status["propublica"] = f"ok {len(prospects)}"
        except Exception as e:                       # a failing source never sinks the run
            status["propublica"] = f"skipped: {type(e).__name__}: {e}"
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for p in orgs + prospects:
        p.standing = standing(p)
        p.id = stable_id("partner", p.ein or p.url or p.name)
        p.first_seen = seen.setdefault(p.id, stamp)
    orgs.sort(key=lambda p: (0 if p.lane == "primary" else 1, -p.standing, p.name))
    prospects.sort(key=lambda p: (-p.standing, -(p.revenue or 0)))
    data = {"program": program, "channels": channels, "orgs": [p.to_dict() for p in orgs],
            "prospects": [p.to_dict() for p in prospects[: cfg["partners"].get("max_prospects", 60)]],
            "attribution": "Live prospects: ProPublica Nonprofit Explorer API (IRS data)"}
    return data, status
