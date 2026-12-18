"""Roadmap to hire: for every posting, what she has, what she's missing, and
what to do about it.

The engine reads each posting's own requirement lists. It finds the
qualification and preference sections, splits them into single requirements,
and checks each one against her record in `roadmap.toml` and `profile.toml`.
Every requirement comes out as met, partly met (it needs framing or a small
step), being sat (CPHQ and CPXP), missing, or a blocker (a licence or degree
from a different career path). Each gap carries a concrete action with an
honest effort estimate.

From those it writes, per job:
- a verdict: apply now, apply and close a gap in parallel, build toward it, or
  not your road, with how long until she's ready;
- the ordered moves that close the gaps;
- positioning for the title gap: a headline, three résumé lines and two
  interview stories chosen for what this posting asks, and the posting's own
  words she can honestly mirror;
- logistics worth knowing (travel, hours, location, citizenship);
- any required lines the engine couldn't map, so she reads those herself.

Across all postings it writes the plan: which gaps block the most jobs, which
single moves would open the most, and where the next titles are.
"""
from __future__ import annotations

import re
import statistics
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .model import Job, annualize

EFFORT_ORDER = ["reframe", "quick", "medium", "long", "blocker"]
EFFORT_LABEL = {"reframe": "Today, on the application", "quick": "Up to about a month",
                "medium": "One to six months", "long": "Six months or more", "blocker": "A different career path"}
VERDICTS = {
    "apply-now": "Apply now",
    "apply-and-close": "Apply now, close a gap in parallel",
    "build-toward": "Build toward it",
    "not-your-road": "Not your road",
    "unclear": "Read the posting",
}
VERDICT_RANK = {"apply-now": 0, "apply-and-close": 1, "unclear": 1, "build-toward": 2, "not-your-road": 3}
LEVEL_WORD = {"manager": "manager", "lead": "lead", "senior": "senior", "specialist": "specialist or analyst",
              "director": "director", "coordinator": "coordinator", "intern": "intern", "unknown": ""}

# ------------------------------------------------------------------ posting structure

_REQ_HEAD = (r"(?:required|minimum|basic|essential|job|key|position)?\s*(?:qualifications|requirements)"
             r"(?:\s*\((?:must haves?|required)\))?|required (?:skills|experience|education)|"
             r"(?:here(?:'|’)s )?what you(?:(?:'|’)ll| will)? (?:need|bring)(?: to the (?:role|team))?|who you are|"
             r"you (?:have|bring)|you(?:'|’)ll (?:need|have)|what we(?:'|’)re looking for|what we look for|"
             r"requirements? (?:and|&) qualifications|qualifications (?:and|&) (?:experience|skills)|"
             r"must haves?|knowledge,? skills,? (?:and|&) abilities|skills (?:and|&) (?:experience|qualifications)|"
             r"education(?: (?:and|&) (?:experience|training))?|experience (?:and|&) education|why you\??|"
             r"your background|about you")
_PREF_HEAD = (r"(?:preferred|desired|desirable|additional|bonus|nice[- ]to[- ]have)(?: (?:experience and )?"
              r"(?:qualifications|skills|experience|requirements|attributes))?|it would be a plus|bonus points|pluses")
_DUTY_HEAD = (r"(?:key |primary |essential |core |major )?(?:responsibilities|duties|functions)|"
              r"what you(?:(?:'|’)ll| will) do|the role|about the (?:role|position|job)|your (?:role|impact)|"
              r"your (?:primary |key )?responsibilities(?: (?:may )?include)?|"
              r"day[- ]to[- ]day|position (?:summary|overview)|job (?:summary|description|overview)|in this role")
_STOP_HEAD = (r"about (?:us|the company|our company)|benefits|compensation|pay (?:range|transparency)|"
              r"salary(?: range)?|equal (?:opportunity|employment)|eeo statement|why (?:join|work)|perks|"
              r"what we offer|our (?:commitment|culture|values)|physical (?:demands|requirements)|"
              r"work(?:ing)? (?:environment|conditions)|disclaimer|hiring process|application process|how to apply")
_HEAD = re.compile(rf"(?P<pref>{_PREF_HEAD})|(?P<req>{_REQ_HEAD})|(?P<duty>{_DUTY_HEAD})|(?P<stop>{_STOP_HEAD})", re.I)

