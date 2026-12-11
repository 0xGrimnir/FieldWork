"""Field taxonomy: which jobs belong on Fieldwork, and in which lane.

Every rule here is plain data so it can be read and argued with. A job is kept
only if it lands in at least one lane and trips no exclusion.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Words that mark a posting as health-system work. Lanes flagged
# needs_health_context only match when one of these appears somewhere.
HEALTH_CONTEXT = re.compile(
    r"\b(health|healthcare|medical|medicaid|medicare|patient|clinical|hospital|"
    r"payer|health plan|managed care|care management|pharmacy benefit|"
    r"provider network|hedis|ncqa|centers for medicare|ltss|waiver|fssa)\b",
    re.I,
)


@dataclass(frozen=True)
class Lane:
    id: str
    label: str
    weight: float                      # how central the lane is to Ashley's market
    title: re.Pattern                  # matched against the title
    body: re.Pattern | None = None     # matched against the description (weaker)
    needs_health_context: bool = False
    usajobs_series: tuple[str, ...] = field(default_factory=tuple)


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


LANES: tuple[Lane, ...] = (
    Lane(
        "medicaid", "Medicaid & managed care", 1.0,
        _rx(r"\bmedicaid\b", r"\bmanaged care\b", r"\bltss\b", r"long[- ]term services",
            r"\bwaiver\b", r"\bd-?snp\b", r"dual[- ]eligible", r"\bmco\b", r"\bfssa\b",
            r"\bchip\b", r"hoosier healthwise", r"healthy indiana plan"),
        _rx(r"\bmedicaid\b", r"managed care organization", r"\bltss\b", r"\bfssa\b"),
        usajobs_series=("0671",),
    ),
    Lane(
        "payer-ops", "Payer operations", 0.9,
        _rx(r"\bclaims?\b", r"\benrollment\b", r"\beligibility\b", r"provider data",
            r"network (operations|management)", r"\bcredentialing\b",
            r"appeals?( and|&| ) ?grievances?", r"\bgrievance", r"utilization management",
            r"prior auth", r"payment integrity", r"encounter data", r"risk adjustment",
            r"configuration analyst", r"benefits? configuration", r"member services"),
        _rx(r"\bclaims\b", r"\bpayer\b", r"health plan", r"\benrollment\b"),
        needs_health_context=True,
    ),
    Lane(
        "health-data", "Healthcare data administration", 0.9,
        _rx(r"health information", r"\bhim\b", r"medical records?", r"release of information",
            r"data integrity", r"data governance", r"data stewar", r"data quality",
            r"master data", r"records management", r"data (administrator|coordinator|specialist)",
            r"reporting (analyst|specialist)"),
        _rx(r"data integrity", r"data governance", r"\bhipaa\b", r"health information"),
        needs_health_context=True,
        usajobs_series=("0669", "0675"),
    ),
    Lane(
        "quality", "Healthcare quality & patient experience", 0.85,
        _rx(r"\bhedis\b", r"quality (improvement|analyst|specialist|coordinator|manager|program)",
            r"\bncqa\b", r"\bstars?\b", r"\baccreditation\b", r"\bcahps\b",
            r"patient experience", r"member experience", r"performance improvement"),
        _rx(r"\bhedis\b", r"\bncqa\b", r"quality improvement", r"\bcahps\b"),
        needs_health_context=True,
    ),
    Lane(
        "research", "Research coordination & human subjects", 0.85,
        _rx(r"research (coordinator|associate|assistant|program|project|manager|specialist|analyst)",
            r"study coordinator", r"clinical research", r"\birb\b", r"human (subjects|research) protection",
            r"informed consent", r"research compliance", r"research administrat"),
        _rx(r"\birb\b", r"informed consent", r"human subjects", r"\bciti\b"),
        usajobs_series=("0601",),
    ),
    Lane(
        "anthropology", "Anthropology", 0.8,
        _rx(r"anthropolog", r"ethnograph", r"archa?eolog", r"cultural resources?",
            r"\bmuseum\b", r"\bcurator", r"collections (manager|specialist)", r"\bregistrar\b",
            r"qualitative research"),
        _rx(r"anthropolog", r"ethnograph", r"qualitative (research|methods)"),
        usajobs_series=("0190", "0193", "1015", "1016"),
    ),
    Lane(
        "sociology", "Sociology & social research", 0.75,
        _rx(r"sociolog", r"social scien", r"demograph", r"survey (research|methodolog|scientist|analyst)",
            r"social research", r"program evaluat", r"evaluation (specialist|analyst|associate)",
            r"mixed[- ]methods"),
        _rx(r"sociolog", r"survey (design|research)", r"mixed[- ]methods", r"program evaluation"),
        usajobs_series=("0184", "0101"),
    ),
    Lane(
        "health-admin", "Healthcare administration", 0.8,
        _rx(r"health(care)? (administrat|operations|services manager)", r"practice (manager|administrator)",
            r"(operations|program|project) (manager|coordinator|specialist|lead)",
            r"administrative (manager|supervisor)", r"office manager", r"health system"),
        None,
        needs_health_context=True,
        usajobs_series=("0670",),
    ),
    Lane(
        "public-health", "Public health, literacy & equity", 0.8,
        _rx(r"health literacy", r"health equity", r"community health", r"public health",
            r"health educat", r"health policy", r"policy analyst", r"population health"),
        _rx(r"health literacy", r"health equity", r"social determinants"),
        usajobs_series=("0685",),
    ),
)

LANE_BY_ID = {lane.id: lane for lane in LANES}

# The human-readable codebook the site shows: a three-letter code, a definition,
# and inclusion/exclusion rules written to match the patterns above.
CODEBOOK = {
    "medicaid": ("MED", "Work inside Medicaid programs and the managed-care plans that run them.",
                 "Title names Medicaid, managed care, LTSS, a waiver, D-SNP or dual-eligible members, FSSA or the Healthy Indiana Plan.",
                 "Roles that require a clinical licence."),
    "payer-ops": ("PAY", "The operating machinery of a health plan: claims, enrollment, eligibility, provider data and appeals.",
                  "Title names claims, enrollment, eligibility, provider data, credentialing, appeals and grievances, utilization management, payment integrity or risk adjustment, and the posting is about health coverage.",
                  "Property, auto and other non-health insurance."),
    "health-data": ("DAT", "Keeping health records and data accurate, governed and usable.",
                    "Title names health information, HIM, medical records, data integrity, data governance, stewardship, data quality or records management, in a health setting.",
                    "Software, data engineering and database development roles."),
    "quality": ("QUA", "Measuring and improving care quality and the patient or member experience.",
                "Title names HEDIS, NCQA, Stars, CAHPS, accreditation, quality improvement or patient or member experience, in a health setting.",
                "Manufacturing and software quality assurance."),
    "research": ("RES", "Running studies and protecting the people in them.",
                 "Title names a research coordinator, associate, analyst or manager, study coordination, clinical research, the IRB, human subjects protection or informed consent.",
                 "Laboratory bench science."),
    "anthropology": ("ANT", "Applied, medical and cultural anthropology, ethnography and museum work.",
                     "Title names anthropology, ethnography, archaeology, cultural resources, a museum, curator, collections or registrar, or qualitative research.",
                     "Nothing beyond the global exclusions."),
    "sociology": ("SOC", "Social research: surveys, demography, evaluation and mixed methods.",
                  "Title names sociology, social science, demography, survey research, social research, program evaluation or mixed methods, or the federal series is 0184 or 0101.",
                  "Nothing beyond the global exclusions."),
    "health-admin": ("ADM", "Running health organisations, programs and practices.",
                     "Title names healthcare administration or operations, a practice manager, or a program, project or operations role, in a health setting.",
                     "Clinical management that requires a licence."),
    "public-health": ("PUB", "Public health programs, health literacy and health equity.",
                      "Title names health literacy, health equity, community or public health, health education, health or population policy, or a policy analyst.",
                      "Nothing beyond the global exclusions."),
}


def codebook() -> list[dict]:
    return [{"id": lane.id, "code": CODEBOOK[lane.id][0], "label": lane.label, "weight": lane.weight,
             "definition": CODEBOOK[lane.id][1], "include": CODEBOOK[lane.id][2],
             "exclude": CODEBOOK[lane.id][3], "series": list(lane.usajobs_series)} for lane in LANES]

# Titles that are clearly outside her market even if a lane keyword hits.
EXCLUDE_TITLE = _rx(
    r"\b(registered nurse|rn|lpn|lvn|cna|nurse practitioner|physician|surgeon|pharmacist|"
    r"dentist|hygienist|therapist|psychologist|counsel(l)?or|social worker|lcsw|"
    r"phlebotom|sonograph|radiolog|technologist|paramedic|emt)\b",
    r"\b(engineer|engineering|developer|data scientist|machine learning|actuar\w*|architect)\b",
    r"\bproduct (manager|designer|owner|lead)\b", r"\bmedical director\b",
    r"\b(driver|warehouse|cashier|cook|housekeep|janitor|security officer|cdl)\b",
    r"\b(sales representative|account executive|business development representative|insurance agent)\b",
    r"\bcommission only\b",
)

# Descriptions that require a clinical license she doesn't hold.
REQUIRES_LICENSE = _rx(r"(active|current|valid|unrestricted) (rn|lpn|nursing|clinical) licen[cs]e",
                       r"licensed (clinical|practical|vocational)", r"must be an? (rn|lpn|lcsw)")

# Staffing intermediaries. Keep the jobs, flag them, let the toggle decide.
STAFFING_FIRMS = _rx(
    r"robert half", r"insight global", r"teksystems", r"kforce", r"aerotek", r"actalent", r"randstad",
    r"adecco", r"kelly (services)?", r"manpower", r"experis", r"apex systems", r"vaco", r"beacon hill",
    r"\bhays\b", r"\bmedix\b", r"repucare", r"cynet", r"tandym", r"cybercoders", r"collabera",
    r"judge group", r"accountemps", r"\byoh\b", r"lancesoft", r"pyramid consulting", r"mindlance",
    r"diverse lynx", r"system one", r"akkodis", r"russell tobin", r"bcforward", r"sunrise systems",
    r"genuine talent", r"aston carter", r"rose international", r"spectraforce", r"net2source",
)
STAFFING_PHRASES = _rx(r"on behalf of (our|a) client", r"our client,? a", r"\bw2 contract\b",
                       r"contract[- ]to[- ]hire", r"\bc2h\b")

# What she brings, as written on her materials. Hits raise fit, never gate.
PROFILE_TERMS = _rx(
    r"\bmedicaid\b", r"\bltss\b", r"\bpayer\b", r"health plan", r"\bclaims\b", r"\benrollment\b",
    r"informed consent", r"health literacy", r"\birb\b", r"human subjects", r"\bciti\b",
    r"data integrity", r"data governance", r"qualitative", r"mixed[- ]methods", r"\bsurvey\b",
    r"medical anthropolog", r"\bmba\b", r"\bdba\b", r"patient experience", r"quality improvement",
    r"elderly|older adults|aging", r"disabilit", r"health equity",
)

INDY_METRO = {
    "indianapolis", "carmel", "fishers", "noblesville", "westfield", "zionsville", "greenwood",
    "plainfield", "avon", "brownsburg", "lawrence", "speedway", "beech grove", "franklin",
    "greenfield", "mccordsville", "mooresville", "lebanon", "whitestown", "anderson",
    "shelbyville", "martinsville", "danville", "new palestine", "cicero",
}

ALL_USAJOBS_SERIES = sorted({s for lane in LANES for s in lane.usajobs_series})


def classify(title: str, body: str = "", usajobs_series: str | None = None) -> dict[str, float]:
    """Return {lane_id: strength} for every lane the posting belongs to.

    Title hits count 1.0, body-only hits 0.5, a matching federal series 1.0.
    Empty dict means the job is out of scope.
    """
    title = title or ""
    body = body or ""
    if EXCLUDE_TITLE.search(title):
        return {}
    has_health = bool(HEALTH_CONTEXT.search(title) or HEALTH_CONTEXT.search(body[:4000]))
    hits: dict[str, float] = {}
    for lane in LANES:
        strength = 0.0
        if usajobs_series and usajobs_series in lane.usajobs_series:
            strength = 1.0
        elif lane.title.search(title):
            strength = 1.0
        elif lane.body is not None and lane.body.search(body[:4000]):
            strength = 0.5
        if strength and lane.needs_health_context and not has_health and not usajobs_series:
            strength = 0.0
        if strength:
            hits[lane.id] = strength
    # A body-only hit alone is too weak to admit a job; it only adds lanes.
    if hits and max(hits.values()) < 1.0:
        return {}
    return hits
