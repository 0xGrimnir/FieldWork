"""Fetch → normalize → classify → de-duplicate → score → write.

    python -m fieldwork.pipeline            # live run, writes data/
    python -m fieldwork.pipeline --only usajobs,himalayas
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tomllib
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .model import (Job, annualize, infer_seniority, infer_work_mode, norm_key, parse_salary,
                    stable_id)
from .net import FetchError
from . import fit, opportunities, partners, press, roadmap
from .sources import apis, ats
from .taxonomy import (INDY_METRO, LANE_BY_ID, REQUIRES_LICENSE, STAFFING_FIRMS,
                       STAFFING_PHRASES, classify, codebook)

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {
    "usajobs": apis.fetch_usajobs, "adzuna": apis.fetch_adzuna, "themuse": apis.fetch_themuse,
    "himalayas": apis.fetch_himalayas, "remotive": apis.fetch_remotive, "remoteok": apis.fetch_remoteok,
    "jobicy": apis.fetch_jobicy, "jooble": apis.fetch_jooble,
}
# Lower wins when the same job arrives from several places: the employer's own
# board first, then official government data, then aggregators.
PRIORITY = {"greenhouse": 0, "lever": 0, "ashby": 0, "smartrecruiters": 0, "workable": 0,
            "usajobs": 1, "themuse": 2, "himalayas": 3, "remotive": 4, "jobicy": 5,
            "remoteok": 6, "adzuna": 7, "jooble": 8}
_CITY_ST = re.compile(r"([A-Za-z .'-]+),\s*([A-Z]{2})\b")


def now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ enrich

def enrich(job: Job, cfg: dict) -> Job | None:
    if job.closes_at and job.closes_at < now().isoformat():
        return None                                  # expired; Himalayas' terms require dropping these
    job.lanes = classify(job.title, job.description, job.usajobs_series or None)
    if not job.lanes:
        return None
    if not (job.city and job.state):
        m = _CITY_ST.search(job.location or "")
        if m:
            job.city, job.state = job.city or m.group(1).strip(), job.state or m.group(2)
    if job.work_mode == "unknown":
        job.work_mode = infer_work_mode(job.title, job.location, job.description)
    job.seniority = infer_seniority(job.title, job.seniority if job.seniority != "unknown" else "")
    if job.salary_min is None and job.description:
        lo, hi, period = parse_salary(job.description)
        if lo:
            job.salary_min, job.salary_max, job.salary_period = lo, hi, period
    blob = f"{job.company} {job.description[:1500]}"
    job.staffing_agency = bool(STAFFING_FIRMS.search(job.company) or STAFFING_PHRASES.search(blob))
    job.requires_license = bool(REQUIRES_LICENSE.search(job.description))
    st = (job.state or "").upper()
    job.near_home = st in ("IN", "INDIANA") and (job.city or "").lower().strip() in INDY_METRO
    us_ok = job.country in ("", "US", "USA", "United States") or "United States" in job.location
    if not us_ok and not job.near_home:
        return None
    if job.work_mode == "remote" and re.search(r"\b(EMEA|Europe|UK only|Canada only|LATAM|APAC)\b",
                                               job.location, re.I) and "US" not in job.location:
        return None
    job.id = stable_id(job.source, job.source_id)
    return job


# ------------------------------------------------------------------ de-dup

def dedup_key(job: Job) -> str:
    place = "remote" if job.work_mode == "remote" else (job.city or job.location)
    return norm_key(job.company, job.title, place)


def deduplicate(jobs: list[Job]) -> list[Job]:
    best: dict[str, Job] = {}
    for job in sorted(jobs, key=lambda j: PRIORITY.get(j.source, 9)):
        k = dedup_key(job)
        if k not in best:
            best[k] = job
            continue
        keep = best[k]
        if job.source not in keep.also_on and job.source != keep.source:
            keep.also_on.append(job.source)
        # Fill gaps from the duplicate without overriding what the better source said.
        if keep.salary_min is None and job.salary_min is not None:
            keep.salary_min, keep.salary_max, keep.salary_period = job.salary_min, job.salary_max, job.salary_period
            keep.salary_estimated = job.salary_estimated
        if keep.work_mode == "unknown":
            keep.work_mode = job.work_mode
        for lane, s in job.lanes.items():
            keep.lanes[lane] = max(s, keep.lanes.get(lane, 0))
    return list(best.values())


# ------------------------------------------------------------------ history + flags

def apply_history(jobs: list[Job], seen: dict, today: datetime) -> dict:
    stamp = today.isoformat(timespec="seconds")
    for job in jobs:
        k = dedup_key(job)
        rec = seen.setdefault(k, {"first_seen": stamp, "ids": []})
        if job.id not in rec["ids"]:
            if rec["ids"]:
                job.flags.append("reposted")
            rec["ids"] = (rec["ids"] + [job.id])[-10:]
        rec["last_seen"] = stamp
        job.first_seen, job.last_seen = rec["first_seen"], stamp
        posted = datetime.fromisoformat(job.posted_at) if job.posted_at else None
        first = datetime.fromisoformat(rec["first_seen"])
        age = today - min(d for d in (posted, first) if d)
        if age > timedelta(days=45):
            job.flags.append("stale")
        if "reposted" in job.flags and age < timedelta(days=30):
            job.flags.remove("reposted")      # a fresh id inside a month is usually a re-index
        if job.salary_min is None:
            job.flags.append("no-salary")
        elif job.salary_estimated:
            job.flags.append("salary-estimated")
        if job.closes_at and datetime.fromisoformat(job.closes_at) - today < timedelta(days=5):
            job.flags.append("closing-soon")
    cutoff = (today - timedelta(days=180)).isoformat()
    return {k: v for k, v in seen.items() if v.get("last_seen", v["first_seen"]) >= cutoff}


# ------------------------------------------------------------------ fit

def score(job: Job, cfg: dict, profile: "fit.Profile | None" = None) -> None:
    fit.score(job, cfg, profile or load_profile_for(cfg))


def load_profile_for(cfg: dict) -> "fit.Profile":
    return fit.load_profile(ROOT / cfg.get("profile", {}).get("file", "profile.toml"))


# ------------------------------------------------------------------ market

def market(jobs: list[Job]) -> dict:
    by_lane: dict[str, dict] = {}
    for lane in LANE_BY_ID.values():
        js = [j for j in jobs if lane.id in j.lanes]
        pay = [annualize(j.salary_max if j.salary_max else j.salary_min, j.salary_period)
               for j in js if j.salary_min is not None and not j.salary_estimated]
        by_lane[lane.id] = {
            "label": lane.label, "count": len(js),
            "work_mode": dict(Counter(j.work_mode for j in js)),
            "near_home": sum(j.near_home for j in js),
            "permanent": sum(j.employment == "permanent" for j in js),
            "step_up": sum(j.seniority in ("lead", "manager", "senior") for j in js),
            "salary_disclosed": len(pay),
            "salary_median": round(statistics.median(pay)) if pay else None,
            "top_employers": Counter(j.company for j in js if not j.staffing_agency).most_common(6),
        }
    return {"generated_at": now().isoformat(timespec="seconds"), "total": len(jobs),
            "lanes": by_lane, "sources": dict(Counter(j.source for j in jobs)),
            "codebook": codebook(), "attribution": apis.ATTRIBUTION}


# ------------------------------------------------------------------ run

def run(cfg: dict, out: Path, only: set[str] | None = None) -> dict:
    raw: list[Job] = []
    status: dict[str, str] = {}
    enabled = [s for s in cfg["sources"]["enabled"] if not only or s in only]
    for name in enabled:
        try:
            batch = SOURCES[name](cfg)
            raw += batch
            status[name] = f"ok {len(batch)}"
        except FetchError as e:
            status[name] = f"skipped: {e}"
        except Exception as e:                       # one bad source never sinks the run
            status[name] = f"error: {type(e).__name__}: {e}"
    if not only or "employers" in only:
        for entry in cfg.get("employers", []):
            label = f"{entry['ats']}:{entry['slug']}"
            try:
                batch = ats.fetch_employer(entry)
                raw += batch
                status[label] = f"ok {len(batch)}"
            except Exception as e:
                status[label] = f"error: {e}"

    today = now()
    kept = [j for j in (enrich(j, cfg) for j in raw) if j]
    jobs = deduplicate(kept)
    seen_path = out / "seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    seen = apply_history(jobs, seen, today)
    profile = load_profile_for(cfg)
    for j in jobs:
        score(j, cfg, profile)
    kb = roadmap.load_kb(ROOT / "roadmap.toml", ROOT / cfg.get("profile", {}).get("file", "profile.toml"))
    for j in jobs:
        j.roadmap = roadmap.analyze(j, kb, profile.step_up_levels)
    plan = roadmap.aggregate(jobs, kb, profile.step_up_levels, profile.focus_lanes)
    for j in jobs:
        j.roadmap.pop("_gap_actions", None)
    jobs.sort(key=lambda j: j.posted_at or "", reverse=True)
    jobs.sort(key=lambda j: -j.fit)               # stable: newest first within a score

    out.mkdir(parents=True, exist_ok=True)
    (out / "jobs.json").write_text(json.dumps([j.to_dict() for j in jobs], indent=1))
    (out / "roadmap.json").write_text(json.dumps(plan, indent=1))
    mk = market(jobs)
    mk["settings"] = {"salary_floor": cfg.get("profile", {}).get("salary_floor"),
                      "home": cfg.get("home", {}).get("label", "")}
    (out / "market.json").write_text(json.dumps(mk, indent=1))
    seen_path.write_text(json.dumps(seen))
    summary = {"date": today.date().isoformat(), "total": mk["total"],
               "lanes": {k: v["count"] for k, v in mk["lanes"].items()},
               "remote": sum(j.work_mode == "remote" for j in jobs),
               "near_home": sum(j.near_home for j in jobs)}
    hist = out / "history.jsonl"
    lines = [l for l in (hist.read_text().splitlines() if hist.exists() else [])
             if not l.startswith(f'{{"date": "{summary["date"]}"')]
    hist.write_text("\n".join(lines + [json.dumps(summary)]) + "\n")
    run_info = {"ran_at": today.isoformat(timespec="seconds"), "fetched": len(raw),
                "in_scope": len(kept), "unique": len(jobs), "sources": status}
    if "opportunities" in cfg and (not only or "opportunities" in only):
        oseen_path = out / "opportunities_seen.json"
        oseen = json.loads(oseen_path.read_text()) if oseen_path.exists() else {}
        items, ostatus = opportunities.collect(cfg, ROOT, oseen)
        (out / "opportunities.json").write_text(json.dumps([o.to_dict() for o in items], indent=1))
        oseen_path.write_text(json.dumps(oseen))
        run_info["opportunities"] = {"kept": len(items), "sources": ostatus}
    if "press" in cfg and (not only or "press" in only):
        pseen_path = out / "press_seen.json"
        pseen = json.loads(pseen_path.read_text()) if pseen_path.exists() else {}
        pitems, pstatus = press.collect(cfg, ROOT, pseen)
        (out / "press.json").write_text(json.dumps([o.to_dict() for o in pitems], indent=1))
        pseen_path.write_text(json.dumps(pseen))
        run_info["press"] = {"kept": len(pitems), "sources": pstatus}
    if "partners" in cfg and (not only or "partners" in only):
        aseen_path = out / "partners_seen.json"
        aseen = json.loads(aseen_path.read_text()) if aseen_path.exists() else {}
        pdata, astatus = partners.collect(cfg, ROOT, aseen)
        (out / "partners.json").write_text(json.dumps(pdata, indent=1))
        aseen_path.write_text(json.dumps(aseen))
        run_info["partners"] = {"orgs": len(pdata["orgs"]), "prospects": len(pdata["prospects"]), "sources": astatus}
    (out / "run.json").write_text(json.dumps(run_info, indent=1))
    return run_info


def load_config(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fieldwork")
    ap.add_argument("--config", default=str(ROOT / "config.toml"))
    ap.add_argument("--out", default=str(ROOT / "data"))
    ap.add_argument("--only", help="comma-separated source names (add 'employers' for ATS boards)")
    a = ap.parse_args(argv)
    info = run(load_config(Path(a.config)), Path(a.out), set(a.only.split(",")) if a.only else None)
    json.dump(info, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
