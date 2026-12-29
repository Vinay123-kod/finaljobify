"""Tests for authentication and admin/seeker job CRUD views."""

from django.urls import reverse
import pytest

from delivery.models import Customer, JobNotification


@pytest.mark.django_db
def test_signup_creates_customer_and_rejects_duplicate(client):
    payload = {
        "username": "bob",
        "password": "password123",
        "email": "bob@test.com",
        "mobile": "9998887776",
        "address": "Chennai",
    }
    first_resp = client.post(reverse("signup"), payload)
    assert first_resp.status_code == 200
    assert Customer.objects.filter(username="bob").exists()

    dup_resp = client.post(reverse("signup"), payload)
    assert dup_resp.status_code == 200
    assert dup_resp.content.decode() == "Duplicate username!"
    assert Customer.objects.filter(username="bob").count() == 1


@pytest.mark.django_db
def test_signin_routes_admin_seeker_and_invalid_user(client, customer, admin_customer, job):
    admin_resp = client.post(
        reverse("signin"),
        {"username": admin_customer.username, "password": admin_customer.password},
    )
    assert admin_resp.status_code == 200
    assert "delivery/admin_home.html" in [t.name for t in admin_resp.templates]

    seeker_resp = client.post(
        reverse("signin"),
        {"username": customer.username, "password": customer.password},
    )
    assert seeker_resp.status_code == 200
    assert seeker_resp.context["username"] == customer.username
    assert list(seeker_resp.context["job"]) == [job]

    invalid_resp = client.post(
        reverse("signin"),
        {"username": "alice", "password": "wrong"},
    )
    assert invalid_resp.status_code == 200
    assert invalid_resp.content.decode() == "Please signup before signin"


@pytest.mark.django_db
def test_signout_flushes_session_and_redirects(client):
    session = client.session
    session["user"] = "alice"
    session.save()

    response = client.get(reverse("signout"))
    assert response.status_code == 302
    assert response.url == reverse("open_signin")
    assert "user" not in client.session


@pytest.mark.django_db
def test_add_job_creates_notification_and_rejects_duplicate_company(client):
    payload = {
        "job_title": "Backend Engineer",
        "company_name": "Nova Systems",
        "job_description": "Build scalable APIs.",
        "job_role": "Software Engineer",
        "required_skills": "Python, Django",
        "experience_required": "1-3 years",
        "job_location": "Hyderabad",
        "employment_type": "Full-Time",
        "salary_package": "10 LPA",
        "number_of_openings": "2",
        "application_deadline": "2027-08-01",
        "apply_link": "https://example.com/nova",
    }
    first_resp = client.post(reverse("add_job"), payload)
    assert first_resp.status_code == 200
    assert first_resp.content.decode() == "Job notification added successfully!"
    assert JobNotification.objects.filter(company_name="Nova Systems").count() == 1

    dup_resp = client.post(reverse("add_job"), payload)
    assert dup_resp.status_code == 200
    assert dup_resp.content.decode() == "Duplicate company name!"
    assert JobNotification.objects.filter(company_name="Nova Systems").count() == 1


@pytest.mark.django_db
def test_show_job_and_job_seeker_home_list_jobs(client, customer, job, second_job):
    show_resp = client.get(reverse("show_job"))
    assert show_resp.status_code == 200
    assert len(show_resp.context["jobList"]) == 2

    home_resp = client.get(reverse("job_seeker_home", kwargs={"username": customer.username}))
    assert home_resp.status_code == 200
    assert home_resp.context["username"] == customer.username
    assert {j.id for j in home_resp.context["job"]} == {job.id, second_job.id}


@pytest.mark.django_db
def test_open_update_job_and_update_job_persists_changes(client, job):
    open_resp = client.get(reverse("open_update_job", kwargs={"job_id": job.id}))
    assert open_resp.status_code == 200
    assert open_resp.context["job"] == job

    missing_open = client.get(reverse("open_update_job", kwargs={"job_id": 99999}))
    assert missing_open.content.decode() == "Job not found."

    update_payload = {
        "job_title": "Senior Python Developer",
        "company_name": "Acme Corp",
        "job_description": "Lead Django backend projects.",
        "job_role": "Lead Developer",
        "required_skills": "Python, Django, PostgreSQL",
        "experience_required": "4+ years",
        "job_location": "Remote",
        "employment_type": "Full-Time",
        "salary_package": "18 LPA",
        "number_of_openings": "1",
        "application_deadline": "2027-09-01",
        "apply_link": "https://example.com/apply/senior-python",
    }
    update_resp = client.post(reverse("update_job", kwargs={"job_id": job.id}), update_payload)
    assert update_resp.status_code == 200

    job.refresh_from_db()
    assert job.job_title == "Senior Python Developer"
    assert job.job_location == "Remote"
    assert job.salary_package == "18 LPA"
    assert job.number_of_openings == 1

    missing_update = client.post(reverse("update_job", kwargs={"job_id": 99999}), update_payload)
    assert missing_update.content.decode() == "Job not found."


@pytest.mark.django_db
def test_delete_job_removes_record_and_handles_missing_id(client, job):
    delete_resp = client.get(reverse("delete_job", kwargs={"job_id": job.id}))
    assert delete_resp.status_code == 302
    assert delete_resp.url == reverse("show_job")
    assert not JobNotification.objects.filter(id=job.id).exists()

    missing_resp = client.get(reverse("delete_job", kwargs={"job_id": 99999}))
    assert missing_resp.content.decode() == "Job not found."


@pytest.mark.django_db
def test_job_details_valid_and_missing_job(client, customer, job):
    resp = client.get(
        reverse("job_details", kwargs={"job_id": job.id, "username": customer.username})
    )
    assert resp.status_code == 200
    assert resp.context["job"] == job
    assert resp.context["username"] == customer.username

    missing_resp = client.get(
        reverse("job_details", kwargs={"job_id": 99999, "username": customer.username})
    )
    assert missing_resp.status_code == 404