_STARTERS = (r"Experience|Ability|Able to|Strong|Proficien\w*|Demonstrated|Knowledge|Bachelor\S*|Master\S*|"
             r"Associate\S*|High school|Graduate|Familiarity|Understanding|Excellent|Advanced|Previous|Prior|"
             r"Certification|Certified|Must|Working knowledge|Comfort\w*|Proven|At least|Minimum|Current|Active|"
             r"Valid|Self-\w+|Detail|Solid|Exceptional|Basic|Intermediate|Expert\w*|Comprehensive|Hands-on|"
             r"Background|Superior|Outstanding|Willing\w*|Licensed|License|Registered|Proficiency|Competen\w*|"
             r"Skilled|Skill in|Successful|Track record|Commitment|Bilingual|Fluency|Exposure|Familiar|"
             r"Preferred|Required|Desired|Effective|Professional|Thorough|Excellent|"
             r"\d{1,2}\+?\s*(?:\(\d+\)\s*)?(?:or more\s*)?(?:-\s*\d+\s*)?\+?\s*years?|"
             r"One|Two|Three|Four|Five|Six|Seven|Eight|Ten")
_SPLIT_STARTER = re.compile(rf"(?<=[a-z0-9\)%’'])\s+(?=(?:{_STARTERS})\b)")
_SPLIT_SENT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z0-9(])")
_SPLIT_BULLET = re.compile(r"\s*(?:[•·▪‣●■◦]|\s-\s(?=[A-Z]))\s*")
_REQ_CUE = re.compile(r"experience|degree|required|requirement|must|ability to|knowledge of|proficien|certif|"
                      r"licen|years|familiar|understanding of|skills? in|background in|preferred", re.I)
_BOILER = re.compile(r"(for more information|please visit|to learn more|if you (require|need)|we are an equal|"
                     r"equal opportunity|e-?verify|this (position|role) (is|will)|the (pay|salary|compensation)|"
                     r"pay range|base pay|benefits include|our company|about us|join us|apply (now|today))", re.I)
_STRONG_REQ = re.compile(r"\b\d{1,2}\+?\s*(?:\(\d+\)\s*)?years?|degree|required|must have|certif|licen|proficien|"
                         r"knowledge of|experience (?:in|with|working)|familiarity with|understanding of", re.I)
_DUTY_VERB = re.compile(r"(coordinate|contribute|manage|lead|develop|support|serve|partner|own|drive|build|create|"
                        r"ensure|maintain|oversee|monitor|review|prepare|conduct|provide|assist|perform|track|analyze|"
                        r"identify|collaborate|work with|act as|facilitate|respond|process|document|implement)\b", re.I)
_UNREAD_CUE = re.compile(r"experience|degree|required|must|knowledge of|proficien|certif|licen|years|familiar", re.I)
_NOT_REQ = re.compile(r"^(together|we |our |at |the company|this (role|position)|you will|join)|citizen|clearance|"
                      r"background check|drug (test|screen)|travel|vaccinat|equal opportunity", re.I)
_PREF_WORDS = re.compile(r"\b(preferred|a plus|desired|desirable|nice to have|bonus|ideally|helpful|"
                         r"advantageous|is a plus|not required)\b", re.I)
_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_YEARS = re.compile(r"(?:\b(\d{1,2})|\b(one|two|three|four|five|six|seven|eight|nine|ten))\s*(?:\(\d+\)\s*)?"
                    r"(?:\+|or more)?\s*(?:-|to)?\s*(?:\d{1,2}\s*)?\+?\s*years?", re.I)


def _is_header(text: str, m: re.Match) -> bool:
    s = m.group(0).strip()
    if not s or not s[0].isupper():
        return False
    before = text[max(0, m.start() - 2): m.start()]
    if re.search(r"[,(/&]\s*$", before):
        return False                                    # an item in a list, like "(HR, Benefits, Finance)"
    after = text[m.end(): m.end() + 3]
    at_line_start = m.start() == 0 or "\n" in before
    if re.match(r"\s*[:\-–—]", after) or at_line_start and (not after or after[0] in "\n:"):
        return True
    if re.match(r"[^.\n:]{0,35}:", text[m.end(): m.end() + 40]) and m.lastgroup != "stop":
        return True                                     # "What we're looking for you to bring:"
    title_case = all(w[0].isupper() for w in re.findall(r"[A-Za-z][\w'’]*", s) if w.lower() not in ("and", "to", "the", "of", "you", "will", "ll"))
    return title_case and bool(re.match(r"\s+[A-Z0-9•]", after)) and (at_line_start or not re.search(r"[a-z,]$", before.strip() or "."))


