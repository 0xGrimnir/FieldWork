"""Fit: how well a job matches her actual record, and where it falls short.

Scoring reads `profile.toml`, which holds only professional history that is
already public. For each job it works out:

- strengths: the parts of her record the posting asks for, each with the line
  from her record that backs it up;
- gaps: credentials, licences, tools or years the posting asks for that her
  record doesn't show (a credential she is sitting is shown as "sitting", not
  as a gap);
- level: whether the title is a step up from coordinator, a lateral move, or a
  stretch;
- fit: 0 to 100, built from the lane, the evidence, the level, place, appointment
  type and pay, less penalties for hard gaps.

Nothing here drops a job. Gaps lower the score and are shown, so she can judge.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .model import Job, annualize
from .taxonomy import LANE_BY_ID

LEVEL_PTS = {"manager": 14, "lead": 14, "senior": 12, "specialist": 10, "director": 6,
             "unknown": 6, "coordinator": 3, "intern": 0}
LEVEL_NOTE = {"manager": "manager level, a step up", "lead": "lead level, a step up",
              "senior": "senior level, a step up", "specialist": "specialist or analyst level, a step up",
              "director": "director level, a stretch", "coordinator": "coordinator level, a lateral move"}
PREFERRED = re.compile(r"prefer|a plus|nice to have|bonus|desir|ideal(ly)?|helpful|not required", re.I)
_YEARS = re.compile(
    r"(?:minimum (?:of )?|at least )?(\d{1,2})\s*(?:\+|or more)?\s*(?:-|to)?\s*(?:\d{1,2}\s*)?\+?\s*years?'?\s*(?:of\s+)?"
    r"((?:[\w/&,-]+\s+){0,8}?)experience", re.I)
_HEALTH = re.compile(r"health|medical|clinical|hospital|payer|managed care|insurance|medicaid|medicare", re.I)
_MASTERS = re.compile(r"master'?s(?: degree)?|\bmba\b|\bmha\b|\bmph\b", re.I)
_NURSING_DEGREE = re.compile(r"\b(bsn|msn)\b|bachelor'?s (?:degree )?(?:of science )?in nursing|nursing degree", re.I)


@dataclass
class Profile:
    current_level: str = "coordinator"
    step_up_levels: list = field(default_factory=list)
    stretch_levels: list = field(default_factory=list)
    focus_lanes: list = field(default_factory=list)
    health_admin_years: float = 0.0
    evidence: list = field(default_factory=list)      # dicts with compiled "rx"
    credentials: list = field(default_factory=list)
    tool_gaps: list = field(default_factory=list)


def load_profile(path: Path) -> Profile:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    p = raw.get("profile", {})
    comp = lambda rows: [{**r, "rx": re.compile(r["pattern"], re.I)} for r in rows]
    return Profile(current_level=p.get("current_level", "coordinator"),
                   step_up_levels=p.get("step_up_levels", []), stretch_levels=p.get("stretch_levels", []),
                   focus_lanes=p.get("focus_lanes", []),
                   health_admin_years=float(p.get("health_admin_years", 0)),
                   evidence=comp(raw.get("evidence", [])), credentials=comp(raw.get("credential", [])),
                   tool_gaps=comp(raw.get("tool_gap", [])))


def _context(text: str, m: re.Match, width: int = 90) -> str:
    return text[max(0, m.start() - width): m.end() + width]


def years_checks(text: str, profile: Profile, limit: int = 2) -> list[dict]:
    """Years-of-experience asks, matched to the strand of her record they're about."""
    out = []
    for m in _YEARS.finditer(text[:6000]):
        asks = int(m.group(1))
        if not 1 <= asks <= 15:
            continue
        window = (m.group(2) or "") + " " + text[m.end(): m.end() + 60]
        area, has = None, None
        for ev in sorted(profile.evidence, key=lambda e: -e["weight"]):
            if ev["rx"].search(window):
                area, has = ev["label"], float(ev["years"])
                break
        if area is None:
            if not _HEALTH.search(window):
                continue
            area, has = "health care administration", profile.health_admin_years
        preferred = bool(PREFERRED.search(_context(text, m, 60)))
        out.append({"asks": asks, "area": area, "has": round(has, 1), "ok": has + 0.5 >= asks,
                    "preferred": preferred})
        if len(out) >= limit:
            break
    return out


