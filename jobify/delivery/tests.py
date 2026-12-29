from io import StringIO
import json
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from .models import Customer, JobNotification, SavedJob
from .services import (
    fetch_arbeitnow_jobs,
    html_to_text,
    normalize_arbeitnow_job,
    sync_arbeitnow_jobs,
)


SAMPLE_API_RESPONSE = {
    "data": [
        {
            "slug": "senior-python-dev-berlin-101",
            "company_name": "Berlin Tech GmbH",
            "title": "Senior Python Developer",
            "description": "<p>Build <strong>Django</strong> APIs.</p><ul><li>Python 3</li><li>SQL</li></ul><script>alert(1)</script>",
            "remote": True,
            "url": "https://www.arbeitnow.com/jobs/companies/berlin-tech/senior-python-dev-berlin-101",
            "tags": ["Python", "Django", "Backend"],
            "job_types": ["Full-time"],
            "location": "Berlin",
            "created_at": 1700000000,
            "salary": "75000 EUR",
        },
        {
            "slug": "frontend-intern-munich-202",
            "company_name": "Munich Studio",
            "title": "Frontend Intern",
            "description": "<p>Work with React &amp; CSS.</p>",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/companies/munich-studio/frontend-intern-munich-202",
            "tags": ["React", "CSS"],
            "job_types": ["Internship"],
            "location": "Munich",
            "created_at": 1700001000,
        },
        {
            "slug": "part-time-qa-remote-303",
            "company_name": "Quality Corp",
            "title": "QA Engineer",
            "description": "<p>Manual and automated testing.</p>",
            "remote": True,
            "url": "javascript:alert(1)",
            "tags": ["QA"],
            "job_types": ["Part-time"],
            "location": "",
            "created_at": 1700002000,
        },
    ],
    "links": {
        "first": "https://www.arbeitnow.com/api/job-board-api?page=1",
        "last": "https://www.arbeitnow.com/api/job-board-api?page=5",
        "prev": None,
        "next": "https://www.arbeitnow.com/api/job-board-api?page=2",
    },
    "meta": {
        "current_page": 1,
        "last_page": 5,
        "per_page": 100,
    },
}


def _mock_urlopen(payload):
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