def sections(text: str) -> list[tuple[str, str]]:
    """Split a posting into (kind, text) sections: required, preferred, duties, stop, intro."""
    heads = [(m.start(), m.end(), m.lastgroup) for m in _HEAD.finditer(text) if _is_header(text, m)]
    if not heads:
        return [("intro", text)]
    out = [("intro", text[: heads[0][0]])] if heads[0][0] > 0 else []
    for i, (s, e, kind) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        chunk = re.sub(r"^[^.\n:]{0,35}:\s*", "", text[e:end].strip(" :-–—\n"))
        if chunk:
            out.append(({"req": "required", "pref": "preferred", "duty": "duties", "stop": "stop"}[kind], chunk))
    return out


def units(text: str) -> list[str]:
    """Split a section into single requirements or duties."""
    out = []
    for line in text.split("\n"):
        for piece in _SPLIT_BULLET.split(line):
            for sent in _SPLIT_SENT.split(piece):
                parts = _SPLIT_STARTER.split(sent)
                merged = []
                for u in parts:
                    if merged and re.search(r"\b(or|and|with|of|to|than|plus|including|in|a|an|the)$", merged[-1].strip(), re.I):
                        merged[-1] = merged[-1].rstrip() + " " + u
                    else:
                        merged.append(u)
                for u in merged:
                    u = u.strip(" ,;:-–—")
                    if 12 <= len(u):
                        out.append(u[:400])
    return out


# ------------------------------------------------------------------ knowledge

@dataclass
class KB:
    skills: list = field(default_factory=list)
    actions: dict = field(default_factory=dict)
    proofs: list = field(default_factory=list)
    stories: list = field(default_factory=list)
    families: list = field(default_factory=list)
    years: dict = field(default_factory=dict)          # skill id -> years on her record
    health_years: float = 0.0
    total_years: float = 0.0


# Which strand of profile.toml counts for years asked about a skill.
YEARS_FROM = {"provider-data": "provider-data", "credentialing": "provider-data", "medicaid": "medicaid",
              "ltss": "ltss", "um": "prior-auth", "notices": "notices", "appeals": "notices",
              "incidents": "incidents", "hedis": "quality", "quality": "quality", "stars": "quality",
              "lean": "lean", "data-quality": "data-quality", "research": "research", "training": "training",
              "supervision": "supervision", "commercial": "payer-ops", "claims": "payer-ops",
              "compliance": "compliance", "health-literacy": "health-literacy", "experience": "experience",
              "documentation": "documentation", "projects": "documentation", "data-analysis": "analysis",
              "case-mgmt": "ltss", "fwa": "incidents", "value-based": "payer-ops", "medicare": "payer-ops"}
_PAYER = re.compile(r"managed care|health plan|payer|insurance|health insurance", re.I)
_HEALTH = re.compile(r"health ?care|health|medical|clinical|hospital", re.I)
_FIELD_SPECIFIC = re.compile(r"degree in (?!a |an |the )([a-z ,/&-]{4,80})", re.I)
_FIELD_OK = re.compile(r"related|equivalent|similar|any field|business|health|social|public|administration|"
                       r"management|anthropolog|sociolog|liberal arts|human services|behavioral", re.I)
_LEADERSHIP_YEARS = re.compile(r"supervis|leadership|managerial|management experience|leading|people manag|lead role", re.I)


def load_kb(path: Path, profile_path: Path) -> KB:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    with open(profile_path, "rb") as fh:
        prof = tomllib.load(fh)
    ev_years = {e["id"]: float(e.get("years", 0)) for e in prof.get("evidence", [])}
    kb = KB(actions={a["id"]: a for a in raw.get("action", [])}, proofs=raw.get("proof", []),
            stories=raw.get("story", []),
            families=[{**f, "rx": re.compile(f["pattern"], re.I)} for f in raw.get("family", [])],
            health_years=float(prof.get("profile", {}).get("health_admin_years", 0)),
            total_years=float(prof.get("profile", {}).get("total_professional_years", 0)))
    kb.skills = [{**s, "rx": re.compile(s["pattern"], re.I)} for s in raw.get("skill", [])]
    kb.years = {sid: ev_years.get(src, 0.0) for sid, src in YEARS_FROM.items()}
    kb.actions.setdefault("degree-field", {
        "id": "degree-field", "title": "Bridge the degree field", "effort": "reframe", "time": "Today",
        "steps": "Where a posting names a degree field, your MBA usually stands in. Name the concentrations too: "
                 "medical anthropology, medical sociology and the medical humanities minor."})
    return kb


