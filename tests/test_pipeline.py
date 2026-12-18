"""Offline tests: parsers against documented response shapes, the taxonomy,
inference rules, de-duplication and an end-to-end run with the network stubbed."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fieldwork import pipeline
from fieldwork.model import Job, infer_employment, infer_seniority, infer_work_mode, parse_salary
from fieldwork.sources import apis, ats
from fieldwork.taxonomy import LANE_BY_ID, classify

FIX = Path(__file__).parent / "fixtures"
CFG = pipeline.load_config(Path(__file__).resolve().parent.parent / "config.toml")


def fx(name):
    return json.loads((FIX / name).read_text())


class Taxonomy(unittest.TestCase):
    def test_in_scope(self):
        self.assertIn("medicaid", classify("Medicaid LTSS Operations Manager"))
        self.assertIn("research", classify("Clinical Research Coordinator II", "IRB submissions"))
        self.assertIn("health-data", classify("Data Integrity Analyst", "health plan member data"))

    def test_health_context_required(self):
        self.assertEqual(classify("Claims Adjuster", "auto insurance property damage"), {})
        self.assertIn("payer-ops", classify("Claims Adjuster", "Medicaid health plan"))

    def test_exclusions(self):
        self.assertEqual(classify("Registered Nurse - Medicaid Care Manager"), {})
        self.assertEqual(classify("Senior Software Engineer, Claims Platform", "health plan"), {})
        self.assertEqual(classify("Frontend Engineer, Patient Experience"), {})
        self.assertEqual(classify("Senior Data Scientist, Risk Adjustment", "health plan"), {})
        self.assertEqual(classify("Product Manager, Patient Experience", "hospital"), {})
        self.assertEqual(classify("Medical Director-IRB"), {})

    def test_field_work_stays_off_the_board(self):
        # Anthropology, sociology and museum roles belong to the Research tab.
        for title in ("Applied Anthropologist, Patient Experience Research", "Museum Specialist",
                      "Sociologist, Program Evaluation", "Ethnographic Research Associate, Hospital Medicine",
                      "Curator of Medical History", "Archaeologist, Cultural Resources"):
            self.assertEqual(classify(title, "hospital patients Medicaid"), {}, title)
        self.assertEqual(classify("Museum Specialist", "", "1016"), {})
        self.assertEqual(classify("Social Science Analyst", "", "0101"), {})
        self.assertNotIn("anthropology", LANE_BY_ID)
        self.assertNotIn("sociology", LANE_BY_ID)

    def test_body_only_is_not_enough(self):
        self.assertEqual(classify("Administrative Assistant", "experience with Medicaid a plus"), {})

    def test_federal_series(self):
        self.assertIn("medicaid", classify("Health Insurance Specialist", "", "0671"))


class Inference(unittest.TestCase):
    def test_work_mode(self):
        self.assertEqual(infer_work_mode("Analyst (Remote)", "", ""), "remote")
        self.assertEqual(infer_work_mode("Analyst", "Indianapolis, IN", "hybrid schedule"), "hybrid")
        self.assertEqual(infer_work_mode("Analyst", "Indianapolis, IN", ""), "onsite")

    def test_employment(self):
        self.assertEqual(infer_employment("Medicaid LTSS Specialist", "Long-term services"), "unknown")
        self.assertEqual(infer_employment("Analyst", "", "Contract"), "contract")
        self.assertEqual(infer_employment("Analyst", "This is a full-time role"), "permanent")

    def test_seniority(self):
        self.assertEqual(infer_seniority("Senior Manager, Quality"), "manager")
        self.assertEqual(infer_seniority("Enrollment Coordinator"), "coordinator")
        self.assertEqual(infer_seniority("Quality Specialist II"), "senior")
        self.assertEqual(infer_seniority("Clinical Research Coordinator II"), "coordinator")

    def test_salary(self):
        self.assertEqual(parse_salary("Pay: $68,000 - $82,000 a year"), (68000, 82000, "year"))
        self.assertEqual(parse_salary("$31.50/hr"), (31.5, 31.5, "hour"))
        self.assertEqual(parse_salary("$75k-$90k"), (75000, 90000, "year"))
        self.assertEqual(parse_salary("401k match"), (None, None, ""))


class Parsers(unittest.TestCase):
    def test_usajobs(self):
        j = apis.parse_usajobs(fx("usajobs.json"))[0]
        self.assertEqual((j.title, j.state, j.work_mode, j.employment, j.usajobs_series),
                         ("Social Science Analyst", "Indiana", "hybrid", "permanent", "0101"))
        self.assertEqual(j.salary_min, 72553.0)

    def test_adzuna(self):
        j = apis.parse_adzuna(fx("adzuna.json"))[0]
        self.assertEqual((j.city, j.employment, j.salary_estimated), ("Indianapolis", "permanent", True))

    def test_himalayas(self):
        j = apis.parse_himalayas(fx("himalayas.json"))[0]
        self.assertEqual((j.work_mode, j.apply_url), ("remote", "https://himalayas.app/companies/acme/jobs/x/apply"))

    def test_remotive_and_remoteok(self):
        self.assertEqual(apis.parse_remotive(fx("remotive.json"))[0].salary_max, 90000)
        self.assertEqual(len(apis.parse_remoteok(fx("remoteok.json"))), 1)   # skips legal notice

    def test_ats(self):
        g = ats.parse_greenhouse(fx("greenhouse.json"), "Acme Health", "acme")[0]
        self.assertIn("Medicaid", g.description)                              # double-escaped HTML
        l = ats.parse_lever(fx("lever.json"), "Acme Health", "acme")[0]
        self.assertEqual((l.work_mode, l.salary_min), ("remote", 70000))
        a = ats.parse_ashby(fx("ashby.json"), "Acme Health", "acme")
        self.assertEqual(len(a), 1)                                           # unlisted dropped

    def test_detect(self):
        self.assertEqual(ats.detect("https://job-boards.greenhouse.io/acmehealth/jobs/1"), ("greenhouse", "acmehealth"))
        self.assertEqual(ats.detect("https://jobs.lever.co/acme/abc"), ("lever", "acme"))
        self.assertIsNone(ats.detect("https://example.com/careers"))


class ConfigWiring(unittest.TestCase):
    """Every fetcher must run against the real config.toml. Catches keys that
    land in the wrong TOML table, which a parser-only test cannot see."""

    def test_every_source_reads_its_config(self):
        env = {"USAJOBS_API_KEY": "k", "USAJOBS_EMAIL": "e@x", "ADZUNA_APP_ID": "i",
               "ADZUNA_APP_KEY": "k", "JOOBLE_API_KEY": "k"}
        calls = []

        def fake(url, params=None, headers=None, body=None, timeout=25.0):
            calls.append(url)
            return [] if "remoteok" in url else {"jobs": [], "results": [], "content": [], "page_count": 0}

        with mock.patch.dict("os.environ", env), mock.patch.object(apis, "get_json", fake), \
                mock.patch.object(ats, "get_json", fake):
            for name, fetch in pipeline.SOURCES.items():
                with self.subTest(source=name):
                    self.assertIsInstance(fetch(CFG), list)
            for entry in CFG.get("employers", []):
                with self.subTest(employer=entry["slug"]):
                    self.assertIsInstance(ats.fetch_employer(entry), list)
        from fieldwork import opportunities as opps
        with mock.patch.object(opps, "get_json", lambda *a, **k: {"data": {"oppHits": []}, "projects": []}):
            for name in ("grantsgov", "zooniverse"):
                with self.subTest(opportunity_source=name):
                    self.assertIsInstance(opps.SOURCES[name](CFG), list)
        from fieldwork import press
        with mock.patch.object(press, "get_json", lambda *a, **k: {"results": []} if "federalregister" in a[0] else []):
            for name in press.SOURCES:
                with self.subTest(press_source=name):
                    self.assertIsInstance(press.SOURCES[name](CFG), list)
        self.assertTrue(CFG["search"]["terms"])
        self.assertTrue(CFG.get("employers"))
        self.assertTrue(any("himalayas" in u for u in calls))


class Pipeline(unittest.TestCase):
    def test_dedup_prefers_employer_board(self):
        a = Job("adzuna", "1", "Medicaid Program Manager", "Acme Health Inc", "u", city="Indianapolis")
        b = Job("greenhouse", "acme:1", "Medicaid Program Manager", "Acme Health", "v", city="Indianapolis",
                salary_min=None)
        a.salary_min, a.salary_max, a.salary_period = 80000, 95000, "year"
        for j in (a, b):
            j.lanes = {"medicaid": 1.0}
        out = pipeline.deduplicate([a, b])
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0].source, out[0].also_on, out[0].salary_min), ("greenhouse", ["adzuna"], 80000))

    def test_end_to_end_offline(self):
        payloads = {
            "fetch_usajobs": apis.parse_usajobs(fx("usajobs.json")),
            "fetch_adzuna": apis.parse_adzuna(fx("adzuna.json")),
            "fetch_himalayas": apis.parse_himalayas(fx("himalayas.json")),
        }
        cfg = {**CFG, "sources": {"enabled": ["usajobs", "adzuna", "himalayas"]}, "employers": []}
        cfg.pop("opportunities", None)
        cfg.pop("press", None)
        cfg.pop("partners", None)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(
                pipeline.SOURCES, {k.replace("fetch_", ""): (lambda c, v=v: list(v)) for k, v in payloads.items()}):
            info = pipeline.run(cfg, Path(d))
            jobs = json.loads((Path(d) / "jobs.json").read_text())
            market = json.loads((Path(d) / "market.json").read_text())
            self.assertEqual(info["unique"], len(jobs))
            self.assertTrue(all(j["lanes"] and 0 <= j["fit"] <= 100 for j in jobs))
            self.assertFalse(any(j["title"].startswith("Registered Nurse") for j in jobs))
            self.assertEqual(market["total"], len(jobs))
            top = jobs[0]
            self.assertGreaterEqual(top["fit"], jobs[-1]["fit"])
            # second run marks nothing as reposted and keeps first_seen
            first = {j["id"]: j["first_seen"] for j in jobs}
            pipeline.run(cfg, Path(d))
            again = json.loads((Path(d) / "jobs.json").read_text())
            self.assertTrue(all(first[j["id"]] == j["first_seen"] for j in again))
            self.assertFalse(any("reposted" in j["flags"] for j in again))


class Opportunities(unittest.TestCase):
    ICS = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:SLA27: Linguistic Anthropology Conference\r\n"
           "DTSTART;VALUE=DATE:20270603\r\nDTEND;VALUE=DATE:20270606\r\nURL:https://americananthro.org/event/sla27/\r\n"
           "LOCATION:Austin\\, TX\r\nDESCRIPTION:Submissions are due January 15\\, 2027. Early registration close\r\n s March 31\\, 2027.\r\n"
           "END:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:Webinar: Reviewing the year\r\nDTSTART:20261217T140000\r\n"
           "URL:https://americananthro.org/event/x/\r\nDESCRIPTION:Join us.\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nSUMMARY:Field School in Ethnography\r\nDTSTART;VALUE=DATE:20270601\r\n"
           "URL:https://americananthro.org/event/y/\r\nLOCATION:Oaxaca\\, Mexico\r\nDESCRIPTION:Applications due March 1\\, 2027.\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")

    def test_ics_calls_and_deadlines(self):
        from fieldwork.opportunities import parse_aaa_calendar, screen
        got = parse_aaa_calendar(self.ICS, "2026-12-10")
        self.assertEqual([o.title for o in got], ["SLA27: Linguistic Anthropology Conference", "Field School in Ethnography"])
        sla = got[0]
        self.assertEqual((sla.kind, sla.deadline, sla.starts, sla.location), ("call", "2027-01-15", "2027-06-03", "Austin, TX"))
        self.assertEqual(got[1].kind, "training")
        self.assertIsNone(screen(got[1], "2026-12-10"))            # field school abroad
        self.assertIsNotNone(screen(sla, "2026-12-10"))
        self.assertIsNone(screen(parse_aaa_calendar(self.ICS, "2026-12-10")[0], "2027-02-01"))  # deadline passed

    def test_no_degrees_or_certificates(self):
        from fieldwork.opportunities import Opportunity, screen
        mk = lambda t, s="": Opportunity(kind="grant", title=t, host="", url="u", source="x", summary=s, deadline="2027-03-01")
        self.assertIsNone(screen(mk("Master's Program in Applied Anthropology"), "2026-12-10"))
        self.assertIsNone(screen(mk("Graduate Certificate in Qualitative Methods"), "2026-12-10"))
        kept = screen(mk("Field School", "Certificate of completion; 6 credits"), "2026-12-10")
        self.assertIsNotNone(kept)
        flagged = screen(mk("Research Award", "Doctoral candidates only"), "2026-12-10")
        self.assertIn("students-only", flagged.flags)

    def test_grants_gov(self):
        from fieldwork.opportunities import parse_grants_gov
        o = parse_grants_gov({"data": {"oppHits": [{"id": 351234, "number": "20270101-FEL", "title": "Public Scholars",
                                                     "agency": "National Endowment for the Humanities", "closeDate": "04/15/2027"}]}})[0]
        self.assertEqual((o.deadline, o.host, o.url), ("2027-04-15", "National Endowment for the Humanities",
                                                       "https://www.grants.gov/search-results-detail/351234"))

    def test_zooniverse(self):
        from fieldwork.opportunities import parse_zooniverse
        got = parse_zooniverse({"projects": [
            {"display_name": "Letters of a Medical Mission", "slug": "a/letters", "description": "Transcribe hospital letters", "live": True},
            {"display_name": "Galaxy Zoo", "slug": "z/gz", "description": "Classify galaxies", "live": True}]})
        self.assertEqual([o.title for o in got], ["Letters of a Medical Mission"])

    def test_noise_filters(self):
        from fieldwork.opportunities import Opportunity, screen, parse_zooniverse
        g = lambda t, host: Opportunity(kind="grant", title=t, host=host, url="u", source="grantsgov", deadline="2027-03-01")
        self.assertIsNone(screen(g("SEFSC Bluefin Tuna Research Program", "DOC NOAA"), "2026-12-10"))
        self.assertIsNone(screen(g("Annual Program Statement", "U.S. Mission to Italy"), "2026-12-10"))
        self.assertIsNotNone(screen(g("Public Scholars", "National Endowment for the Humanities"), "2026-12-10"))
        self.assertIsNotNone(screen(g("Oral History Collaborative Grants", "DOI"), "2026-12-10"))
        c = Opportunity(kind="call", title="ISCSS", host="", url="u", source="aaa", deadline="2027-01-10",
                        location="Flamingo Grand Congress Centre")
        self.assertIsNone(screen(c, "2026-12-10"))
        c2 = Opportunity(kind="call", title="SAR", host="", url="u2", source="aaa", deadline="2027-01-04", location="New Orleans, LA")
        self.assertIsNotNone(screen(c2, "2026-12-10"))
        self.assertIsNone(screen(Opportunity(kind="call", title="Closed call", host="", url="u3", source="aaa"), "2026-12-10"))
        z = parse_zooniverse({"projects": [
            {"display_name": "Right to Be Heard: The Hospital Diaries", "slug": "a/b", "description": "Patients' diaries"},
            {"display_name": "Butterfly Specimens", "slug": "c/d", "description": "Museum specimens"},
            {"display_name": "Alzheimer's Cell Mapping", "slug": "e/f", "description": "medical research on cells"}]})
        self.assertEqual([o.title for o in z], ["Right to Be Heard: The Hospital Diaries"])

    def test_deadline_ignores_registration(self):
        from fieldwork.opportunities import find_deadline
        d, _ = find_deadline("Early registration closes December 15, 2026. Submissions are due January 15, 2027.", "2026-12-10")
        self.assertEqual(d, "2027-01-15")
        d, _ = find_deadline("Submissions open December 15, 2026 and are due January 15, 2027.", "2026-12-10")
        self.assertEqual(d, "2027-01-15")
        d, _ = find_deadline("Full-time faculty pay $350 by December 15, 2026 for proposals.", "2026-12-10")
        self.assertEqual(d, "")
        d, _ = find_deadline("Submissions close January 4, 2027, and early registration ends February 20, 2027.", "2026-12-10")
        self.assertEqual(d, "2027-01-04")
        d, _ = find_deadline("Submission portal closes: December 7, 2026 [EXTENDED] Decisions shared: December 15, 2026", "2026-12-10")
        self.assertEqual(d, "")

    def test_curated_file_loads(self):
        from fieldwork.opportunities import load_curated
        xs = load_curated(Path(__file__).resolve().parent.parent / "opportunities.toml")
        self.assertTrue(xs and all(o.url.startswith("https://") for o in xs))


if __name__ == "__main__":
    unittest.main()


class Press(unittest.TestCase):
    TODAY = "2026-12-18"

    def status(self, text, posted="2026-12-17T15:00:00Z", acct="reporter"):
        return {"content": f"<p>{text}</p>", "created_at": posted, "url": f"https://journa.host/@{acct}/1",
                "account": {"display_name": "A Reporter", "acct": acct}}

    def test_requests_sorted_into_lanes(self):
        from fieldwork.press import parse_mastodon
        rows = [self.status("#journorequest Looking for experts on Medicaid work requirements and coverage loss. Deadline Dec 20."),
                self.status("#journorequest Seeking an anthropologist on folk medicine and traditional healers", acct="b"),
                self.status("#journorequest Need sources on crypto wallets", acct="c"),
                self.status("#journorequest Guest post with dofollow backlinks about health insurance", acct="d"),
                self.status("#journorequest Medicaid sources", posted="2026-11-01T00:00:00Z", acct="e")]
        got = parse_mastodon(rows, "journa.host", self.TODAY)
        self.assertEqual([o.lane for o in got], ["primary", "hobby"])
        self.assertEqual(got[0].deadline, "2026-12-20")

    def test_media_coverage_is_not_health_coverage(self):
        from fieldwork.press import lane_for
        self.assertIsNone(lane_for("Looking for sources for coverage of a new phone launch"))
        self.assertEqual(lane_for("Families losing Medicaid coverage"), "primary")

    def test_employer_flag_marks_but_keeps(self):
        from fieldwork.press import PressItem, screen
        o = screen(PressItem(kind="press", title="Experts on UnitedHealthcare prior authorization denials", host="x",
                             url="u", source="mastodon", deadline="2026-12-22"), self.TODAY)
        self.assertIsNotNone(o)
        self.assertIn("employer-check", o.flags)
        self.assertIn("closing-soon", o.flags)
        self.assertIsNone(screen(PressItem(kind="byline", title="Old call", host="x", url="u2", source="curated",
                                           deadline="2026-12-01"), self.TODAY))

    def test_federal_register_keeps_hhs_topics_only(self):
        from fieldwork.press import parse_federal_register
        hhs = [{"name": "Centers for Medicare & Medicaid Services"}]
        payload = {"results": [
            {"title": "Medicaid Program; Managed Care Access", "abstract": "", "comments_close_on": "2027-01-30",
             "html_url": "https://fr/a", "agencies": hhs, "type": "Proposed Rule", "regulations_dot_gov_url": "x"},
            {"title": "Agency Information Collection Activities: Medicaid", "abstract": "", "comments_close_on": "2027-01-30",
             "html_url": "https://fr/b", "agencies": hhs, "type": "Notice"},
            {"title": "Informed consent for crop insurance", "abstract": "", "comments_close_on": "2027-01-30",
             "html_url": "https://fr/c", "agencies": [{"name": "Agriculture Department"}], "type": "Notice"},
            {"title": "Medicaid Program; Eligibility", "abstract": "", "comments_close_on": "2026-12-01",
             "html_url": "https://fr/d", "agencies": hhs, "type": "Final Rule"}]}
        got = parse_federal_register(payload, self.TODAY)
        self.assertEqual([o.url for o in got], ["https://fr/a"])
        self.assertIn("Regulations.gov", got[0].action)

    def test_curated_list_loads_cleanly(self):
        from fieldwork.press import KINDS, load_curated
        items, problems = load_curated(Path(__file__).resolve().parent.parent / "press.toml")
        self.assertEqual(problems, [])
        self.assertTrue(items)
        self.assertTrue(all(o.kind in KINDS and o.checked and o.url.startswith("https://") for o in items))
        self.assertTrue(any(o.lane == "hobby" for o in items))


class Fit(unittest.TestCase):
    PROFILE = None

    @classmethod
    def setUpClass(cls):
        from fieldwork import fit
        cls.fit = fit
        cls.PROFILE = fit.load_profile(Path(__file__).resolve().parent.parent / "profile.toml")

    def job(self, title, body, seniority="unknown", lanes=None):
        j = Job("lever", "x", title, "Example Health Plan", "https://example.org/x", description=body,
                work_mode="remote", employment="permanent")
        j.seniority, j.lanes = seniority, lanes or {"payer-ops": 1.0}
        return j

    def test_strengths_come_from_her_record(self):
        j = self.job("Senior Provider Data Analyst",
                     "3+ years of provider data experience. SQL preferred. CPHQ a plus. HEDIS audits in SharePoint.", "senior")
        self.fit.score(j, CFG, self.PROFILE)
        ids = [s["id"] for s in j.strengths]
        self.assertEqual(ids[0], "provider-data")
        self.assertIn("quality", ids)
        self.assertIn("office-tools", ids)
        self.assertIn("SQL preferred", j.gaps)
        self.assertTrue(any(c.startswith("CPHQ: you're sitting it") for c in j.credentials_held))
        self.assertFalse(any("years" in g for g in j.gaps))
        self.assertIn("qualified-step-up", j.flags)

    def test_hard_gaps_cost_points_and_are_named(self):
        easy = self.job("Quality Manager", "Lead HEDIS quality improvement for a health plan.", "manager", {"quality": 1.0})
        hard = self.job("Quality Manager", "Lead HEDIS quality improvement for a health plan. PMP required. "
                        "Minimum of 8 years of quality improvement experience. SQL and Tableau required.", "manager", {"quality": 1.0})
        for j in (easy, hard):
            self.fit.score(j, CFG, self.PROFILE)
        self.assertLess(hard.fit, easy.fit)
        self.assertIn("PMP required", hard.gaps)
        self.assertTrue(any(g.startswith("asks 8+ years of Quality improvement and HEDIS") for g in hard.gaps))
        self.assertNotIn("qualified-step-up", hard.flags)

    def test_step_up_beats_lateral(self):
        body = "Medicaid HCBS waiver authorizations and notices of action for a health plan."
        up = self.job("Authorization Specialist", body, "specialist")
        same = self.job("Authorization Coordinator", body, "coordinator")
        for j in (up, same):
            self.fit.score(j, CFG, self.PROFILE)
        self.assertGreater(up.fit, same.fit)
        self.assertIn("coordinator level, a lateral move", same.fit_reasons)

    def test_masters_is_noted(self):
        j = self.job("Health Plan Operations Manager", "Master's degree required. Managed care operations.", "manager")
        self.fit.score(j, CFG, self.PROFILE)
        self.assertEqual(j.degree_note, "asks for a master's: you hold an MBA")

    def test_new_titles_reach_the_board(self):
        self.assertIn("quality", classify("Critical Incident Specialist", "Medicaid waiver"))
        self.assertIn("quality", classify("Process Improvement Specialist", "hospital operations"))
        self.assertIn("medicaid", classify("HCBS Waiver Coordinator"))
        self.assertIn("payer-ops", classify("Provider Directory Analyst", "health plan"))
        self.assertEqual(classify("Lean Engineer", "hospital"), {})
        self.assertEqual(classify("Medicaid Systems Information Security Manager", "health plan"), {})
        self.assertEqual(classify("Corporate MD Grievance & Appeals", "health plan"), {})
        self.assertIn("payer-ops", classify("Grievance and Appeals Supervisor", "health plan"))


class Partners(unittest.TestCase):
    def test_curated_list_loads_and_ranks(self):
        from fieldwork.partners import load_curated, standing
        program, channels, orgs, problems = load_curated(Path(__file__).resolve().parent.parent / "partners.toml")
        self.assertEqual(problems, [])
        self.assertTrue(program["partner_commits"] and channels)
        self.assertTrue(all(o.url.startswith("https://") and o.problems and o.checked for o in orgs))
        by = {o.name: standing(o) for o in orgs}
        self.assertGreater(by["Indy Reads"], by["Indiana Legal Services"])   # a high conflict costs standing

    def test_live_prospects_are_scored_and_flagged(self):
        from fieldwork.partners import assess_nonprofit, parse_org, parse_search
        rows = parse_search({"organizations": [
            {"ein": 852523633, "name": "Aging Connections Of Michiana", "city": "Mishawaka", "state": "IN", "ntee_code": "W01", "subseccd": 3},
            {"ein": 1, "name": "Out Of State", "city": "Chicago", "state": "IL", "ntee_code": "P81", "subseccd": 3}]})
        self.assertEqual([r["ein"] for r in rows], ["852523633"])
        self.assertEqual(parse_org({"organization": {"revenue_amount": 36360238}}), 36360238.0)
        self.assertEqual(parse_org({"organization": {}, "filings_with_data": [{"totrevenue": 900}]}), 900.0)
        fit, feas, conflict, _, topic = assess_nonprofit("Central Indiana Senior Services", "P81", "Indianapolis", 2_000_000)
        self.assertEqual((topic, conflict), ("aging and LTSS", "medium"))
        self.assertEqual(fit, 4)
        self.assertEqual(feas, 5)
        self.assertEqual(assess_nonprofit("Hoosier Home Care Services", "P81", "Muncie", None)[2], "medium")

    def test_offline_collect(self):
        from fieldwork import partners
        cfg = {**CFG, "partners": {**CFG["partners"], "enabled": ["propublica"]}}
        calls = []
        def fake(url, params=None, *a, **k):
            calls.append(url)
            if "search.json" in url:
                return {"organizations": [{"ein": 123456789, "name": "Indy Literacy Partners", "city": "Indianapolis",
                                           "state": "IN", "ntee_code": "B92", "subseccd": 3}]}
            return {"organization": {"revenue_amount": 1200000}}
        with mock.patch.object(partners, "get_json", fake):
            data, status = partners.collect(cfg, Path(__file__).resolve().parent.parent, {})
        self.assertEqual(status["propublica"], "ok 1")
        self.assertEqual(data["prospects"][0]["topic"], "literacy")
        self.assertTrue(data["orgs"][0]["standing"] >= data["orgs"][-1]["standing"] or data["orgs"][-1]["lane"] == "hobby")

    def test_empty_searches_do_not_sink_prospects(self):
        from fieldwork import partners
        from fieldwork.net import FetchError
        cfg = {**CFG, "partners": {**CFG["partners"], "search_terms": ["nothing here", "aging"]}}
        def fake(url, params=None, *a, **k):
            if "search.json" in url:
                if params["q"] == "nothing here":
                    raise FetchError("projects.propublica.org: HTTP 404")
                return {"organizations": [{"ein": 987654321, "name": "Westside Senior Services", "city": "Indianapolis",
                                           "state": "IN", "ntee_code": "P81", "subseccd": 3}]}
            return {"organization": {"revenue_amount": 800000}}
        with mock.patch.object(partners, "get_json", fake):
            out = partners.fetch_propublica(cfg, set())
        self.assertEqual([p.name for p in out], ["Westside Senior Services"])


class Roadmap(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    @classmethod
    def setUpClass(cls):
        from fieldwork import fit, roadmap
        cls.rm = roadmap
        cls.profile = fit.load_profile(cls.ROOT / "profile.toml")
        cls.kb = roadmap.load_kb(cls.ROOT / "roadmap.toml", cls.ROOT / "profile.toml")

    def job(self, title, body, seniority="lead"):
        j = Job("lever", "x", title, "Example Health Plan", "https://example.org/x", description=body,
                work_mode="remote", employment="permanent", location="Remote (US)")
        j.seniority, j.lanes = seniority, {"payer-ops": 1.0}
        return j

    POSTING = ("About the role\nLead the provider data team for our Medicaid plan.\n"
               "Responsibilities: Manage provider data intake. Coach analysts.\n"
               "Required Qualifications: Bachelor's degree in business, healthcare administration, or a related field "
               "3+ years of provider data experience with a health plan 2+ years of supervisory experience "
               "Proficiency in SQL Experience with Facets\n"
               "Preferred Qualifications: CPHQ Six Sigma Green Belt\n"
               "Benefits: medical, dental and 401(k).")

    def test_sections_and_units(self):
        kinds = [k for k, _ in self.rm.sections(self.POSTING)]
        self.assertEqual(kinds, ["duties", "duties", "required", "preferred", "stop"])
        req = dict(self.rm.sections(self.POSTING))["required"]
        us = self.rm.units(req)
        self.assertTrue(any(u.startswith("3+ years of provider data") for u in us))
        self.assertTrue(any(u.startswith("Proficiency in SQL") for u in us))

    def test_roadmap_for_a_lead_role(self):
        j = self.job("Provider Data Lead", self.POSTING)
        r = self.rm.analyze(j, self.kb, self.profile.step_up_levels)
        have = {i["skill"] for i in r["have"]}
        gaps = {i["skill"]: i for i in r["gaps"]}
        self.assertIn("years-provider-data", have)               # about 4.8 years against 3
        self.assertIn("bachelors", have)
        self.assertEqual(gaps["years-supervision"]["status"], "partial")
        self.assertEqual(gaps["sql"]["status"], "missing")
        self.assertEqual(gaps["core-admin"]["status"], "partial")
        self.assertEqual(gaps["cphq"]["status"], "sitting")
        self.assertEqual(r["verdict"], "apply-and-close")         # SQL is the slowest required gap, about a month
        self.assertEqual([m["id"] for m in r["moves"]][:2], ["lead-visible", "core-admin"])
        self.assertIn("sql", [m["id"] for m in r["moves"]])
        self.assertEqual(r["position"]["family_id"], "provider-data")
        self.assertTrue(r["position"]["proofs"])
        self.assertNotIn("Benefits", " ".join(i["unit"] for i in r["have"] + r["gaps"]))

    def test_blockers_and_alternatives(self):
        rn = self.rm.analyze(self.job("Quality Analyst", "Requirements: RN license required. 2 years of HEDIS experience."),
                             self.kb, self.profile.step_up_levels)
        self.assertEqual(rn["verdict"], "not-your-road")
        either = self.rm.analyze(self.job("Research Associate", "Requirements: Bachelor's Degree OR Nursing Degree. "
                                          "Experience with informed consent."), self.kb, self.profile.step_up_levels)
        self.assertNotIn("nursing-degree", {g["skill"] for g in either["gaps"]})
        self.assertEqual(either["verdict"], "apply-now")

    def test_unmapped_years_are_flagged_not_guessed(self):
        r = self.rm.analyze(self.job("Client Success Manager", "Qualifications: 5+ years of experience in account management, "
                                     "with digital health clients."), self.kb, self.profile.step_up_levels)
        g = next(g for g in r["gaps"] if g["skill"] == "years-unmapped")
        self.assertIn("account management", g["label"])
        self.assertIn("Judge this one yourself", g["evidence"])

    def test_no_requirements_means_read_it(self):
        r = self.rm.analyze(self.job("Operations Manager", "We are a fast-growing company. Join us."), self.kb,
                            self.profile.step_up_levels)
        self.assertEqual(r["verdict"], "unclear")

    def test_plan_across_postings(self):
        jobs = []
        for i, body in enumerate([self.POSTING, self.POSTING.replace("Proficiency in SQL", "Power BI required"),
                                  "Requirements: 3 years of clinical trials experience. Bachelor's degree."]):
            j = self.job(f"Lead {i}", body)
            j.roadmap = self.rm.analyze(j, self.kb, self.profile.step_up_levels)
            jobs.append(j)
        agg = self.rm.aggregate(jobs, self.kb, self.profile.step_up_levels, self.profile.focus_lanes)
        self.assertEqual(agg["step_up_total"], 3)
        self.assertEqual([p["when"] for p in agg["plan"]], ["This week", "Next 30 days", "This quarter", "April 2027"])
        self.assertIn("ref", agg)
        self.assertTrue(agg["families"])

    def test_degree_years_and_boilerplate(self):
        r = self.rm.analyze(self.job("Business Analyst", "Basic Qualifications: 2 years with BS/BA or 6 years with a HS diploma. "
                                     "Associate 4-year university degree. For more information, please visit our Transparency Reporting page."),
                            self.kb, self.profile.step_up_levels)
        labels = [g.get("label", g["skill"]) for g in r["gaps"]] + [h.get("label", h["skill"]) for h in r["have"]]
        self.assertFalse(any("university degree" in l or "years of with" in l for l in labels), labels)
        self.assertNotIn("data-analysis", {g["skill"] for g in r["gaps"]})
