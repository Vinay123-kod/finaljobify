"""Mocked tests for external Arbeitnow API fetching, syncing, and CLI command."""

from io import StringIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.management import call_command
from django.core.management.base import CommandError
import pytest

from delivery.models import JobNotification
from delivery.services import (
    fetch_arbeitnow_page,
    find_and_import_arbeitnow_job,
    normalize_arbeitnow_job,
    sync_arbeitnow_jobs,
    upsert_arbeitnow_job,
)


def test_fetch_arbeitnow_page_builds_url_and_parses_json(
    sample_api_response, make_mock_urlopen, settings
):
    settings.ARBEITNOW_API_URL = "https://mock.arbeitnow.test/api?lang=en"
    settings.ARBEITNOW_API_TIMEOUT = 7

    with patch(
        "delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)
    ) as mock_open:
        payload, error = fetch_arbeitnow_page(page=3)

    assert error is None
    assert payload == sample_api_response
    request_obj = mock_open.call_args[0][0]
    assert request_obj.full_url == "https://mock.arbeitnow.test/api?lang=en&page=3"
    assert mock_open.call_args[1]["timeout"] == 7


@pytest.mark.parametrize("bad_page", [0, -5, "abc", None])
def test_fetch_arbeitnow_page_clamps_invalid_page_to_1(
    sample_api_response, make_mock_urlopen, bad_page
):
    with patch(
        "delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)
    ) as mock_open:
        _, error = fetch_arbeitnow_page(page=bad_page)

    assert error is None
    request_obj = mock_open.call_args[0][0]
    assert "page=1" in request_obj.full_url


@pytest.mark.parametrize(
    "exc_factory, expected_message",
    [
        (
            lambda: HTTPError("https://example.com", 503, "Service Unavailable", None, None),
            "Arbeitnow API returned HTTP 503.",
        ),
        (
            lambda: URLError("connection refused"),
            "Could not reach Arbeitnow API: connection refused",
        ),
        (
            lambda: TimeoutError("timed out"),
            "Arbeitnow API request timed out.",
        ),
    ],
    ids=["http_503", "url_error", "timeout"],
)
def test_fetch_arbeitnow_page_handles_network_errors(exc_factory, expected_message):
    with patch("delivery.services.urlopen", side_effect=exc_factory()):
        payload, error = fetch_arbeitnow_page(page=1)

    assert payload is None
    assert error == expected_message


@pytest.mark.parametrize(
    "raw_bytes, expected_message",
    [
        (b"{not valid json", "Failed to parse JSON response from Arbeitnow API."),
        (b"\xff\xfe\xfd", "Failed to parse JSON response from Arbeitnow API."),
        (b'["unexpected", "list"]', "Unexpected response format from Arbeitnow API."),
    ],
)
def test_fetch_arbeitnow_page_handles_bad_payloads(
    make_mock_urlopen, raw_bytes, expected_message
):
    with patch(
        "delivery.services.urlopen", return_value=make_mock_urlopen(None, raw_bytes=raw_bytes)
    ):
        payload, error = fetch_arbeitnow_page(page=1)

    assert payload is None
    assert error == expected_message


@pytest.mark.django_db
def test_upsert_arbeitnow_job_creates_then_updates(sample_api_response):
    normalized = normalize_arbeitnow_job(sample_api_response["data"][0])
    created_job, created = upsert_arbeitnow_job(normalized)
    assert created is True
    assert created_job.source == "Arbeitnow"
    assert created_job.job_title == "Senior Python Developer"

    normalized["job_title"] = "Staff Python Developer"
    updated_job, created_again = upsert_arbeitnow_job(normalized)
    assert created_again is False
    assert updated_job.id == created_job.id
    assert updated_job.job_title == "Staff Python Developer"
    assert JobNotification.objects.count() == 1


@pytest.mark.django_db
def test_find_and_import_arbeitnow_job_returns_existing_without_api_call(job):
    job.external_id = "already-imported-1"
    job.source = "Arbeitnow"
    job.save()

    with patch("delivery.services.urlopen") as mock_open:
        found, created, error = find_and_import_arbeitnow_job("already-imported-1")

    mock_open.assert_not_called()
    assert error is None
    assert created is False
    assert found.id == job.id


@pytest.mark.django_db
def test_find_and_import_arbeitnow_job_imports_from_api(
    sample_api_response, make_mock_urlopen
):
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        imported, created, error = find_and_import_arbeitnow_job(
            "frontend-intern-munich-202", page=1
        )

    assert error is None
    assert created is True
    assert imported.job_title == "Frontend Intern"


@pytest.mark.django_db
def test_find_and_import_arbeitnow_job_missing_or_error(
    sample_api_response, make_mock_urlopen
):
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        imported, created, error = find_and_import_arbeitnow_job("does-not-exist", page=1)
    assert imported is None
    assert created is False
    assert error == "Job listing was not found on Arbeitnow."

    with patch("delivery.services.urlopen", side_effect=URLError("down")):
        imported, created, error = find_and_import_arbeitnow_job("senior-python-dev-berlin-101")
    assert imported is None
    assert created is False
    assert "Could not reach Arbeitnow API" in error


@pytest.mark.django_db
def test_sync_arbeitnow_jobs_is_idempotent_and_respects_limit(
    sample_api_response, make_mock_urlopen
):
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        created, updated, error = sync_arbeitnow_jobs(page=1, limit=2)
    assert (created, updated, error) == (2, 0, None)
    assert JobNotification.objects.filter(source="Arbeitnow").count() == 2

    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        created, updated, error = sync_arbeitnow_jobs(page=1, limit=2)
    assert (created, updated, error) == (0, 2, None)
    assert JobNotification.objects.filter(source="Arbeitnow").count() == 2


@pytest.mark.django_db
def test_sync_arbeitnow_jobs_returns_error_when_fetch_fails():
    with patch("delivery.services.urlopen", side_effect=TimeoutError("slow")):
        created, updated, error = sync_arbeitnow_jobs(page=1, limit=5)

    assert (created, updated) == (0, 0)
    assert error == "Arbeitnow API request timed out."
    assert JobNotification.objects.count() == 0


@pytest.mark.django_db
def test_sync_arbeitnow_management_command_success(sample_api_response, make_mock_urlopen):
    stdout = StringIO()
    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        call_command("sync_arbeitnow", "--page", "1", "--limit", "1", stdout=stdout)

    assert "1 created, 0 updated" in stdout.getvalue()
    assert JobNotification.objects.count() == 1


@pytest.mark.django_db
def test_sync_arbeitnow_management_command_raises_on_api_error():
    with patch("delivery.services.urlopen", side_effect=URLError("offline")):
        with pytest.raises(CommandError, match="Could not reach Arbeitnow API"):
            call_command("sync_arbeitnow")