# ------------------------------------------------------------------ one posting

def _years_item(unit: str, kb: KB, required: bool) -> dict | None:
    nums = []
    for m in _YEARS.finditer(unit):
        if re.search(r"\d-years?\b", m.group(0)):
            continue                                    # "a 4-year degree" describes a degree, not experience
        n = int(m.group(1)) if m.group(1) else _WORDNUM[m.group(2).lower()]
        if 1 <= n <= 20:
            nums.append(n)
    if not nums:
        return None
    asks = min(nums) if re.search(r"\bor\b", unit, re.I) and len(nums) > 1 else nums[0]
    area, has, sid = None, None, None
    if _LEADERSHIP_YEARS.search(unit):
        sid, area, has = "supervision", "supervising or leading staff", kb.years.get("supervision", 0)
    else:
        # the area is whatever the posting names first after the number of years
        after = unit[_YEARS.search(unit).end():]
        window = after[:70]
        best = None
        for s in kb.skills:
            if s["kind"] in ("domain", "leadership") and s["id"] in kb.years:
                m = s["rx"].search(window)
                if m and (best is None or m.start() < best[0]):
                    best = (m.start(), s)
        if best:
            s = best[1]
            sid, area, has = s["id"], s["label"].lower(), kb.years[s["id"]]
        else:
            pm = re.search(r"experience\s+(?:in|with|as|of|working (?:in|with))?\s*(?:an? |the )?([^,.;()]{3,60})", after) \
                or re.match(r"\s*(?:of\s+)?(?:in\s+|with\s+)?([a-z][^,.;()]{3,60})", after)
            phrase = pm.group(1).strip() if pm else ""
            phrase = re.split(r"\s+(?=[A-Z])", phrase)[0]                       # stop at the next run-on heading
            phrase = phrase if len(phrase) <= 45 else phrase[:45].rsplit(" ", 1)[0]
            phrase = re.sub(r"^(?:or|and/or|and|of)\s+", "", phrase, flags=re.I)
            if re.match(r"(with|a|an|the|of|in)?\s*(bs|ba|b\.?s|b\.?a|hs|high school|degree|diploma|bachelor|master|associate)", phrase, re.I) \
                    or len(phrase) < 5:
                phrase = ""                             # "2 years with a BS/BA": years of work alongside a degree
            elif re.match(r"(commensurate|equivalent|relevant|related|professional|progressive|progressively|work|"
                          r"demonstrated|combination|similar|comparable|prior|previous|full[- ]time)\b", phrase, re.I):
                phrase = ""                             # generic years: count all of her professional work
                area, has, sid = "professional work", kb.total_years, "general"
            elif re.match(r"operations?\b", phrase, re.I):
                phrase, area, has, sid = "", "health care operations", kb.health_years, "health"
            if phrase and not (_PAYER.search(phrase) or _HEALTH.search(phrase)):
                return {"skill": "years-unmapped", "label": f"{asks}+ years of {phrase}", "status": "partial",
                        "evidence": f"The roadmap can't match \u201c{phrase}\u201d to your record. Judge this one yourself.",
                        "required": required, "action": "", "effort": "reframe", "unit": unit[:200]}
    if area is None:
        if _PAYER.search(unit):
            sid, area, has = "payer", "health plan work", kb.years.get("commercial", kb.health_years)
        elif _HEALTH.search(unit):
            sid, area, has = "health", "health care", kb.health_years
        else:
            sid, area, has = "general", "professional work", kb.total_years
    short = asks - has
    if short <= 0.5:
        status, effort = "have", None
    elif short <= 1.5:
        status, effort = "partial", "reframe"
    elif short <= 3:
        status, effort = "missing", "medium"
    else:
        status, effort = "missing", "long"
    if sid == "supervision" and status != "have":
        status = "partial" if short <= 3 else "missing"
        effort = "reframe" if short <= 3 else "long"
    return {"skill": f"years-{sid}", "label": f"{asks}+ years of {area}", "status": status,
            "evidence": f"Your record shows about {has:g} years of {area}", "required": required,
            "action": ("lead-visible" if sid == "supervision" else "years-short") if status != "have" else "",
            "effort": effort, "unit": unit[:200]}