def assess(job: Job, profile: Profile) -> dict:
    title, body = job.title or "", (job.description or "")[:8000]
    text = f"{title}\n{body}"
    strengths, core_title, core_body = [], 0, 0
    for ev in profile.evidence:
        in_title = bool(ev["rx"].search(title))
        if in_title or ev["rx"].search(body):
            # A strand named in the title is what the job is; one in the body is part of it.
            pts = ev["weight"] * (1.5 if in_title else 0.5)
            strengths.append((pts, {"id": ev["id"], "label": ev["label"], "record": ev["record"]}))
            if ev.get("core"):
                core_title += in_title
                core_body += not in_title
    strengths.sort(key=lambda s: -s[0])
    ev_pts = sum(p for p, _ in strengths[:5])

    gaps, held, gap_pts, cred_pts = [], [], 0, 0
    for c in profile.credentials:
        m = c["rx"].search(text)
        if not m:
            continue
        preferred = bool(PREFERRED.search(_context(text, m)))
        if c["status"] == "held":
            held.append(f"{c['label']}: held ({c['note']})" if c["note"] else f"{c['label']}: held")
            cred_pts += 3
        elif c["status"] == "sitting":
            held.append(f"{c['label']}: you're sitting it ({c['note']})")
            cred_pts += 2
        else:
            gaps.append(f"{c['label']} {'preferred' if preferred else 'required'}")
            gap_pts += 2 if preferred else 8
    tool_pts = 0
    for t in profile.tool_gaps:
        m = t["rx"].search(text)
        if m:
            preferred = bool(PREFERRED.search(_context(text, m)))
            gaps.append(f"{t['label']} {'preferred' if preferred else 'asked for'}")
            tool_pts += 1 if preferred else 3
    if _NURSING_DEGREE.search(text):
        gaps.append("nursing degree asked for")
        gap_pts += 8
    degree_note = ""
    m = _MASTERS.search(text)
    if m and not PREFERRED.search(_context(text, m, 40)):
        degree_note = "asks for a master's: you hold an MBA"
    elif m:
        degree_note = "prefers a master's: you hold an MBA"

    years = years_checks(text, profile)
    year_pts = 0
    for y in years:
        if not y["ok"]:
            short = y["asks"] - y["has"]
            gaps.append(f"asks {y['asks']}+ years of {y['area']}; your record shows about {y['has']:g}"
                        + (" (preferred)" if y["preferred"] else ""))
            if not y["preferred"]:
                year_pts += 8 if short >= 2 else 4
    return {"strengths": [s for _, s in strengths], "evidence_pts": min(ev_pts, 30),
            "core_ok": core_title >= 1 or core_body >= 2,
            "credentials_held": held, "cred_pts": min(cred_pts, 6), "gaps": gaps,
            "gap_pts": min(gap_pts, 16) + min(tool_pts, 6) + min(year_pts, 10),
            "years": years, "degree_note": degree_note}


def score(job: Job, cfg: dict, profile: Profile) -> None:
    prefs = cfg.get("profile", {})
    a = assess(job, profile)
    reasons: list[str] = []

    lane_pts = max(LANE_BY_ID[l].weight * s for l, s in job.lanes.items()) * 25
    top = max(job.lanes, key=lambda l: LANE_BY_ID[l].weight * job.lanes[l])
    reasons.append(LANE_BY_ID[top].label)

    level = LEVEL_PTS.get(job.seniority, 6)
    if job.seniority in LEVEL_NOTE:
        reasons.append(LEVEL_NOTE[job.seniority])

    place = 0
    if job.work_mode == "remote" or job.near_home:
        place = 10
        reasons.append("remote" if job.work_mode == "remote" else f"{job.city}, IN")
    elif job.work_mode == "hybrid" and (job.state or "").upper() in ("IN", "INDIANA"):
        place = 8
    perm = {"permanent": 8, "unknown": 4, "part_time": 1, "contract": 2, "temporary": 1}.get(job.employment, 0)
    if job.employment == "permanent":
        reasons.append("permanent")
    pay = 5 if job.salary_min is not None and not job.salary_estimated else 0
    floor = prefs.get("salary_floor")
    if floor and job.salary_max is not None and annualize(job.salary_max, job.salary_period) < floor:
        pay -= 10
        job.flags.append("below-floor")

    penalty = a["gap_pts"] + (25 if job.requires_license else 0) + (4 if job.staffing_agency else 0) \
        + (5 if "stale" in job.flags else 0) + (3 if "reposted" in job.flags else 0)
    job.fit = max(0, min(100, round(lane_pts + a["evidence_pts"] + a["cred_pts"] + level + place + perm + pay - penalty)))
    job.fit_reasons = reasons[:5]
    job.strengths = a["strengths"][:5]
    job.gaps = a["gaps"][:5]
    job.credentials_held = a["credentials_held"]
    job.degree_note = a["degree_note"]
    if job.seniority in profile.step_up_levels and a["core_ok"] and a["evidence_pts"] >= 15 \
            and not job.requires_license and a["gap_pts"] < 8:
        job.flags.append("qualified-step-up")
