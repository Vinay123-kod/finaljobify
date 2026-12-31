"""Shared pytest fixtures for the Jobify test suite.

All database fixtures use pytest-django's isolated temporary SQLite test
database (never the development ``db.sqlite3`` file).
"""

import json
from unittest.mock import MagicMock

# pyrefly: ignore[missing-import]
import pytest

from delivery.models import AppliedJob, Customer, JobNotification, SavedJob
from delivery.services import normalize_arbeitnow_job


@pytest.fixture
def sample_api_response():
    """Return a realistic Arbeitnow API payload covering multiple job types."""
    return {
        "data": [
            {
                "slug": "senior-python-dev-berlin-101",
                "company_name": "Berlin Tech GmbH",
                "title": "Senior Python Developer",
                "description": (
                    "<p>Build <strong>Django</strong> REST APIs.</p>"
                    "<ul><li>Python 3</li><li>SQL</li></ul>"
                    "<script>alert('xss')</script>"
                ),
                "remote": True,
                "url": "https://www.arbeitnow.com/jobs/companies/berlin-tech/senior-python-dev-berlin-101",
                "tags": ["Python", "Django", "Backend"],
                "job_types": ["Full-time"],
                "location": "Berlin",
                "created_at": 1700000000,
                "salary": {"min": 65000, "max": 85000, "currency": "EUR"},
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
                "description": "<p>Manual and automated pytest testing.</p>",
                "remote": True,
                "url": "javascript:alert(1)",
                "tags": ["QA", "Pytest"],
                "job_types": ["Part-time"],
                "location": "",
                "created_at": 1700002000,
                "salary": "45000 EUR",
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


@pytest.fixture
def normalized_jobs(sample_api_response):
    """Return normalized job dicts without touching the database or network."""
    return [normalize_arbeitnow_job(raw) for raw in sample_api_response["data"]]


@pytest.fixture
def make_mock_urlopen():
    """Factory fixture producing a context-manager mock for ``urllib.request.urlopen``."""

    def _factory(payload, *, raw_bytes=None):
        response = MagicMock()
        if raw_bytes is not None:
            response.read.return_value = raw_bytes
        else:
            response.read.return_value = json.dumps(payload).encode("utf-8")
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        return response

    return _factory


@pytest.fixture
def customer(db):
    """Create a sample job-seeker Customer in the isolated test database."""
    return Customer.objects.create(
        username="alice",
        password="secret",
        email="alice@test.com",
        mobile="9876543210",
        address="Bengaluru",
    )


@pytest.fixture
def admin_customer(db):
    """Create a sample admin Customer in the isolated test database."""
    return Customer.objects.create(
        username="admin",
        password="adminpass",
        email="admin@test.com",
        mobile="9000000000",
        address="HQ",
    )


@pytest.fixture
def job(db):
    """Create a sample local JobNotification in the isolated test database."""
    return JobNotification.objects.create(
        job_title="Python Developer",
        company_name="Acme Corp",
        job_description="Build Django web applications and REST APIs.",
        job_role="Backend Developer",
        required_skills="Python, Django, SQL",
        experience_required="2+ years",
        job_location="Bengaluru",
        employment_type="Full-Time",
        salary_package="12 LPA",
        number_of_openings=3,
        application_deadline="2027-06-30",
        apply_link="https://example.com/apply/python-dev",
        job_status="Active",
        source="Local",
    )


@pytest.fixture
def second_job(db):
    """Create a second local JobNotification for multi-job test scenarios."""
    return JobNotification.objects.create(
        job_title="Data Analyst Intern",
        company_name="Insight Labs",
        job_description="Analyze hiring trends using Python and SQL.",
        job_role="Data Analyst",
        required_skills="SQL, Excel, Python",
        experience_required="0-1 years",
        job_location="Remote",
        employment_type="Internship",
        salary_package="25k/month",
        number_of_openings=2,
        application_deadline="2027-07-15",
        apply_link="https://example.com/apply/data-intern",
        job_status="Active",
        source="Local",
    )


@pytest.fixture
def saved_job(customer, job):
    """Create a SavedJob linking ``customer`` and ``job``."""
    return SavedJob.objects.create(customer=customer, job=job)


@pytest.fixture
def applied_job(customer, job):
    """Create an AppliedJob linking ``customer`` and ``job``."""
    return AppliedJob.objects.create(customer=customer, job=job)