def _match_unit(unit: str, kb: KB, required: bool) -> list[dict]:
    items = []
    matched = {s["id"] for s in kb.skills if s["rx"].search(unit)}
    has_alternatives = bool(re.search(r"\bor\b", unit, re.I))
    for s in kb.skills:
        if s["id"] not in matched:
            continue
        status = s["status"]
        if s.get("or_ok") and has_alternatives and matched & {"bachelors", "masters", "associate"}:
            continue                                    # nursing is one acceptable path among several
        if s["id"] == "bachelors" and "nursing-degree" in matched and not has_alternatives:
            continue
        if s["id"] in ("bachelors", "masters"):
            fm = _FIELD_SPECIFIC.search(unit)
            if fm and not _FIELD_OK.search(unit):
                items.append({"skill": s["id"], "label": f"{s['label']} in {fm.group(1).strip()[:60]}",
                              "status": "partial", "evidence": s.get("evidence", ""), "required": required,
                              "action": "degree-field", "effort": "reframe", "unit": unit[:200]})
                continue
        if s["id"] == "excel" and "excel-advanced" in matched:
            continue
        if s["id"] == "doctorate" and not required:
            status = "have"
        action = s.get("action", "") if status in ("partial", "missing", "blocker", "sitting") else ""
        effort = kb.actions.get(action, {}).get("effort") if action else None
        if status == "blocker":
            effort = "blocker"
        items.append({"skill": s["id"], "label": s["label"], "status": status,
                      "evidence": s.get("evidence", ""), "required": required, "action": action,
                      "effort": effort, "unit": unit[:200]})
    return items


def _verdict(reqs: list[dict]) -> tuple[str, str]:
    if not any(i["required"] for i in reqs):
        return "unclear", "No requirements list to check against"
    gaps = [i for i in reqs if i["required"] and i["status"] != "have"]
    if not gaps:
        return "apply-now", "Ready now"
    worst = max((EFFORT_ORDER.index(i["effort"] or "reframe") for i in gaps), default=0)
    eff = EFFORT_ORDER[worst]
    if eff == "blocker":
        return "not-your-road", EFFORT_LABEL["blocker"]
    if eff == "long":
        return "build-toward", "Six months or more"
    if eff == "medium":
        return "build-toward", "One to six months"
    if eff == "quick":
        return "apply-and-close", "Ready within about a month"
    return "apply-now", "Ready now, with framing"


