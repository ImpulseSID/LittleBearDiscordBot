"""Unit tests for AI/ML 2027 job filters, reputable ATS parsers, and deduplication storage."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jobs.base import matches_aiml_fresher_profile
from jobs.sources import (
    parse_2027_board_html,
    parse_ashby_json,
    parse_greenhouse_json,
    parse_lever_json,
    parse_remotive_json,
    parse_unstop_json,
    parse_wwr_rss,
)
from storage import Storage


class TestJobFilter(unittest.TestCase):
    def test_aiml_fresher_profile(self) -> None:
        self.assertTrue(
            matches_aiml_fresher_profile(
                "Junior Machine Learning Engineer (2027 Batch)", "Bengaluru, India", "Full-Time"
            )
        )
        self.assertTrue(
            matches_aiml_fresher_profile(
                "AI/ML Intern (Intern-to-Full-Time PPO)", "Remote India", "intern-to-fte"
            )
        )
        self.assertFalse(matches_aiml_fresher_profile("Senior ML Engineer", "India", "Full-Time"))
        self.assertFalse(matches_aiml_fresher_profile("Python Developer (5+ years)", "India", "Full-Time"))
        self.assertFalse(matches_aiml_fresher_profile("AI Engineer", "USA Only", "Full-Time"))
        self.assertFalse(matches_aiml_fresher_profile("Summer ML Intern", "India", "2 months stipend"))


class TestJobParsers(unittest.TestCase):
    def test_parse_greenhouse_lever_ashby(self) -> None:
        gh = json.dumps(
            {
                "jobs": [
                    {
                        "title": "Graduate Software Engineer (AI/ML)",
                        "location": {"name": "Bengaluru, India"},
                        "absolute_url": "https://boards.greenhouse.io/razorpay/jobs/123",
                    }
                ]
            }
        )
        gh_jobs = parse_greenhouse_json(gh, "Razorpay")
        self.assertEqual(len(gh_jobs), 1)
        self.assertEqual(gh_jobs[0].company, "Razorpay")

        lever = json.dumps(
            [
                {
                    "text": "AI/ML Intern (Intern-to-FTE)",
                    "categories": {"location": "Bengaluru, India", "commitment": "Intern-to-Full-Time"},
                    "hostedUrl": "https://jobs.lever.co/sarvam/123",
                    "descriptionPlain": "Pre-placement offer opportunity for 2027 batch.",
                }
            ]
        )
        lever_jobs = parse_lever_json(lever, "Sarvam AI")
        self.assertEqual(len(lever_jobs), 1)
        self.assertEqual(lever_jobs[0].job_type, "Intern-to-FTE")

        ashby = json.dumps(
            {
                "jobs": [
                    {
                        "title": "Associate Python & GenAI Engineer",
                        "location": "Remote",
                        "isRemote": True,
                        "employmentType": "FullTime",
                        "jobUrl": "https://jobs.ashbyhq.com/modal/123",
                    }
                ]
            }
        )
        ashby_jobs = parse_ashby_json(ashby, "Modal")
        self.assertEqual(len(ashby_jobs), 1)
        self.assertEqual(ashby_jobs[0].company, "Modal")

    def test_parse_remotive_and_wwr(self) -> None:
        payload = json.dumps(
            {
                "jobs": [
                    {
                        "title": "Junior AI Engineer",
                        "company_name": "GenAI Labs",
                        "candidate_required_location": "Worldwide",
                        "job_type": "full_time",
                        "url": "https://remotive.com/remote-jobs/1",
                        "description": "<p>Build LLM apps in Python.</p>",
                    }
                ]
            }
        )
        self.assertEqual(len(parse_remotive_json(payload)), 1)

        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Acme AI: Junior Python AI Developer</title>
            <link>https://weworkremotely.com/jobs/1</link>
            <region>Anywhere in the World</region>
            <description>Entry level LLM &amp; Python role.</description>
          </item>
        </channel></rss>
        """
        self.assertEqual(len(parse_wwr_rss(rss)), 1)

        unstop = json.dumps(
            {
                "data": {
                    "data": [
                        {
                            "title": "Applied Sciences Intern (AI/ML)",
                            "organisation": {"name": "Microsoft"},
                            "jobDetail": {
                                "locations": ["Bengaluru", "Hyderabad"],
                                "min_salary": 80000,
                                "max_salary": 120000,
                            },
                            "seo_url": "internships/microsoft-ai-ml-123",
                            "type": "internships",
                        }
                    ]
                }
            }
        )
        unstop_jobs = parse_unstop_json(unstop)
        self.assertEqual(len(unstop_jobs), 1)
        self.assertEqual(unstop_jobs[0].stipend_or_ctc, "₹80000–₹120000")

        board_html = """
        <article>
          <a href="/jobs/google-2027">Google Summer 2027 SWE & AI Intern</a>
        </article>
        """
        board_jobs = parse_2027_board_html(board_html, "CareersAt.Tech", "https://careersat.tech")
        self.assertEqual(len(board_jobs), 1)


class TestJobStorage(unittest.TestCase):
    def test_job_config_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Storage(Path(tmp) / "test.db")
            cfg = db.get_job_config(777)
            cfg.channel_id = 888
            cfg.interval_hours = 4
            db.upsert_job_config(cfg)

            loaded = db.get_job_config(777)
            self.assertEqual(loaded.channel_id, 888)
            self.assertEqual(loaded.interval_hours, 4)

            unseen = db.filter_unseen_job_keys(["k1", "k2"])
            self.assertEqual(unseen, {"k1", "k2"})
            db.mark_jobs_seen([("k1", "ML Eng", "Co", "Greenhouse (Razorpay)", "https://example.com/1")])
            self.assertEqual(db.filter_unseen_job_keys(["k1", "k2"]), {"k2"})
            self.assertEqual(db.count_seen_jobs(), 1)


if __name__ == "__main__":
    unittest.main()
