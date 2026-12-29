"""Tests for saving, retrieving, importing, and removing saved jobs."""

from unittest.mock import patch
from urllib.error import URLError

from django.urls import reverse
import pytest

from delivery.models import JobNotification, SavedJob


@pytest.mark.django_db
def test_save_job_creates_bookmark_and_prevents_duplicates(client, customer, job):
    url = reverse("save_job", kwargs={"job_id": job.id, "username": customer.username})
    expected_redirect = reverse("saved_jobs", kwargs={"username": customer.username})

    first_response = client.get(url)
    assert first_response.status_code == 302
    assert first_response.url == expected_redirect
    assert SavedJob.objects.filter(customer=customer, job=job).count() == 1

    second_response = client.get(url)
    assert second_response.status_code == 302
    assert SavedJob.objects.filter(customer=customer, job=job).count() == 1


@pytest.mark.django_db
def test_save_job_returns_404_for_missing_customer_or_job(client, customer, job):
    missing_customer_url = reverse(
        "save_job", kwargs={"job_id": job.id, "username": "ghost"}
    )
    missing_job_url = reverse(
        "save_job", kwargs={"job_id": 99999, "username": customer.username}
    )

    assert client.get(missing_customer_url).status_code == 404
    assert client.get(missing_job_url).status_code == 404


@pytest.mark.django_db
def test_saved_jobs_lists_only_customers_bookmarks(client, customer, saved_job, second_job):
    other_customer_url = reverse("saved_jobs", kwargs={"username": "unknown"})
    assert client.get(other_customer_url).status_code == 404

    url = reverse("saved_jobs", kwargs={"username": customer.username})
    response = client.get(url)

    assert response.status_code == 200
    entries = list(response.context["saved_entries"])
    assert len(entries) == 1
    assert entries[0].job == saved_job.job
    assert saved_job.job.job_title in response.content.decode()
    assert second_job.job_title not in response.content.decode()


@pytest.mark.django_db
def test_remove_saved_job_deletes_bookmark(client, customer, saved_job):
    url = reverse(
        "remove_saved_job",
        kwargs={"saved_id": saved_job.id, "username": customer.username},
    )
    response = client.get(url)

    assert response.status_code == 302
    assert response.url == reverse("saved_jobs", kwargs={"username": customer.username})
    assert not SavedJob.objects.filter(id=saved_job.id).exists()


@pytest.mark.django_db
def test_remove_saved_job_returns_404_for_nonexistent_id(client, customer):
    url = reverse(
        "remove_saved_job",
        kwargs={"saved_id": 99999, "username": customer.username},
    )
    assert client.get(url).status_code == 404


@pytest.mark.django_db
def test_import_arbeitnow_job_save_and_view_actions(
    client, customer, sample_api_response, make_mock_urlopen
):
    url = reverse("import_arbeitnow_job", kwargs={"username": customer.username})

    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        save_resp = client.post(
            url,
            {
                "external_id": "senior-python-dev-berlin-101",
                "page": 1,
                "action": "save",
            },
        )
    assert save_resp.status_code == 302
    assert save_resp.url == reverse("saved_jobs", kwargs={"username": customer.username})
    saved_imported = JobNotification.objects.get(external_id="senior-python-dev-berlin-101")
    assert SavedJob.objects.filter(customer=customer, job=saved_imported).exists()

    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        view_resp = client.post(
            url,
            {
                "external_id": "frontend-intern-munich-202",
                "page": 1,
                "action": "view",
            },
        )
    intern_job = JobNotification.objects.get(external_id="frontend-intern-munich-202")
    assert view_resp.status_code == 302
    assert view_resp.url == reverse(
        "job_details", kwargs={"job_id": intern_job.id, "username": customer.username}
    )


@pytest.mark.django_db
def test_import_arbeitnow_job_handles_get_missing_id_and_api_error(client, customer):
    url = reverse("import_arbeitnow_job", kwargs={"username": customer.username})
    browse_url = reverse("arbeitnow_jobs", kwargs={"username": customer.username})

    get_resp = client.get(url)
    assert get_resp.status_code == 302
    assert get_resp.url == browse_url

    empty_id_resp = client.post(url, {"external_id": "   ", "page": "bad"})
    assert empty_id_resp.status_code == 302
    assert empty_id_resp.url == browse_url

    with patch("delivery.services.urlopen", side_effect=URLError("offline")):
        error_resp = client.post(url, {"external_id": "some-job", "page": 1})
    assert error_resp.status_code == 302
    assert error_resp.url == browse_url
    assert JobNotification.objects.count() == 0