def analyze(job: Job, kb: KB, step_up_levels: list) -> dict:
    text = (job.description or "").replace("’", "'").replace("‘", "'").replace("–", "-")
    secs = sections(text)
    req_units, duty_units = [], []
    found_req = any(k in ("required", "preferred") for k, _ in secs)
    for kind, chunk in secs:
        if kind == "stop":
            continue
        for u in units(chunk):
            if kind == "preferred":
                req_units.append((u, False))
            elif kind == "required":
                req_units.append((u, not _PREF_WORDS.search(u)))
            elif kind in ("duties", "intro"):
                if not found_req and _STRONG_REQ.search(u) and not _DUTY_VERB.match(u):
                    req_units.append((u, not _PREF_WORDS.search(u)))
                else:
                    duty_units.append(u)

    items: dict[str, dict] = {}
    unread = []
    req_units = [(u, r) for u, r in req_units if not _BOILER.match(u)]
    for u, required in req_units:
        found = _match_unit(u, kb, required)
        y = _years_item(u, kb, required)
        if y:
            ysid = y["skill"].removeprefix("years-")
            found = [f for f in found if f["skill"] != ysid] + [y]
        if not found and required and _UNREAD_CUE.search(u) and not _NOT_REQ.search(u) and len(u) < 240 \
                and len(unread) < 4:
            unread.append(u[:220])
        for it in found:
            k = it["skill"]
            prev = items.get(k)
            # keep the stricter reading: required over preferred, worse status over better
            rank = lambda x: (x["required"], ["have", "sitting", "partial", "missing", "blocker"].index(x["status"]))
            if prev is None or rank(it) > rank(prev):
                items[k] = it
    reqs = list(items.values())
    verdict, ready = _verdict(reqs)

    have = [i for i in reqs if i["status"] == "have"]
    gaps = [i for i in reqs if i["status"] != "have"]
    gaps.sort(key=lambda i: (not i["required"], -EFFORT_ORDER.index(i["effort"] or "reframe")))
    req_total = sum(i["required"] for i in reqs)
    req_met = sum(i["required"] and i["status"] == "have" for i in reqs)

    # Moves: one per action, required gaps first, cheapest first within them.
    moves, seen = [], set()
    for i in sorted(gaps, key=lambda i: (not i["required"], EFFORT_ORDER.index(i["effort"] or "reframe"))):
        a = kb.actions.get(i["action"])
        if not a or a["id"] in seen:
            if a:
                next(m for m in moves if m["id"] == a["id"])["covers"].append(i["label"])
            continue
        if not i["required"] and a["effort"] in ("long", "blocker"):
            continue
        seen.add(a["id"])
        moves.append({"id": a["id"], "covers": [i["label"]], "required": i["required"]})

    # Positioning: what this posting leans on, and her lines that answer it.
    weight = Counter()
    for i in reqs:
        weight[i["skill"]] += 2 if i["required"] else 1
    for u in duty_units:
        for s in kb.skills:
            if s["kind"] in ("domain", "leadership") and s["rx"].search(u):
                weight[s["id"]] += 1
    step_up = job.seniority in step_up_levels or job.seniority == "director"
    def pscore(p):
        return sum(weight[t] for t in p["tags"]) + (2 if step_up and p["level"] == "step-up" else 0)
    proofs = [n for n, p in sorted(enumerate(kb.proofs), key=lambda x: -pscore(x[1])) if pscore(p) > 0][:3]
    sscore = lambda s: sum(weight[t] for t in s["tags"])
    stories = [n for n, s in sorted(enumerate(kb.stories), key=lambda x: -sscore(x[1])) if sscore(s) > 0][:2]
    family = next((f for f in kb.families if f["rx"].search(job.title)), kb.families[-1] if kb.families else None)
    keywords = []
    for i in sorted(have + [g for g in gaps if g["status"] in ("partial", "sitting")], key=lambda i: -weight[i["skill"]]):
        s = next((s for s in kb.skills if s["id"] == i["skill"]), None)
        if not s or s["kind"] not in ("domain", "tool", "cert") or s["id"] in ("ms-office", "excel", "compliance"):
            continue
        m = s["rx"].search(i["unit"])
        if m and m.group(0).lower() not in (k.lower() for k in keywords) and len(m.group(0)) > 2:
            keywords.append(m.group(0).strip())
    logistics = []
    tm = re.search(r"(\d{1,2})\s*%\s*(?:of (?:the )?time\s*)?travel|travel (?:up to |approximately |about )?(\d{1,2})\s*%", text, re.I)
    if tm:
        logistics.append(f"Travel about {tm.group(1) or tm.group(2)}%")
    elif re.search(r"\btravel (is )?required|overnight travel|willing(ness)? to travel", text, re.I):
        logistics.append("Some travel")
    hm = re.search(r"(west coast|pacific|mountain) (hours|time)|\bevenings?\b|\bweekends?\b|on[- ]call|\bshift\b", text, re.I)
    if hm:
        logistics.append(f"Hours: mentions {hm.group(0).lower()}")
    if re.search(r"u\.?s\.? citizen(ship)?", text, re.I):
        logistics.append("U.S. citizenship required")
    if re.search(r"security clearance|public trust", text, re.I):
        logistics.append("Clearance or public trust")
    if job.work_mode in ("onsite", "hybrid") and not job.near_home:
        logistics.append(f"{'On-site' if job.work_mode == 'onsite' else 'Hybrid'} in {job.location or 'an unstated location'}")

    labels = {s["id"]: s["label"] for s in kb.skills}
    def slim(i, unit_len):
        d = {"skill": i["skill"], "status": i["status"], "required": i["required"], "unit": i["unit"][:unit_len]}
        if i["skill"].startswith("years-") or labels.get(i["skill"]) != i["label"]:
            d["label"], d["evidence"] = i["label"], i["evidence"]
        return d
    return {
        "verdict": verdict, "ready": ready,
        "required_met": req_met, "required_total": req_total,
        "have": [slim(i, 110) for i in sorted(have, key=lambda i: (not i["required"], -weight[i["skill"]]))[:8]],
        "gaps": [slim(i, 160) | {"effort": i["effort"]} for i in gaps[:8]],
        "moves": moves[:6],
        "position": {"family_id": family["id"] if family else "", "level": job.seniority,
                     "proofs": proofs, "stories": stories, "keywords": keywords[:8]},
        "logistics": logistics,
        "unread": unread,
        "parsed": found_req,
        "_gap_actions": sorted({(i["action"], i["effort"] or "reframe") for i in gaps if i["required"] and i["action"]}),
    }


