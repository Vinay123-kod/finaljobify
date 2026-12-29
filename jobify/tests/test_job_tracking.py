"""Tests for application tracking and admin Arbeitnow sync view."""

from unittest.mock import patch
from urllib.error import URLError

from django.urls import reverse
import pytest

from delivery.models import JobNotification, SavedJob


@pytest.mark.django_db
def test_apply_job_creates_entry_and_blocks_duplicate_application(client, customer, job):
    url = reverse("apply_job", kwargs={"job_id": job.id, "username": customer.username})

    first_resp = client.get(url)
    assert first_resp.status_code == 302
    assert first_resp.url == reverse("job_seeker_home", kwargs={"username": customer.username})
    assert SavedJob.objects.filter(customer=customer, job=job).count() == 1

    second_resp = client.get(url)
    assert second_resp.status_code == 200
    assert second_resp.content.decode() == "You have already applied for this job."
    assert SavedJob.objects.filter(customer=customer, job=job).count() == 1


@pytest.mark.django_db
def test_apply_job_returns_404_for_missing_customer_or_job(client, customer, job):
    assert (
        client.get(reverse("apply_job", kwargs={"job_id": job.id, "username": "nobody"})).status_code
        == 404
    )
    assert (
        client.get(
            reverse("apply_job", kwargs={"job_id": 99999, "username": customer.username})
        ).status_code
        == 404
    )


@pytest.mark.django_db
def test_application_history_shows_tracked_jobs(client, customer, saved_job):
    url = reverse("application_history", kwargs={"username": customer.username})
    response = client.get(url)

    assert response.status_code == 200
    applied_jobs = list(response.context["applied_jobs"])
    assert len(applied_jobs) == 1
    assert applied_jobs[0].job == saved_job.job
    assert saved_job.job.job_title in response.content.decode()


@pytest.mark.django_db
def test_application_history_empty_and_unknown_user(client, customer):
    url = reverse("application_history", kwargs={"username": customer.username})
    response = client.get(url)
    assert response.status_code == 200
    assert list(response.context["applied_jobs"]) == []
    assert "No applications submitted yet." in response.content.decode()

    assert (
        client.get(reverse("application_history", kwargs={"username": "missing"})).status_code
        == 404
    )


@pytest.mark.django_db
def test_admin_sync_arbeitnow_view_get_and_post(client, sample_api_response, make_mock_urlopen):
    url = reverse("sync_arbeitnow")

    get_resp = client.get(url)
    assert get_resp.status_code == 302
    assert get_resp.url == reverse("show_job")
    assert JobNotification.objects.count() == 0

    with patch("delivery.services.urlopen", return_value=make_mock_urlopen(sample_api_response)):
        post_resp = client.post(url, {"page": "bad", "limit": "999"}, follow=True)

    assert post_resp.status_code == 200
    assert JobNotification.objects.count() == 3
    assert "3 new job(s) added" in post_resp.content.decode()


@pytest.mark.django_db
def test_admin_sync_arbeitnow_view_shows_error_message(client):
    url = reverse("sync_arbeitnow")
    with patch("delivery.services.urlopen", side_effect=URLError("down")):
        response = client.post(url, {"page": 1, "limit": 10}, follow=True)

    assert response.status_code == 200
    assert "Arbeitnow sync failed" in response.content.decode()
    assert JobNotification.objects.count() == 0
