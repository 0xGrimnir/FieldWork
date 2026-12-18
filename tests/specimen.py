"""Build a clearly-labelled specimen data set for previewing the site before the
first live run. Every employer here is fictional.

    python -m tests.specimen data_specimen
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fieldwork import pipeline
from fieldwork.model import Job

NOW = datetime.now(timezone.utc)


def d(days):
    return (NOW - timedelta(days=days)).isoformat(timespec="seconds")


S = [  # source, title, employer, location, mode, employment, lo, hi, period, age, body
    ("greenhouse", "Senior Provider Data Analyst", "Example Health Plan", "Remote (US)", "remote", "permanent", 68000, 84000, "year", 2,
     "Own provider data integrity for Medicaid and Medicare lines. 3+ years of provider data experience required. HEDIS directory audits, SharePoint and Visio. SQL preferred. Full-time."),
    ("adzuna", "Critical Incident Specialist", "Specimen Managed Care Co.", "Indianapolis, IN", "hybrid", "permanent", 58000, 66000, "year", 3,
     "Follow up on critical incidents for Medicaid HCBS waiver members, including abuse, neglect and exploitation reporting to the state. 2 years of managed care experience."),
    ("lever", "Process Improvement Specialist, Lean", "Placeholder Hospital System", "Carmel, IN", "onsite", "permanent", 72000, 90000, "year", 6,
     "Lead Lean and Six Sigma projects in hospital operations. Green Belt required; Black Belt preferred. 5 years of process improvement experience. Master's degree preferred."),
    ("greenhouse", "Medicaid LTSS Operations Manager", "Example Health Plan", "Indianapolis, IN", "hybrid", "permanent", 82000, 98000, "year", 2,
     "Lead a team of eight coordinators supporting Medicaid LTSS enrollment and waiver claims. Full-time."),
    ("adzuna", "Quality Program Manager, HEDIS", "Specimen Managed Care Co.", "Carmel, IN", "onsite", "permanent", 85000, 102000, "year", 4,
     "Own HEDIS and NCQA accreditation for a Medicaid health plan. Quality improvement leadership."),
    ("himalayas", "Senior Health Literacy Specialist", "Sample Health Equity Lab", "Remote (United States)", "remote", "permanent", 74000, 88000, "year", 1,
     "Design plain-language member materials and test them with older adults and people with disabilities."),
    ("lever", "Clinical Research Coordinator II", "Placeholder University Health", "Indianapolis, IN", "onsite", "permanent", 52000, 61000, "year", 3,
     "Manage IRB submissions, informed consent and CITI training records for adolescent health studies."),
    ("adzuna", "Enrollment Coordinator", "Insight Global", "Fishers, IN", "onsite", "contract", 22, 25, "hour", 2,
     "On behalf of our client, a health plan, a 6-month contract role in Medicaid enrollment."),
    ("ashby", "Data Integrity Lead, Member Data", "Example Health Plan", "Remote (US)", "remote", "permanent", 95000, 112000, "year", 8,
     "Lead data integrity and data governance for health plan member and provider data. HIPAA."),
    ("adzuna", "Appeals and Grievances Specialist", "Specimen Managed Care Co.", "Indianapolis, IN", "hybrid", "permanent", None, None, "", 12,
     "Resolve Medicaid member appeals and grievances within regulatory timelines."),
    ("usajobs", "Health System Specialist", "Specimen Medical Center", "Indianapolis, IN", "onsite", "permanent", 79000, 103000, "year", 15,
     "Program analysis and process improvement for a medical center. Federal series 0671."),
    ("adzuna", "Provider Data Management Analyst", "Example Payer Services", "Remote", "remote", "permanent", 60000, 72000, "year", 50,
     "Maintain provider network data for Medicaid and Medicare health plans."),
    ("themuse", "Health Equity Program Manager", "Placeholder Community Health", "Indianapolis, IN", "hybrid", "permanent", 76000, 90000, "year", 7,
     "Run community health programs addressing social determinants of health."),
    ("greenhouse", "Patient Experience Manager", "Placeholder Hospital System", "Greenwood, IN", "onsite", "permanent", 80000, 95000, "year", 10,
     "Lead CAHPS improvement and patient experience programs across three hospitals."),
    ("adzuna", "Medical Records Coordinator", "Example Physician Group", "Avon, IN", "onsite", "permanent", 38000, 44000, "year", 3,
     "Release of information and medical records requests."),
    ("himalayas", "Research Program Manager, Informed Consent", "Sample Bioethics Center", "Remote (United States)", "remote", "permanent", 98000, 118000, "year", 4,
     "Manage a multi-site study on informed consent comprehension. IRB and human subjects protection."),
    ("adzuna", "Utilization Management Coordinator", "Example Health Plan", "Indianapolis, IN", "hybrid", "temporary", 21, 24, "hour", 1,
     "Temporary assignment supporting prior authorization for Medicaid members."),
    ("remoteok", "Healthcare Data Governance Manager", "Specimen Analytics Partners", "Remote (US)", "remote", "permanent", None, None, "", 20,
     "Stand up a healthcare data governance program and data stewardship council."),
]


def specimen_jobs():
    out = []
    for i, (src, title, co, loc, mode, emp, lo, hi, per, age, body) in enumerate(S):
        out.append(Job(source=src, source_id=f"spec-{i}", title=title, company=co,
                       url="https://example.org/specimen", apply_url="https://example.org/specimen",
                       location=loc, country="US", work_mode=mode, employment=emp,
                       salary_min=lo, salary_max=hi, salary_period=per, posted_at=d(age),
                       description=body, attribution="Specimen",
                       usajobs_series={"usajobs": ""}.get(src, "")))
    return out


def main(out="data_specimen"):
    out = Path(out)
    cfg = pipeline.load_config(Path(__file__).resolve().parent.parent / "config.toml")
    cfg = {**cfg, "sources": {"enabled": ["specimen"]}, "employers": [],
           "opportunities": {**cfg["opportunities"], "enabled": []},     # hand-checked list only, no network
           "press": {**cfg["press"], "enabled": []},
           "partners": {**cfg["partners"], "enabled": []}}
    with mock.patch.dict(pipeline.SOURCES, {"specimen": lambda c: specimen_jobs()}):
        pipeline.run(cfg, out)
    run = json.loads((out / "run.json").read_text())
    run["specimen"] = True
    (out / "run.json").write_text(json.dumps(run, indent=1))
    print(f"specimen data written to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