# ------------------------------------------------------------------ across all postings

def aggregate(jobs: list[Job], kb: KB, step_up_levels: list, focus_lanes: list | None = None) -> dict:
    focus = set(focus_lanes or [])
    rows = [j for j in jobs if getattr(j, "roadmap", None)]
    verdicts = Counter(j.roadmap["verdict"] for j in rows)
    step = [j for j in rows if j.seniority in step_up_levels]
    step_verdicts = Counter(j.roadmap["verdict"] for j in step)

    # Leverage: which single action, if done, moves the most postings to apply-now or apply-and-close.
    lever = defaultdict(lambda: {"jobs": 0, "step_up": 0, "unlocks": 0, "unlocks_step_up": 0, "value": 0.0,
                                 "focus_value": 0.0, "unlocks_outside": 0})
    for j in rows:
        acts = j.roadmap["_gap_actions"]
        if not acts:
            continue
        cur = VERDICT_RANK[j.roadmap["verdict"]]
        for a, eff in set(acts):
            rest = [e for (b, e) in acts if b != a]
            worst = max((EFFORT_ORDER.index(e) for e in rest), default=0)
            new = 0 if worst <= EFFORT_ORDER.index("reframe") else 1 if worst == 1 else 3 if worst == 4 else 2
            L = lever[a]
            L["jobs"] += 1
            L["step_up"] += j.seniority in step_up_levels
            if cur >= 2 and new <= 1:
                L["unlocks"] += 1
                L["unlocks_step_up"] += j.seniority in step_up_levels
                primary = {l for l, s in j.lanes.items() if s >= 1.0} or set(j.lanes)
                in_focus = not focus or bool(focus & primary)
                w = 1.5 if j.seniority in step_up_levels else 1.0
                L["value"] += (1.0 if in_focus else 0.35) * w
                L["focus_value"] += w if in_focus else 0.0
                L["unlocks_outside"] += not in_focus
    leverage = []
    for a, L in lever.items():
        act = kb.actions.get(a)
        if not act or act["effort"] == "blocker" or a == "years-short":
            continue
        leverage.append({"id": a, "title": act["title"], "effort": act["effort"], "time": act["time"],
                         "steps": act["steps"], **L})
    leverage.sort(key=lambda x: (-x["value"], EFFORT_ORDER.index(x["effort"]), -x["jobs"]))
    for x in leverage:
        x["value"], x["focus_value"] = round(x["value"], 1), round(x["focus_value"], 1)

    # Next titles: step-up postings grouped by family.
    fam = defaultdict(list)
    for j in step:
        fam[j.roadmap["position"]["family_id"]].append(j)
    families = []
    labels = {f["id"]: f for f in kb.families}
    for fid, js in fam.items():
        pays = [annualize(j.salary_max or j.salary_min, j.salary_period) for j in js if j.salary_min is not None]
        pays = [p for p in pays if p]
        families.append({
            "id": fid, "label": labels.get(fid, {}).get("label", fid), "headline": labels.get(fid, {}).get("headline", ""),
            "count": len(js), "apply_now": sum(j.roadmap["verdict"] == "apply-now" for j in js),
            "apply_and_close": sum(j.roadmap["verdict"] == "apply-and-close" for j in js),
            "median_pay": round(statistics.median(pays)) if pays else None,
            "employers": [c for c, _ in Counter(j.company for j in js).most_common(4)],
            "titles": [t for t, _ in Counter(j.title for j in sorted(js, key=lambda j: -j.fit)).most_common(4)],
        })
    families.sort(key=lambda f: (-(f["apply_now"] + f["apply_and_close"]), -f["count"]))

    # Most common gaps among step-ups, any effort.
    labels = {s["id"]: s["label"] for s in kb.skills}
    glabel = lambda g: g.get("label") or labels.get(g["skill"], g["skill"])
    gap_counts, frame_counts = Counter(), Counter()
    for j in step:
        for g in j.roadmap["gaps"]:
            if not g["required"] or g["status"] == "blocker":
                continue
            (frame_counts if g.get("effort") == "reframe" else gap_counts)[glabel(g)] += 1
    top_gaps = [{"label": k, "jobs": n} for k, n in gap_counts.most_common(10)]
    framing = [{"label": k, "jobs": n} for k, n in frame_counts.most_common(8)]

    plan = _plan(leverage, step, kb)
    ref = {"skills": {s["id"]: {"label": s["label"], "evidence": s.get("evidence", "")} for s in kb.skills},
           "actions": {a["id"]: {k: a.get(k, "") for k in ("title", "effort", "time", "steps")} for a in kb.actions.values()},
           "proofs": [p["text"] for p in kb.proofs], "stories": [{"title": s["title"], "seed": s["seed"]} for s in kb.stories],
           "families": {f["id"]: {"label": f["label"], "headline": f["headline"]} for f in kb.families},
           "step_up_levels": list(step_up_levels)}
    return {"ref": ref, "total": len(rows), "verdicts": dict(verdicts), "step_up_total": len(step),
            "step_up_verdicts": dict(step_verdicts), "families": families, "leverage": leverage[:10],
            "top_gaps": top_gaps, "framing": framing, "plan": plan, "parsed": sum(j.roadmap["parsed"] for j in rows)}


