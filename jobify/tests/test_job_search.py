"""Tests for job searching, filtering, pagination, and Arbeitnow browse view."""

from unittest.mock import patch
from urllib.error import URLError

from django.urls import reverse
import pytest

from delivery.models import JobNotification, SavedJob
from delivery.services import _matches_filters, fetch_arbeitnow_jobs


def test_matches_filters_no_filters_returns_true(normalized_jobs):
    for job in normalized_jobs:
        assert _matches_filters(job) is True


@pytest.mark.parametrize(
    "filters, expected_titles",
    [
        ({"query": "python"}, ["Senior Python Developer"]),
        ({"query": "DJANGO"}, ["Senior Python Developer"]),
        ({"query": "pytest"}, ["QA Engineer"]),
        ({"query": "nonexistent-skill"}, []),
        ({"location": "munich"}, ["Frontend Intern"]),
        ({"location": "remote"}, ["Senior Python Developer", "QA Engineer"]),
        ({"remote_only": True}, ["Senior Python Developer", "QA Engineer"]),
        ({"employment_type": "Internship"}, ["Frontend Intern"]),
        ({"employment_type": "Part-Time"}, ["QA Engineer"]),
        ({"employment_type": "All"}, ["Senior Python Developer", "Frontend Intern", "QA Engineer"]),
        (
            {
                "query": "python",
                "location": "berlin",
                "remote_only": True,
                "employment_type": "Full-Time",
            },
            ["Senior Python Developer"],
        ),
        (
            {"query": "python", "employment_type": "Internship"},
            [],
        ),
    ],
)
def test_matches_filters_combinations(normalized_jobs, filters, expected_titles):
    matched = [job["job_title"] for job in normalized_jobs if _matches_filters(job, **filters)]
    assert matched == expected_titles


def test_fetch_arbeitnow_jobs_filters_and_paginates(sample_api_response, make_mock_urlopen):
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        result = fetch_arbeitnow_jobs(
            page=1,
            query="python",
            location="berlin",
            remote_only=True,
            employment_type="Full-Time",
        )

    assert result["error"] is None
    assert result["page"] == 1
    assert len(result["jobs"]) == 1
    assert result["jobs"][0]["company_name"] == "Berlin Tech GmbH"
    assert result["has_next"] is True
    assert result["has_prev"] is False
    assert result["meta"]["last_page"] == 5


def test_fetch_arbeitnow_jobs_empty_data_and_invalid_page(make_mock_urlopen):
    payload = {
        "data": [],
        "links": {},
        "meta": {"current_page": 1, "last_page": 1},
    }
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(payload)):
        result = fetch_arbeitnow_jobs(page="invalid")

    assert result["error"] is None
    assert result["page"] == 1
    assert result["jobs"] == []
    assert result["has_next"] is False
    assert result["has_prev"] is False


def test_fetch_arbeitnow_jobs_uses_meta_when_next_link_missing(
    sample_api_response, make_mock_urlopen
):
    payload = {
        "data": sample_api_response["data"],
        "links": {"next": None, "prev": None},
        "meta": {"current_page": 2, "last_page": 4},
    }
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(payload)):
        result = fetch_arbeitnow_jobs(page=2)

    assert result["has_next"] is True
    assert result["has_prev"] is True


def test_fetch_arbeitnow_jobs_skips_invalid_records(make_mock_urlopen):
    payload = {
        "data": [
            None,
            {"title": "Missing ID"},
            {"slug": "valid-role", "title": "Valid Role", "company_name": "Good Co"},
        ]
    }
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(payload)):
        result = fetch_arbeitnow_jobs(page=1)

    assert len(result["jobs"]) == 1
    assert result["jobs"][0]["external_id"] == "valid-role"


def test_fetch_arbeitnow_jobs_returns_error_dict_on_api_failure():
    with patch("delivery.services.urlopen", side_effect=URLError("offline")):
        result = fetch_arbeitnow_jobs(page=2)

    assert result["jobs"] == []
    assert result["page"] == 2
    assert result["has_prev"] is True
    assert result["has_next"] is False
    assert "Could not reach Arbeitnow API" in result["error"]


@pytest.mark.django_db
def test_arbeitnow_jobs_view_filters_and_marks_saved_jobs(
    client, customer, sample_api_response, make_mock_urlopen
):
    imported_job = JobNotification.objects.create(
        external_id="senior-python-dev-berlin-101",
        source="Arbeitnow",
        job_title="Senior Python Developer",
        company_name="Berlin Tech GmbH",
        job_description="Build Django APIs.",
        job_role="Python",
        required_skills="Python, Django",
        experience_required="Not specified",
        job_location="Berlin (Remote)",
        employment_type="Full-Time",
        salary_package="65000-85000 EUR",
    )
    SavedJob.objects.create(customer=customer, job=imported_job)

    url = reverse("arbeitnow_jobs", kwargs={"username": customer.username})
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        response = client.get(url, {"q": "Django", "remote": "true", "page": "not-a-number"})

    assert response.status_code == 200
    assert response.context["page"] == 1
    assert response.context["remote_only"] is True
    assert len(response.context["jobs"]) == 1
    assert response.context["jobs"][0]["local_job_id"] == imported_job.id
    assert response.context["jobs"][0]["is_saved"] is True
    assert "Senior Python Developer" in response.content.decode()
    assert "Frontend Intern" not in response.content.decode()


@pytest.mark.django_db
def test_arbeitnow_jobs_view_displays_error_banner_when_api_fails(client, customer):
    url = reverse("arbeitnow_jobs", kwargs={"username": customer.username})
    with patch("delivery.services.urlopen", side_effect=URLError("network down")):
        response = client.get(url)

    assert response.status_code == 200
    assert "Unable to load live jobs" in response.content.decode()
    assert response.context["jobs"] == []


@pytest.mark.django_db
def test_arbeitnow_jobs_view_unknown_customer_returns_404(client):
    url = reverse("arbeitnow_jobs", kwargs={"username": "nobody"})
    response = client.get(url)
    assert response.status_code == 404
