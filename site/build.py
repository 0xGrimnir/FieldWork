"""Bake the day's data into one self-contained page.

    python site/build.py data _site

The page needs no server and makes no requests for data: jobs, the market
summary, run status and history are inlined as JSON at build time.
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP = ("id", "source", "title", "company", "url", "apply_url", "location", "city", "state",
        "work_mode", "employment", "seniority", "salary_min", "salary_max", "salary_period",
        "salary_estimated", "posted_at", "closes_at", "lanes", "near_home", "staffing_agency",
        "requires_license", "fit", "fit_reasons", "strengths", "gaps", "credentials_held", "degree_note", "roadmap",
        "flags", "also_on", "first_seen", "attribution")


def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def main(data_dir="data", out_dir="_site"):
    data, out = Path(data_dir), Path(out_dir)
    jobs = load(data / "jobs.json", [])
    slim = []
    for j in jobs:
        s = {k: j.get(k) for k in KEEP}
        s["description"] = (j.get("description") or "")[:320]
        slim.append(s)
    hist_path = data / "history.jsonl"
    history = [json.loads(l) for l in hist_path.read_text().splitlines() if l.strip()] if hist_path.exists() else []
    payload = {"jobs": slim, "market": load(data / "market.json", {}), "run": load(data / "run.json", {}),
               "history": history[-120:], "opportunities": load(data / "opportunities.json", []),
               "press": load(data / "press.json", []),
               "partners": load(data / "partners.json", {}),
               "roadmap": load(data / "roadmap.json", {})}
    blob = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    page = (HERE / "index.html").read_text().replace(
        "<!--FIELDWORK_DATA-->", f'<script type="application/json" id="fw-data">{blob}</script>')
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    shutil.copytree(HERE / "fonts", out / "fonts", dirs_exist_ok=True)
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (out / ".nojekyll").write_text("")
    print(f"{out / 'index.html'}: {len(slim)} jobs, {len(page) // 1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