def _plan(leverage: list, step: list, kb: KB) -> list[dict]:
    """A dated plan: what to do this week, this month, this quarter, and in April."""
    week = [
        {"title": "Lead every application with the headline for its job family",
         "why": "Screeners read the top third of a résumé. A headline that names the function at the level of the "
                "role closes the title gap before they reach the job titles."},
        {"title": "List the CPHQ and CPXP as in progress",
         "why": "Quality and experience postings screen on these. 'Candidate, exam Q1 2027' and 'Candidate, exam "
                "April 2027' count for something now, and the credentials themselves will count for more."},
    ]
    if sum(any("supervis" in (g.get("label") or g["skill"]).lower() for g in j.roadmap["gaps"]) for j in step) >= 3:
        week.append({"title": "Put the leadership you already do on the page",
                     "why": "Supervising staff is the most common gap in step-up postings. Your record has it "
                            "(about 20 associates as an Assistant Manager) plus informal leadership now; most "
                            "applications don't show either."})
    week.append({"title": "Mirror each posting's own words",
                 "why": "Every roadmap lists the exact phrases from the posting that your record supports. Use them "
                        "as written; applicant tracking systems match words, not meaning."})
    month = [{"title": l["title"], "why": _lever_why(l), "steps": l["steps"]}
             for l in leverage if l["effort"] == "quick"][:2]
    in_focus = sorted((l for l in leverage if l["effort"] == "medium" and l["focus_value"] > 0),
                      key=lambda l: -l["focus_value"])
    quarter = [{"title": l["title"], "why": _lever_why(l), "steps": l["steps"]} for l in in_focus[:1]]
    outside = [l for l in leverage if l["unlocks_outside"] >= 5 and l not in in_focus[:1]]
    if outside:
        o = outside[0]
        quarter.append({"title": f"Outside your focus lanes: {o['title'].lower()}",
                        "why": f"It would open {o['unlocks_outside']} more postings, mostly outside the lanes you've said "
                               f"you want to grow in. Worth it only if that work appeals to you.", "steps": o["steps"]})
    quarter.append({"title": "Ask for the lead or trainer role in writing",
                    "why": "You already train colleagues and own intake. A written designation from your manager "
                           "turns that into something a background check and a reference can confirm."})
    quarter.append({"title": "Sit the CPHQ (Q1 2027)",
                    "why": "It moves every quality posting that requires it from 'in progress' to 'met'."})
    april = [{"title": "Sit the CPXP and attend ELEVATE PX (April 2027)",
              "why": "The credential and the patient experience field's main conference fall in the same month. "
                     "One trip builds the network and the credential together."}]
    return [{"when": "This week", "items": week}, {"when": "Next 30 days", "items": month},
            {"when": "This quarter", "items": quarter}, {"when": "April 2027", "items": april}]


def _lever_why(l: dict) -> str:
    if l["unlocks_step_up"]:
        return (f"Closing it moves {l['unlocks_step_up']} step-up posting{'s' if l['unlocks_step_up'] != 1 else ''} "
                f"(and {l['unlocks']} in all) from 'build toward' to apply-ready, and it is a gap in {l['jobs']} today.")
    if l["unlocks"]:
        return f"Closing it moves {l['unlocks']} postings from 'build toward' to apply-ready."
    return f"It comes up as a required gap in {l['jobs']} of today's postings."