class ArbeitnowServiceTests(TestCase):
    def test_html_to_text_strips_tags_and_scripts(self):
        cleaned = html_to_text(
            "<div><p>Hello &amp; welcome!</p><style>.a{color:red}</style><script>bad()</script><li>Item</li></div>"
        )
        self.assertIn("Hello & welcome!", cleaned)
        self.assertIn("- Item", cleaned)
        self.assertNotIn("<", cleaned)
        self.assertNotIn("bad()", cleaned)
        self.assertNotIn("color:red", cleaned)

    def test_normalize_arbeitnow_job_maps_fields_safely(self):
        normalized = normalize_arbeitnow_job(SAMPLE_API_RESPONSE["data"][0])
        self.assertEqual(normalized["external_id"], "senior-python-dev-berlin-101")
        self.assertEqual(normalized["source"], "Arbeitnow")
        self.assertEqual(normalized["job_location"], "Berlin (Remote)")
        self.assertEqual(normalized["employment_type"], "Full-Time")
        self.assertEqual(normalized["required_skills"], "Python, Django, Backend")
        self.assertEqual(normalized["salary_package"], "75000 EUR")
        self.assertNotIn("alert(1)", normalized["job_description"])

        intern = normalize_arbeitnow_job(SAMPLE_API_RESPONSE["data"][1])
        self.assertEqual(intern["employment_type"], "Internship")
        self.assertEqual(intern["salary_package"], "Not disclosed")

        unsafe = normalize_arbeitnow_job(SAMPLE_API_RESPONSE["data"][2])
        self.assertEqual(unsafe["apply_link"], "")
        self.assertEqual(unsafe["job_location"], "Remote")
        self.assertEqual(unsafe["employment_type"], "Part-Time")

    @patch("delivery.services.urlopen")
    def test_fetch_arbeitnow_jobs_filters_and_paginates(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        result = fetch_arbeitnow_jobs(
            page=1,
            query="python",
            location="berlin",
            remote_only=True,
            employment_type="Full-Time",
        )
        self.assertIsNone(result["error"])
        self.assertEqual(len(result["jobs"]), 1)
        self.assertEqual(result["jobs"][0]["company_name"], "Berlin Tech GmbH")
        self.assertTrue(result["has_next"])
        self.assertFalse(result["has_prev"])

    @patch("delivery.services.urlopen", side_effect=URLError("offline"))
    def test_fetch_arbeitnow_jobs_handles_network_error(self, _mock_open):
        result = fetch_arbeitnow_jobs(page=2)
        self.assertEqual(result["jobs"], [])
        self.assertIn("Could not reach Arbeitnow API", result["error"])
        self.assertTrue(result["has_prev"])
        self.assertFalse(result["has_next"])

    @patch("delivery.services.urlopen")
    def test_sync_arbeitnow_jobs_is_idempotent(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        created, updated, error = sync_arbeitnow_jobs(page=1, limit=2)
        self.assertIsNone(error)
        self.assertEqual((created, updated), (2, 0))
        self.assertEqual(JobNotification.objects.filter(source="Arbeitnow").count(), 2)

        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        created, updated, error = sync_arbeitnow_jobs(page=1, limit=2)
        self.assertIsNone(error)
        self.assertEqual((created, updated), (0, 2))
        self.assertEqual(JobNotification.objects.filter(source="Arbeitnow").count(), 2)

    @patch("delivery.services.urlopen")
    def test_sync_management_command(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        stdout = StringIO()
        call_command("sync_arbeitnow", "--page", "1", "--limit", "1", stdout=stdout)
        self.assertIn("1 created, 0 updated", stdout.getvalue())
        self.assertEqual(JobNotification.objects.count(), 1)

    @patch("delivery.services.urlopen", side_effect=URLError("down"))
    def test_sync_management_command_reports_error(self, _mock_open):
        with self.assertRaises(CommandError):
            call_command("sync_arbeitnow")


class ArbeitnowViewTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            username="alice",
            password="secret",
            email="alice@test.com",
            mobile="1234567890",
            address="Test City",
        )

    @patch("delivery.services.urlopen")
    def test_admin_sync_view_post_and_get(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        response = self.client.get(reverse("sync_arbeitnow"))
        self.assertRedirects(response, reverse("show_job"))
        self.assertEqual(JobNotification.objects.count(), 0)

        response = self.client.post(reverse("sync_arbeitnow"), {"page": 1, "limit": 2}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JobNotification.objects.count(), 2)
        self.assertContains(response, "2 new job(s) added")
        self.assertContains(response, "Arbeitnow")

    @patch("delivery.services.urlopen")
    def test_arbeitnow_jobs_browse_view(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        response = self.client.get(
            reverse("arbeitnow_jobs", kwargs={"username": "alice"}),
            {"q": "Django"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Senior Python Developer")
        self.assertNotContains(response, "Frontend Intern")

    @patch("delivery.services.urlopen", side_effect=URLError("blocked"))
    def test_arbeitnow_jobs_browse_view_error_banner(self, _mock_open):
        response = self.client.get(
            reverse("arbeitnow_jobs", kwargs={"username": "alice"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unable to load live jobs")

    @patch("delivery.services.urlopen")
    def test_import_arbeitnow_job_save_and_view(self, mock_open):
        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        response = self.client.post(
            reverse("import_arbeitnow_job", kwargs={"username": "alice"}),
            {
                "external_id": "senior-python-dev-berlin-101",
                "page": 1,
                "action": "save",
            },
        )
        self.assertRedirects(
            response, reverse("saved_jobs", kwargs={"username": "alice"})
        )
        job = JobNotification.objects.get(external_id="senior-python-dev-berlin-101")
        self.assertTrue(SavedJob.objects.filter(customer=self.customer, job=job).exists())

        mock_open.return_value = _mock_urlopen(SAMPLE_API_RESPONSE)
        response = self.client.post(
            reverse("import_arbeitnow_job", kwargs={"username": "alice"}),
            {
                "external_id": "frontend-intern-munich-202",
                "page": 1,
                "action": "view",
            },
        )
        intern_job = JobNotification.objects.get(external_id="frontend-intern-munich-202")
        self.assertRedirects(
            response,
            reverse("job_details", kwargs={"job_id": intern_job.id, "username": "alice"}),
        )
