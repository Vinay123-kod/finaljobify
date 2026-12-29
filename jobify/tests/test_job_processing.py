"""Unit tests for Arbeitnow job data processing helpers in delivery.services."""

from datetime import datetime, timezone

import pytest

from delivery.services import (
    DEFAULT_COMPANY_LOGO,
    _format_location,
    _format_salary,
    _map_employment_type,
    _parse_created_at,
    _sanitize_url,
    html_to_text,
    normalize_arbeitnow_job,
)


def test_html_to_text_converts_markup_and_strips_scripts():
    raw = (
        "<div><h2>Role</h2><p>Hello &amp; welcome!</p>"
        "<style>.hide{display:none}</style>"
        "<script>alert('xss')</script>"
        "<ul><li>Python</li><li>SQL</li></ul></div>"
    )
    cleaned = html_to_text(raw)

    assert "Role" in cleaned
    assert "Hello & welcome!" in cleaned
    assert "- Python" in cleaned
    assert "- SQL" in cleaned
    assert "<" not in cleaned
    assert "alert('xss')" not in cleaned
    assert "display:none" not in cleaned


@pytest.mark.parametrize("raw_html", [None, "", "   "])
def test_html_to_text_empty_inputs(raw_html):
    assert html_to_text(raw_html) == ""


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.com/jobs/1", "https://example.com/jobs/1"),
        ("  http://example.com/apply  ", "http://example.com/apply"),
        ("javascript:alert(1)", ""),
        ("ftp://example.com/file", ""),
        ("/relative/path", ""),
        ("not-a-url", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_sanitize_url(url, expected):
    assert _sanitize_url(url) == expected


def test_sanitize_url_truncates_to_500_chars():
    long_url = "https://example.com/" + ("a" * 600)
    sanitized = _sanitize_url(long_url)
    assert len(sanitized) == 500
    assert sanitized.startswith("https://example.com/")


@pytest.mark.parametrize(
    "job_types, expected",
    [
        (["Full-time"], "Full-Time"),
        (["Part-time"], "Part-Time"),
        (["part time"], "Part-Time"),
        (["Teilzeit"], "Part-Time"),
        (["Internship"], "Internship"),
        (["Working student"], "Internship"),
        (["Werkstudent"], "Internship"),
        (["Praktikum"], "Internship"),
        ([], "Full-Time"),
        (None, "Full-Time"),
        ("Internship", "Full-Time"),  # Non-list falls back to Full-Time
    ],
)
def test_map_employment_type(job_types, expected):
    assert _map_employment_type(job_types) == expected


@pytest.mark.parametrize(
    "location, remote, expected",
    [
        ("Berlin", False, "Berlin"),
        ("Berlin", True, "Berlin (Remote)"),
        ("Berlin (Remote)", True, "Berlin (Remote)"),
        ("", True, "Remote"),
        ("", False, "Not specified"),
        (None, False, "Not specified"),
        pytest.param("A" * 200, False, "A" * 150, id="truncates-150-chars"),
    ],
)
def test_format_location(location, remote, expected):
    assert _format_location(location, remote) == expected


@pytest.mark.parametrize(
    "salary, expected",
    [
        ({"min": 50000, "max": 70000, "currency": "EUR"}, "50000-70000 EUR"),
        ({"from": 40000, "to": 60000, "currency": "USD"}, "40000-60000 USD"),
        ({"min": 55000, "currency": "EUR"}, "55000 EUR"),
        ({"max": 80000, "currency": "EUR"}, "Up to 80000 EUR"),
        ({}, "Not disclosed"),
        ("75000 EUR", "75000 EUR"),
        ("   ", "Not disclosed"),
        (None, "Not disclosed"),
        pytest.param("X" * 150, "X" * 100, id="truncates-100-chars"),
    ],
)
def test_format_salary(salary, expected):
    assert _format_salary(salary) == expected


def test_parse_created_at_valid_formats():
    from_timestamp = _parse_created_at(1700000000)
    assert isinstance(from_timestamp, datetime)
    assert from_timestamp.tzinfo == timezone.utc
    assert from_timestamp == datetime.fromtimestamp(1700000000, tz=timezone.utc)

    from_iso = _parse_created_at("2026-05-01T10:30:00Z")
    assert from_iso == datetime(2026, 5, 1, 10, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "raw_value",
    [None, "", "not-a-date", 10**20, ["invalid"]],
)
def test_parse_created_at_invalid_inputs_return_none(raw_value):
    assert _parse_created_at(raw_value) is None


def test_normalize_arbeitnow_job_valid_payload(sample_api_response):
    normalized = normalize_arbeitnow_job(sample_api_response["data"][0])

    assert normalized["external_id"] == "senior-python-dev-berlin-101"
    assert normalized["source"] == "Arbeitnow"
    assert normalized["job_title"] == "Senior Python Developer"
    assert normalized["company_name"] == "Berlin Tech GmbH"
    assert normalized["job_location"] == "Berlin (Remote)"
    assert normalized["employment_type"] == "Full-Time"
    assert normalized["job_role"] == "Python"
    assert normalized["required_skills"] == "Python, Django, Backend"
    assert normalized["salary_package"] == "65000-85000 EUR"
    assert normalized["number_of_openings"] == 1
    assert normalized["job_status"] == "Active"
    assert normalized["company_logo"] == DEFAULT_COMPANY_LOGO
    assert normalized["remote"] is True
    assert "alert('xss')" not in normalized["job_description"]


def test_normalize_arbeitnow_job_uses_defaults_and_sanitizes_url():
    minimal = {
        "slug": "minimal-job",
        "url": "javascript:void(0)",
    }
    normalized = normalize_arbeitnow_job(minimal)

    assert normalized["external_id"] == "minimal-job"
    assert normalized["job_title"] == "Untitled Position"
    assert normalized["company_name"] == "Unknown Company"
    assert normalized["job_description"] == "No description provided."
    assert normalized["job_role"] == "Untitled Position"
    assert normalized["required_skills"] == "See description"
    assert normalized["salary_package"] == "Not disclosed"
    assert normalized["apply_link"] == ""


def test_normalize_arbeitnow_job_falls_back_to_url_for_external_id():
    raw = {"url": "https://www.arbeitnow.com/jobs/unique-role", "title": "Engineer"}
    normalized = normalize_arbeitnow_job(raw)
    assert normalized["external_id"] == "https://www.arbeitnow.com/jobs/unique-role"


@pytest.mark.parametrize(
    "invalid_payload",
    [
        None,
        "string",
        [],
        {},
        {"slug": "", "url": ""},
        {"slug": "   ", "url": "javascript:alert(1)"},
    ],
)
def test_normalize_arbeitnow_job_rejects_invalid_records(invalid_payload):
    assert normalize_arbeitnow_job(invalid_payload) is None
